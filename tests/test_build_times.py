"""Pure-logic tests for round-10 build-time tracking (build_times.py).

HARD RULE honoured: qlop is NEVER run against the real /var/log/emerge.log
here. The one test that invokes the real qlop binary points it at a SYNTHETIC
fixture log in a temp directory (``qlop -f <fixture>``, explicitly allowed by
the SPEC) and skips when the binary is absent. No sudo, no emerge, no eix-sync
is ever started.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import build_times  # noqa: E402


def settings_with(**overrides) -> dict:
    from gentoo_update.settings import DEFAULTS

    data = dict(DEFAULTS)
    data.update(overrides)
    return data


class BuildTimesPathTest(unittest.TestCase):
    def test_build_times_path_is_pinned_to_program_folder(self):
        # Same approach as SETTINGS_PATH (round 4 rule): program folder,
        # independent of launch CWD.
        project_root = Path(__file__).resolve().parent.parent
        self.assertEqual(build_times.BUILD_TIMES_PATH, project_root / "build_times.json")


class StorageTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "build_times.json"
        patcher = patch.object(build_times, "BUILD_TIMES_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_missing_file_degrades_to_empty(self):
        self.assertEqual(build_times.load_build_times(), {})

    def test_corrupt_file_degrades_to_empty(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(build_times.load_build_times(), {})

    def test_wrong_shape_degrades_to_empty(self):
        self.path.write_text("[1, 2, 3]", encoding="utf-8")
        self.assertEqual(build_times.load_build_times(), {})

    def test_malformed_values_are_dropped(self):
        self.path.write_text(
            json.dumps({"app-misc/foo": [100, "x", None, -5, 200, True]}),
            encoding="utf-8",
        )
        data = build_times.load_build_times()
        # Only sane, non-negative numbers survive; booleans are not times.
        self.assertEqual(data["app-misc/foo"], [100.0, 200.0])

    def test_load_trims_oversize_arrays_to_last_five(self):
        self.path.write_text(
            json.dumps({"app-misc/foo": [1, 2, 3, 4, 5, 6, 7]}), encoding="utf-8"
        )
        data = build_times.load_build_times()
        self.assertEqual(data["app-misc/foo"], [3.0, 4.0, 5.0, 6.0, 7.0])

    def test_save_round_trip(self):
        build_times.save_build_times({"app-misc/foo": [100.0, 200.0]})
        self.assertEqual(build_times.load_build_times(), {"app-misc/foo": [100.0, 200.0]})

    def test_merge_times_keeps_last_five_oldest_dropped(self):
        data: dict = {}
        build_times.merge_times(data, {"app-misc/foo": [1.0, 2.0, 3.0]})
        build_times.merge_times(data, {"app-misc/foo": [4.0, 5.0]})
        self.assertEqual(data["app-misc/foo"], [1.0, 2.0, 3.0, 4.0, 5.0])
        build_times.merge_times(data, {"app-misc/foo": [6.0, 7.0, 8.0]})
        # 8 recorded, last 5 kept — the oldest three dropped.
        self.assertEqual(data["app-misc/foo"], [4.0, 5.0, 6.0, 7.0, 8.0])

    def test_merge_times_multiple_keys(self):
        data: dict = {}
        build_times.merge_times(data, {"a/b": [1.0], "c/d": [2.0]})
        self.assertEqual(data, {"a/b": [1.0], "c/d": [2.0]})


class ParseQlopOutputTest(unittest.TestCase):
    def test_flat_machine_format(self):
        # The exact shape qlop prints for `qlop -C -q -M -t -m [-l]`:
        # one "category/package: <seconds>" line per completed merge.
        text = "app-misc/foo: 100\ndev-lang/bar: 300\nsci-math/baz: 60\n"
        self.assertEqual(
            build_times.parse_qlop_output(text),
            {"app-misc/foo": [100.0], "dev-lang/bar": [300.0], "sci-math/baz": [60.0]},
        )

    def test_repeated_package_keeps_order(self):
        text = "app-misc/foo: 10\napp-misc/foo: 20\n"
        self.assertEqual(build_times.parse_qlop_output(text), {"app-misc/foo": [10.0, 20.0]})

    def test_malformed_lines_are_skipped(self):
        text = "\nnot a time line\napp-misc/foo: abc\n: 5\napp-misc/foo: -3\napp-misc/foo: 7\n"
        self.assertEqual(build_times.parse_qlop_output(text), {"app-misc/foo": [7.0]})

    def test_empty_output(self):
        self.assertEqual(build_times.parse_qlop_output(""), {})


class QlopCommandTest(unittest.TestCase):
    def test_flags(self):
        # sudo off → no sudo prefix; merge-only (-m), machine seconds (-M),
        # elapsed (-t), quiet flat keys (-q), no color (-C).
        self.assertEqual(
            build_times.qlop_command(settings_with(sudo=False), is_root=True, last_action=True),
            ["qlop", "-C", "-q", "-M", "-t", "-m", "-l"],
        )
        # Manual import: FULL history → no -l.
        self.assertNotIn(
            "-l", build_times.qlop_command(settings_with(sudo=False), is_root=True, last_action=False)
        )

    def test_sudo_rules(self):
        # Non-root + sudo setting on → sudo prepended (qlop needs it to read
        # /var/log/emerge.log on this system).
        self.assertEqual(
            build_times.qlop_command(settings_with(sudo=True), is_root=False, last_action=True)[0],
            "sudo",
        )
        # Root → never sudo. Non-root + setting off → never sudo.
        self.assertNotIn("sudo", build_times.qlop_command(settings_with(sudo=True), is_root=True, last_action=True))
        self.assertNotIn("sudo", build_times.qlop_command(settings_with(sudo=False), is_root=False, last_action=True))


class AtomToKeyTest(unittest.TestCase):
    def test_strips_version_and_keeps_category_package(self):
        self.assertEqual(build_times.atom_to_key("app-misc/foo-1.0"), "app-misc/foo")
        self.assertEqual(build_times.atom_to_key("dev-lang/python-3.14"), "dev-lang/python")
        self.assertEqual(build_times.atom_to_key("sys-kernel/gentoo-sources-6.6.1"), "sys-kernel/gentoo-sources")

    def test_strips_operators_repo_slot(self):
        self.assertEqual(build_times.atom_to_key("=app-misc/foo-1.0"), "app-misc/foo")
        self.assertEqual(build_times.atom_to_key("~dev-lang/bar-2.1-r1"), "dev-lang/bar")
        self.assertEqual(build_times.atom_to_key("app-misc/foo-1.0::gentoo"), "app-misc/foo")
        self.assertEqual(build_times.atom_to_key(">=sci-math/baz-0.5::gentoo"), "sci-math/baz")

    def test_no_version_part_is_left_alone(self):
        self.assertEqual(build_times.atom_to_key("app-misc/foo"), "app-misc/foo")


class EstimateTest(unittest.TestCase):
    def test_average_and_totals(self):
        data = {"app-misc/foo": [100.0, 200.0], "dev-lang/bar": [60.0]}
        total, recorded, unknown = build_times.estimate_totals(
            data, ["app-misc/foo-1.0", "dev-lang/bar-2.0", "sci-math/baz-0.5"]
        )
        # foo average 150 + bar average 60 = 210; baz has no entry.
        self.assertEqual((total, recorded, unknown), (210.0, 2, 1))

    def test_duplicate_atoms_counted_once(self):
        data = {"app-misc/foo": [100.0]}
        total, recorded, unknown = build_times.estimate_totals(data, ["app-misc/foo-1.0"] * 3)
        self.assertEqual((total, recorded, unknown), (100.0, 1, 0))

    def test_average_of_empty_is_none(self):
        self.assertIsNone(build_times.average([]))
        self.assertEqual(build_times.average([2.0, 4.0]), 3.0)


class HumanizeTest(unittest.TestCase):
    def test_seconds_below_a_minute(self):
        self.assertEqual(build_times.humanize_duration(45), "45 sec")

    def test_minutes(self):
        self.assertEqual(build_times.humanize_duration(60), "1 min")
        self.assertEqual(build_times.humanize_duration(150), "2 min")

    def test_hours_follow_the_developer_example(self):
        # Developer's example wording: "1 hour 45 min".
        self.assertEqual(build_times.humanize_duration(3600), "1 hour")
        self.assertEqual(build_times.humanize_duration(3600 + 45 * 60), "1 hour 45 min")
        self.assertEqual(build_times.humanize_duration(7200), "2 hours")
        self.assertEqual(build_times.humanize_duration(0), "0 sec")


class FormatEtaTextTest(unittest.TestCase):
    def test_empty_update_list(self):
        self.assertEqual(
            build_times.format_eta_text({}, []), "Next emerge update ETA: no updates available"
        )

    def test_nothing_recorded_yet(self):
        text = build_times.format_eta_text({}, ["app-misc/foo-1.0"])
        self.assertEqual(text, "Next emerge update ETA: no recorded build times yet")

    def test_partial_recording_shows_unknown_count(self):
        data = {"app-misc/foo": [100.0, 200.0]}
        text = build_times.format_eta_text(
            data, ["app-misc/foo-1.0", "dev-lang/bar-2.0"]
        )
        # foo average 150 → "2 min"; bar unrecorded → (+1 ...).
        self.assertEqual(text, "Next emerge update ETA: 2 min (+1 not recorded packages)")

    def test_all_recorded_has_no_suffix(self):
        data = {"app-misc/foo": [3600.0], "dev-lang/bar": [60.0]}
        text = build_times.format_eta_text(data, ["app-misc/foo-1.0", "dev-lang/bar-2.0"])
        self.assertEqual(text, "Next emerge update ETA: 1 hour 1 min")


class RealQlopAgainstFixtureTest(unittest.TestCase):
    """End-to-end check of the chosen qlop invocation against a SYNTHETIC
    emerge.log fixture — never the real /var/log/emerge.log (hard rule).
    Skipped when the qlop binary is not installed."""

    FIXTURE = """\
1699999000:  Started emerge on: Nov 29, 2025 10:00:00
1699999000:  *** emerge --sync
1699999000:  === sync
1699999060:  === Sync completed for gentoo
1699999100:  >>> emerge (1 of 2) app-misc/old-1.0 to /
1699999200:  ::: completed emerge (1 of 2) app-misc/old-1.0 to /
1699999300:  >>> emerge (1 of 1) dev-lang/ancient-0.1 to /
1699999360:  ::: completed emerge (1 of 1) dev-lang/ancient-0.1 to /
1699999400:  *** terminating.
1700000000:  Started emerge on: Nov 30, 2025 15:15:51
1700000000:  *** emerge --ask --update --deep --newuse @world
1700000000:  >>> emerge (1 of 3) app-misc/foo-1.0 to /
1700000100:  ::: completed emerge (1 of 3) app-misc/foo-1.0 to /
1700000100:  >>> emerge (2 of 3) dev-lang/bar-2.1-r1 to /
1700000400:  ::: completed emerge (2 of 3) dev-lang/bar-2.1-r1 to /
1700000400:  >>> emerge (3 of 3) sci-math/baz-0.5 to /
1700000460:  ::: completed emerge (3 of 3) sci-math/baz-0.5 to /
1700000500:  *** terminating.
"""

    @unittest.skipIf(shutil.which("qlop") is None, "qlop not installed")
    def test_qlop_last_action_against_synthetic_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "emerge.log"
            fixture.write_text(self.FIXTURE, encoding="utf-8")
            # The app's own invocation (sudo-free variant), pointed at the
            # synthetic fixture with -f.
            command = build_times.qlop_command(
                settings_with(sudo=False), is_root=True, last_action=True
            ) + ["-f", str(fixture)]
            proc = subprocess.run(command, capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            parsed = build_times.parse_qlop_output(proc.stdout)
            # -l selected ONLY the last emerge action: the two "old"/"ancient"
            # merges from the first action are absent.
            self.assertEqual(
                parsed,
                {"app-misc/foo": [100.0], "dev-lang/bar": [300.0], "sci-math/baz": [60.0]},
            )

    @unittest.skipIf(shutil.which("qlop") is None, "qlop not installed")
    def test_qlop_full_history_against_synthetic_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "emerge.log"
            fixture.write_text(self.FIXTURE, encoding="utf-8")
            command = build_times.qlop_command(
                settings_with(sudo=False), is_root=True, last_action=False
            ) + ["-f", str(fixture)]
            proc = subprocess.run(command, capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            parsed = build_times.parse_qlop_output(proc.stdout)
            # Full history: all five packages, keys without versions.
            self.assertEqual(
                parsed,
                {
                    "app-misc/old": [100.0],
                    "dev-lang/ancient": [60.0],
                    "app-misc/foo": [100.0],
                    "dev-lang/bar": [300.0],
                    "sci-math/baz": [60.0],
                },
            )


if __name__ == "__main__":
    unittest.main()