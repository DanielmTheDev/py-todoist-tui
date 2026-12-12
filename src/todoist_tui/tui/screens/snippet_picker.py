"""Pick which of a task's code snippets to copy."""

from typing import ClassVar

from textual import events
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.screen import ModalScreen
from textual.widgets import OptionList

from todoist_tui.tui.screens.picking import numbered, row_for_key
from todoist_tui.tui.screens.scrolling import PickList


def snippet_label(snippet: str) -> str:
    """A snippet in one line: its first, marked when more follow."""
    first, *rest = snippet.splitlines()
    return f"{first} …" if rest else first


class SnippetPickerScreen(ModalScreen["str | None"]):
    """The snippets by number: a digit or enter picks one, escape picks none."""

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape", "cancel", "Cancel"),
        Binding("j", "cursor('down')", "Down", show=False),
        Binding("k", "cursor('up')", "Up", show=False),
    ]

    DEFAULT_CSS = """
    SnippetPickerScreen {
        align: center middle;
    }
    SnippetPickerScreen OptionList {
        width: 60%;
        max-width: 80;
        border: round $primary;
    }
    """

    def __init__(self, snippets: list[str]) -> None:
        super().__init__()
        self._snippets = snippets

    def compose(self) -> ComposeResult:
        yield PickList(*numbered(map(snippet_label, self._snippets)))

    def on_mount(self) -> None:
        self.query_one(OptionList).highlighted = 0

    def on_key(self, event: events.Key) -> None:
        index = row_for_key(event.key)
        if index is None or index >= len(self._snippets):
            return
        event.stop()
        self.dismiss(self._snippets[index])

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(self._snippets[event.option_index])

    def action_cursor(self, way: str) -> None:
        options = self.query_one(OptionList)
        if way == "down":
            options.action_cursor_down()
        else:
            options.action_cursor_up()

    def action_cancel(self) -> None:
        self.dismiss(None)
