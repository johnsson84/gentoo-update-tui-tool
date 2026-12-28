"""Pending-updates state across restarts (round 18): ``update_state.json``.

Per SPEC.md "Developer decisions 2026-12-28 (round 18)": a single JSON file
in the program folder (same family/pattern as ``settings.json`` and
``build_times.json``) remembering the package list of the LAST SUCCESSFUL
check-updates run, so the main-menu ETA line survives an app restart.

Rules (developer-agreed):
- Check updates succeeds with >=1 update  -> the file is WRITTEN (package list
  + timestamp).
- Check updates succeeds with 0 updates   -> the file is CLEARED (deleted) —
  the app NEVER remembers "no updates" across restarts.
- Update system succeeds                  -> the file is CLEARED.
- Check updates fails                     -> the file is untouched.
- Corrupt/missing/unreadable file         -> silently degrade to the default
  state, never crash (same philosophy as build_times.json).

Pure logic lives here (storage + the staleness note); the runner decides WHEN
to write/clear (see gentoo_update.runner).
"""

import datetime
import json
from pathlib import Path

# "Program folder" = the project root (parent directory of this package),
# same approach as SETTINGS_PATH in settings.py / BUILD_TIMES_PATH in
# build_times.py. Gitignored (round 18).
UPDATE_STATE_PATH = Path(__file__).resolve().parent.parent / "update_state.json"


def now_local() -> datetime.datetime:
    """Current local time, timezone-aware. Single clock seam so tests can
    pin it (the staleness note compares calendar days in LOCAL time)."""
    return datetime.datetime.now().astimezone()


# -- storage ----------------------------------------------------------------


def save_state(names: list[str], *, when: datetime.datetime | None = None) -> None:
    """Write update_state.json with the pending package list + timestamp.

    Best-effort: an OSError (read-only folder, disk full, ...) is swallowed —
    persisting the state must never break the check-updates flow (same
    graceful philosophy as the rest of the app).
    """
    when = when if when is not None else now_local()
    payload = {
        "packages": list(names),
        "checked_at": when.isoformat(timespec="seconds"),
    }
    try:
        UPDATE_STATE_PATH.write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )
    except OSError:
        pass


def clear_state() -> None:
    """Delete update_state.json (best-effort) — the ETA line then falls back
    to the default "run check updates" text at the next startup."""
    try:
        UPDATE_STATE_PATH.unlink(missing_ok=True)
    except OSError:
        pass


def load_state() -> dict | None:
    """Load update_state.json; degrade to None on missing/corrupt/wrong-shape.

    Never raises (same graceful philosophy as build_times.load_build_times).
    Returns ``{"packages": [...], "checked_at": datetime | None}`` when the
    file holds >=1 package, otherwise None — an empty package list counts as
    "no state": the app must never remember "no updates" across restarts.
    """
    try:
        raw = json.loads(UPDATE_STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    raw_packages = raw.get("packages")
    if not isinstance(raw_packages, list):
        return None
    packages = [name for name in raw_packages if isinstance(name, str) and name.strip()]
    if not packages:
        return None
    checked_at: datetime.datetime | None = None
    raw_checked = raw.get("checked_at")
    if isinstance(raw_checked, str):
        try:
            checked_at = datetime.datetime.fromisoformat(raw_checked)
        except ValueError:
            # Unparseable timestamp: the package list is still usable, the
            # staleness note is simply omitted (graceful, never crashes).
            checked_at = None
    return {"packages": packages, "checked_at": checked_at}


# -- staleness note (round 18, item 3) -----------------------------------------


def staleness_note(
    checked_at: datetime.datetime | None, now: datetime.datetime
) -> str | None:
    """The "[checked …]" note appended to a check-derived ETA line.

    Same calendar day -> ``[checked HH:MM]``; a different day -> the date is
    included as well, using the SAME date format the error-log filenames use
    (``errorlogDDMMYYYY`` — see gentoo_update.error_log): ``[checked
    DDMMYYYY HH:MM]``. Both times are local (timezone-aware). ``checked_at``
    None (missing/unparseable timestamp) -> no note, silently.
    """
    if checked_at is None:
        return None
    if checked_at.date() == now.date():
        return f"[checked {checked_at:%H:%M}]"
    return f"[checked {checked_at:%d%m%Y} {checked_at:%H:%M}]"