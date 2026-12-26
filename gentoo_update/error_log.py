"""Error logging for failed commands (build step 5).

Per SPEC.md: when a command fails (non-zero exit), write an error log to
``<program folder>/logs/errorlogDDMMYYYY.log`` (round 4: pinned to the program
folder, regardless of launch CWD); if that day's file already exists, append
``-1``, ``-2``, ... before the extension. No retry — failure means manual
intervention.

Deliberately minimal content: timestamp, which action failed, the command and
its exit code. Command *output* is NOT captured: capturing it would require
piping the child's stdio, which breaks interactive prompts (sudo password,
emerge -a confirmations read from the tty). The suspend/resume approach keeps
the real terminal for the commands; whether output should also be captured
(e.g. via a PTY) is an open question for the developer.

The filename resolution is pure logic (given a directory + timestamp) so it can
be unit-tested without touching the real ./logs folder.
"""

import datetime
import shlex
from pathlib import Path


def resolve_error_log_path(directory: Path, when: datetime.datetime) -> Path:
    """Return the log-file path for ``when`` inside ``directory``.

    Naming per SPEC.md: ``errorlogDDMMYYYY.log``; if that file already exists,
    try ``errorlogDDMMYYYY-1.log``, then ``-2``, ... The returned path does not
    exist yet (the caller creates it).
    """
    stem = f"errorlog{when:%d%m%Y}"
    path = directory / f"{stem}.log"
    index = 0
    while path.exists():
        index += 1
        path = directory / f"{stem}-{index}.log"
    return path


def command_repr(command: list[str] | str) -> str:
    """Human-readable form of a command for the log entry.

    Token lists are quoted with shlex so they can be copy-pasted into a shell;
    shell strings (the ``time``-wrapped update command) are logged as-is.
    """
    if isinstance(command, str):
        return command
    return shlex.join(command)


def write_error_log(
    directory: Path,
    *,
    when: datetime.datetime,
    action: str,
    command: list[str] | str,
    exit_code: int,
) -> Path | None:
    """Best-effort write of one failure entry; returns the path written.

    Returns None (without raising) if the log cannot be written — a logging
    problem must never crash or block the TUI itself. Each failed run gets its
    own file per the SPEC naming rule, so entries are opened exclusively ("x").
    """
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path = resolve_error_log_path(directory, when)
        entry = (
            f"{when.isoformat(timespec='seconds')}\n"
            f"action: {action}\n"
            f"exit code: {exit_code}\n"
            f"command: {command_repr(command)}\n"
        )
        with path.open("x", encoding="utf-8") as handle:
            handle.write(entry)
    except OSError:
        return None
    return path