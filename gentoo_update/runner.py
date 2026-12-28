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

from gentoo_update import build_times, flatpak, news, update_state
from gentoo_update.build_times import DEFAULT_ETA_TEXT
from gentoo_update.settings import save_settings
from gentoo_update.command_builder import (
    check_updates_commands,
    news_read_command,
    update_system_command,
)
from gentoo_update.error_log import write_error_log
from gentoo_update.finish_screen import FinishScreen
from gentoo_update.update_summary import format_summary_wrapped, parse_pretend_output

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


def collect_build_times(app: App, *, last_action: bool) -> None:
    """Round 10: collect merge times via qlop into build_times.json.

    Runs the qlop command (see build_times.qlop_command for the invocation
    and why) suspended on the real terminal so the sudo password prompt works
    naturally (qlop needs sudo to read /var/log/emerge.log on this system).

    ``last_action=True``  — automatic recording after a SUCCESSFUL update-system
    run: qlop -l limits selection to the last Portage emerge action, i.e. the
    update that just completed (failed updates record nothing — callers only
    invoke this on success).
    ``last_action=False`` — the manual "Record build times (qlop)" settings
    option: imports/seeds from the FULL qlop history (bootstrap).

    Best-effort by design: qlop missing, sudo denied or an unreadable log
    simply records nothing — recording must never break the update flow, and
    the app's philosophy is no retries. HARD RULE honoured: tests never let a
    real qlop/sudo run happen here (subprocess.run is patched in tests).
    """
    command = build_times.qlop_command(
        app.settings, is_root=is_root(), last_action=last_action
    )
    try:
        with app.suspend():
            proc = subprocess.run(command, capture_output=True, text=True)
        if proc.returncode != 0:
            return
        new_times = build_times.parse_qlop_output(proc.stdout)
        if not new_times:
            return
        data = build_times.load_build_times()
        build_times.merge_times(data, new_times)
        build_times.save_build_times(data)
    except OSError:
        # qlop not installed / not executable — silent, per app philosophy.
        return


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
    log_errors: bool = True,
) -> Path | None:
    """Suspend the TUI and run each command on the real terminal, in order.

    Each command is either a token list (run directly, no shell) or a string
    (run via /bin/sh — used for the ``time``-wrapped update command). Stops at
    the first failing command; every failure is logged to LOGS_DIR (step 5).

    Round 6: ``capture_index``/``capture_path`` tee-capture the combined output
    of the command at that index to a file (live display AND capture) while
    preserving its exit code — used for the pretend step only.

    Round 14 (developer-confirmed): ``log_errors=False`` skips error logging
    entirely — for best-effort actions whose exit code cannot be classified
    (the flatpak update action: cancelling with 'n' exits with the SAME code
    flatpak uses for real failures).

    Returns the path of the error log written on failure (None when everything
    succeeded, logging was disabled, or logging itself failed) so callers can
    mention it in the finish prompt (round-4 decision).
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
                if log_errors:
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
            names = parse_pretend_output(text)
            # Round 18: the finish-screen summary's name list WRAPS at roughly
            # 2/3 of the console width (pure logic in update_summary);
            # FinishScreen renders the lines as-is.
            summary = "\n".join(format_summary_wrapped(names, app.size.width))
            # Round 18: persist the pending updates across restarts — >=1
            # update WRITES update_state.json (package list + timestamp); 0
            # updates CLEARS it (the app never remembers "no updates" across
            # restarts). A failed check leaves the file untouched.
            checked = update_state.now_local()
            if names:
                update_state.save_state(names, when=checked)
            else:
                update_state.clear_state()
            # Round 10: the main screen's ETA box shows the estimate for THIS
            # check's update list: sum of per-package averages from
            # build_times.json, plus how many packages have no entry yet.
            # Round 18: plus the staleness note (same-session check ->
            # "[checked HH:MM]"). Round 23: exclusion-aware — packages the
            # settings exclude field currently matches are dropped from the
            # estimate (the line reflects what will ACTUALLY be updated) and
            # counted in the '(+N excluded)' hint. A check-updates run never
            # clears the exclude field (round 22), so stale exclusions from a
            # failed update are reflected here too.
            pending, excluded = build_times.filter_excluded(names, app.settings)
            app.eta_text = build_times.format_eta_text(
                build_times.load_build_times(),
                pending,
                note=update_state.staleness_note(checked, checked),
                excluded=excluded,
            )
    finally:
        capture_path.unlink(missing_ok=True)
    # Round 12: news arrives with the tree sync — refresh the unread-news
    # count after a SUCCESSFUL check (the sync step ran). The main menu sits
    # behind the finish screen and picks the new count up on resume; the News
    # menu item appears/disappears (and renumbers) accordingly.
    if error_log_path is None:
        app.news_items = news.unread_items()
    # Step 6 finish flow: ask back-to-menu or exit. No time summary here —
    # not needed for check-updates (developer decision round 3). On failure the
    # prompt mentions the error-log path that was written (round-4 decision).
    app.push_screen(
        FinishScreen("Check updates finished.", error_log_path=error_log_path, summary=summary)
    )


def read_news_item(app: App, number: int) -> None:
    """Round 12: mark news item ``<number>`` read, then view it via less.

    WHY THE TEMP FILE (developer decision round 12): ``eselect news read``
    has NO pager of its own, and piping it directly into less risks SIGPIPE
    killing eselect BEFORE it updates its read-state files — items would stay
    unread forever. So the item's output goes to a temp file (mkstemp)
    instead: eselect runs to completion writing the file, then less displays
    it. Both steps run suspended on the real terminal — the sudo password
    prompt (when the sudo rules prepend it) works naturally. The temp file is
    removed afterwards, whatever happens.

    ``number`` is eselect's OWN list position (see news.NewsItem) — passed
    through verbatim, never renumbered.

    Best-effort by design: if the read command fails (e.g. sudo denied),
    nothing is displayed and no state is changed by us; the app never retries
    (its philosophy). The unread list is re-run by the caller (NewsScreen)
    after this returns.
    """
    command = news_read_command(app.settings, is_root=is_root(), number=number)
    fd, name = tempfile.mkstemp(prefix="gentoo-update-news-", suffix=".txt")
    path = Path(name)
    try:
        with app.suspend():
            with open(fd, "w", encoding="utf-8") as stdout_file:
                returncode = subprocess.run(command, stdout=stdout_file).returncode
            if returncode == 0:
                subprocess.run(["less", str(path)])
    finally:
        path.unlink(missing_ok=True)


def run_flatpak_update(app: App) -> None:
    """Menu entry (round 13): the real ``flatpak update -u`` (+ ``-y`` iff
    the settings toggle 'Auto-confirm (-y)' is on), run suspended on the real
    terminal — the prompt, progress and the (never needed) sudo all behave
    like a normal command line.

    User scope only: ``-u`` is explicit because bare ``flatpak update``
    defaults to SYSTEM scope on machines with system installations — that
    would prompt for sudo, violating the "no sudo for flatpak" rule. User
    installations need NO root, so no sudo is ever prepended here.

    Round 14 (developer-confirmed): the action is BEST-EFFORT — its outcome
    is never classified. Cancelling with 'n' exits with code 1, the SAME code
    flatpak uses for real failures, so the exit code cannot distinguish a
    deliberate cancel from a failure. Hence: no error log is EVER written for
    this action, the finish screen is always the neutral "Flatpak update
    finished." (no error-log mention), and the background update-count check
    re-runs after EVERY action (cancel, failure, or success) so the menu
    label always reflects reality."""
    command = flatpak.update_command(app.settings)
    _execute(app, [command], action="flatpak update", log_errors=False)
    # The count check re-runs after EVERY action, not just on success.
    app.refresh_flatpak_count_async()
    # Step 6 finish flow: always the neutral message, never an error log.
    app.push_screen(FinishScreen("Flatpak update finished.", error_log_path=None))


def run_update_system(app: App) -> None:
    """Menu item 2: the assembled emerge command without --pretend, in `time`."""
    command = update_system_command(app.settings, is_root=is_root())
    start = time.monotonic()
    error_log_path = _execute(app, [command], action="update system")
    duration = time.monotonic() - start
    if error_log_path is None:
        # Round 10: ONLY on success — collect this update's per-package merge
        # times via qlop (before the finish flow) and reset the ETA box to its
        # default. A failed update records nothing (developer point 4).
        collect_build_times(app, last_action=True)
        app.eta_text = DEFAULT_ETA_TEXT
        # Round 18: a successful update clears the persisted pending-updates
        # state (a failed update leaves update_state.json untouched).
        update_state.clear_state()
        # Round 22: a successful update clears the exclude field — exclusions
        # are a per-update action, not a standing setting (developer decision
        # 2026-12-28). A failed update leaves the field untouched. Guarded so
        # an already-empty field causes no write.
        if app.settings.get("exclude_packages"):
            app.settings["exclude_packages"] = ""
            save_settings(app.settings)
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