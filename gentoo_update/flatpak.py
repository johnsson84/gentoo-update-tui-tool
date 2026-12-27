"""Flatpak support (round 13): graceful detection + output parsing.

Mirrors the news.py architecture: PURE parsing lives here; the real update
command runs through the established suspend/resume runner (user scope, no
sudo ever).

DETECTION: flatpak has NO dry-run, so the update-count check runs the real
``flatpak update -u`` with ``n`` fed on stdin (cancel at the prompt) and
counts the numbered list lines in its stdout. The check NEVER uses ``-y``.
flatpak's exit codes are untrustworthy (the eselect lesson — see SPEC round
12): the exit code is IGNORED; only the parsed output decides. Everything is
graceful: flatpak missing, network failure, timeout, any exception → treated
as "no updates known" (0), no crash, no error-log noise.

SCOPE: user only, ``-u`` explicit. Bare ``flatpak update`` defaults to SYSTEM
scope on machines with system installations — that would prompt for sudo,
violating the "no sudo for flatpak" rule. ``-u`` guarantees user scope
everywhere (verified empirically on the developer's system: bare == -u).

HARD RULE honoured: tests never run the real flatpak — every subprocess call
is patched and the parser is exercised against the developer's real output
fixture (kept in tests/test_flatpak.py).
"""

import re
import shutil
import subprocess

# A numbered list line of `flatpak update -u` output, e.g.
#   " 1.     com.github.unrud.VideoDownloader.Locale   stable   u   ..."
# Single- AND double-digit numbering; the 'Op' column ('u'/'i') is irrelevant
# to the count — every numbered row counts.
_NUMBERED_LINE_RE = re.compile(r"^\s*\d+\.")

# The check's subprocess timeout (seconds). flatpak talks to remotes; a hung
# network must not wedge the app — the daemon thread simply gives up → 0.
_CHECK_TIMEOUT_SECONDS = 120


def binary_present() -> bool:
    """True when the flatpak binary is on PATH — same graceful detection
    philosophy as the eix/news checks (shutil.which, no execution)."""
    return shutil.which("flatpak") is not None


def count_updates_from_output(text: str) -> int:
    """Count the numbered list lines in `flatpak update -u` output.

    The real output (developer's fixture) looks like::

        Looking for updates…


                ID                                                         Branch                  Op             Remote              Download
     1.     com.github.unrud.VideoDownloader.Locale                    stable                  u              flathub              < 92.3 kB (partial)
    ...
    16.     org.freedesktop.Platform                                   25.08                   u              flathub             < 260.3 MB

    Proceed with these changes to the user installation? [Y/n]: n

    Every line matching ``^\\s*\\d+\\.`` counts (regardless of the Op column).
    "Nothing to do." / empty / error text contains no numbered lines → 0.
    """
    return sum(1 for line in text.splitlines() if _NUMBERED_LINE_RE.match(line))


def check_command() -> list[str]:
    """The update-COUNT check command — ``flatpak update -u`` with NO ``-y``
    ever (the check must cancel at the prompt, never confirm)."""
    return ["flatpak", "update", "-u"]


def update_command(settings: dict) -> list[str]:
    """The REAL update command for the menu entry: ``flatpak update -u``,
    plus ``-y`` iff the settings toggle 'Auto-confirm (-y)' is on. User scope
    only — NO sudo is ever needed or used for flatpak."""
    command = ["flatpak", "update", "-u"]
    if settings.get("flatpak_auto_confirm"):
        command.append("-y")
    return command


def check_updates() -> int:
    """Run the check and return the number of available updates.

    ``n`` is fed on stdin (cancel at the Y/n prompt). ALL exceptions are
    swallowed (missing binary, network failure, timeout, ...) → 0, and the
    exit code is IGNORED (flatpak's exit codes are untrustworthy — the
    eselect lesson): only the parsed stdout decides. Best-effort by design —
    the check must never crash the app or log errors.
    """
    try:
        proc = subprocess.run(
            check_command(),
            input="n\n",
            capture_output=True,
            text=True,
            timeout=_CHECK_TIMEOUT_SECONDS,
        )
    except Exception:
        # Everything: FileNotFoundError (missing binary), TimeoutExpired,
        # PermissionError, ... — "no updates known", per the graceful rule.
        return 0
    return count_updates_from_output(proc.stdout)