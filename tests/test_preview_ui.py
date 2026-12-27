"""Side-effect-free headless checks for the round-6 live preview lines.

The preview must show what each action will actually run, computed from the
same command_builder functions used for real execution, and must update live
when settings change. The settings screen persists every change, so its
settings.json path is patched to a temporary file — the real one is never
touched. Menu items 1-2 are never triggered here.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.command_builder import build_preview_lines  # noqa: E402
from textual.widgets import Static  # noqa: E402


def _static_content(widget: Static) -> str:
    """The raw content string of a Static widget (Textual stores it privately)."""
    return str(getattr(widget, "_Static__content", ""))


class PreviewLinesTest(unittest.TestCase):
    """The preview lines are literally the real commands, formatted."""

    def test_preview_lines_match_real_commands(self):
        settings = dict(settings_module.DEFAULTS)
        settings["exclude_packages"] = "firefox, gcc"
        lines = build_preview_lines(settings, is_root=True, eix_available=True)
        # Check-updates line: sync && pretend emerge — the exact commands that
        # would run, in copy-pasteable form.
        self.assertIn("emerge --ask --verbose --update --deep --newuse --pretend @world", lines[0])
        self.assertIn("--exclude 'firefox gcc'", lines[0])
        self.assertIn("time emerge --ask --verbose --update --deep --newuse @world --exclude 'firefox gcc'", lines[1])


class PreviewUiTest(unittest.IsolatedAsyncioTestCase):
    async def _run_settings_session(self, keys: list[str]) -> list[str]:
        """Run a headless session pressing keys on menu → settings.

        Returns the preview content seen on the menu screen after each step,
        starting with the initial main-screen preview.
        """
        seen: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            patcher = patch.object(
                settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"
            )
            patcher.start()
            try:
                app = GentooUpdateApp()
                async with app.run_test() as pilot:
                    await pilot.pause()
                    seen.append(_static_content(app.screen.query_one("#preview-box", Static)))
                    for key in keys:
                        await pilot.press(key)
                        await pilot.pause()
                        if not app.is_running:
                            break
                        seen.append(_static_content(app.screen.query_one("#preview-box", Static)))
            finally:
                patcher.stop()
        return seen

    async def test_main_screen_shows_both_preview_lines(self):
        seen = await self._run_settings_session([])
        preview = seen[0]
        self.assertIn("Check updates :", preview)
        self.assertIn("Update system:", preview)

    async def test_settings_screen_preview_updates_on_toggle(self):
        # "3" opens settings; "space" toggles the first row (Ask). The preview
        # on the settings screen must drop --ask immediately.
        seen = await self._run_settings_session(["3", "space"])
        settings_preview = seen[-1]
        self.assertIn("Check updates :", settings_preview)
        self.assertNotIn("--ask", settings_preview)
        self.assertIn("--verbose", settings_preview)

    async def test_menu_preview_refreshes_after_returning_from_settings(self):
        # "3" opens settings, "space" toggles Ask off, escape goes back —
        # the main menu's preview must reflect the change (ScreenResume).
        seen = await self._run_settings_session(["3", "space", "escape"])
        menu_preview = seen[-1]
        self.assertIn("Check updates :", menu_preview)
        self.assertNotIn("--ask", menu_preview)


if __name__ == "__main__":
    unittest.main()