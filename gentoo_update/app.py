"""Gentoo update TUI application.

Build-order status: step 1 (skeleton) and step 2 (main menu) are done.
Settings, command execution, error logging and the finish flow come in later steps.
"""

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Center
from textual.widgets import Static

MENU_ITEMS = ["1. Check updates", "2. Update system", "3. Settings", "4. Exit"]

# Inner width of the menu box (matches the ASCII mockup in SPEC.md).
_BOX_WIDTH = 22


class GentooUpdateApp(App):
    """Main menu screen: a bordered, navigable list; Exit quits."""

    TITLE = "Gentoo Update"

    CSS = """
    Screen {
        align: center middle;
    }

    #menu-box {
        width: auto;
        height: auto;
        padding: 0 1;
    }
    """

    BINDINGS = [
        Binding("up", "previous", show=False),
        Binding("down", "next", show=False),
        Binding("enter", "select", show=False),
        Binding("1", "select_index(0)", show=False),
        Binding("2", "select_index(1)", show=False),
        Binding("3", "select_index(2)", show=False),
        Binding("4", "select_index(3)", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._selected = 0

    def compose(self) -> ComposeResult:
        with Center():
            yield Static(self._render_menu(), id="menu-box")

    def _render_menu(self) -> str:
        border = "=" * _BOX_WIDTH
        lines = [border]
        for index, item in enumerate(MENU_ITEMS):
            line = f"= {item}".ljust(_BOX_WIDTH - 1) + "="
            if index == self._selected:
                line = f"[reverse]{line}[/]"
            lines.append(line)
        lines.append(border)
        return "\n".join(lines)

    def _refresh_menu(self) -> None:
        self.query_one("#menu-box", Static).update(self._render_menu())

    def action_previous(self) -> None:
        self._selected = (self._selected - 1) % len(MENU_ITEMS)
        self._refresh_menu()

    def action_next(self) -> None:
        self._selected = (self._selected + 1) % len(MENU_ITEMS)
        self._refresh_menu()

    def action_select_index(self, index: int) -> None:
        self._selected = index
        self._refresh_menu()
        self.action_select()

    def action_select(self) -> None:
        item = MENU_ITEMS[self._selected]
        if item == "4. Exit":
            self.exit()
        # Items 1-3 (check updates / update system / settings) are not
        # implemented yet — later build-order steps fill them in.