"""Pure command assembly from settings (build step 4).

No Textual imports and no side effects here — everything is plain data, so the
assembled commands can be unit-tested without executing anything. Execution
(suspend/resume on the real terminal) lives in gentoo_update.runner.

Per SPEC.md:
- The emerge command is assembled at runtime from the settings checkboxes.
- ``--exclude`` is NOT wired in yet (developer decision 2026-12-26): the
  settings field persists its value, but it must not affect commands until a
  later feature request activates it.
- sudo is prepended to the sync command and to the update-system emerge only
  when running as non-root AND the sudo setting is enabled; never to the
  pretend check. When euid == 0 there is no sudo anywhere.
"""

import shlex

# SPEC.md flag mapping, in settings-screen row order so assembled commands are
# stable and readable.
FLAG_MAP = [
    ("ask", "--ask"),
    ("verbose", "--verbose"),
    ("quiet", "--quiet"),
    ("update", "--update"),
    ("deep", "--deep"),
    ("newuse", "--newuse"),
    ("changed_use", "--changed-use"),
    ("oneshot", "--oneshot"),
]

# Deliberately absent: --exclude (developer decision 2026-12-26 — the field
# persists but must not affect commands until the developer asks for it).


def build_emerge_flags(settings: dict) -> list[str]:
    """Map enabled boolean settings to emerge flags, in FLAG_MAP order."""
    return [flag for key, flag in FLAG_MAP if settings.get(key)]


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
    """
    sync = sync_command(settings, is_root=is_root, eix_available=eix_available)
    pretend = ["emerge", *build_emerge_flags(settings), "--pretend", "@world"]
    return [sync, pretend]


def update_system_command(settings: dict, *, is_root: bool) -> str:
    """Shell command string for the "Update system" action.

    The assembled emerge command without ``--pretend``, wrapped in the shell's
    ``time`` keyword so the length of the update can be viewed afterwards
    (SPEC.md). sudo prepended per the sudo rules.

    Returned as a single shell string because ``time`` is a shell builtin/
    keyword, not an executable on a default Gentoo system; it is run via
    /bin/sh (bash on Gentoo), which provides the keyword.
    """
    tokens = [
        *_sudo_prefix(settings, is_root),
        "emerge",
        *build_emerge_flags(settings),
        "@world",
    ]
    return f"time {' '.join(shlex.quote(token) for token in tokens)}"