"""Pure command assembly from settings (build step 4).

No Textual imports and no side effects here — everything is plain data, so the
assembled commands can be unit-tested without executing anything. Execution
(suspend/resume on the real terminal) lives in gentoo_update.runner.

Per SPEC.md:
- The emerge command is assembled at runtime from the settings checkboxes.
- ``--exclude`` is wired in (round 6): when the exclude box is non-empty its
  atoms are appended to BOTH assembled emerge commands, as ONE joined
  space-separated argument (see build_exclude_tokens for the source evidence).
- sudo is prepended to the sync command and to the update-system emerge only
  when running as non-root AND the sudo setting is enabled; never to the
  pretend check. When euid == 0 there is no sudo anywhere.
"""

import shlex

# SPEC.md flag mapping, in settings-screen row order so assembled commands are
# stable and readable. Round 6: "oneshot" removed from the schema entirely —
# a stale oneshot key in settings.json is simply not a known key any more
# (same pattern as sync_method, round 5).
FLAG_MAP = [
    ("ask", "--ask"),
    ("verbose", "--verbose"),
    ("quiet", "--quiet"),
    ("update", "--update"),
    ("deep", "--deep"),
    ("newuse", "--newuse"),
    ("changed_use", "--changed-use"),
]


def build_emerge_flags(settings: dict) -> list[str]:
    """Map enabled boolean settings to emerge flags, in FLAG_MAP order."""
    return [flag for key, flag in FLAG_MAP if settings.get(key)]


def split_exclude_atoms(settings: dict) -> list[str]:
    """Split the exclude box value into individual atoms.

    Comma-separated input, whitespace-trimmed, empties dropped (round 6).
    """
    raw = str(settings.get("exclude_packages") or "")
    return [atom for atom in (part.strip() for part in raw.split(",")) if atom]


def build_exclude_tokens(settings: dict) -> list[str]:
    """The ``--exclude`` token pair to append to an emerge command, or [].

    TOKEN FORMAT: the atoms go into ONE joined space-separated argument
    (``"--exclude"``, ``"firefox gcc"``), NOT as separate argv tokens.

    Source evidence (portage 3.0.83, read-only inspection):
    - ``_emerge/main.py`` parses the command line with argparse; ``--exclude``
      is registered with ``action="append"`` and no ``nargs``, so argparse
      consumes exactly ONE token per occurrence. A separate-tokens invocation
      ``emerge --exclude firefox gcc`` would therefore bind only "firefox" to
      the flag and silently treat "gcc" as a positional atom to merge — the
      asymmetric failure mode warned about in round 6.
    - ``_emerge/depgraph.py`` then does
      ``" ".join(str(a) for a in myopts.get("--exclude", [])).split()`` —
      so a single joined argument is split back into the individual atoms and
      behaves exactly as the man page documents ("a space separated list").

    The joined form therefore works unambiguously, while the separate-tokens
    form is silently wrong for everything after the first atom.
    """
    atoms = split_exclude_atoms(settings)
    if not atoms:
        return []
    return ["--exclude", " ".join(atoms)]


def _sudo_prefix(settings: dict, is_root: bool) -> list[str]:
    """["sudo"] only when running as non-root AND the sudo setting is on."""
    if not is_root and settings.get("sudo"):
        return ["sudo"]
    return []


def sync_command(
    settings: dict, *, is_root: bool, eix_available: bool
) -> list[str]:
    """Return the command tokens for the repository sync.

    Round 5 (developer decision 2026-12-26): no user setting — auto-detection
    at runtime. If the ``eix-sync`` binary is on PATH (the ``eix_available``
    flag, detected per action by the runner), use it; otherwise fall back to
    ``emerge --sync`` silently. sudo is prepended per the sudo rules above.
    """
    prefix = _sudo_prefix(settings, is_root)
    if eix_available:
        return [*prefix, "eix-sync"]
    return [*prefix, "emerge", "--sync"]


def check_updates_commands(
    settings: dict, *, is_root: bool, eix_available: bool
) -> list[list[str]]:
    """Commands for the "Check updates" action, in execution order.

    1. the auto-detected sync command (sudo per the sudo rules), then
    2. ``emerge <assembled flags> --pretend @world`` — never with sudo: a
       pretend check needs no root privileges (SPEC.md).

    Round 6: when the exclude box is non-empty, its atoms are appended to the
    pretend command as a single joined ``--exclude`` argument (after @world,
    matching the SPEC's example ordering).
    """
    sync = sync_command(settings, is_root=is_root, eix_available=eix_available)
    pretend = [
        "emerge",
        *build_emerge_flags(settings),
        "--pretend",
        "@world",
        *build_exclude_tokens(settings),
    ]
    return [sync, pretend]


def update_system_command(settings: dict, *, is_root: bool) -> str:
    """Shell command string for the "Update system" action.

    The assembled emerge command without ``--pretend``, wrapped in the shell's
    ``time`` keyword so the length of the update can be viewed afterwards
    (SPEC.md). sudo prepended per the sudo rules.

    Returned as a single shell string because ``time`` is a shell builtin/
    keyword, not an executable on a default Gentoo system; it is run via
    /bin/sh (bash on Gentoo), which provides the keyword.

    Round 6: when the exclude box is non-empty, its atoms are appended as a
    single joined ``--exclude`` argument (after @world). shlex.quote keeps
    the joined value as one shell word.
    """
    tokens = [
        *_sudo_prefix(settings, is_root),
        "emerge",
        *build_emerge_flags(settings),
        "@world",
        *build_exclude_tokens(settings),
    ]
    return f"time {' '.join(shlex.quote(token) for token in tokens)}"


def format_command(command: list[str] | str) -> str:
    """Human-readable, shell-copyable form of an assembled command.

    Token lists are quoted with shlex.join (same representation the error log
    uses); shell strings (the ``time``-wrapped update command) are as-is.
    Used by the live preview lines so they show exactly what will run.
    """
    if isinstance(command, str):
        return command
    return shlex.join(command)


def build_preview_lines(
    settings: dict, *, is_root: bool, eix_available: bool
) -> list[str]:
    """The live preview lines shown below the menu / settings list.

    Round 6: computed from the very same command_builder functions used for
    real execution (check_updates_commands / update_system_command) — single
    source of truth, reflecting runtime facts (sudo only when non-root +
    setting enabled; eix detection for the sync line). The "Check updates"
    line shows the FULL truth: sync command && pretend emerge command.
    """
    sync, pretend = check_updates_commands(
        settings, is_root=is_root, eix_available=eix_available
    )
    update = update_system_command(settings, is_root=is_root)
    return [
        f"Check updates : {format_command(sync)} && {format_command(pretend)}",
        f"Update system: {update}",
    ]