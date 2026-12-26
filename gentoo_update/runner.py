"""Suspend/resume command execution (build step 4) with error logging and the
finish flow (build steps 5-6).

Per SPEC.md ("Display approach"): the Textual app is suspended so each command
runs directly on the real terminal — emerge -a confirmations, sudo password
prompts and colors all behave exactly like a normal command line. When the
commands finish, the TUI resumes.

The commands themselves are assembled by gentoo_update.command_builder (pure
logic); this module only decides how they are executed. On a non-zero exit it
writes an error log via gentoo_update.error_log (step 5), and afterwards shows
the back-to-menu/exit question via gentoo_update.finish_screen (step 6).
"""

import datetime
import os
import shutil
import subprocess
import time
from pathlib import Path

from textual.app import App

from gentoo_update.command_builder import check_updates_commands, update_system_command
from gentoo_update.error_log import write_error_log
from gentoo_update.finish_screen import FinishScreen

# SPEC.md: error logs live in ./logs/ (relative to the working directory).
LOGS_DIR = Path("logs")


def is_root() -> bool:
    """True when the process has euid 0 (POSIX). No sudo anywhere then."""
    return hasattr(os, "geteuid") and os.geteuid() == 0


def _eix_available() -> bool:
    return shutil.which("eix") is not None


def _execute(app: App, commands: list[list[str] | str], note: str | None, action: str) -> None:
    """Suspend the TUI and run each command on the real terminal, in order.

    Each command is either a token list (run directly, no shell) or a string
    (run via /bin/sh — used for the ``time``-wrapped update command). Stops at
    the first failing command; every failure is logged to ./logs/ (step 5).
    """
    with app.suspend():
        for command in commands:
            if isinstance(command, str):
                returncode = subprocess.run(command, shell=True).returncode
            else:
                returncode = subprocess.run(command).returncode
            if returncode != 0:
                write_error_log(
                    LOGS_DIR,
                    when=datetime.datetime.now().astimezone(),
                    action=action,
                    command=command,
                    exit_code=returncode,
                )
                break
    if note:
        app.notify(note, timeout=8)


def run_check_updates(app: App) -> None:
    """Menu item 1: configured sync command, then the pretend @world check."""
    commands, note = check_updates_commands(
        app.settings, is_root=is_root(), eix_available=_eix_available()
    )
    _execute(app, commands, note, action="check updates")
    # Step 6 finish flow: ask back-to-menu or exit. No time summary here —
    # not needed for check-updates (developer decision round 3).
    app.push_screen(FinishScreen("Check updates finished."))


def run_update_system(app: App) -> None:
    """Menu item 2: the assembled emerge command without --pretend, in `time`."""
    command = update_system_command(app.settings, is_root=is_root())
    start = time.monotonic()
    _execute(app, [command], None, action="update system")
    duration = time.monotonic() - start
    # Step 6 finish flow: the elapsed time must be visible before returning to
    # the main menu (round-3 decision). The shell's own `time` output scrolled
    # by during execution and is covered by the resume redraw, so the app
    # measures wall-clock time itself and shows it on the finish screen.
    app.push_screen(FinishScreen("Update system finished.", duration_seconds=duration))