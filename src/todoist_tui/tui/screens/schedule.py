import datetime
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal

from rich.style import Style
from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.screen import ModalScreen
from textual.widgets import Input, Static

from todoist_tui.domain.day_load import LoadLevel, load_level
from todoist_tui.domain.deadline import Deadline
from todoist_tui.domain.due import Due, DueText
from todoist_tui.domain.schedule import (
    POSTPONE_LADDER,
    Postpone,
    QuickKind,
    month_weeks,
    parse_time_digits,
    quick_due,
    reschedule,
    shift_month,
)
from todoist_tui.tui.screens.scrolling import ScrollBody, page_scrolled
from todoist_tui.tui.theme import PALETTE_CLASSES, PALETTE_CSS, load_styles

Kind = Literal["due", "deadline"]


@dataclass(frozen=True, slots=True)
class DueResult:
    """A chosen date. `text` set means the user typed natural language for
    Todoist to parse and wins over `due`; `postpone` set means "in X", resolved
    per task against its own time; otherwise `due is None` means "clear it"
    (distinct from a cancelled modal, which dismisses with None instead of a
    DueResult). In deadline mode the carried `Due` is date-only — the caller
    reads its `date`."""

    due: Due | None = None
    text: str | None = None
    postpone: Postpone | None = None


def rescheduled(
    result: DueResult, current: Due | DueText | None
) -> Due | DueText | None:
    """What a task's due becomes once the picker's answer lands on it: a typed
    phrase verbatim, otherwise the picked date grafted onto the task's own rule
    so a recurring task keeps recurring."""
    if result.text is not None:
        return DueText(result.text)
    original = current if isinstance(current, Due) else None
    if result.postpone is not None:
        return result.postpone.applied_to(original)
    return reschedule(original, result.due)


def deadline_start(
    deadline: Deadline | None, due: Due | DueText | None
) -> datetime.date | None:
    """Where the deadline calendar opens: the deadline itself, else the due
    date, since a deadline usually lands on or after it."""
    if deadline is not None:
        return deadline.date
    return due.date if isinstance(due, Due) else None


# Quick-key row: key -> (quick kind, label shown in the hint).
_QUICK_KEYS: dict[str, tuple[QuickKind, str]] = {
    "t": ("today", "Today"),
    "m": ("tomorrow", "Tomorrow"),
    "w": ("next_week", "Next week"),
    "e": ("weekend", "Weekend"),
    "x": ("clear", "No date"),
}
_HINT = "  ".join(f"[{key}] {label}" for key, (_kind, label) in _QUICK_KEYS.items())
_WEEKDAYS = "Mo Tu We Th Fr Sa Su"

_DAY = datetime.timedelta(days=1)
_WEEK = datetime.timedelta(days=7)
# Calendar cursor moves: h/j/k/l like the task list, [/] step whole months.
_VIM_NAV: dict[str, Callable[[datetime.date], datetime.date]] = {
    "h": lambda d: d - _DAY,
    "l": lambda d: d + _DAY,
    "k": lambda d: d - _WEEK,
    "j": lambda d: d + _WEEK,
    "[": lambda d: shift_month(d, -1),
    "]": lambda d: shift_month(d, 1),
}
# Arrows are aliases of hjkl. Looked up by Textual key name, since arrow keys
# carry no character — the bracket keys have no key-name entry and fall back to it.
_NAV = _VIM_NAV | {
    arrow: _VIM_NAV[vim]
    for arrow, vim in (("left", "h"), ("right", "l"), ("up", "k"), ("down", "j"))
}


class Calendar(Static):
    """The month grid and its hints. Palette-aware, so day loads tint here."""

    COMPONENT_CLASSES: ClassVar[set[str]] = set(PALETTE_CLASSES)
    DEFAULT_CSS = PALETTE_CSS


class ScheduleScreen(ModalScreen["DueResult | None"]):
    """Pick a due date: quick keys commit at once, or arrow the calendar and
    press enter. Escape cancels (dismisses None)."""

    # "" disables auto-focus: the calendar owns the keys until `s` focuses the Input
    AUTO_FOCUS: ClassVar[str | None] = ""

    DEFAULT_CSS = """
    ScheduleScreen {
        align: center middle;
    }
    ScheduleScreen ScrollBody {
        width: 70%;
        max-width: 80;
        padding: 1 2;
        border: round $primary;
    }
    ScheduleScreen Static {
        width: 100%;
        height: auto;
    }
    ScheduleScreen Input {
        width: 100%;
        border: round $primary;
    }
    """

    def __init__(
        self,
        today: datetime.date,
        current: datetime.date | None = None,
        current_time: datetime.time | None = None,
        kind: Kind = "due",
        allow_text: bool = False,
        current_text: str | None = None,
        now: datetime.datetime | None = None,
        loads: Mapping[datetime.date, int] | None = None,
    ) -> None:
        super().__init__()
        self._today = today
        # open tasks per day; None hides the load tint and summary altogether
        self._loads = loads
        # "in X" counts from the wall clock, so +/- stay off without one
        self._now = now if kind == "due" else None
        self._current = Due(current, current_time) if current else None
        self._postpone_step = 0  # rungs climbed on POSTPONE_LADDER; 0 = off
        self._kind = kind
        self._allow_text = allow_text
        self._current_text = current_text or ""
        self._cursor = current or today  # calendar starts on the task's date
        # Time-of-day buffer as typed digits (HHMM); "" means all-day. Deadlines
        # are date-only, so the buffer is always empty and the time UI is hidden.
        self._time = (
            f"{current_time:%H%M}" if kind == "due" and current_time is not None else ""
        )
        self._error: str | None = None

    def compose(self) -> ComposeResult:
        # the calendar is a dozen rows before the hints below it; the phrase box
        # scrolls with it rather than beside it, or a short terminal drops it
        with ScrollBody():
            yield Calendar(id="schedule")
            if self._allow_text:
                yield Input(
                    value=self._current_text,
                    placeholder="every mon until Dec 31",
                    # keep a prefilled rule: focusing a selecting Input wipes it
                    # on the first keypress
                    select_on_focus=False,
                    id="due-text",
                )

    def on_mount(self) -> None:
        self._refresh()  # the load tint resolves only once the calendar is mounted

    def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if text:  # an empty phrase says nothing: stay open
            self.dismiss(DueResult(text=text))

    def on_key(self, event: events.Key) -> None:
        if page_scrolled(self, event.key):
            event.stop()
            return
        if self._typing:
            if event.key == "escape":  # back to the calendar, keeping the text
                self.set_focus(None)
                event.stop()
            return
        if event.key == "escape":
            self.dismiss(None)
        elif event.key == "enter":
            self._confirm()
        elif event.key in _QUICK_KEYS:  # quick keys are all-day, ignore any time
            kind, _label = _QUICK_KEYS[event.key]
            self.dismiss(DueResult(quick_due(kind, self._today)))
        elif self._allow_text and event.key == "s":
            self.query_one("#due-text", Input).focus()
        elif self._now is not None and event.character in ("+", "-"):
            step = self._postpone_step + (1 if event.character == "+" else -1)
            self._postpone_step = max(0, min(len(POSTPONE_LADDER), step))
            self._refresh()
        elif self._kind == "due" and event.character and event.character.isdigit():
            # a full buffer restarts, so a prefilled time is retyped without clearing
            self._edit_time(
                event.character
                if len(self._time) == 4
                else self._time + event.character
            )
        elif self._kind == "due" and event.key == "backspace":
            self._edit_time(self._time[:-1])
        elif self._kind == "due" and event.key == "r":  # remove time, keep date
            self._edit_time("")
        elif (
            move := _NAV.get(event.key) or _NAV.get(event.character or "")
        ) is not None:
            self._cursor = move(self._cursor)
            self._postpone_step = 0  # a picked day replaces "in X"
            self._refresh()
        event.stop()  # consume every key so app bindings never fire under the modal

    def _edit_time(self, digits: str) -> None:
        self._time = digits
        self._postpone_step = 0  # any time edit replaces "in X"
        self._error = None
        self._refresh()

    def _confirm(self) -> None:
        if (postpone := self._postpone) is not None:
            self.dismiss(DueResult(postpone=postpone))
            return
        try:
            time = parse_time_digits(self._time)
        except ValueError:
            self._error = f"invalid time: {self._time}"
            self._refresh()
            return
        self.dismiss(DueResult(Due(date=self._cursor, time=time)))

    @property
    def _postpone(self) -> Postpone | None:
        if self._now is None or not self._postpone_step:
            return None
        return Postpone(POSTPONE_LADDER[self._postpone_step - 1], self._now)

    @property
    def _typing(self) -> bool:
        return isinstance(self.focused, Input)

    def _refresh(self) -> None:
        self.query_one("#schedule", Calendar).update(self._content())

    def _content(self) -> Text:
        text = Text()
        label = "deadline" if self._kind == "deadline" else "due"
        text.append(f"Set {label} — {self._cursor:%B %Y}\n\n", style="bold")
        text.append(f"{_HINT}\n\n")
        text.append(f"{_WEEKDAYS}\n", style="dim")
        tints = load_styles(self.query_one("#schedule", Calendar))
        for week in month_weeks(self._cursor.year, self._cursor.month):
            for column, cell in enumerate(week):
                if column:
                    text.append(" ")
                if cell is None:
                    text.append("  ")
                else:
                    text.append(f"{cell.day:2d}", style=self._day_style(cell, tints))
            text.append("\n")
        if self._loads is not None:
            text.append(f"\n{_load_summary(self._cursor, self._loads)}\n")
        if self._kind == "due":
            text.append(f"\n\n{self._time_line()}\n")
        else:
            text.append("\n\n")
        if self._error is not None:
            text.append(f"{self._error}\n", style="bold red")
        hint = "hjkl/arrows move  [ ] month"
        if self._kind == "due":
            hint += "  digits time"
            if self._now is not None:
                hint += "  +/- in"
            if self._time:
                hint += "  r remove time"
        if self._allow_text:
            hint += "  s type"
        hint += "  enter pick  esc cancel"
        text.append(hint, style="dim")
        return text

    def _day_style(self, day: datetime.date, tints: Mapping[LoadLevel, Style]) -> Style:
        style = Style()
        if self._loads is not None:
            style = tints[load_level(self._loads.get(day, 0))]
        if day == self._cursor:
            return style + Style(reverse=True)
        if day == self._today:
            return style + Style(bold=True, underline=True)
        return style

    def _time_line(self) -> Text:
        line = Text("Time: ", style="bold")
        if (postpone := self._postpone) is not None:
            landing = postpone.applied_to(self._current)
            day = "today" if landing.date == self._today else f"{landing.date:%a %d %b}"
            line.append(f"in {_offset_label(postpone.by)}")
            line.append(f"  → {landing.time:%H:%M} {day}", style="dim")
            return line
        if not self._time:
            line.append("all-day", style="dim")
            return line
        line.append(self._time)
        try:  # show the parsed HH:MM preview while the buffer is valid
            parsed = parse_time_digits(self._time)
        except ValueError:
            return line
        if parsed is not None:
            line.append(f"  → {parsed:%H:%M}", style="dim")
        return line


def _load_summary(day: datetime.date, loads: Mapping[datetime.date, int]) -> str:
    count = loads.get(day, 0)
    tasks = "no tasks" if not count else f"{count} task{'s' if count > 1 else ''}"
    return f"{day:%a %d %b} · {tasks}"


def _offset_label(offset: datetime.timedelta) -> str:
    hours, minutes = divmod(int(offset.total_seconds()) // 60, 60)
    if not hours:
        return f"{minutes}m"
    return f"{hours}h{minutes}m" if minutes else f"{hours}h"
