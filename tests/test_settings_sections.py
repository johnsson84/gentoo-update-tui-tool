"""Headless UI tests for the round-10 settings restructure.

Verifies the developer's requirements: one box with non-selectable section
header rows ("- Emerge options -", "- Other -"), navigation skipping the
headers, space/enter/escape behavior preserved, and the exclude Input rendered
directly under its row (the detached "Exclude packages:" label is gone).

No real commands are ever started: the "Record build times (qlop)" row's
runner function is patched out in every test that could reach it.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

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
from gentoo_update.settings_screen import ExcludeInput, SettingsScreen  # noqa: E402
from textual.css.query import NoMatches  # noqa: E402
from textual.widgets import Static  # noqa: E402


def _static_content(widget: Static) -> str:
    """The raw content string of a Static widget (Textual stores it privately)."""
    return str(getattr(widget, "_Static__content", ""))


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
        # 12 downs = more than the number of selectable rows: the selection
        # wraps around and NEVER lands on a header row.
        async with self._session(["down"] * 12) as (app, pilot):
            content = self._box_content(app)
            highlighted = [
                line for line in content.splitlines() if "[reverse]" in line
            ]
            self.assertTrue(highlighted)
            for line in highlighted:
                self.assertNotIn("- Emerge options -", line)
                self.assertNotIn("- Other -", line)

    async def test_navigation_order_skips_headers(self):
        # Selectable order: ask, verbose, quiet, update, deep, newuse,
        # changed_use, sudo, exclude(text), record(action), back.
        # From the initial ask row: 1 downs → verbose, 7 downs → changed_use,
        # 8 downs → exclude row (space focuses the field), 9 downs → record
        # row, 10 downs → back row, 11 downs → wraps to ask.
        async with self._session(["down"] * 11 + ["space"]) as (app, pilot):
            # 11 downs wrapped back to ask; space toggled it (default True).
            self.assertFalse(app.settings["ask"])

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
        async with self._session([]) as (app, pilot):
            screen = app.screen
            top = screen.query_one("#settings-box")
            bottom = screen.query_one("#settings-box-bottom")
            field = screen.query_one("#exclude-input")
            self.assertLess(top.region.y, field.region.y)
            self.assertLess(field.region.y, bottom.region.y)
            # Same column width: the whole settings block stays uniform.
            self.assertEqual(top.region.width, bottom.region.width)
            self.assertEqual(top.region.width, field.region.width)
            with self.assertRaises(NoMatches):
                screen.query_one("#exclude-label")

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