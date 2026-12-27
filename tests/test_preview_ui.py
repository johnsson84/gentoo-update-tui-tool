"""Side-effect-free headless checks for the round-6 live preview lines.

The preview must show what each action will actually run, computed from the
same command_builder functions used for real execution, and must update live
when settings change. The settings screen persists every change, so its
settings.json path is patched to a temporary file — the real one is never
touched. Menu items 1-2 are never triggered here.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import html
import re
import sys
from contextlib import asynccontextmanager
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import runner  # noqa: E402
from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.command_builder import build_preview_lines  # noqa: E402
from textual.widgets import Static  # noqa: E402


def _static_content(widget: Static) -> str:
    """The raw content string of a Static widget (Textual stores it privately)."""
    return str(getattr(widget, "_Static__content", ""))


class PreviewLinesTest(unittest.TestCase):
    """The preview lines are literally the real commands, formatted.

    Round 7: the emerge boolean flags display in clustered SHORT form
    (-avuDN); everything else (sudo, time, --pretend, --exclude, @world)
    is unchanged.
    """

    def test_preview_lines_match_real_commands(self):
        settings = dict(settings_module.DEFAULTS)
        settings["exclude_packages"] = "firefox, gcc"
        lines = build_preview_lines(settings, is_root=True, eix_available=True)
        # Check-updates line: sync && pretend emerge — the exact commands that
        # would run, in short-flag display form.
        self.assertIn("emerge -avuDN --pretend @world", lines[0])
        self.assertIn("--exclude 'firefox gcc'", lines[0])
        self.assertIn("time emerge -avuDN @world --exclude 'firefox gcc'", lines[1])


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
        # on the settings screen must drop the short -a flag immediately.
        seen = await self._run_settings_session(["3", "space"])
        settings_preview = seen[-1]
        self.assertIn("Check updates :", settings_preview)
        self.assertNotIn("-avuDN", settings_preview)
        self.assertIn("-vuDN", settings_preview)

    async def test_menu_preview_refreshes_after_returning_from_settings(self):
        # "3" opens settings, "space" toggles Ask off, escape goes back —
        # the main menu's preview must reflect the change (ScreenResume).
        seen = await self._run_settings_session(["3", "space", "escape"])
        menu_preview = seen[-1]
        self.assertIn("Check updates :", menu_preview)
        self.assertNotIn("-avuDN", menu_preview)
        self.assertIn("-vuDN", menu_preview)


def _svg_text_items(app) -> list[tuple[float, str]]:
    """Rendered text lines from the headless SVG screenshot.

    Returns (column, text) pairs, where column is the horizontal start of the
    text in terminal columns (fractional). Used to verify that centered text
    really starts at the centered column — region checks alone can't see
    text-align.
    """
    svg = app.export_screenshot()
    viewBox = re.search(r'viewBox="0 0 ([\d.]+) [\d.]+"', svg)
    assert viewBox is not None
    cell = float(viewBox.group(1)) / app.size.width
    items = []
    for match in re.finditer(r"<text[^>]*\bx=\"([\d.]+)\"[^>]*>(.*?)</text>", svg, re.S):
        content = html.unescape(re.sub(r"<[^>]+>", "", match.group(2)))
        content = content.replace("\xa0", " ")
        items.append((float(match.group(1)) / cell, content))
    return items


@asynccontextmanager
async def _menu_app():
    """Headless main-menu app with deterministic runtime facts (root, eix)."""
    with tempfile.TemporaryDirectory() as tmp:
        patchers = [
            patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"),
            patch.object(runner, "is_root", lambda: True),
            patch.object(runner, "eix_sync_available", lambda: True),
        ]
        for p in patchers:
            p.start()
        try:
            app = GentooUpdateApp()
            async with app.run_test() as pilot:
                await pilot.pause()
                yield app, pilot
        finally:
            for p in patchers:
                p.stop()


class CenteringTest(unittest.IsolatedAsyncioTestCase):
    """Round 7: menu box and preview lines are centered in the console."""

    async def test_menu_box_is_centered_and_preview_spans_full_width(self):
        async with _menu_app() as (app, pilot):
            screen_width = app.size.width
            menu_box = app.screen.query_one("#menu-box")
            preview_box = app.screen.query_one("#preview-box")
            # The menu box shrinks to its content and is centered...
            self.assertLess(menu_box.region.width, screen_width)
            self.assertAlmostEqual(
                menu_box.region.x, (screen_width - menu_box.region.width) // 2, delta=1
            )
            # ...while the preview box spans the full width (its TEXT is what
            # gets centered — see test_preview_text_is_centered).
            self.assertEqual(preview_box.region.x, 0)
            self.assertEqual(preview_box.region.width, screen_width)

    async def test_preview_text_is_centered(self):
        async with _menu_app() as (app, pilot):
            screen_width = app.size.width
            items = _svg_text_items(app)
            preview_items = [
                (column, content)
                for column, content in items
                if "Check updates :" in content or "Update system:" in content
            ]
            self.assertTrue(preview_items, "preview lines missing from render")
            for column, content in preview_items:
                # Centered text starts at column (width - len) / 2; allow a
                # tolerance of 1.5 columns for the SVG's fractional metrics.
                expected = (screen_width - len(content)) / 2
                self.assertLessEqual(abs(column - expected), 1.5, msg=content)

    async def test_settings_screen_column_stays_centered(self):
        with tempfile.TemporaryDirectory() as tmp:
            patchers = [
                patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"),
                patch.object(runner, "is_root", lambda: True),
                patch.object(runner, "eix_sync_available", lambda: True),
            ]
            for p in patchers:
                p.start()
            try:
                app = GentooUpdateApp()
                async with app.run_test() as pilot:
                    await pilot.press("3")  # open settings
                    await pilot.pause()
                    screen_width = app.size.width
                    settings_box = app.screen.query_one("#settings-box")
                    preview_box = app.screen.query_one("#preview-box")
                    # The whole settings column (box + preview) is centered...
                    self.assertAlmostEqual(
                        settings_box.region.x,
                        (screen_width - settings_box.region.width) // 2,
                        delta=1,
                    )
                    # ...and the preview sits in that same centered column.
                    self.assertEqual(preview_box.region.x, settings_box.region.x)
                    self.assertEqual(preview_box.region.width, settings_box.region.width)
            finally:
                for p in patchers:
                    p.stop()


if __name__ == "__main__":
    unittest.main()