"""Pure-logic + temp-dir tests for error logging (build step 5).

Nothing here spawns a real command; log files are written only inside
temporary directories. Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import datetime
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update.error_log import (  # noqa: E402
    command_repr,
    resolve_error_log_path,
    write_error_log,
)


def when() -> datetime.datetime:
    return datetime.datetime(2026, 12, 26, 14, 32, 5, tzinfo=datetime.timezone.utc)


class TestResolveErrorLogPath(unittest.TestCase):
    def test_first_file_of_the_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = resolve_error_log_path(Path(tmp), when())
            self.assertEqual(path.name, "errorlog26122026.log")
            self.assertFalse(path.exists())  # not created yet

    def test_suffixes_for_same_day_repeats(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "errorlog26122026.log").write_text("x")
            self.assertEqual(
                resolve_error_log_path(directory, when()).name,
                "errorlog26122026-1.log",
            )
            (directory / "errorlog26122026-1.log").write_text("x")
            self.assertEqual(
                resolve_error_log_path(directory, when()).name,
                "errorlog26122026-2.log",
            )

    def test_different_day_starts_fresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "errorlog26122026.log").write_text("x")
            other = datetime.datetime(2027, 1, 2, tzinfo=datetime.timezone.utc)
            self.assertEqual(resolve_error_log_path(directory, other).name, "errorlog02012027.log")


class TestCommandRepr(unittest.TestCase):
    def test_token_list_is_shell_quotable(self):
        self.assertEqual(command_repr(["sudo", "emerge", "--sync"]), "sudo emerge --sync")

    def test_shell_string_logged_as_is(self):
        text = "time sudo emerge --ask @world"
        self.assertEqual(command_repr(text), text)


class TestWriteErrorLog(unittest.TestCase):
    def test_writes_entry_with_timestamp_action_command_exit_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "logs"  # does not exist yet
            path = write_error_log(
                directory,
                when=when(),
                action="check updates",
                command=["sudo", "emerge", "--sync"],
                exit_code=1,
            )
            self.assertIsNotNone(path)
            content = path.read_text(encoding="utf-8")
            self.assertIn("2026-12-26T14:32:05+00:00", content)
            self.assertIn("action: check updates", content)
            self.assertIn("exit code: 1", content)
            self.assertIn("command: sudo emerge --sync", content)

    def test_second_failure_same_day_gets_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "logs"
            first = write_error_log(directory, when=when(), action="a", command=["x"], exit_code=1)
            second = write_error_log(directory, when=when(), action="a", command=["x"], exit_code=2)
            self.assertEqual(first.name, "errorlog26122026.log")
            self.assertEqual(second.name, "errorlog26122026-1.log")

    def test_unwritable_directory_returns_none_without_raising(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "logs"
            blocker.write_text("not a directory")  # mkdir will fail with OSError
            result = write_error_log(blocker, when=when(), action="a", command=["x"], exit_code=1)
            self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()