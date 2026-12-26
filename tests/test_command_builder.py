"""Pure-logic tests for command assembly (build step 4).

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v

No real emerge/sync/sudo commands are executed here — everything is asserted
as plain data, per the testing guardrails.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update.command_builder import (  # noqa: E402
    build_emerge_flags,
    check_updates_commands,
    sync_command,
    update_system_command,
)
from gentoo_update.settings import DEFAULTS  # noqa: E402


def settings_with(**overrides) -> dict:
    data = dict(DEFAULTS)
    data.update(overrides)
    return data


class TestEmergeFlags(unittest.TestCase):
    def test_defaults_match_avundn(self):
        # Developer-confirmed defaults: ask/verbose/update/deep/newuse ON.
        self.assertEqual(
            build_emerge_flags(settings_with()),
            ["--ask", "--verbose", "--update", "--deep", "--newuse"],
        )

    def test_all_flags_on_in_order(self):
        flags = build_emerge_flags(
            settings_with(quiet=True, changed_use=True, oneshot=True)
        )
        self.assertEqual(
            flags,
            [
                "--ask",
                "--verbose",
                "--quiet",
                "--update",
                "--deep",
                "--newuse",
                "--changed-use",
                "--oneshot",
            ],
        )

    def test_all_flags_off(self):
        flags = build_emerge_flags(
            settings_with(
                ask=False, verbose=False, quiet=False, update=False,
                deep=False, newuse=False, changed_use=False, oneshot=False,
            )
        )
        self.assertEqual(flags, [])

    def test_exclude_packages_never_affects_commands(self):
        # Developer decision 2026-12-26: --exclude persists but is NOT wired in.
        settings = settings_with(exclude_packages="firefox, gcc")
        for command in check_updates_commands(settings, is_root=False, eix_available=True)[0]:
            self.assertNotIn("--exclude", command)
            self.assertNotIn("firefox", command)
            self.assertNotIn("gcc", command)
        self.assertNotIn("firefox", update_system_command(settings, is_root=False))


class TestSyncCommand(unittest.TestCase):
    def test_emerge_sync_non_root_with_sudo(self):
        tokens, note = sync_command(
            settings_with(sudo=True), is_root=False, eix_available=True
        )
        self.assertEqual(tokens, ["sudo", "emerge", "--sync"])
        self.assertIsNone(note)

    def test_emerge_sync_non_root_without_sudo(self):
        tokens, note = sync_command(
            settings_with(sudo=False), is_root=False, eix_available=True
        )
        self.assertEqual(tokens, ["emerge", "--sync"])
        self.assertIsNone(note)

    def test_no_sudo_when_root_even_if_setting_on(self):
        for sudo in (True, False):
            tokens, _ = sync_command(
                settings_with(sudo=sudo), is_root=True, eix_available=True
            )
            self.assertEqual(tokens, ["emerge", "--sync"])

    def test_eix_sync_when_eix_available(self):
        tokens, note = sync_command(
            settings_with(sync_method="eix-sync"), is_root=False, eix_available=True
        )
        self.assertEqual(tokens, ["sudo", "eix-sync"])
        self.assertIsNone(note)

    def test_eix_sync_falls_back_when_eix_missing(self):
        tokens, note = sync_command(
            settings_with(sync_method="eix-sync"), is_root=False, eix_available=False
        )
        self.assertEqual(tokens, ["sudo", "emerge", "--sync"])
        self.assertIsNotNone(note)
        self.assertIn("eix", note)

    def test_unknown_sync_method_treated_as_emerge_sync(self):
        tokens, _ = sync_command(
            settings_with(sync_method="something-else"), is_root=True, eix_available=False
        )
        self.assertEqual(tokens, ["emerge", "--sync"])


class TestCheckUpdatesCommands(unittest.TestCase):
    def test_default_non_root(self):
        commands, note = check_updates_commands(
            settings_with(), is_root=False, eix_available=True
        )
        self.assertEqual(len(commands), 2)
        # Sync gets sudo (non-root + setting on); pretend never does.
        self.assertEqual(commands[0], ["sudo", "emerge", "--sync"])
        self.assertEqual(
            commands[1],
            ["emerge", "--ask", "--verbose", "--update", "--deep", "--newuse",
             "--pretend", "@world"],
        )
        self.assertIsNone(note)

    def test_default_root(self):
        commands, _ = check_updates_commands(
            settings_with(), is_root=True, eix_available=True
        )
        self.assertEqual(commands[0], ["emerge", "--sync"])
        self.assertEqual(
            commands[1],
            ["emerge", "--ask", "--verbose", "--update", "--deep", "--newuse",
             "--pretend", "@world"],
        )

    def test_eix_sync_selected_and_available(self):
        commands, note = check_updates_commands(
            settings_with(sync_method="eix-sync"), is_root=True, eix_available=True
        )
        self.assertEqual(commands[0], ["eix-sync"])
        self.assertIsNone(note)


class TestUpdateSystemCommand(unittest.TestCase):
    def test_default_non_root_with_sudo(self):
        self.assertEqual(
            update_system_command(settings_with(), is_root=False),
            "time sudo emerge --ask --verbose --update --deep --newuse @world",
        )

    def test_default_root(self):
        self.assertEqual(
            update_system_command(settings_with(), is_root=True),
            "time emerge --ask --verbose --update --deep --newuse @world",
        )

    def test_no_sudo_setting_non_root(self):
        self.assertEqual(
            update_system_command(settings_with(sudo=False), is_root=False),
            "time emerge --ask --verbose --update --deep --newuse @world",
        )

    def test_minimal_flags(self):
        settings = settings_with(
            ask=False, verbose=False, quiet=False, update=False,
            deep=False, newuse=False, changed_use=False, oneshot=False,
        )
        self.assertEqual(
            update_system_command(settings, is_root=True), "time emerge @world"
        )

    def test_never_contains_pretend(self):
        self.assertNotIn("--pretend", update_system_command(settings_with(), is_root=False))


if __name__ == "__main__":
    unittest.main()