"""Gentoo update TUI application.

Build-order status: steps 1-6 are done (skeleton, main menu, settings,
command runner, error logging, finish flow). Appearance polish (step 7) is
still to come.
"""

from textual.app import App

from gentoo_update import news
from gentoo_update.build_times import DEFAULT_ETA_TEXT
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
        # Round 10: in-session ETA line shown in the main screen's ETA box.
        # The runner updates it after check-updates (real estimate) and
        # resets it to the default after a successful update-system run.
        self.eta_text: str = DEFAULT_ETA_TEXT
        # Round 12: unread eselect news items (empty when eselect is missing,
        # failing, or everything is read — graceful, no crash). Checked at
        # startup; refreshed after the sync step of check-updates (news
        # arrives with the tree sync) and after each news read. The main menu
        # shows a dynamic 'News : N' entry only while this list is non-empty.
        self.news_items: list[news.NewsItem] = news.unread_items()

    def on_mount(self) -> None:
        self.push_screen(MenuScreen())