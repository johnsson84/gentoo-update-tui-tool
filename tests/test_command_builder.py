"""Pure-logic tests for command assembly (build step 4 + round 6).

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
    build_preview_lines,
    build_exclude_tokens,
    check_updates_commands,
    split_exclude_atoms,
    sync_command,
    update_system_command,
)
from gentoo_update.settings import DEFAULTS  # noqa: E402


def settings_with(**overrides) -> dict:
    data = dict(DEFAULTS)
    data.update(overrides)
    return data


class TestSchemaRemovals(unittest.TestCase):
    """Round 6: the oneshot setting is gone entirely (like sync_method in r5)."""

    def test_defaults_have_no_oneshot(self):
        self.assertNotIn("oneshot", DEFAULTS)

    def test_stale_oneshot_key_never_produces_a_flag(self):
        # A stale settings dict still carrying the removed key must not
        # influence command assembly — the key is simply unknown now.
        settings = settings_with(oneshot=True)
        self.assertEqual(
            build_emerge_flags(settings),
            ["--ask", "--verbose", "--update", "--deep", "--newuse"],
        )
        commands = check_updates_commands(settings, is_root=True, eix_available=False)
        for command in commands:
            self.assertNotIn("--oneshot", command)
        self.assertNotIn("--oneshot", update_system_command(settings, is_root=True))


class TestEmergeFlags(unittest.TestCase):
    def test_defaults_match_avudn(self):
        # Developer-confirmed defaults: ask/verbose/update/deep/newuse ON.
        self.assertEqual(
            build_emerge_flags(settings_with()),
            ["--ask", "--verbose", "--update", "--deep", "--newuse"],
        )

    def test_all_flags_on_in_order(self):
        flags = build_emerge_flags(
            settings_with(quiet=True, changed_use=True)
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
            ],
        )

    def test_all_flags_off(self):
        flags = build_emerge_flags(
            settings_with(
                ask=False, verbose=False, quiet=False, update=False,
                deep=False, newuse=False, changed_use=False,
            )
        )
        self.assertEqual(flags, [])


class TestExcludeWiring(unittest.TestCase):
    """Round 6: --exclude is wired into both assembled emerge commands."""

    def test_split_trims_and_drops_empties(self):
        self.assertEqual(
            split_exclude_atoms(settings_with(exclude_packages="firefox, gcc, ,sys-kernel/linux")),
            ["firefox", "gcc", "sys-kernel/linux"],
        )
        self.assertEqual(split_exclude_atoms(settings_with(exclude_packages="")), [])
        self.assertEqual(split_exclude_atoms(settings_with(exclude_packages=" , ,, ")), [])

    def test_token_shape_flag_and_one_joined_argument(self):
        # EXACT token shape (round 6, source-verified against portage's
        # argparse-based option parsing): TWO tokens — the flag, and ONE
        # joined space-separated value. Separate argv tokens would silently
        # turn every atom after the first into a positional atom.
        self.assertEqual(
            build_exclude_tokens(settings_with(exclude_packages="firefox, gcc")),
            ["--exclude", "firefox gcc"],
        )
        self.assertEqual(build_exclude_tokens(settings_with(exclude_packages="")), [])

    def test_exclude_appended_to_both_pretend_and_update(self):
        settings = settings_with(exclude_packages="firefox, gcc")
        commands = check_updates_commands(
            settings, is_root=True, eix_available=False
        )
        self.assertEqual(
            commands[1],
            ["emerge", "--ask", "--verbose", "--update", "--deep", "--newuse",
             "--pretend", "@world", "--exclude", "firefox gcc"],
        )
        self.assertEqual(
            update_system_command(settings, is_root=True),
            "time emerge --ask --verbose --update --deep --newuse @world "
            "--exclude 'firefox gcc'",
        )

    def test_empty_exclude_box_changes_nothing(self):
        settings = settings_with(exclude_packages="")
        commands = check_updates_commands(
            settings, is_root=True, eix_available=False
        )
        self.assertEqual(
            commands[1],
            ["emerge", "--ask", "--verbose", "--update", "--deep", "--newuse",
             "--pretend", "@world"],
        )
        self.assertEqual(
            update_system_command(settings, is_root=True),
            "time emerge --ask --verbose --update --deep --newuse @world",
        )


class TestSyncCommand(unittest.TestCase):
    """Round 5: the sync command is auto-detected at runtime — no setting."""

    def test_eix_sync_when_detected_non_root_with_sudo(self):
        tokens = sync_command(
            settings_with(sudo=True), is_root=False, eix_available=True
        )
        self.assertEqual(tokens, ["sudo", "eix-sync"])

    def test_emerge_sync_when_not_detected(self):
        # sudo still follows the usual rules: non-root + setting on → prepended.
        tokens = sync_command(
            settings_with(sudo=True), is_root=False, eix_available=False
        )
        self.assertEqual(tokens, ["sudo", "emerge", "--sync"])
        tokens = sync_command(
            settings_with(sudo=False), is_root=False, eix_available=False
        )
        self.assertEqual(tokens, ["emerge", "--sync"])

    def test_no_sudo_when_root_even_if_setting_on(self):
        for sudo in (True, False):
            tokens = sync_command(
                settings_with(sudo=sudo), is_root=True, eix_available=True
            )
            self.assertEqual(tokens, ["eix-sync"])
            tokens = sync_command(
                settings_with(sudo=sudo), is_root=True, eix_available=False
            )
            self.assertEqual(tokens, ["emerge", "--sync"])

    def test_stale_sync_method_key_is_ignored(self):
        # Round 5: a stale settings dict still carrying the removed key must
        # not influence command assembly — detection is via eix_available only.
        tokens = sync_command(
            settings_with(sync_method="eix-sync"), is_root=True, eix_available=False
        )
        self.assertEqual(tokens, ["emerge", "--sync"])
        tokens = sync_command(
            settings_with(sync_method="emerge --sync"), is_root=True, eix_available=True
        )
        self.assertEqual(tokens, ["eix-sync"])


class TestCheckUpdatesCommands(unittest.TestCase):
    def test_default_non_root(self):
        commands = check_updates_commands(
            settings_with(), is_root=False, eix_available=True
        )
        self.assertEqual(len(commands), 2)
        # Sync gets sudo (non-root + setting on); pretend never does.
        self.assertEqual(commands[0], ["sudo", "eix-sync"])
        self.assertEqual(
            commands[1],
            ["emerge", "--ask", "--verbose", "--update", "--deep", "--newuse",
             "--pretend", "@world"],
        )

    def test_default_root(self):
        commands = check_updates_commands(
            settings_with(), is_root=True, eix_available=True
        )
        self.assertEqual(commands[0], ["eix-sync"])
        self.assertEqual(
            commands[1],
            ["emerge", "--ask", "--verbose", "--update", "--deep", "--newuse",
             "--pretend", "@world"],
        )

    def test_eix_not_detected_falls_back_to_emerge_sync(self):
        commands = check_updates_commands(
            settings_with(), is_root=True, eix_available=False
        )
        self.assertEqual(commands[0], ["emerge", "--sync"])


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
            deep=False, newuse=False, changed_use=False,
        )
        self.assertEqual(
            update_system_command(settings, is_root=True), "time emerge @world"
        )

    def test_never_contains_pretend(self):
        self.assertNotIn("--pretend", update_system_command(settings_with(), is_root=False))


class TestPreviewLines(unittest.TestCase):
    """Round 6: live preview lines — single source of truth (the real builders)."""

    def test_preview_reflects_runtime_facts(self):
        settings = settings_with()
        lines = build_preview_lines(settings, is_root=True, eix_available=True)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("Check updates : "))
        self.assertTrue(lines[1].startswith("Update system: "))
        # Root + eix detected: no sudo anywhere; full truth for check-updates
        # is the sync command AND the pretend emerge command.
        self.assertEqual(
            lines[0],
            "Check updates : eix-sync && emerge --ask --verbose --update "
            "--deep --newuse --pretend @world",
        )
        self.assertEqual(
            lines[1],
            "Update system: time emerge --ask --verbose --update --deep --newuse @world",
        )

    def test_preview_shows_sudo_only_when_non_root_and_enabled(self):
        settings = settings_with(sudo=True)
        lines = build_preview_lines(settings, is_root=False, eix_available=False)
        self.assertIn("sudo emerge --sync", lines[0])
        self.assertIn("time sudo emerge", lines[1])
        lines = build_preview_lines(settings_with(sudo=False), is_root=False, eix_available=False)
        self.assertNotIn("sudo", lines[0])

    def test_preview_shows_exclude_exactly_as_executed(self):
        settings = settings_with(exclude_packages="firefox, gcc")
        lines = build_preview_lines(settings, is_root=True, eix_available=False)
        # The joined --exclude argument survives shlex quoting as one word.
        self.assertIn("--exclude 'firefox gcc'", lines[0])
        self.assertIn("--exclude 'firefox gcc'", lines[1])


if __name__ == "__main__":
    unittest.main()