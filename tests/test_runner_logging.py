"""Side-effect-free tests for the runner's error logging (build step 5).

The runner's subprocess.run is patched out, so no real emerge/sync/sudo command
is ever started; log files are written only inside temporary directories.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import contextlib
import os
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


class RunnerLoggingTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_cwd = os.getcwd()
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._old_cwd)
        self._tmp.cleanup()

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
        self.assertFalse(Path("logs").exists())

    def test_failure_writes_log_and_stops_at_first_failing_command(self):
        calls = self._run([1, 0], [["sudo", "emerge", "--sync"], ["emerge", "-x"]])
        # Stops at the first failing command — the second is never run.
        self.assertEqual(calls, [["sudo", "emerge", "--sync"]])
        logs = list(Path("logs").glob("errorlog*.log"))
        self.assertEqual(len(logs), 1)
        content = logs[0].read_text(encoding="utf-8")
        self.assertIn("exit code: 1", content)
        self.assertIn("command: sudo emerge --sync", content)
        self.assertIn("action: check updates", content)

    def test_same_day_second_failure_appends_suffix(self):
        self._run([3], [["emerge", "--sync"]])
        self._run([4], [["emerge", "--sync"]])
        names = sorted(p.name for p in Path("logs").glob("errorlog*.log"))
        self.assertEqual(len(names), 2)
        self.assertTrue(any(name.endswith("-1.log") for name in names))

    def test_unwritable_logs_dir_does_not_crash(self):
        # A regular file where logs/ should be: logging fails silently, the
        # runner still stops at the failing command without raising.
        Path("logs").write_text("blocker")
        calls = self._run([1], [["emerge", "--sync"]])
        self.assertEqual(calls, [["emerge", "--sync"]])


if __name__ == "__main__":
    unittest.main()