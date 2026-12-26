"""Side-effect-free tests for the runner's error logging (build step 5).

The runner's subprocess.run is patched out, so no real emerge/sync/sudo command
is ever started; log files are written only inside temporary directories. Since
round 4 LOGS_DIR is pinned to <program folder>/logs/, every test patches it to
a temp directory — nothing is ever written into the real project logs/ folder.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import contextlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import runner  # noqa: E402


class FakeApp:
    """Minimal stand-in for the Textual App used by runner._execute."""

    def __init__(self):
        self.settings = {}
        self.notes = []

    @contextlib.contextmanager
    def suspend(self):
        yield

    def notify(self, message, timeout=None):  # noqa: ARG002 - signature match
        self.notes.append(message)


class TestLogsDirPinned(unittest.TestCase):
    """Round 4: LOGS_DIR is pinned to the program folder, like SETTINGS_PATH."""

    def test_logs_dir_is_pinned_to_program_folder(self):
        # Independent of launch CWD — checked against the module-level value,
        # with no patching involved.
        project_root = Path(__file__).resolve().parent.parent
        self.assertEqual(runner.LOGS_DIR, project_root / "logs")


class RunnerLoggingTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        # Round 4: LOGS_DIR is pinned to the program folder; redirect it into a
        # temp directory so tests never touch the real logs/ folder.
        patcher = patch.object(runner, "LOGS_DIR", Path(self._tmp.name) / "logs")
        self.logs_dir = patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, returncodes, commands):
        """Run runner._execute with subprocess.run patched to the given codes."""
        app = FakeApp()
        calls = []

        def fake_run(command, *args, **kwargs):
            calls.append(command)
            code = returncodes[len(calls) - 1]

            class Result:
                pass

            result = Result()
            result.returncode = code
            return result

        with patch.object(runner.subprocess, "run", fake_run):
            runner._execute(app, commands, None, action="check updates")
        return calls

    def test_success_writes_no_log(self):
        self._run([0, 0], [["emerge", "--sync"], ["emerge", "--pretend", "@world"]])
        self.assertFalse(Path(self._tmp.name).joinpath("logs").exists())

    def test_failure_writes_log_and_stops_at_first_failing_command(self):
        calls = self._run([1, 0], [["sudo", "emerge", "--sync"], ["emerge", "-x"]])
        # Stops at the first failing command — the second is never run.
        self.assertEqual(calls, [["sudo", "emerge", "--sync"]])
        logs = list(self.logs_dir.glob("errorlog*.log"))
        self.assertEqual(len(logs), 1)
        content = logs[0].read_text(encoding="utf-8")
        self.assertIn("exit code: 1", content)
        self.assertIn("command: sudo emerge --sync", content)
        self.assertIn("action: check updates", content)

    def test_same_day_second_failure_appends_suffix(self):
        self._run([3], [["emerge", "--sync"]])
        self._run([4], [["emerge", "--sync"]])
        names = sorted(p.name for p in self.logs_dir.glob("errorlog*.log"))
        self.assertEqual(len(names), 2)
        self.assertTrue(any(name.endswith("-1.log") for name in names))

    def test_unwritable_logs_dir_does_not_crash(self):
        # A regular file where logs/ should be: logging fails silently, the
        # runner still stops at the failing command without raising.
        self.logs_dir.write_text("blocker")
        calls = self._run([1], [["emerge", "--sync"]])
        self.assertEqual(calls, [["emerge", "--sync"]])

    def test_execute_returns_log_path_on_failure_none_on_success(self):
        # Round 4: the finish prompt mentions the error-log path on failure.
        app = FakeApp()

        class Result:
            returncode = 1

        with patch.object(runner.subprocess, "run", lambda *a, **k: Result()):
            written = runner._execute(app, [["emerge", "--sync"]], None, action="check updates")
        self.assertIsNotNone(written)
        self.assertEqual(written.parent, self.logs_dir)

        app_ok = FakeApp()

        class OkResult:
            returncode = 0

        with patch.object(runner.subprocess, "run", lambda *a, **k: OkResult()):
            written = runner._execute(app_ok, [["emerge", "--sync"]], None, action="check updates")
        self.assertIsNone(written)


if __name__ == "__main__":
    unittest.main()
