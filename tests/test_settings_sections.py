"""Headless UI tests for the settings restructure (round 10) and the
round-11 field-row fix.

Verifies the developer's requirements: one box with non-selectable section
header rows ("- Emerge options -", "- Other -"), navigation skipping the
headers, space/enter/escape behavior preserved, the exclude Input rendered
directly under its row (the detached "Exclude packages:" label is gone),
and — round 11 — the settings box rendering as ONE continuous '='-bordered
column INCLUDING the exclude field row.

No real commands are ever started: the "Record build times (qlop)" row's
runner function is patched out in every test that could reach it.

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

from gentoo_update import runner  # noqa: E402
from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.menu_screen import MenuScreen  # noqa: E402
from gentoo_update.settings_screen import (  # noqa: E402
    _BOX_WIDTH,
    ExcludeInput,
    ROWS,
    SettingsScreen,
)
from textual.css.query import NoMatches  # noqa: E402
from textual.widgets import Static  # noqa: E402


def _static_content(widget: Static) -> str:
    """The raw content string of a Static widget (Textual stores it privately)."""
    return str(getattr(widget, "_Static__content", ""))


def _svg_text_items(app) -> list[tuple[float, float, float, str]]:
    """Rendered text items from the headless SVG screenshot.

    Returns (x, y, char_width, text) in SVG pixel units, where char_width is
    the per-character width of that item (from its textLength). Used for the
    round-11 on-screen column alignment checks.
    """
    svg = app.export_screenshot()
    items = []
    pattern = re.compile(
        r'<text[^>]*\bx="([\d.]+)"[^>]*\by="([\d.]+)"[^>]*>(.*?)</text>', re.S
    )
    for match in pattern.finditer(svg):
        tag = match.group(0)
        text_length = re.search(r'textLength="([\d.]+)"', tag)
        content = html.unescape(re.sub(r"<[^>]+>", "", match.group(3)))
        content = content.replace("\xa0", " ")
        if not content.strip():
            continue
        char_width = (
            float(text_length.group(1)) / len(content) if text_length else 0.0
        )
        items.append(
            (float(match.group(1)), float(match.group(2)), char_width, content)
        )
    return items


class SettingsSectionsTest(unittest.IsolatedAsyncioTestCase):
    async def _open_settings(self, pilot, app: GentooUpdateApp):
        await pilot.press("3")
        await pilot.pause()
        self.assertIsInstance(app.screen, SettingsScreen)

    def _box_content(self, app: GentooUpdateApp) -> str:
        screen = app.screen
        return _static_content(screen.query_one("#settings-box")) + "\n" + _static_content(
            screen.query_one("#settings-box-bottom")
        )

    @asynccontextmanager
    async def _session(self, keys: list[str]):
        """Run menu → settings, pressing keys; return the app (settings.json
        is redirected to a temp file, real qlop/sudo never run)."""
        with tempfile.TemporaryDirectory() as tmp:
            patchers = [
                patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"),
                patch.object(runner, "collect_build_times", lambda app, *, last_action: None),
                # Round 12: hermetic — the startup news check must never depend
                # on the machine's eselect state (an unread-news menu would
                # shift the number keys these tests press).
                patch("gentoo_update.news.unread_items", lambda: []),
                # Round 13: hermetic — flatpak detection faked off; the
                # "Update flatpak" entry would shift the number keys these tests press.
                patch("gentoo_update.flatpak.binary_present", lambda: False),
            ]
            for p in patchers:
                p.start()
            app = GentooUpdateApp()
            try:
                async with app.run_test() as pilot:
                    await pilot.pause()
                    await self._open_settings(pilot, app)
                    for key in keys:
                        await pilot.press(key)
                        await pilot.pause()
                        if not app.is_running:
                            break
                    yield app, pilot
            finally:
                for p in patchers:
                    p.stop()

    async def test_headers_are_never_selected(self):
        # 12 downs = the number of selectable rows (round 13 added the Flatpak
        # section): the selection wraps around and NEVER lands on a header row.
        async with self._session(["down"] * 12) as (app, pilot):
            content = self._box_content(app)
            highlighted = [
                line for line in content.splitlines() if "[reverse]" in line
            ]
            self.assertTrue(highlighted)
            for line in highlighted:
                self.assertNotIn("- Emerge options -", line)
                self.assertNotIn("- Other -", line)
                self.assertNotIn("- Flatpak -", line)

    async def test_navigation_order_skips_headers(self):
        # Selectable order: ask, verbose, quiet, update, deep, newuse,
        # changed_use, sudo, exclude(text), record(action), back,
        # auto_confirm(bool) — round 13 added the Flatpak section.
        # From the initial ask row: 1 downs → verbose, 7 downs → changed_use,
        # 8 downs → exclude row (space focuses the field), 9 downs → record
        # row, 10 downs → back row, 12 downs → wraps to ask.
        async with self._session(["down"] * 12 + ["space"]) as (app, pilot):
            # 12 downs wrapped back to ask; space toggled it (default True).
            self.assertFalse(app.settings["ask"])

    async def test_space_toggles_the_flatpak_auto_confirm_row(self):
        # Round 13: the new '- Flatpak -' section's toggle row is selectable;
        # 11 downs from the first selectable row (ask) lands on it.
        async with self._session(["down"] * 11 + ["space"]) as (app, pilot):
            self.assertTrue(app.settings["flatpak_auto_confirm"])
            self.assertTrue(app.settings["ask"])  # untouched

    async def test_space_toggles_the_first_bool_row(self):
        async with self._session(["space"]) as (app, pilot):
            self.assertFalse(app.settings["ask"])
            self.assertTrue(app.settings["verbose"])  # untouched

    async def test_enter_on_action_row_triggers_qlop_import(self):
        calls: list[bool] = []

        def fake_collect(app, *, last_action):
            calls.append(last_action)

        with tempfile.TemporaryDirectory() as tmp:
            patchers = [
                patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"),
                patch.object(runner, "collect_build_times", fake_collect),
                # Round 12: hermetic — no dependence on the machine's eselect state.
                patch("gentoo_update.news.unread_items", lambda: []),
                # Round 13: hermetic — flatpak detection faked off; the
                # "Update flatpak" entry would shift the number keys these tests press.
                patch("gentoo_update.flatpak.binary_present", lambda: False),
            ]
            for p in patchers:
                p.start()
            try:
                app = GentooUpdateApp()
                async with app.run_test() as pilot:
                    await pilot.pause()
                    await self._open_settings(pilot, app)
                    # 9 downs from ask → the "Record build times (qlop)" row.
                    for _ in range(9):
                        await pilot.press("down")
                    await pilot.pause()
                    await pilot.press("enter")
                    await pilot.pause()
                    self.assertEqual(calls, [False])  # full-history import
            finally:
                for p in patchers:
                    p.stop()

    async def test_enter_on_back_row_returns_to_menu(self):
        async with self._session(["down"] * 10 + ["enter"]) as (app, pilot):
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_escape_returns_to_menu(self):
        async with self._session(["escape"]) as (app, pilot):
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_space_on_exclude_row_focuses_the_field(self):
        async with self._session(["down"] * 8 + ["space"]) as (app, pilot):
            self.assertIsInstance(app.focused, ExcludeInput)

    async def test_exclude_input_sits_between_the_box_halves(self):
        # Round 10: the Input renders directly under the "Exclude packages"
        # row (the last row of the top box half) — between the two halves,
        # and the detached "Exclude packages:" label is gone.
        # Round 11: the field row carries '=' flanks, so the Input itself is
        # 2 columns narrower than the box Statics (one '=' column each side).
        async with self._session([]) as (app, pilot):
            screen = app.screen
            top = screen.query_one("#settings-box")
            bottom = screen.query_one("#settings-box-bottom")
            row = screen.query_one("#exclude-row")
            field = screen.query_one("#exclude-input")
            self.assertLess(top.region.y, field.region.y)
            self.assertLess(field.region.y, bottom.region.y)
            # Same column width: the whole settings block stays uniform —
            # the field row matches the box halves exactly. The Input fills
            # the row's content area between the two '=' flanks, so it is
            # 4 columns narrower than the box widget (1 padding column +
            # 1 '=' flank on each side).
            self.assertEqual(top.region.width, bottom.region.width)
            self.assertEqual(top.region.width, row.region.width)
            self.assertEqual(top.region.width, field.region.width + 4)
            with self.assertRaises(NoMatches):
                screen.query_one("#exclude-label")

    async def test_settings_box_is_a_continuous_bordered_column(self):
        # Round 11 (developer acceptance criterion): the settings box reads
        # as ONE continuous '='-bordered column INCLUDING the exclude field
        # row — every box row carries '=' at the same left and right
        # on-screen columns, checked on the rendered SVG screenshot.
        async with self._session([]) as (app, pilot):
            items = _svg_text_items(app)
            by_y: dict[float, list[tuple[float, float, str]]] = {}
            for x, y, char_width, content in items:
                by_y.setdefault(y, []).append((x, char_width, content))
            ys = sorted(by_y)

            # Character width: derive it from a top border row ("=" * W).
            border_rows = [
                y for y in ys
                if any(c == "=" * _BOX_WIDTH for _x, _cw, c in by_y[y])
            ]
            self.assertTrue(border_rows)
            border_item = next(
                item for item in by_y[border_rows[0]]
                if item[2] == "=" * _BOX_WIDTH
            )
            char_width = border_item[1]
            self.assertGreater(char_width, 0)
            left_col = border_item[0]
            right_col = left_col + (_BOX_WIDTH - 1) * char_width

            def is_preview_row(contents: list[str]) -> bool:
                return any(
                    c.startswith(("Current settings", "Check updates",
                                  "Update system"))
                    or set(c) <= {"-"}
                    for c in contents
                )

            box_rows = 0
            for y in ys:
                row_items = by_y[y]
                contents = [c for _x, _cw, c in row_items]
                if any(c == app.title for c in contents) or is_preview_row(contents):
                    continue
                box_rows += 1
                # Every box row must carry '=' at the shared left column...
                self.assertTrue(
                    any(c.startswith("=") and abs(x - left_col) <= 0.5
                        for x, _cw, c in row_items),
                    f"row y={y} lacks the left '=' border: {contents}",
                )
                # ...and at the shared right column (the row's last '=' char).
                self.assertTrue(
                    any(c.endswith("=")
                        and abs(x + (len(c) - 1) * char_width - right_col) <= 0.5
                        for x, _cw, c in row_items),
                    f"row y={y} lacks the right '=' border: {contents}",
                )
            # One box row per settings row + 2 border rows + the field row.
            self.assertEqual(box_rows, len(ROWS) + 3)

            # The field row (placeholder visible) explicitly: '=' on BOTH
            # sides, at exactly the box's border columns.
            field_rows = [
                y for y in ys
                if any("comma-separated" in c for _x, _cw, c in by_y[y])
            ]
            self.assertEqual(len(field_rows), 1)
            field_contents = [c for _x, _cw, c in by_y[field_rows[0]]]
            self.assertIn("=", field_contents)

    async def test_exclude_row_is_last_row_of_top_half(self):
        # The "Exclude packages" row must be the LAST content row of the top
        # box half, so the Input sits directly under it.
        async with self._session([]) as (app, pilot):
            top = _static_content(app.screen.query_one("#settings-box"))
            lines = [line for line in top.splitlines() if "Exclude packages" in line]
            self.assertEqual(len(lines), 1)
            # It is the LAST content row of the top half (no bottom border —
            # the Input follows it directly).
            content_lines = top.splitlines()
            self.assertIn("Exclude packages", content_lines[-1])


if __name__ == "__main__":
    unittest.main()