"""Settings persistence: settings.json in the program folder (project root).

Plain JSON via the standard library, per SPEC.md. The file is created on first
run with sensible defaults if it does not exist yet.
"""

import json
from pathlib import Path

# "Program folder" = the project root (parent directory of this package),
# matching .gitignore which ignores settings.json there.
SETTINGS_PATH = Path(__file__).resolve().parent.parent / "settings.json"

#: Sensible defaults; also defines the known schema. Unknown keys in an
#: existing file are ignored, missing keys fall back to these values.
#: Defaults developer-confirmed 2026-12-26: ask/verbose/update/deep/newuse
#: ON (the default emerge invocation matches -avuDN); quiet/changed_use OFF;
#: sudo ON. Removed keys are handled the same way: "sync_method" in round 5
#: (runtime auto-detection replaced it) and "oneshot" in round 6 (not relevant
#: for system updates). Stale files containing removed keys are ignored and
#: the keys drop out on next save.
DEFAULTS: dict = {
    # emerge flag checkboxes (SPEC.md flag mapping)
    "ask": True,
    "verbose": True,
    "quiet": False,
    "update": True,
    "deep": True,
    "newuse": True,
    "changed_use": False,
    # comma-separated package list, e.g. "firefox, gcc"
    "exclude_packages": "",
    # sudo is only used when running as a non-root user (step 4)
    "sudo": True,
    # round 13: flatpak 'Auto-confirm (-y)' toggle — DEFAULT OFF (the user
    # answers the Y/n prompt themselves). A missing key in an old settings.json
    # loads as this default (same graceful pattern as removed keys).
    "flatpak_auto_confirm": False,
}


def load_settings() -> dict:
    """Load settings.json; create it with defaults on first run.

    A missing file is created immediately (spec: "created on first run").
    An unreadable/corrupt file falls back to defaults without crashing.
    """
    data = dict(DEFAULTS)
    try:
        raw = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        save_settings(data)
        return data
    except (OSError, json.JSONDecodeError):
        raw = None
    if isinstance(raw, dict):
        for key in DEFAULTS:
            if key in raw:
                data[key] = raw[key]
    return data


def save_settings(data: dict) -> None:
    """Write the known settings to settings.json (pretty-printed)."""
    payload = {key: data.get(key, default) for key, default in DEFAULTS.items()}
    SETTINGS_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")