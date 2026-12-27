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
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from textual.app import App

from gentoo_update.command_builder import check_updates_commands, update_system_command
from gentoo_update.error_log import write_error_log
from gentoo_update.finish_screen import FinishScreen
from gentoo_update.update_summary import format_summary, parse_pretend_output

# SPEC.md round 4: runtime files belong inside the program folder, so the
# error-log directory is pinned to <program folder>/logs/ regardless of the
# launch CWD — same approach as SETTINGS_PATH in settings.py.
LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"


def is_root() -> bool:
    """True when the process has euid 0 (POSIX). No sudo anywhere then."""
    return hasattr(os, "geteuid") and os.geteuid() == 0


def eix_sync_available() -> bool:
    """Round 5: check for the ``eix-sync`` binary itself, not merely ``eix``
    — detect what is actually run. Per action, at runtime.

    Public because the live preview lines (round 6) must reflect the same
    runtime fact as the real execution."""
    return shutil.which("eix-sync") is not None


def _tee_shell_command(command: list[str] | str, capture_path: Path) -> str:
    """Wrap a command so its combined output is teed to ``capture_path``.

    Round 6: only the pretend step is tee-captured (it never prompts and never
    gets sudo, so piping is safe; the sync step stays fully native). The real
    command's exit code is preserved via ``${PIPESTATUS[0]}`` — which requires
    bash; /bin/sh on Gentoo is bash, the same assumption the ``time`` keyword
    already relies on (see command_builder.update_system_command).
    """
    base = shlex.join(command) if isinstance(command, list) else command
    return (
        f"{base} 2>&1 | tee {shlex.quote(str(capture_path))}; "
        "exit ${PIPESTATUS[0]}"
    )


def _execute(
    app: App,
    commands: list[list[str] | str],
    action: str,
    *,
    capture_index: int | None = None,
    capture_path: Path | None = None,
) -> Path | None:
    """Suspend the TUI and run each command on the real terminal, in order.

    Each command is either a token list (run directly, no shell) or a string
    (run via /bin/sh — used for the ``time``-wrapped update command). Stops at
    the first failing command; every failure is logged to LOGS_DIR (step 5).

    Round 6: ``capture_index``/``capture_path`` tee-capture the combined output
    of the command at that index to a file (live display AND capture) while
    preserving its exit code — used for the pretend step only.

    Returns the path of the error log written on failure (None when everything
    succeeded or logging itself failed) so callers can mention it in the finish
    prompt (round-4 decision).
    """
    error_log_path: Path | None = None
    with app.suspend():
        for index, command in enumerate(commands):
            logged = command
            if (
                capture_index is not None
                and index == capture_index
                and capture_path is not None
            ):
                logged = _tee_shell_command(command, capture_path)
            if isinstance(logged, str):
                returncode = subprocess.run(logged, shell=True).returncode
            else:
                returncode = subprocess.run(logged).returncode
            if returncode != 0:
                error_log_path = write_error_log(
                    LOGS_DIR,
                    when=datetime.datetime.now().astimezone(),
                    action=action,
                    command=logged,
                    exit_code=returncode,
                )
                break
    return error_log_path


def run_check_updates(app: App) -> None:
    """Menu item 1: auto-detected sync command, then the pretend @world check."""
    commands = check_updates_commands(
        app.settings, is_root=is_root(), eix_available=eix_sync_available()
    )
    # Round 6: tee-capture the pretend step's output ONLY (index 1) so a
    # summary of what can be updated can be shown afterwards. The temp file
    # lives in /tmp and is removed after parsing, whatever happens.
    fd, capture_name = tempfile.mkstemp(
        prefix="gentoo-update-pretend-", suffix=".log"
    )
    os.close(fd)
    capture_path = Path(capture_name)
    try:
        error_log_path = _execute(
            app,
            commands,
            action="check updates",
            capture_index=1,
            capture_path=capture_path,
        )
        summary: str | None = None
        # Only summarise a successful pretend run — on failure the user must
        # examine the (native, error-logged) output instead.
        if error_log_path is None and capture_path.exists():
            text = capture_path.read_text(encoding="utf-8", errors="replace")
            summary = format_summary(parse_pretend_output(text))
    finally:
        capture_path.unlink(missing_ok=True)
    # Step 6 finish flow: ask back-to-menu or exit. No time summary here —
    # not needed for check-updates (developer decision round 3). On failure the
    # prompt mentions the error-log path that was written (round-4 decision).
    app.push_screen(
        FinishScreen("Check updates finished.", error_log_path=error_log_path, summary=summary)
    )


def run_update_system(app: App) -> None:
    """Menu item 2: the assembled emerge command without --pretend, in `time`."""
    command = update_system_command(app.settings, is_root=is_root())
    start = time.monotonic()
    error_log_path = _execute(app, [command], action="update system")
    duration = time.monotonic() - start
    # Step 6 finish flow: the elapsed time must be visible before returning to
    # the main menu (round-3 decision). The shell's own `time` output scrolled
    # by during execution and is covered by the resume redraw, so the app
    # measures wall-clock time itself and shows it on the finish screen.
    app.push_screen(
        FinishScreen(
            "Update system finished.",
            duration_seconds=duration,
            error_log_path=error_log_path,
        )
    )