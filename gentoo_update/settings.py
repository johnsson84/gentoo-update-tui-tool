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
DEFAULTS: dict = {
    # emerge flag checkboxes (SPEC.md flag mapping)
    "ask": False,
    "verbose": False,
    "quiet": False,
    "update": False,
    "deep": False,
    "newuse": False,
    "changed_use": False,
    "oneshot": False,
    # comma-separated package list, e.g. "firefox, gcc"
    "exclude_packages": "",
    # sudo is only used when running as a non-root user (step 4)
    "sudo": True,
    # either "emerge --sync" or "eix-sync"
    "sync_method": "emerge --sync",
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