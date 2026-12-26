"""Gentoo update TUI application.

Build-order status: steps 1-3 are done (skeleton, main menu, settings).
Command execution (step 4), error logging (step 5) and the finish flow
(step 6) come in later steps; menu items 1-2 are no-ops until then.
"""

from textual.app import App

from gentoo_update.menu_screen import MenuScreen
from gentoo_update.settings import load_settings


class GentooUpdateApp(App):
    """Thin app shell: loads settings on startup and shows the main menu."""

    TITLE = "Gentoo Update"

    CSS = """
    Screen {
        align: center middle;
    }
    """

    def __init__(self) -> None:
        super().__init__()
        # Loaded once at startup (settings.json is created with defaults on
        # first run). The settings screen mutates this dict in place and
        # persists every change.
        self.settings: dict = load_settings()

    def on_mount(self) -> None:
        self.push_screen(MenuScreen())