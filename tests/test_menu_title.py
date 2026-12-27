"""Headless UI test for the round-15 app title on the main menu.

The developer: the main menu must show the app's name — a centered, bold
title line reading exactly 'Gentoo update tool' ABOVE the menu box, on the
MAIN MENU screen only (settings/news/finish screens unchanged).

Hermetic: settings/build-times files redirected to a temp dir, news check and
flatpak detection stubbed — no real emerge/eix-sync/sudo/news/flatpak command
is ever started.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import html
import re
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import build_times  # noqa: E402
from gentoo_update import runner  # noqa: E402
from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.menu_screen import MenuScreen  # noqa: E402
from textual.css.query import NoMatches  # noqa: E402
from textual.widgets import Static  # noqa: E402


def _static_content(widget: Static) -> str:
    return str(getattr(widget, "_Static__content", ""))


def _svg_text_items(app) -> list[tuple[float, str]]:
    """Rendered text lines from the headless SVG screenshot as
    (column, text) pairs — used to verify the title's on-screen centering."""
    svg = app.export_screenshot()
    viewBox = re.search(r'viewBox="0 0 ([\d.]+) [\d.]+"', svg)
    assert viewBox is not None
    cell = float(viewBox.group(1)) / app.size.width
    items = []
    for match in re.finditer(r'<text[^>]*\bx="([\d.]+)"[^>]*>(.*?)</text>', svg, re.S):
        content = html.unescape(re.sub(r"<[^>]+>", "", match.group(2)))
        items.append((float(match.group(1)) / cell, content.replace("\xa0", " ")))
    return items


@asynccontextmanager
async def _app_session():
    """Headless app with settings.json and build_times.json redirected to a
    temp file; news check and flatpak detection stubbed hermetically."""
    with tempfile.TemporaryDirectory() as tmp:
        patchers = [
            patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"),
            patch.object(build_times, "BUILD_TIMES_PATH", Path(tmp) / "build_times.json"),
            patch.object(runner, "collect_build_times", lambda app, *, last_action: None),
            patch("gentoo_update.news.unread_items", lambda: []),
            patch("gentoo_update.flatpak.binary_present", lambda: False),
        ]
        for p in patchers:
            p.start()
        app = GentooUpdateApp()
        try:
            async with app.run_test() as pilot:
                await pilot.pause()
                yield app, pilot
        finally:
            for p in patchers:
                p.stop()


class MenuTitleTest(unittest.IsolatedAsyncioTestCase):
    async def test_title_shown_on_main_menu(self):
        async with _app_session() as (app, pilot):
            self.assertIsInstance(app.screen, MenuScreen)
            title = app.screen.query_one("#title-box", Static)
            # Exact developer wording; bold markup for visual distinction.
            self.assertEqual(_static_content(title), "[bold]Gentoo update tool[/bold]")

    async def test_title_is_centered_as_a_whole(self):
        async with _app_session() as (app, pilot):
            items = _svg_text_items(app)
            title_lines = [text for _, text in items if "Gentoo update tool" in text]
            self.assertEqual(len(title_lines), 1)
            columns = [col for col, text in items if "Gentoo update tool" in text]
            # Centered as a whole: the text's horizontal midpoint sits at the
            # console's midpoint (within one cell for rounding).
            midpoint = columns[0] + len("Gentoo update tool") / 2
            self.assertLess(abs(midpoint - app.size.width / 2), 1.0)

    async def test_title_does_not_appear_on_settings_screen(self):
        async with _app_session() as (app, pilot):
            await pilot.press("3")  # Settings — number keys unchanged by the title
            await pilot.pause()
            from gentoo_update.settings_screen import SettingsScreen

            self.assertIsInstance(app.screen, SettingsScreen)
            with self.assertRaises(NoMatches):
                app.screen.query_one("#title-box", Static)
            # The title's presence must not have shifted the number-key
            # mappings: the menu still works after coming back.
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)
            await pilot.press("3")  # Settings again — still entry 3
            await pilot.pause()
            self.assertIsInstance(app.screen, SettingsScreen)

    async def test_title_does_not_disturb_menu_box_or_preview_centering(self):
        async with _app_session() as (app, pilot):
            items = _svg_text_items(app)
            # The menu box's top border and the title must both be centered:
            # their midpoints agree within one cell (rounding).
            def _midpoint(needle: str) -> float:
                matches = [
                    col + len(text) / 2
                    for col, text in items
                    if needle in text
                ]
                self.assertTrue(matches, f"{needle!r} not rendered")
                return matches[0]

            border_mid = _midpoint("= 1. Check updates")
            title_mid = _midpoint("Gentoo update tool")
            self.assertLess(abs(border_mid - title_mid), 1.0)


if __name__ == "__main__":
    unittest.main()