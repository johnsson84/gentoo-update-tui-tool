"""Headless UI test for the app title on the main menu.

Round 15: the main menu shows the app's name as a centered title ABOVE the
menu box, on the MAIN MENU screen only.
Round 16 (developer): the title is now the developer-supplied 6-line
ASCII-art block reading 'Gentoo Update Tool' (widest line 96 columns),
embedded VERBATIM as the constant TITLE_ART in gentoo_update.menu_screen.
Settings/news/finish screens remain title-free.

Hermetic: settings/build-times files redirected to a temp dir, news check and
flatpak detection stubbed — no real emerge/eix-sync/sudo/news/flatpak command
is ever started. The expected art is INLINED below (no fixture file read at
runtime), including the backslash escaping proof: the embedded constant must
match it byte-for-byte.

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
from gentoo_update.menu_screen import TITLE_ART  # noqa: E402
from gentoo_update.menu_screen import MenuScreen  # noqa: E402
from textual.css.query import NoMatches  # noqa: E402
from textual.widgets import Static  # noqa: E402

# The developer-supplied art, inlined byte-for-byte. Raw triple-quoted string:
# the art contains backslashes and r""" keeps them LITERAL (no escaping games).
# test_embedded_constant_matches_the_developer_art_byte_for_byte proves the
# module constant matches this copy exactly.
EXPECTED_TITLE_ART = r"""   ______           __                  __  __          __      __          ______            __
  / ____/__  ____  / /_____  ____      / / / /___  ____/ /___ _/ /____     /_  __/___  ____  / /
 / / __/ _ \/ __ \/ __/ __ \/ __ \    / / / / __ \/ __  / __ `/ __/ _ \     / / / __ \/ __ \/ /
/ /_/ /  __/ / / / /_/ /_/ / /_/ /   / /_/ / /_/ / /_/ / /_/ / /_/  __/    / / / /_/ / /_/ /
\____/\___/_/ /_/\__/\____/\____/    \____/ .___/\__,_/\__,_/\__/\___/    /_/  \____/\____/_/
                                         /_/"""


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
    temp file; news check and flatpak detection stubbed hermetically.

    Round 16: the terminal is 120 columns wide so the 96-column art renders
    unwrapped (on narrower real terminals it wraps — recorded caveat, the
    developer watches for that; no wrap-handling logic)."""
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
            async with app.run_test(size=(120, 40)) as pilot:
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
            content = _static_content(title)
            lines = content.split("\n")
            # The full 6-line art block, verbatim (first line and line count
            # spelled out; the whole block asserted too).
            self.assertEqual(len(lines), 6)
            self.assertEqual(lines[0], EXPECTED_TITLE_ART.split("\n")[0])
            self.assertEqual(content, EXPECTED_TITLE_ART)

    def test_embedded_constant_matches_the_developer_art_byte_for_byte(self):
        # Hermetic: the expected art is inlined in THIS file, so this proves
        # the module constant — including its backslash escaping — matches the
        # developer-supplied art with no fixture file involved.
        self.assertEqual(TITLE_ART.encode("utf-8"), EXPECTED_TITLE_ART.encode("utf-8"))
        # The escaping proof: the art genuinely contains backslashes, and they
        # survived the raw-string embedding as single literal characters.
        self.assertIn("\\", TITLE_ART)
        self.assertNotIn("\\\\", TITLE_ART)

    async def test_title_is_centered_as_a_whole(self):
        async with _app_session() as (app, pilot):
            items = _svg_text_items(app)
            art_lines = EXPECTED_TITLE_ART.split("\n")
            widest = max(len(line) for line in art_lines)
            self.assertEqual(widest, 96)
            # All 6 art lines render, each exactly once, and every line's
            # rendered text starts at the SAME column: the block's left edge.
            # The art's own leading spaces keep the letter shapes intact, so
            # the whole line (spaces included) is the rendered content.
            columns = set()
            for line in art_lines:
                matches = [col for col, text in items if text == line]
                self.assertEqual(len(matches), 1, f"line {line[:20]!r}... rendered {len(matches)}x")
                columns.add(matches[0])
            self.assertEqual(len(columns), 1, "art lines do not share one left edge")
            left = columns.pop()
            # Centered as a whole: the block's left edge sits at
            # (width - widest_line) / 2 (within one cell for rounding).
            self.assertLess(abs(left - (app.size.width - widest) / 2), 1.0)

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
            # The menu box's top border and the widest art line (96 columns)
            # must both be centered: their midpoints agree within one cell.
            def _midpoint(needle: str) -> float:
                matches = [
                    col + len(text) / 2
                    for col, text in items
                    if needle in text
                ]
                self.assertTrue(matches, f"{needle[:20]!r}... not rendered")
                return matches[0]

            border_mid = _midpoint("= 1. Check updates")
            art_mid = _midpoint(EXPECTED_TITLE_ART.split("\n")[0])
            self.assertLess(abs(border_mid - art_mid), 1.0)


if __name__ == "__main__":
    unittest.main()