"""Headless UI tests for the ETA line and preview-block header.

The ETA line lives on the App (``app.eta_text``); the runner sets it after
check-updates and resets it after a successful update-system run. Command
execution is stubbed everywhere — no real emerge/sync/qlop/sudo is started.

Round 11 (developer): the ETA line must look like the preview block and share
its LEFT EDGE — plain text, no separate '='-bordered box (EtaAlignmentTest).

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import datetime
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
from gentoo_update import update_state  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.menu_screen import MenuScreen  # noqa: E402
from rich.markup import escape  # noqa: E402
from textual.widgets import Static  # noqa: E402


def _static_content(widget: Static) -> str:
    return str(getattr(widget, "_Static__content", ""))


def _svg_text_items(app) -> list[tuple[float, str]]:
    """Rendered text lines from the headless SVG screenshot.

    Returns (column, text) pairs, where column is the horizontal start of the
    text in terminal columns — used to verify on-screen alignment (round 11:
    the ETA line must share the preview block's left column).
    """
    svg = app.export_screenshot()
    viewBox = re.search(r'viewBox="0 0 ([\d.]+) [\d.]+"', svg)
    assert viewBox is not None
    cell = float(viewBox.group(1)) / app.size.width
    items = []
    for match in re.finditer(r'<text[^>]*\bx="([\d.]+)"[^>]*>(.*?)</text>', svg, re.S):
        content = html.unescape(re.sub(r"<[^>]+>", "", match.group(2)))
        items.append((float(match.group(1)) / cell, content.replace("\xa0", " ")))
    return items


#: Round 18: the staleness-note clock is PINNED in these tests so the
#: "[checked HH:MM]" suffix is deterministic (the note itself is covered in
#: tests/test_update_state.py).
PINNED_NOW = datetime.datetime(
    2026, 12, 28, 14, 32, tzinfo=datetime.timezone(datetime.timedelta(hours=1))
)
PINNED_NOTE = "[checked 14:32]"
# Round 18: the ETA box escapes Rich markup (menu_screen._render_eta), so the
# rendered box shows the escaped form of the note; app.eta_text stays raw.
ESCAPED_NOTE = escape(PINNED_NOTE)


@asynccontextmanager
async def _app_session():
    """Headless app with settings.json, build_times.json and update_state.json
    redirected to temp files; runner execution and qlop collection stubbed
    out; the staleness-note clock pinned (round 18)."""
    with tempfile.TemporaryDirectory() as tmp:
        patchers = [
            patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"),
            patch.object(build_times, "BUILD_TIMES_PATH", Path(tmp) / "build_times.json"),
            # Round 18: hermetic — the persisted pending-updates state must
            # never leak in from the developer's real update_state.json.
            patch.object(update_state, "UPDATE_STATE_PATH", Path(tmp) / "update_state.json"),
            patch.object(update_state, "now_local", lambda: PINNED_NOW),
            patch.object(runner, "collect_build_times", lambda app, *, last_action: None),
            # Round 12: hermetic — the startup news check must never depend on
            # the machine's eselect state (an unread-news menu would shift the
            # number keys these tests press).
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
                # Round 18: the line carries the staleness note (pinned clock).
                self.assertEqual(
                    app.eta_text,
                    f"Next emerge update ETA: 2 min (+1 not recorded packages) {PINNED_NOTE}",
                )
                # Back to the menu → the ETA box shows the new text.
                await pilot.press("escape")
                await pilot.pause()
                self.assertIsInstance(app.screen, MenuScreen)
                eta = _static_content(app.screen.query_one("#eta-box"))
                self.assertIn(
                    f"Next emerge update ETA: 2 min (+1 not recorded packages) {ESCAPED_NOTE}",
                    eta,
                )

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
                # Round 18: check-derived lines carry the staleness note too.
                self.assertEqual(
                    app.eta_text,
                    f"Next emerge update ETA: no updates available {PINNED_NOTE}",
                )

    async def test_successful_update_system_resets_eta(self):
        async with _app_session() as (app, pilot):
            app.eta_text = "Next emerge update ETA: 2 min (+1 not recorded packages)"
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
            app.eta_text = "Next emerge update ETA: 2 min (+1 not recorded packages)"
            error = Path("/tmp/does-not-matter.log")

            def fake_execute(app_, commands, action, **kw):
                return error  # failure

            with patch.object(runner, "_execute", fake_execute):
                await pilot.press("2")
                await pilot.pause()
            # Failed run: no reset, no recording (developer point 4).
            self.assertEqual(app.eta_text, "Next emerge update ETA: 2 min (+1 not recorded packages)")


class EtaAlignmentTest(unittest.IsolatedAsyncioTestCase):
    """Round 11 (developer): the ETA line reads as part of the preview
    block's visual family — same left-aligned column, plain text, not a
    separately-bordered box."""

    async def test_eta_line_shares_the_preview_block_left_edge(self):
        async with _app_session() as (app, pilot):
            items = _svg_text_items(app)
            eta_cols = {
                column for column, content in items if "Next emerge update ETA" in content
            }
            preview_cols = {
                column
                for column, content in items
                if "Check updates :" in content or "Update system:" in content
            }
            # The ETA line renders exactly once, at the SAME on-screen column
            # as the preview block's lines (the developer's acceptance
            # criterion: shared left edge).
            self.assertEqual(len(eta_cols), 1)
            self.assertEqual(len(preview_cols), 1)
            self.assertEqual(eta_cols, preview_cols)

    async def test_eta_line_is_plain_text_not_a_bordered_box(self):
        # Round 11: no '=' borders around the ETA line any more — the content
        # is exactly the app's ETA text (the box styling is gone).
        async with _app_session() as (app, pilot):
            content = _static_content(app.screen.query_one("#eta-box"))
            self.assertNotIn("=", content)
            self.assertEqual(content, build_times.DEFAULT_ETA_TEXT)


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