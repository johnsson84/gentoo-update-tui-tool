"""Round 18: update_state.json — pending updates persist across restarts,
plus the ETA-line staleness note and the wrapped finish-screen summary.

Everything is hermetic: UPDATE_STATE_PATH / BUILD_TIMES_PATH / SETTINGS_PATH
are patched to temp files and every subprocess entry point is stubbed, so no
emerge, eix-sync, qlop, eselect, sudo or flatpak command is ever started.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import asyncio
import datetime
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import build_times  # noqa: E402
from gentoo_update import runner  # noqa: E402
from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update import update_state  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.update_summary import format_summary_wrapped  # noqa: E402

TZ = datetime.timezone(datetime.timedelta(hours=1))
TODAY = datetime.datetime(2026, 12, 28, 14, 32, tzinfo=TZ)
YESTERDAY = datetime.datetime(2026, 12, 27, 9, 5, tzinfo=TZ)


def _today_iso(hour: int, minute: int) -> str:
    """ISO timestamp for TODAY's actual date at the given local time.

    Round 24 hermeticity fix: two startup-ETA tests used to hard-code
    ``2026-12-28`` as 'today' — they passed only on 2026-12-28 and started
    failing on 2026-12-29 (the app's staleness note compares checked_at
    against the REAL wall clock). Building the timestamp from the actual
    current date makes them time-independent — same spirit as the *_PATH
    hermeticity rule in AGENTS.md.
    """
    return datetime.datetime.now().astimezone().replace(
        hour=hour, minute=minute, second=0, microsecond=0
    ).isoformat(timespec="seconds")

PRETEND_OUTPUT = (
    "[ebuild  U     ] app-misc/foo-1.0::gentoo  USE=\"\" 100 KiB\n"
    "[ebuild  U     ] dev-lang/bar-2.0::gentoo  USE=\"\" 200 KiB\n"
)
PRETEND_OUTPUT_EMPTY = ">>> These are the packages that would be merged:\n"


def _hermetic_patches(tmp: Path):
    """The standard patch set: state/build-times/settings paths in tmp,
    news + flatpak detection faked off (same pattern as the other
    app-level test files)."""
    return [
        patch.object(update_state, "UPDATE_STATE_PATH", tmp / "update_state.json"),
        patch.object(build_times, "BUILD_TIMES_PATH", tmp / "build_times.json"),
        # Round 22: a successful Update system now clears the exclude field via
        # save_settings — keep it away from the developer's real settings.json.
        patch.object(settings_module, "SETTINGS_PATH", tmp / "settings.json"),
        patch("gentoo_update.news.unread_items", lambda: []),
        patch("gentoo_update.flatpak.binary_present", lambda: False),
    ]


class TestStalenessNote(unittest.TestCase):
    """Round 18 item 3: same day -> '[checked HH:MM]'; a different day adds
    the date in the SAME format the error-log filenames use (DDMMYYYY)."""

    def test_same_calendar_day_shows_time_only(self):
        note = update_state.staleness_note(TODAY, TODAY)
        self.assertEqual(note, "[checked 14:32]")

    def test_different_day_uses_the_error_log_date_format(self):
        note = update_state.staleness_note(YESTERDAY, TODAY)
        self.assertEqual(note, "[checked 27122026 09:05]")
        # The date part mirrors error_log's errorlogDDMMYYYY naming exactly.
        self.assertIn(f"{YESTERDAY:%d%m%Y}", note)
        self.assertEqual(f"{YESTERDAY:%d%m%Y}", "27122026")

    def test_missing_timestamp_degrades_to_no_note(self):
        self.assertIsNone(update_state.staleness_note(None, TODAY))

    def test_midnight_boundary_counts_as_different_day(self):
        late = datetime.datetime(2026, 12, 27, 23, 59, tzinfo=TZ)
        just_after_midnight = datetime.datetime(2026, 12, 28, 0, 1, tzinfo=TZ)
        note = update_state.staleness_note(late, just_after_midnight)
        self.assertEqual(note, "[checked 27122026 23:59]")


class TestStorage(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "update_state.json"
        patcher = patch.object(update_state, "UPDATE_STATE_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_save_load_round_trip(self):
        update_state.save_state(["app-misc/foo-1.0", "dev-lang/bar-2.0"], when=TODAY)
        self.assertTrue(self.path.exists())
        state = update_state.load_state()
        self.assertEqual(
            state, {"packages": ["app-misc/foo-1.0", "dev-lang/bar-2.0"],
                    "checked_at": TODAY}
        )

    def test_clear_deletes_the_file(self):
        update_state.save_state(["app-misc/foo-1.0"], when=TODAY)
        update_state.clear_state()
        self.assertFalse(self.path.exists())
        self.assertIsNone(update_state.load_state())

    def test_clear_is_safe_when_no_file_exists(self):
        update_state.clear_state()  # must not raise
        self.assertIsNone(update_state.load_state())

    def test_corrupt_file_degrades_to_none(self):
        self.path.write_text("{not json at all", encoding="utf-8")
        self.assertIsNone(update_state.load_state())

    def test_wrong_shapes_degrade_to_none(self):
        for content in ("[]", '"text"', '{"packages": "nope"}',
                        '{"packages": []}', '{"packages": [1, 2]}'):
            self.path.write_text(content, encoding="utf-8")
            self.assertIsNone(
                update_state.load_state(), msg=f"content: {content}"
            )

    def test_empty_package_list_counts_as_no_state(self):
        # The app must NEVER remember "no updates" across restarts.
        self.path.write_text(
            '{"packages": [], "checked_at": "2026-12-28T14:32:00+01:00"}',
            encoding="utf-8",
        )
        self.assertIsNone(update_state.load_state())

    def test_unparseable_timestamp_still_yields_the_package_list(self):
        self.path.write_text(
            '{"packages": ["app-misc/foo-1.0"], "checked_at": "yesterday-ish"}',
            encoding="utf-8",
        )
        state = update_state.load_state()
        self.assertEqual(state["packages"], ["app-misc/foo-1.0"])
        self.assertIsNone(state["checked_at"])
        # ...and the staleness note is simply omitted, never crashes.
        self.assertIsNone(
            update_state.staleness_note(state["checked_at"], TODAY)
        )


class TestRunnerStateRules(unittest.TestCase):
    """Round 18: write on a successful check with >=1 update, clear on 0
    updates and on a successful update-system run, keep on failure."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        self.patches = [
            patch.object(update_state, "UPDATE_STATE_PATH", tmp / "update_state.json"),
            patch.object(build_times, "BUILD_TIMES_PATH", tmp / "build_times.json"),
            # Round 22: a successful Update system now clears the exclude field
            # via save_settings — keep it away from the real settings.json.
            patch.object(settings_module, "SETTINGS_PATH", tmp / "settings.json"),
            patch.object(runner, "collect_build_times", lambda app, *, last_action: None),
            patch("gentoo_update.news.unread_items", lambda: []),
            patch("gentoo_update.flatpak.binary_present", lambda: False),
        ]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def _state_path(self):
        return update_state.UPDATE_STATE_PATH

    def _run_check(self, pretend_output: str | None, *, fail: bool = False):
        """Press menu item 1 with _execute stubbed (fake_execute writes the
        tee-captured pretend output where the runner expects it)."""

        def fake_execute(app, commands, action, *, capture_index=None, capture_path=None):
            if pretend_output is not None:
                Path(capture_path).write_text(pretend_output, encoding="utf-8")
            return Path("/tmp/hermetic-error.log") if fail else None

        with patch.object(runner, "_execute", fake_execute):
            app = GentooUpdateApp()
            async_runner = app.run_test()
            # Drive the app headlessly: press "1" (check updates) and quit.

            async def drive():
                async with async_runner as pilot:
                    await pilot.press("1")
                    await pilot.pause()
                    await pilot.press("escape")
                    await pilot.pause()

            asyncio.run(drive())
        return app

    def test_successful_check_with_updates_writes_state(self):
        self._run_check(PRETEND_OUTPUT)
        state = update_state.load_state()
        self.assertIsNotNone(state)
        self.assertEqual(
            state["packages"],
            ["app-misc/foo-1.0::gentoo", "dev-lang/bar-2.0::gentoo"],
        )
        self.assertIsNotNone(state["checked_at"])

    def test_successful_check_without_updates_clears_state(self):
        # A remembered state from an earlier check must NOT survive a
        # successful check that found nothing — the app never remembers
        # "no updates" across restarts.
        update_state.save_state(["app-misc/foo-1.0"], when=TODAY)
        self.assertTrue(self._state_path().exists())
        self._run_check(PRETEND_OUTPUT_EMPTY)
        self.assertFalse(self._state_path().exists())
        self.assertIsNone(update_state.load_state())

    def test_failed_check_leaves_state_untouched(self):
        update_state.save_state(["app-misc/foo-1.0"], when=TODAY)
        before = self._state_path().read_text(encoding="utf-8")
        self._run_check(None, fail=True)
        self.assertEqual(self._state_path().read_text(encoding="utf-8"), before)

    def test_successful_update_clears_state(self):
        update_state.save_state(["app-misc/foo-1.0"], when=TODAY)
        with patch.object(
            runner, "_execute", lambda app, commands, action, **kw: None
        ):
            app = GentooUpdateApp()

            async def drive():
                async with app.run_test() as pilot:
                    # Round 20: a persisted state adds the 'Show updates'
                    # entry at position 2, shifting Update system to position 3.
                    await pilot.press("3")  # update system (stubbed success)
                    await pilot.pause()
                    await pilot.press("escape")
                    await pilot.pause()

            asyncio.run(drive())
        self.assertFalse(self._state_path().exists())

    def test_failed_update_leaves_state_untouched(self):
        update_state.save_state(["app-misc/foo-1.0"], when=TODAY)
        before = self._state_path().read_text(encoding="utf-8")
        with patch.object(
            runner,
            "_execute",
            lambda app, commands, action, **kw: Path("/tmp/hermetic-error.log"),
        ):
            app = GentooUpdateApp()

            async def drive():
                async with app.run_test() as pilot:
                    # Round 20: a persisted state adds the 'Show updates'
                    # entry at position 2, shifting Update system to position 3.
                    await pilot.press("3")  # update system (stubbed failure)
                    await pilot.pause()
                    await pilot.press("escape")
                    await pilot.pause()

            asyncio.run(drive())
        self.assertEqual(self._state_path().read_text(encoding="utf-8"), before)

    # -- Round 22: the exclude field is a per-update action ----------------

    def test_successful_update_clears_exclude_field(self):
        # Round 22 (developer): a successful Update system clears the exclude
        # field — exclusions are a per-update action, not a standing setting.
        # No state is seeded here, so Update system sits at menu position 2.
        settings_module.save_settings(
            {"exclude_packages": "app-portage/gcc, dev-lang/python"}
        )
        in_memory: list[str] = []
        with patch.object(
            runner, "_execute", lambda app, commands, action, **kw: None
        ):
            app = GentooUpdateApp()

            async def drive():
                async with app.run_test() as pilot:
                    await pilot.press("2")  # update system (stubbed success)
                    await pilot.pause()
                    await pilot.press("escape")
                    await pilot.pause()

            asyncio.run(drive())
            in_memory.append(app.settings["exclude_packages"])
        # Cleared in the live settings dict AND in the persisted file.
        self.assertEqual(in_memory, [""])
        self.assertEqual(settings_module.load_settings()["exclude_packages"], "")

    def test_failed_update_keeps_exclude_field(self):
        # A failed update must leave the exclude field untouched — the user
        # may want to retry with the same exclusions.
        settings_module.save_settings({"exclude_packages": "app-portage/gcc"})
        with patch.object(
            runner,
            "_execute",
            lambda app, commands, action, **kw: Path("/tmp/hermetic-error.log"),
        ):
            app = GentooUpdateApp()

            async def drive():
                async with app.run_test() as pilot:
                    await pilot.press("2")  # update system (stubbed failure)
                    await pilot.pause()
                    await pilot.press("escape")
                    await pilot.pause()

            asyncio.run(drive())
        self.assertEqual(
            settings_module.load_settings()["exclude_packages"], "app-portage/gcc"
        )

    def test_check_updates_does_not_clear_exclude_field(self):
        # Only Update system clears the field — a check-updates run must keep
        # the exclusions so the user can re-check before committing to update.
        settings_module.save_settings({"exclude_packages": "app-portage/gcc"})
        self._run_check(PRETEND_OUTPUT)
        self.assertEqual(
            settings_module.load_settings()["exclude_packages"], "app-portage/gcc"
        )


class TestStartupEtaFromState(unittest.IsolatedAsyncioTestCase):
    """Round 18: at startup, a persisted state restores exactly the ETA a
    fresh check would produce (same estimate computation, same '+N not
    recorded packages' part) PLUS the staleness note."""

    async def _startup_eta(self, state_content: str | None, build_data):
        with tempfile.TemporaryDirectory() as tmp:
            patches = _hermetic_patches(Path(tmp))
            for p in patches:
                p.start()
            try:
                build_times.save_build_times(build_data)
                if state_content is not None:
                    (Path(tmp) / "update_state.json").write_text(
                        state_content, encoding="utf-8"
                    )
                app = GentooUpdateApp()
                return app.eta_text
            finally:
                for p in patches:
                    p.stop()

    async def test_no_state_file_gives_the_default_line(self):
        eta = await self._startup_eta(None, {})
        self.assertEqual(eta, build_times.DEFAULT_ETA_TEXT)

    async def test_state_restores_estimate_with_not_recorded_part(self):
        # foo has recorded times (avg 150 s -> "2 min"); bar does not.
        eta = await self._startup_eta(
            '{"packages": ["app-misc/foo-1.0::gentoo", "dev-lang/bar-2.0::gentoo"],'
            f' "checked_at": "{_today_iso(14, 32)}"}}',
            {"app-misc/foo": [100.0, 200.0]},
        )
        self.assertEqual(
            eta,
            "Next emerge update ETA: 2 min (+1 not recorded packages) [checked 14:32]",
        )

    async def test_state_from_another_day_notes_the_date(self):
        eta = await self._startup_eta(
            '{"packages": ["app-misc/foo-1.0"], "checked_at": "2026-12-27T09:05:00+01:00"}',
            {"app-misc/foo": [60.0]},
        )
        self.assertEqual(
            eta,
            "Next emerge update ETA: 1 min [checked 27122026 09:05]",
        )

    async def test_state_without_recorded_times(self):
        eta = await self._startup_eta(
            '{"packages": ["app-misc/foo-1.0"],'
            f' "checked_at": "{_today_iso(14, 32)}"}}',
            {},
        )
        self.assertEqual(
            eta,
            "Next emerge update ETA: no recorded build times yet [checked 14:32]",
        )

    async def test_corrupt_state_degrades_to_default_without_crashing(self):
        eta = await self._startup_eta("{corrupt json", {})
        self.assertEqual(eta, build_times.DEFAULT_ETA_TEXT)

    async def test_empty_state_degrades_to_default(self):
        # The app never remembers "no updates" across restarts.
        eta = await self._startup_eta('{"packages": []}', {})
        self.assertEqual(eta, build_times.DEFAULT_ETA_TEXT)


class TestWrappedSummary(unittest.TestCase):
    """Round 18 item 1: the finish-screen summary's name list wraps at
    roughly 2/3 of the console width; truncation rules unchanged."""

    NAMES = [f"cat{i}/pkg-{i}" for i in range(25)]

    def test_empty_names(self):
        self.assertEqual(format_summary_wrapped([], 80), ["No updates available."])

    def test_wide_console_fits_on_one_line_when_it_fits(self):
        lines = format_summary_wrapped(["a/pkg-1", "b/pkg-2"], 200)
        self.assertEqual(lines, ["2 package(s) can be updated: a/pkg-1, b/pkg-2"])

    def test_narrow_console_wraps_the_name_list(self):
        lines = format_summary_wrapped(self.NAMES[:6], 30)
        # Wrap width = int(30 * 2/3) = 20 columns.
        self.assertGreater(len(lines), 1)
        # No name is ever split: every name appears intact on some line.
        for name in self.NAMES[:6]:
            self.assertTrue(
                any(name in line for line in lines), msg=f"missing {name}"
            )
        # The count prefix appears exactly once, on the first line.
        self.assertTrue(lines[0].startswith("6 package(s) can be updated: "))
        self.assertEqual(sum("package(s)" in line for line in lines), 1)
        # Wrapping actually happened: no continuation line had to carry the
        # prefix, and the total content is spread over >1 line.
        self.assertNotIn("package(s)", lines[-1])

    def test_truncation_survives_wrapping(self):
        lines = format_summary_wrapped(self.NAMES, 40)
        joined = " ".join(lines)
        self.assertIn("25 package(s) can be updated:", joined)
        self.assertIn("cat9/pkg-9", joined)
        self.assertNotIn("cat10/pkg-10", joined)
        self.assertIn("… and 15 more", joined)
        # The truncation marker is the LAST item of the wrapped list.
        self.assertTrue(lines[-1].endswith("… and 15 more"))

    def test_exactly_max_names_not_truncated(self):
        lines = format_summary_wrapped([f"cat{i}/pkg-{i}" for i in range(10)], 40)
        self.assertNotIn("more", " ".join(lines))

    def test_long_single_name_gets_its_own_line_never_split(self):
        long_name = "category/" + "x" * 80 + "-1.0"
        lines = format_summary_wrapped([long_name, "b/pkg-2"], 30)
        # The over-long name is never broken mid-token.
        self.assertTrue(any(long_name in line for line in lines))

    def test_wrap_fraction_is_two_thirds_of_console_width(self):
        # 12 short names on a 60-column console: target = 40 columns. The
        # greedy wrap must respect the budget (names are 13-15 chars + ", ").
        names = [f"cat{i}/pkg-{i}" for i in range(12)]
        lines = format_summary_wrapped(names, 60)
        self.assertGreater(len(lines), 1)
        for line in lines[1:]:
            # Continuation lines hold only wrapped name items — never exceed
            # the wrap budget by more than one trailing name.
            self.assertLessEqual(len(line), 40 + 2 + 15)


if __name__ == "__main__":
    unittest.main()