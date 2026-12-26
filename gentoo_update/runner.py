"""Suspend/resume command execution (build step 4).

Per SPEC.md ("Display approach"): the Textual app is suspended so each command
runs directly on the real terminal — emerge -a confirmations, sudo password
prompts and colors all behave exactly like a normal command line. When the
commands finish, the TUI resumes.

The commands themselves are assembled by gentoo_update.command_builder (pure
logic); this module only decides how they are executed.
"""

import os
import shutil
import subprocess

from textual.app import App

from gentoo_update.command_builder import check_updates_commands, update_system_command


def is_root() -> bool:
    """True when the process has euid 0 (POSIX). No sudo anywhere then."""
    return hasattr(os, "geteuid") and os.geteuid() == 0


def _eix_available() -> bool:
    return shutil.which("eix") is not None


def _execute(app: App, commands: list[list[str] | str], note: str | None) -> None:
    """Suspend the TUI and run each command on the real terminal, in order.

    Each command is either a token list (run directly, no shell) or a string
    (run via /bin/sh — used for the ``time``-wrapped update command). Stops at
    the first failing command; error logging to ./logs/ comes in build step 5.
    """
    with app.suspend():
        for command in commands:
            if isinstance(command, str):
                returncode = subprocess.run(command, shell=True).returncode
            else:
                returncode = subprocess.run(command).returncode
            if returncode != 0:
                break
    if note:
        app.notify(note, timeout=8)


def run_check_updates(app: App) -> None:
    """Menu item 1: configured sync command, then the pretend @world check."""
    commands, note = check_updates_commands(
        app.settings, is_root=is_root(), eix_available=_eix_available()
    )
    _execute(app, commands, note)


def run_update_system(app: App) -> None:
    """Menu item 2: the assembled emerge command without --pretend, in `time`."""
    command = update_system_command(app.settings, is_root=is_root())
    _execute(app, [command], None)