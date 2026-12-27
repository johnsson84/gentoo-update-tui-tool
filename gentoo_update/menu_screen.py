"""Main menu screen: bordered, navigable list; Exit quits (build step 2).

Moved out of the App class in build step 3 so its key bindings live on this
screen only — they must not fire while another screen (e.g. Settings) is open.

Build step 4: items 1-2 now run real commands via gentoo_update.runner
(suspend/resume execution assembled from settings).
"""

from rich.markup import escape
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center
from textual.events import ScreenResume
from textual.screen import Screen
from textual.widgets import Static

from gentoo_update import runner
from gentoo_update.command_builder import build_preview_lines
from gentoo_update.settings_screen import SettingsScreen

MENU_ITEMS = ["1. Check updates", "2. Update system", "3. Settings", "4. Exit"]

# Inner width of the menu box (matches the ASCII mockup in SPEC.md).
_BOX_WIDTH = 22


class MenuScreen(Screen):
    """Main menu: arrow keys to move, Enter/number key to select."""

    CSS = """
    #menu-box {
        width: auto;
        height: auto;
        padding: 0 1;
    }

    /* Round 6 live preview: full width so long command lines wrap.
       Round 7: text centered in the console (developer request) — the box
       still spans the full width, the TEXT is centered per line. */
    #preview-box {
        width: 1fr;
        height: auto;
        margin-top: 1;
        padding: 0 1;
        text-align: center;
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
            # Round 7: the menu box gets its OWN Center wrapper. With two
            # children in one container Textual aligns them as a block, which
            # left the menu box hard against the left edge once the full-width
            # preview sibling was added in round 6. A single-child Center
            # centers its child reliably (verified headlessly in the tests).
            with Center():
                yield Static(self._render_menu(), id="menu-box")
            yield Static(self._render_preview(), id="preview-box")

    def on_mount(self) -> None:
        self._refresh_preview()

    def on_screen_resume(self, event: ScreenResume) -> None:
        # Round 6: settings may have changed while the settings screen was
        # open — refresh the live preview on the way back.
        self._refresh_preview()

    def _render_preview(self) -> str:
        """What each action will actually run, from the real command builder.

        Single source of truth: the lines come from command_builder's
        build_preview_lines (which calls the very functions used for real
        execution), reflecting runtime facts (root, eix detection). Escaped so
        that atoms containing markup-sensitive characters render literally.
        """
        lines = build_preview_lines(
            self.app.settings,
            is_root=runner.is_root(),
            eix_available=runner.eix_sync_available(),
        )
        return "\n".join(escape(line) for line in lines)

    def _refresh_preview(self) -> None:
        self.query_one("#preview-box", Static).update(self._render_preview())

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
            self.app.exit()
        elif item == "3. Settings":
            # Open the settings screen; going back pops it and returns here
            # (ScreenResume refreshes the preview lines on the way back).
            self.app.push_screen(SettingsScreen(self.app.settings))
        elif item == "1. Check updates":
            runner.run_check_updates(self.app)
        elif item == "2. Update system":
            runner.run_update_system(self.app)