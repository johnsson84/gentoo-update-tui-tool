"""Gentoo update TUI application.

Build-order status: steps 1-6 are done (skeleton, main menu, settings,
command runner, error logging, finish flow). Appearance polish (step 7) is
still to come.
"""

import threading

from textual.app import App
from textual.message import Message

from gentoo_update import flatpak, news
from gentoo_update.build_times import DEFAULT_ETA_TEXT
from gentoo_update.menu_screen import MenuScreen, derive_eta_text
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
        # Round 18: the line ALSO survives restarts — when
        # update_state.json holds the last successful check's pending
        # updates (>=1 package), startup restores exactly the same estimate
        # a fresh check would produce, plus the staleness note. A missing,
        # corrupt or empty state silently degrades to the default text.
        # Round 23: the startup derivation goes through the SAME
        # menu_screen.derive_eta_text the menu refreshes use, so it is
        # exclusion-aware too — packages already in the settings exclude
        # field are dropped from the startup estimate (and counted in the
        # '(+N excluded)' hint) from the very first render.
        self.eta_text: str = DEFAULT_ETA_TEXT
        derived = derive_eta_text(self.settings)
        if derived is not None:
            self.eta_text = derived
        # Round 12: unread eselect news items (empty when eselect is missing,
        # failing, or everything is read — graceful, no crash). Checked at
        # startup; refreshed after the sync step of check-updates (news
        # arrives with the tree sync) and after each news read. The main menu
        # shows a dynamic 'News : N' entry only while this list is non-empty.
        self.news_items: list[news.NewsItem] = news.unread_items()
        # Round 13: flatpak support. The ENTRY is visible whenever the binary
        # exists (developer: showing it proves flatpak is supported, even
        # with nothing to update); the LABEL reflects the background check
        # state. flatpak has no dry-run, so the count check runs `flatpak
        # update -u` with 'n' fed on stdin — in a daemon thread at startup so
        # startup NEVER blocks (see on_mount / _check_flatpak_updates).
        self.flatpak_present: bool = flatpak.binary_present()
        # "No updates known" until the background check says otherwise —
        # the graceful default (missing binary, network failure, timeout).
        self.flatpak_updates: int = 0

    class FlatpakCountChecked(Message):
        """Posted from the background check thread back to the event loop.

        post_message is Textual's thread-safe, fire-and-forget channel — it
        returns False once the app is closing, so a daemon thread that lands
        after shutdown is a silent no-op (no 'event loop is closed'
        exceptions, no un-awaited-coroutine warnings).
        """

        def __init__(self, count: int) -> None:
            super().__init__()
            self.count = count

    def on_mount(self) -> None:
        self.push_screen(MenuScreen())
        if self.flatpak_present:
            # Round 13: background update-count check — never block startup.
            threading.Thread(target=self._check_flatpak_updates, daemon=True).start()

    def _check_flatpak_updates(self) -> None:
        """Daemon-thread body: run the check OFF the event loop, then post
        the result back to the loop via post_message (thread-safe)."""
        count = flatpak.check_updates()
        try:
            self.post_message(self.FlatpakCountChecked(count))
        except RuntimeError:
            # App shutting down / loop closed — the count no longer matters.
            pass

    def on_gentoo_update_app_flatpak_count_checked(
        self, event: "GentooUpdateApp.FlatpakCountChecked"
    ) -> None:
        """Event-loop side of the background check: store the count and
        re-render every menu screen's label."""
        self._apply_flatpak_count(event.count)

    def _apply_flatpak_count(self, count: int) -> None:
        """Event-loop side of the background check: store the count and
        re-render every menu screen's label."""
        self.flatpak_updates = count
        for screen in self.screen_stack:
            if isinstance(screen, MenuScreen):
                screen._refresh_menu()

    def refresh_flatpak_count_async(self) -> None:
        """Round 13: re-run the flatpak count check in the background — the
        runner calls this after EVERY flatpak update action (round 14, developer-
        confirmed: cancel, failure or success alike) so the menu label always
        reflects reality."""
        if not self.flatpak_present:
            return
        threading.Thread(target=self._check_flatpak_updates, daemon=True).start()