"""Headless UI tests for the round-10 ETA box and preview-block header.

The ETA line lives on the App (``app.eta_text``); the runner sets it after
check-updates and resets it after a successful update-system run. Command
execution is stubbed everywhere — no real emerge/sync/qlop/sudo is started.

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

from gentoo_update import build_times  # noqa: E402
from gentoo_update import runner  # noqa: E402
from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.menu_screen import MenuScreen  # noqa: E402
from textual.widgets import Static  # noqa: E402


def _static_content(widget: Static) -> str:
    return str(getattr(widget, "_Static__content", ""))


@asynccontextmanager
async def _app_session():
    """Headless app with settings.json and build_times.json redirected to a
    temp file; runner execution and qlop collection stubbed out."""
    with tempfile.TemporaryDirectory() as tmp:
        patchers = [
            patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"),
            patch.object(build_times, "BUILD_TIMES_PATH", Path(tmp) / "build_times.json"),
            patch.object(runner, "collect_build_times", lambda app, *, last_action: None),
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


class EtaBoxTest(unittest.IsolatedAsyncioTestCase):
    async def test_default_eta_text(self):
        async with _app_session() as (app, pilot):
            eta = _static_content(app.screen.query_one("#eta-box"))
            self.assertIn(build_times.DEFAULT_ETA_TEXT, eta)
            self.assertEqual(app.eta_text, build_times.DEFAULT_ETA_TEXT)

    async def test_check_updates_sets_eta_from_recorded_times(self):
        pretend_output = (
            "[ebuild  U     ] app-misc/foo-1.0::gentoo  USE=\"test\" 100 KiB\n"
            "[ebuild  U     ] dev-lang/bar-2.0::gentoo  USE=\"\" 200 KiB\n"
        )

        def fake_execute(app, commands, action, **kwargs):
            # Mimic the tee-capture: write the pretend output where the runner
            # expects it, then "succeed".
            Path(kwargs["capture_path"]).write_text(pretend_output, encoding="utf-8")
            return None  # success

        with patch.object(runner, "_execute", fake_execute):
            async with _app_session() as (app, pilot):
                # Seed build-times INSIDE the session (BUILD_TIMES_PATH is
                # patched there): app-misc/foo averaged over [100, 200] → 150s.
                build_times.save_build_times({"app-misc/foo": [100.0, 200.0]})
                await pilot.press("1")  # check updates (stubbed)
                await pilot.pause()
                # foo average 150 → "2 min"; bar unrecorded → (+1 ...).
                self.assertEqual(
                    app.eta_text, "Next update ETA: 2 min (+1 not recorded packages)"
                )
                # Back to the menu → the ETA box shows the new text.
                await pilot.press("escape")
                await pilot.pause()
                self.assertIsInstance(app.screen, MenuScreen)
                eta = _static_content(app.screen.query_one("#eta-box"))
                self.assertIn("Next update ETA: 2 min (+1 not recorded packages)", eta)

    async def test_check_updates_with_no_updates_available(self):
        def fake_execute(app, commands, action, **kwargs):
            Path(kwargs["capture_path"]).write_text(
                ">>> All requested packages are already installed.\n", encoding="utf-8"
            )
            return None

        with patch.object(runner, "_execute", fake_execute):
            async with _app_session() as (app, pilot):
                await pilot.press("1")
                await pilot.pause()
                self.assertEqual(app.eta_text, "Next update ETA: no updates available")

    async def test_successful_update_system_resets_eta(self):
        async with _app_session() as (app, pilot):
            app.eta_text = "Next update ETA: 2 min (+1 not recorded packages)"
            with patch.object(runner, "_execute", lambda app_, commands, action, **kw: None):
                await pilot.press("2")  # update system (stubbed success)
                await pilot.pause()
            self.assertEqual(app.eta_text, build_times.DEFAULT_ETA_TEXT)
            await pilot.press("escape")
            await pilot.pause()
            eta = _static_content(app.screen.query_one("#eta-box"))
            self.assertIn(build_times.DEFAULT_ETA_TEXT, eta)

    async def test_failed_update_system_keeps_eta(self):
        async with _app_session() as (app, pilot):
            app.eta_text = "Next update ETA: 2 min (+1 not recorded packages)"
            error = Path("/tmp/does-not-matter.log")

            def fake_execute(app_, commands, action, **kw):
                return error  # failure

            with patch.object(runner, "_execute", fake_execute):
                await pilot.press("2")
                await pilot.pause()
            # Failed run: no reset, no recording (developer point 4).
            self.assertEqual(app.eta_text, "Next update ETA: 2 min (+1 not recorded packages)")


class PreviewHeaderTest(unittest.IsolatedAsyncioTestCase):
    async def test_both_screens_show_the_current_settings_header(self):
        async with _app_session() as (app, pilot):
            menu_preview = _static_content(app.screen.query_one("#preview-box"))
            self.assertIn("Current settings", menu_preview)
            self.assertIn("-" * len("Current settings"), menu_preview)
            await pilot.press("3")  # settings screen
            await pilot.pause()
            settings_preview = _static_content(app.screen.query_one("#preview-box"))
            self.assertIn("Current settings", settings_preview)
            self.assertIn("-" * len("Current settings"), settings_preview)
            # The header comes before the command lines on both screens.
            self.assertLess(
                menu_preview.index("Current settings"), menu_preview.index("Check updates :")
            )
            self.assertLess(
                settings_preview.index("Current settings"),
                settings_preview.index("Check updates :"),
            )


if __name__ == "__main__":
    unittest.main()