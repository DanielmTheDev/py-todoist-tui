import datetime
from collections.abc import Callable, Mapping
from typing import ClassVar

from rich.style import Style
from rich.text import Text
from textual.widgets import Static

from todoist_tui.domain.day_load import LoadLevel, load_level
from todoist_tui.domain.schedule import month_weeks, shift_month
from todoist_tui.tui.theme import PALETTE_CLASSES, PALETTE_CSS, load_styles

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

NAV_HINT = "hjkl/arrows move  [ ] month"


def moved(
    cursor: datetime.date, key: str, character: str | None
) -> datetime.date | None:
    """Where a calendar key takes the cursor, or None if it is no move."""
    move = _NAV.get(key) or _NAV.get(character or "")
    return move(cursor) if move is not None else None


class Calendar(Static):
    """A month grid. Palette-aware, so day loads tint here."""

    COMPONENT_CLASSES: ClassVar[set[str]] = set(PALETTE_CLASSES)
    DEFAULT_CSS = PALETTE_CSS

    def month(
        self,
        cursor: datetime.date,
        today: datetime.date,
        loads: Mapping[datetime.date, int] | None,
    ) -> Text:
        """The weekday header and `cursor`'s month; with `loads`, every day
        tinted by how full it is and a line summing up the cursor's day."""
        tints: Mapping[LoadLevel, Style] = (
            load_styles(self) if loads is not None else {}
        )
        text = Text(f"{_WEEKDAYS}\n", style="dim")
        for week in month_weeks(cursor.year, cursor.month):
            for column, cell in enumerate(week):
                if column:
                    text.append(" ")
                if cell is None:
                    text.append("  ")
                    continue
                style = Style()
                if loads is not None:
                    style = tints[load_level(loads.get(cell, 0))]
                text.append(
                    f"{cell.day:2d}", style=style + _marker(cell, cursor, today)
                )
            text.append("\n")
        if loads is not None:
            text.append(f"\n{_load_summary(cursor, loads)}\n")
        return text


def _marker(day: datetime.date, cursor: datetime.date, today: datetime.date) -> Style:
    if day == cursor:
        return Style(reverse=True)
    if day == today:
        return Style(bold=True, underline=True)
    return Style()


def _load_summary(day: datetime.date, loads: Mapping[datetime.date, int]) -> str:
    count = loads.get(day, 0)
    tasks = "no tasks" if not count else f"{count} task{'s' if count > 1 else ''}"
    return f"{day:%a %d %b} · {tasks}"
