import datetime
from collections.abc import Mapping

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.screen import ModalScreen

from todoist_tui.tui.screens.calendar import NAV_HINT, Calendar, moved
from todoist_tui.tui.screens.scrolling import ScrollBody, page_scrolled


class DayPickerScreen(ModalScreen[datetime.date | None]):
    """Browse the month tinted by load and pick a day to open. Escape cancels."""

    DEFAULT_CSS = """
    DayPickerScreen {
        align: center middle;
    }
    DayPickerScreen ScrollBody {
        width: auto;
        padding: 1 2;
        border: round $primary;
    }
    DayPickerScreen Calendar {
        width: auto;
        height: auto;
    }
    """

    def __init__(
        self,
        today: datetime.date,
        start: datetime.date,
        loads: Mapping[datetime.date, int],
    ) -> None:
        super().__init__()
        self._today = today
        self._cursor = start
        self._loads = loads

    def compose(self) -> ComposeResult:
        with ScrollBody():
            yield Calendar(id="calendar")

    def on_mount(self) -> None:
        self._refresh()  # the load tint resolves only once the calendar is mounted

    def on_key(self, event: events.Key) -> None:
        if page_scrolled(self, event.key):
            event.stop()
            return
        if event.key == "escape":
            self.dismiss(None)
        elif event.key == "enter":
            self.dismiss(self._cursor)
        elif event.key == "t":
            self._cursor = self._today
            self._refresh()
        elif (cursor := moved(self._cursor, event.key, event.character)) is not None:
            self._cursor = cursor
            self._refresh()
        event.stop()  # consume every key so app bindings never fire under the modal

    def _refresh(self) -> None:
        calendar = self.query_one(Calendar)
        text = Text(f"Go to day — {self._cursor:%B %Y}\n\n", style="bold")
        text.append_text(calendar.month(self._cursor, self._today, self._loads))
        text.append(f"\n{NAV_HINT}  t today  enter open  esc cancel", style="dim")
        calendar.update(text)
