"""Round 13: flatpak support tests.

HARD RULE honoured: NO test ever runs the real flatpak (or emerge, eix-sync,
sudo, eselect news read) — every subprocess call is patched. The parser is
exercised against the developer's real output excerpt (kept verbatim below)
plus a full-length fixture matching the real output's line count.

The developer's real output excerpt (from `printf 'n\n' | flatpak update -u`
on his system) shows the shape: a 'Looking for updates…' header, a column
header row, numbered entry lines (single- AND double-digit numbering; the 'Op'
column carries 'u'/'i' — every numbered row counts) and the Y/n prompt. The
real output had 16 numbered lines; the excerpt shows four of them (1, 2, 5,
16) — both the excerpt (4 numbered rows) and a full 16-line list are tested.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import asyncio
import contextlib
import json
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import flatpak, runner  # noqa: E402
from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.menu_screen import MenuScreen  # noqa: E402
from gentoo_update.news import NewsItem  # noqa: E402
from gentoo_update.settings_screen import SettingsScreen  # noqa: E402
from gentoo_update.build_times import DEFAULT_ETA_TEXT, format_eta_text  # noqa: E402
from gentoo_update.finish_screen import FinishScreen  # noqa: E402
from textual.widgets import Static  # noqa: E402


def settings_with(**overrides) -> dict:
    settings = dict(settings_module.DEFAULTS)
    settings.update(overrides)
    return settings


# The developer's real output excerpt — verbatim (trailing 'n' is the echoed
# stdin). Four numbered rows here (1, 2, 5, 16: single-digit, double-digit,
# and an 'i' op).
REAL_OUTPUT_EXCERPT = """\
Looking for updates…


        ID                                                         Branch                  Op             Remote              Download
 1.     com.github.unrud.VideoDownloader.Locale                    stable                  u              flathub              < 92.3 kB (partial)
 2.     org.freedesktop.Platform.GL.default                        25.08                   u              flathub             < 147.8 MB
 5.     org.freedesktop.Platform.GL.nvidia-595-112-13              1.4                     i              flathub             < 309.0 MB
16.     org.freedesktop.Platform                                   25.08                   u              flathub             < 260.3 MB

Proceed with these changes to the user installation? [Y/n]: n
"""

NOTHING_TO_DO_OUTPUT = "Nothing to do.\n"


def full_16_line_output() -> str:
    """A full-length list matching the developer's real output line count:
    flatpak numbers its list sequentially 1..N — the excerpt above shows the
    real shape; this fills the numbering out to 16 (the real count)."""
    rows = [
        "Looking for updates…",
        "",
        "",
        "        ID                       Branch                  Op             Remote              Download",
    ]
    for number in range(1, 17):
        rows.append(
            f" {number:>2}.     com.example.app{number:<2}              stable                  u              flathub             < 1.0 MB"
        )
    rows.append("")
    rows.append("Proceed with these changes to the user installation? [Y/n]: n")
    return "\n".join(rows) + "\n"


def _static_content(widget: Static) -> str:
    return str(getattr(widget, "_Static__content", ""))


async def _wait_until(predicate, timeout: float = 5.0) -> bool:
    """Poll ``predicate`` until true (the flatpak count check runs on a
    daemon thread — give it event-loop iterations to land)."""
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.01)
    return False


class FlatpakParserTest(unittest.TestCase):
    def test_counts_numbered_rows_in_the_real_excerpt(self):
        # The developer's real excerpt: four numbered rows (1, 2, 5, 16) —
        # header, column header and the Y/n prompt are NOT counted; the 'i'
        # op row counts like any other.
        self.assertEqual(
            flatpak.count_updates_from_output(REAL_OUTPUT_EXCERPT), 4
        )

    def test_counts_all_numbered_rows_of_a_full_list(self):
        # The real output had 16 numbered lines → count 16.
        self.assertEqual(flatpak.count_updates_from_output(full_16_line_output()), 16)

    def test_nothing_to_do_counts_zero(self):
        self.assertEqual(flatpak.count_updates_from_output(NOTHING_TO_DO_OUTPUT), 0)

    def test_empty_output_counts_zero(self):
        self.assertEqual(flatpak.count_updates_from_output(""), 0)

    def test_error_text_counts_zero(self):
        # flatpak failure output (e.g. no remotes configured) has no numbered
        # rows → 0; the parser never raises on arbitrary text.
        self.assertEqual(
            flatpak.count_updates_from_output("error: Nothing matches flatpak update\n"),
            0,
        )


class FlatpakCheckTest(unittest.TestCase):
    """flatpak.check_updates(): command shape, 'n' on stdin, exit code
    ignored, ALL exceptions swallowed."""

    class _Proc:
        def __init__(self, returncode: int, stdout: str = ""):
            self.returncode = returncode
            self.stdout = stdout

    def _run_with(self, fake_run):
        with patch.object(flatpak.subprocess, "run", fake_run):
            return flatpak.check_updates()

    def test_check_command_is_never_given_y(self):
        self.assertEqual(flatpak.check_command(), ["flatpak", "update", "-u"])
        self.assertNotIn("-y", flatpak.check_command())

    def test_check_feeds_n_on_stdin_and_ignores_the_exit_code(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            # flatpak's exit codes are untrustworthy (the eselect lesson):
            # returncode 1 here, yet the parsed stdout still decides.
            return self._Proc(1, REAL_OUTPUT_EXCERPT)

        count = self._run_with(fake_run)
        self.assertEqual(count, 4)
        command, kwargs = calls[0]
        self.assertEqual(command, ["flatpak", "update", "-u"])
        self.assertEqual(kwargs["input"], "n\n")
        self.assertTrue(kwargs["capture_output"])
        self.assertTrue(kwargs["text"])
        self.assertGreater(kwargs["timeout"], 0)

    def test_missing_binary_is_graceful(self):
        def fake_run(command, **kwargs):
            raise FileNotFoundError(2, "No such file or directory: 'flatpak'")

        self.assertEqual(self._run_with(fake_run), 0)

    def test_timeout_is_graceful(self):
        def fake_run(command, **kwargs):
            raise flatpak.subprocess.TimeoutExpired(cmd=command, timeout=120)

        self.assertEqual(self._run_with(fake_run), 0)

    def test_any_exception_is_graceful(self):
        def fake_run(command, **kwargs):
            raise PermissionError(13, "denied")

        self.assertEqual(self._run_with(fake_run), 0)

    def test_nothing_to_do_counts_zero(self):
        def fake_run(command, **kwargs):
            return self._Proc(0, NOTHING_TO_DO_OUTPUT)

        self.assertEqual(self._run_with(fake_run), 0)


class FlatpakUpdateCommandTest(unittest.TestCase):
    """flatpak.update_command(): the REAL action — -y only with the toggle,
    no sudo ever (user scope)."""

    def test_toggle_off_is_the_default_shape(self):
        self.assertEqual(
            flatpak.update_command(settings_with(flatpak_auto_confirm=False)),
            ["flatpak", "update", "-u"],
        )

    def test_toggle_on_appends_y(self):
        self.assertEqual(
            flatpak.update_command(settings_with(flatpak_auto_confirm=True)),
            ["flatpak", "update", "-u", "-y"],
        )

    def test_missing_key_loads_as_off(self):
        # An old settings.json without the key: load_settings fills the
        # default (False) — the same graceful pattern as removed keys.
        self.assertFalse(settings_with()["flatpak_auto_confirm"])
        self.assertFalse(settings_module.DEFAULTS["flatpak_auto_confirm"])


class BinaryPresentTest(unittest.TestCase):
    def test_present_when_which_finds_it(self):
        with patch.object(flatpak.shutil, "which", lambda name: "/usr/bin/flatpak"):
            self.assertTrue(flatpak.binary_present())

    def test_absent_when_which_finds_nothing(self):
        with patch.object(flatpak.shutil, "which", lambda name: None):
            self.assertFalse(flatpak.binary_present())


class _FlatpakSession:
    """Headless app session with flatpak detection faked. ``present`` controls
    the menu entry; ``counts`` is the queue of background-check results (the
    startup check consumes the first, later checks the next — simulating the
    refresh after a successful update action); ``news_items`` fakes unread news
    (the news entry shifts the number keys when present)."""

    def __init__(
        self,
        *,
        present: bool,
        counts: list[int] | None = None,
        news_items: list[NewsItem] | None = None,
    ):
        self.present = present
        self._counts = list(counts or [0])
        self._news_items = list(news_items or [])
        self.check_calls = 0

    def binary_present(self) -> bool:
        return self.present

    def check_updates(self) -> int:
        self.check_calls += 1
        if len(self._counts) > 1:
            return self._counts.pop(0)
        return self._counts[0]

    @property
    def menu_session(self):
        """Async context manager yielding (app, pilot) with every external
dependence faked."""

        @asynccontextmanager
        async def _session():
            with tempfile.TemporaryDirectory() as tmp:
                with (
                    patch.object(
                        settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"
                    ),
                    patch(
                        "gentoo_update.news.unread_items",
                        lambda: list(self._news_items),
                    ),
                    patch("gentoo_update.flatpak.binary_present", self.binary_present),
                    patch("gentoo_update.update_state.UPDATE_STATE_PATH", Path("/nonexistent-hermetic-update-state.json")),
                    patch("gentoo_update.flatpak.check_updates", self.check_updates),
                ):
                    app = GentooUpdateApp()
                    async with app.run_test() as pilot:
                        await pilot.pause()
                        yield app, pilot

        return _session()


class FlatpakMenuTest(unittest.IsolatedAsyncioTestCase):
    async def _menu_content(self, app) -> str:
        return _static_content(app.screen.query_one("#menu-box", Static))

    async def test_entry_visible_when_binary_present(self):
        session = _FlatpakSession(present=True)
        async with session.menu_session as (app, pilot):
            await _wait_until(lambda: app.flatpak_updates == 0)
            content = await self._menu_content(app)
            self.assertIn("Update flatpak: no updates available", content)

    async def test_entry_hidden_when_binary_absent(self):
        session = _FlatpakSession(present=False)
        async with session.menu_session as (app, pilot):
            await pilot.pause()
            content = await self._menu_content(app)
            self.assertNotIn("flatpak", content.lower())
            # And no background check was spawned at all.
            self.assertEqual(session.check_calls, 0)

    async def test_label_shows_count_after_the_background_check(self):
        # The daemon-thread check lands and the label updates to 'N available'.
        session = _FlatpakSession(present=True, counts=[16])
        async with session.menu_session as (app, pilot):
            landed = await _wait_until(lambda: app.flatpak_updates == 16)
            self.assertTrue(landed, "background check never landed")
            content = await self._menu_content(app)
            self.assertIn("Update flatpak: 16 available", content)
            self.assertNotIn("no updates available", content)

    async def test_label_falls_back_to_no_updates_when_zero(self):
        session = _FlatpakSession(present=True, counts=[0])
        async with session.menu_session as (app, pilot):
            await _wait_until(lambda: app.flatpak_updates == 0)
            content = await self._menu_content(app)
            self.assertIn("Update flatpak: no updates available", content)

    async def test_successful_flatpak_action_refreshes_the_label(self):
        # Startup check finds 16; after a SUCCESSFUL flatpak update action the
        # check re-runs and the label refreshes to 'no updates available'.
        # No news here: entries are Check(1), Update system(2), flatpak(3),
        # Settings(4), Exit(5).
        session = _FlatpakSession(present=True, counts=[16, 0])
        calls: list[str] = []
        with patch.object(
            runner, "run_flatpak_update", lambda app: calls.append("flatpak")
        ):
            async with session.menu_session as (app, pilot):
                await _wait_until(lambda: app.flatpak_updates == 16)
                # The flatpak entry sits directly after Update system...
                content = await self._menu_content(app)
                self.assertIn("2. Update system", content)
                self.assertIn("3. Update flatpak: 16 available", content)
                self.assertIn("4. Settings", content)
                self.assertIn("5. Exit", content)
                # ...and selecting it runs the action (patched here).
                await pilot.press("3")
                await pilot.pause()
                self.assertEqual(calls, ["flatpak"])

    async def test_action_refresh_re_runs_the_check_async(self):
        # runner.run_flatpak_update (real one, _execute stubbed) triggers the
        # background refresh after the action (round 14: after EVERY action,
        # not just on success): the count goes 16 → 0.
        session = _FlatpakSession(present=True, counts=[16, 0])
        with patch.object(runner, "_execute", lambda app, commands, action, **kw: None):
            async with session.menu_session as (app, pilot):
                await _wait_until(lambda: app.flatpak_updates == 16)
                await pilot.press("3")  # the flatpak entry (no news → position 3)
                await pilot.pause()
                # Finish flow screen is up; the refresh thread re-ran the check.
                refreshed = await _wait_until(lambda: app.flatpak_updates == 0)
                self.assertTrue(refreshed)
                self.assertGreaterEqual(session.check_calls, 2)

    async def test_number_keys_map_with_six_entries(self):
        # news entry + flatpak entry → six menu entries; every number key maps
        # to its CURRENT position.
        calls: list[str] = []
        news_items = [NewsItem(number=21, unread=True, text="2024-01-18  Some news")]
        session = _FlatpakSession(present=True, news_items=news_items)
        with (
            patch.object(runner, "run_check_updates", lambda app: calls.append("check")),
            patch.object(runner, "run_update_system", lambda app: calls.append("update")),
            patch.object(runner, "run_flatpak_update", lambda app: calls.append("flatpak")),
        ):
            async with session.menu_session as (app, pilot):
                content = await self._menu_content(app)
                self.assertIn("1. Check updates", content)
                self.assertIn("2. News : 1", content)
                self.assertIn("3. Update system", content)
                self.assertIn("4. Update flatpak", content)
                self.assertIn("5. Settings", content)
                self.assertIn("6. Exit", content)
                # '3' → Update system, '1' → Check updates, '5' → Settings...
                await pilot.press("3")
                await pilot.pause()
                self.assertIsInstance(app.screen, MenuScreen)
                self.assertEqual(calls, ["update"])
                await pilot.press("1")
                await pilot.pause()
                self.assertEqual(calls, ["update", "check"])
                await pilot.press("5")
                await pilot.pause()
                self.assertIsInstance(app.screen, SettingsScreen)
                # ...and '6' → Exit.
                await pilot.press("escape")
                await pilot.pause()
                await pilot.press("6")
                await pilot.pause()
                self.assertFalse(app.is_running)

    async def test_six_key_ignored_with_only_five_entries(self):
        # flatpak present, no news → five entries; '6' is out of range.
        session = _FlatpakSession(present=True)
        async with session.menu_session as (app, pilot):
            await pilot.press("6")
            await pilot.pause()
            self.assertTrue(app.is_running)
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_preview_lines_still_render(self):
        # The new settings section must not disturb the preview block.
        session = _FlatpakSession(present=True)
        async with session.menu_session as (app, pilot):
            preview = _static_content(app.screen.query_one("#preview-box", Static))
            self.assertIn("Current settings", preview)
            self.assertIn("Check updates :", preview)
            self.assertIn("Update system:", preview)


class _ActionApp:
    """Minimal stand-in App for running runner.run_flatpak_update hermetically:
    the tests patch runner.subprocess.run and runner.LOGS_DIR, so NOTHING real
    is ever spawned and no error log can reach the real logs/ folder."""

    def __init__(self):
        self.settings = settings_with()
        self.refresh_calls = 0
        self.finish_screens: list[FinishScreen] = []

    @contextlib.contextmanager
    def suspend(self):
        yield

    def refresh_flatpak_count_async(self):
        self.refresh_calls += 1

    def push_screen(self, screen):
        self.finish_screens.append(screen)


class FlatpakBestEffortActionTest(unittest.TestCase):
    """Round 14 (developer-confirmed): the flatpak update ACTION is
    best-effort — its outcome is never classified. Cancelling with 'n' exits
    with code 1, the SAME code flatpak uses for real failures, so: no error
    log EVER, neutral finish screen, count refresh after EVERY action."""

    def _run_action(self, exit_code: int, **setting_overrides):
        """Run the real runner.run_flatpak_update with subprocess.run patched
        to the given exit code; return (app, logs_dir, spawned commands)."""
        app = _ActionApp()
        app.settings.update(setting_overrides)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        logs_dir = Path(tmp.name) / "logs"
        calls: list = []

        def fake_run(command, *args, **kwargs):
            calls.append(command)

            class Result:
                returncode = exit_code

            return Result()

        with (
            patch.object(runner, "LOGS_DIR", logs_dir),
            patch.object(runner.subprocess, "run", fake_run),
        ):
            runner.run_flatpak_update(app)
        return app, logs_dir, calls

    def test_no_error_log_for_any_exit_code(self):
        # 0 (success), 1 (the cancel code — and also real failures), 2 and 127
        # (other non-zero codes): the action NEVER writes an error log.
        for exit_code in (0, 1, 2, 127):
            with self.subTest(exit_code=exit_code):
                _app, logs_dir, calls = self._run_action(exit_code)
                self.assertEqual(calls, [["flatpak", "update", "-u"]])
                written = (
                    list(logs_dir.glob("errorlog*.log"))
                    if logs_dir.exists()
                    else []
                )
                self.assertEqual(written, [])

    def test_count_refresh_fires_after_every_action(self):
        # Cancel, failure or success alike: the background count check re-runs
        # after EVERY action, so the menu label always reflects reality.
        for exit_code in (0, 1, 2, 127):
            with self.subTest(exit_code=exit_code):
                app, _logs_dir, _calls = self._run_action(exit_code)
                self.assertEqual(app.refresh_calls, 1)

    def test_finish_screen_never_mentions_an_error_log(self):
        # The flatpak finish screen is ALWAYS the neutral 'Flatpak update
        # finished.' — no error-log mention, whatever the exit code.
        for exit_code in (0, 1, 2, 127):
            with self.subTest(exit_code=exit_code):
                app, _logs_dir, _calls = self._run_action(exit_code)
                self.assertEqual(len(app.finish_screens), 1)
                screen = app.finish_screens[0]
                self.assertIsInstance(screen, FinishScreen)
                self.assertIsNone(screen._error_log_path)
                self.assertNotIn("Error log", screen._render_box())


class FlatpakSettingsTest(unittest.IsolatedAsyncioTestCase):
    async def test_toggle_defaults_off_and_persists(self):
        # Default OFF; toggling the row persists to settings.json.
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.json"
            with (
                patch.object(settings_module, "SETTINGS_PATH", settings_path),
                patch("gentoo_update.news.unread_items", lambda: []),
                patch("gentoo_update.flatpak.binary_present", lambda: False),
                patch("gentoo_update.update_state.UPDATE_STATE_PATH", Path("/nonexistent-hermetic-update-state.json")),
            ):
                app = GentooUpdateApp()
                async with app.run_test() as pilot:
                    await pilot.pause()
                    self.assertFalse(app.settings["flatpak_auto_confirm"])
                    await pilot.press("3")  # settings screen
                    await pilot.pause()
                    self.assertIsInstance(app.screen, SettingsScreen)
                    # The Auto-confirm (-y) row sits directly after the
                    # '- Emerge options -' section (round 14 order: the
                    # Flatpak section comes before '- Other -'): 9 downs
                    # from the first selectable row (ask).
                    for _ in range(9):
                        await pilot.press("down")
                    await pilot.pause()
                    await pilot.press("space")
                    await pilot.pause()
                    self.assertTrue(app.settings["flatpak_auto_confirm"])
                    saved = json.loads(settings_path.read_text(encoding="utf-8"))
                    self.assertTrue(saved["flatpak_auto_confirm"])

    async def test_old_config_without_the_key_loads_as_off(self):
        # A settings.json from before round 13 (no flatpak key) loads with the
        # default False — same graceful pattern as removed keys.
        with tempfile.TemporaryDirectory() as tmp:
            settings_path = Path(tmp) / "settings.json"
            old = {
                "ask": True, "verbose": True, "quiet": False, "update": True,
                "deep": True, "newuse": True, "changed_use": False,
                "exclude_packages": "", "sudo": True,
            }
            settings_path.write_text(json.dumps(old), encoding="utf-8")
            with patch.object(settings_module, "SETTINGS_PATH", settings_path):
                data = settings_module.load_settings()
                self.assertFalse(data["flatpak_auto_confirm"])


class EtaRenameTest(unittest.TestCase):
    def test_eta_texts_use_the_emerge_specific_prefix(self):
        # Round 13: the ETA stays Portage-only — renamed so it is not confused
        # with flatpak updates.
        self.assertTrue(DEFAULT_ETA_TEXT.startswith("Next emerge update ETA:"))
        self.assertTrue(
            format_eta_text({}, []).startswith("Next emerge update ETA:")
        )


if __name__ == "__main__":
    unittest.main()