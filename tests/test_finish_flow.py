"""Side-effect-free tests for the finish flow (build step 6).

The runner's command execution (_execute) is patched out, so no real
emerge/sync/sudo command is ever started. Verifies that after check-updates /
update-system the app asks back-to-menu or exit, and that both answers work.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import runner  # noqa: E402
from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.finish_screen import FinishScreen, format_duration  # noqa: E402
from gentoo_update.menu_screen import MenuScreen  # noqa: E402


class TestFormatDuration(unittest.TestCase):
    def test_seconds_only(self):
        self.assertEqual(format_duration(7), "0m 7s")

    def test_minutes_and_seconds(self):
        self.assertEqual(format_duration(65), "1m 5s")

    def test_hours(self):
        self.assertEqual(format_duration(3661), "1h 1m 1s")


class TestFinishScreenRender(unittest.TestCase):
    def test_update_system_shows_duration_check_updates_does_not(self):
        with_finish = FinishScreen("Update system finished.", duration_seconds=65)
        without = FinishScreen("Check updates finished.")
        self.assertIn("Finished in 1m 5s", with_finish._render_box())
        self.assertNotIn("Finished in", without._render_box())

    def test_error_log_path_mentioned_only_on_failure(self):
        # Round-4 decision: the finish prompt mentions the error-log path that
        # was written when a command failed; success case stays unchanged.
        log_path = Path("/tmp/logs/errorlog26122026.log")
        failed = FinishScreen("Check updates finished.", error_log_path=log_path)
        self.assertIn(str(log_path), failed._render_box())
        succeeded = FinishScreen("Check updates finished.")
        self.assertNotIn("Error log", succeeded._render_box())


class TestFinishFlowNavigation(unittest.IsolatedAsyncioTestCase):
    async def _run_menu_item(self, key: str, follow_up_keys: list[str]) -> list[type]:
        """Press a menu item, then follow-up keys; return the screens seen."""
        seen: list[type] = []

        def fake_execute(app, commands, action, **kwargs):  # nothing is spawned
            pass

        def fake_collect(app, *, last_action):  # round 10: never run real qlop
            pass

        with (
            # Round 22 hermeticity: a successful Update system now clears the
            # exclude field via save_settings — SETTINGS_PATH must point at a
            # writable temp file or the test would overwrite the developer's
            # real settings.json.
            tempfile.TemporaryDirectory() as tmp,
            patch.object(runner, "_execute", fake_execute),
            patch.object(runner, "collect_build_times", fake_collect),
            # Round 12: hermetic — the startup news check must never depend on
            # the machine's eselect state (an unread-news menu would shift the
            # number keys these tests press).
            patch("gentoo_update.news.unread_items", lambda: []),
            # Round 13: hermetic — flatpak detection faked off; the
            # "Update flatpak" entry would shift the number keys these tests press.
            patch("gentoo_update.flatpak.binary_present", lambda: False),
            patch("gentoo_update.update_state.UPDATE_STATE_PATH", Path("/nonexistent-hermetic-update-state.json")),
            patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"),
        ):
            app = GentooUpdateApp()
            async with app.run_test() as pilot:
                await pilot.press(key)
                seen.append(type(app.screen))
                for follow in follow_up_keys:
                    if not app.is_running:
                        break
                    await pilot.press(follow)
                    if app.is_running:
                        seen.append(type(app.screen))
        return seen

    async def _update_system_collect_calls(self, execute_result) -> list[bool]:
        """Round 10: run update-system with _execute stubbed; record whether
        collect_build_times was invoked (and with last_action=True)."""
        calls: list[bool] = []

        def fake_collect(app, *, last_action):
            calls.append(last_action)

        with (
            # Round 22 hermeticity: the success case clears the exclude field
            # via save_settings — keep it away from the real settings.json.
            tempfile.TemporaryDirectory() as tmp,
            patch.object(runner, "_execute", lambda app, commands, action, **kw: execute_result),
            patch.object(runner, "collect_build_times", fake_collect),
            # Round 12: hermetic — no dependence on the machine's eselect state.
            patch("gentoo_update.news.unread_items", lambda: []),
            # Round 13: hermetic — flatpak detection faked off; the
            # "Update flatpak" entry would shift the number keys these tests press.
            patch("gentoo_update.flatpak.binary_present", lambda: False),
            patch("gentoo_update.update_state.UPDATE_STATE_PATH", Path("/nonexistent-hermetic-update-state.json")),
            patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"),
        ):
            app = GentooUpdateApp()
            async with app.run_test() as pilot:
                await pilot.press("2")
        return calls

    async def test_successful_update_records_build_times(self):
        # Round 10: build times are collected after a SUCCESSFUL update-system
        # run only — and always with last_action=True (qlop -l: the action
        # that just completed).
        self.assertEqual(await self._update_system_collect_calls(None), [True])

    async def test_failed_update_records_nothing(self):
        # A failed update's partial times must not pollute the data: _execute
        # returns an error-log path on failure → no qlop collection.
        self.assertEqual(await self._update_system_collect_calls(Path("/tmp/x.log")), [])

    async def test_check_updates_then_exit(self):
        # "1" runs check updates (stubbed) → finish screen; "2" exits the app.
        screens = await self._run_menu_item("1", ["2"])
        self.assertEqual(screens[0], FinishScreen)

    async def test_update_system_then_back_to_menu(self):
        # "2" runs update system (stubbed) → finish screen; escape goes back.
        screens = await self._run_menu_item("2", ["escape"])
        self.assertEqual(screens, [FinishScreen, MenuScreen])

    async def test_finish_screen_select_main_menu_returns_to_menu(self):
        # On the finish screen, selecting "1. Main menu" pops back to the menu.
        screens = await self._run_menu_item("1", ["1"])
        self.assertEqual(screens[0], FinishScreen)
        if len(screens) > 1:
            self.assertNotEqual(screens[-1], FinishScreen)

    async def test_failed_run_finish_screen_mentions_error_log_path(self):
        # Round-4 decision: when a command failed, the finish prompt mentions
        # the error-log path that was written. Command execution is stubbed —
        # nothing real is spawned.
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "logs" / "errorlog26122026.log"

            def fake_execute(app, commands, action, **kwargs):  # returns a path
                return log_path

            seen: list[FinishScreen] = []

            def fake_collect(app, *, last_action):  # round 10: never run qlop
                pass

            with (
                patch.object(runner, "_execute", fake_execute),
                patch.object(runner, "collect_build_times", fake_collect),
            ):
                app = GentooUpdateApp()
                async with app.run_test() as pilot:
                    await pilot.press("1")  # check updates (stubbed)
                    self.assertIsInstance(app.screen, FinishScreen)
                    seen.append(app.screen)
            self.assertIn(str(log_path), seen[0]._render_box())


if __name__ == "__main__":
    unittest.main()