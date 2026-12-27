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
    format_command,
    shorten_flag_tokens,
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


class TestShortFlagDisplay(unittest.TestCase):
    """Round 7: DISPLAY-ONLY short flag forms in the preview lines.

    The boolean flags cluster into one grouped short token in FLAG_MAP order;
    changed-use has no short option and keeps its long form. Real execution
    tokens (build_emerge_flags and friends) must NOT change.
    """

    def test_defaults_cluster_to_avudn(self):
        self.assertEqual(
            shorten_flag_tokens(["emerge", "--ask", "--verbose", "--update",
                                "--deep", "--newuse", "--pretend", "@world"]),
            ["emerge", "-avuDN", "--pretend", "@world"],
        )

    def test_all_flags_on_follows_flag_map_order(self):
        # FLAG_MAP order: ask, verbose, quiet, update, deep, newuse.
        self.assertEqual(
            shorten_flag_tokens(["--ask", "--verbose", "--quiet", "--update",
                                "--deep", "--newuse"]),
            ["-avquDN"],
        )

    def test_changed_use_keeps_its_long_form(self):
        # No short option exists for --changed-use in emerge (SPEC/FLAG_MAP).
        self.assertEqual(
            shorten_flag_tokens(["emerge", "--ask", "--changed-use", "@world"]),
            ["emerge", "-a", "--changed-use", "@world"],
        )

    def test_no_flags_no_cluster_token(self):
        self.assertEqual(
            shorten_flag_tokens(["emerge", "--pretend", "@world"]),
            ["emerge", "--pretend", "@world"],
        )

    def test_non_flag_tokens_pass_through_unchanged(self):
        tokens = ["time", "sudo", "emerge", "--sync", "--pretend",
                  "@world", "--exclude", "firefox gcc", "eix-sync"]
        self.assertEqual(shorten_flag_tokens(tokens), tokens)

    def test_format_command_short_for_token_list_and_shell_string(self):
        tokens = ["emerge", "--ask", "--update", "@world"]
        self.assertEqual(format_command(tokens), "emerge --ask --update @world")
        self.assertEqual(format_command(tokens, short=True), "emerge -au @world")
        shell = "time sudo emerge --ask --update --deep --newuse @world"
        self.assertEqual(format_command(shell), shell)
        self.assertEqual(
            format_command(shell, short=True),
            "time sudo emerge -auDN @world",
        )

    def test_execution_tokens_stay_long_form(self):
        # The shortening is display-only: the real builders keep producing the
        # current unambiguous long-form tokens.
        settings = settings_with(quiet=True, changed_use=True)
        self.assertEqual(
            build_emerge_flags(settings),
            ["--ask", "--verbose", "--quiet", "--update",
             "--deep", "--newuse", "--changed-use"],
        )
        commands = check_updates_commands(settings, is_root=True, eix_available=True)
        self.assertEqual(
            commands[1],
            ["emerge", "--ask", "--verbose", "--quiet", "--update",
             "--deep", "--newuse", "--changed-use", "--pretend", "@world"],
        )


class TestPreviewLines(unittest.TestCase):
    """Round 6/7: live preview lines — single source of truth, short display."""

    def test_preview_reflects_runtime_facts(self):
        settings = settings_with()
        lines = build_preview_lines(settings, is_root=True, eix_available=True)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("Check updates : "))
        self.assertTrue(lines[1].startswith("Update system: "))
        # Root + eix detected: no sudo anywhere; full truth for check-updates
        # is the sync command AND the pretend emerge command. Round 7: the
        # emerge flags display in clustered SHORT form.
        self.assertEqual(
            lines[0],
            "Check updates : eix-sync && emerge -avuDN --pretend @world",
        )
        # Round 9: the displayed update line has NO 'time' wrapper ...
        self.assertEqual(
            lines[1],
            "Update system: emerge -avuDN @world",
        )

    def test_preview_strips_time_but_execution_keeps_it(self):
        # Round 9: display-only strip of the leading 'time ' — the real
        # executed string (what the runner gets) keeps the wrapper.
        settings = settings_with()
        lines = build_preview_lines(settings, is_root=True, eix_available=True)
        self.assertFalse(lines[1].startswith("Update system: time "))
        self.assertNotIn("time ", lines[1])
        self.assertTrue(update_system_command(settings, is_root=True).startswith("time "))
        # Also with sudo: display drops 'time', execution keeps 'time sudo'.
        lines = build_preview_lines(settings_with(sudo=True), is_root=False, eix_available=True)
        self.assertEqual(lines[1], "Update system: sudo emerge -avuDN @world")
        self.assertEqual(
            update_system_command(settings_with(sudo=True), is_root=False),
            "time sudo emerge --ask --verbose --update --deep --newuse @world",
        )

    def test_preview_shows_sudo_only_when_non_root_and_enabled(self):
        settings = settings_with(sudo=True)
        lines = build_preview_lines(settings, is_root=False, eix_available=False)
        self.assertIn("sudo emerge --sync", lines[0])
        # Round 9: no 'time' wrapper in the display; sudo still shown.
        self.assertEqual(lines[1], "Update system: sudo emerge -avuDN @world")
        lines = build_preview_lines(settings_with(sudo=False), is_root=False, eix_available=False)
        self.assertNotIn("sudo", lines[0])

    def test_preview_shows_exclude_exactly_as_executed(self):
        settings = settings_with(exclude_packages="firefox, gcc")
        lines = build_preview_lines(settings, is_root=True, eix_available=False)
        # The joined --exclude argument survives shlex quoting as one word;
        # --exclude itself keeps its long form (not a clustered boolean).
        self.assertIn("emerge -avuDN --pretend @world --exclude 'firefox gcc'", lines[0])
        self.assertIn("emerge -avuDN @world --exclude 'firefox gcc'", lines[1])
        self.assertNotIn("time ", lines[1])

    def test_preview_changed_use_display(self):
        # changed-use has no short option: it stays long, as its own token.
        settings = settings_with(changed_use=True)
        lines = build_preview_lines(settings, is_root=True, eix_available=True)
        self.assertIn("emerge -avuDN --changed-use --pretend @world", lines[0])
        self.assertEqual(lines[1], "Update system: emerge -avuDN --changed-use @world")


if __name__ == "__main__":
    unittest.main()