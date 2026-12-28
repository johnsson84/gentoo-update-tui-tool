"""Build-time tracking (round 10): build_times.json + qlop integration.

Per SPEC.md "Developer decisions 2026-12-27 (round 10)":

- Storage: ONE file ``build_times.json`` in the program folder (next to
  settings.json, gitignored): ``{"category/package": [seconds, ...]}`` — an
  array of the LAST 5 recorded merge times per package (oldest dropped).
  Keys are ``category/package`` WITHOUT version, so entries stay general
  across versions. A missing/corrupt file degrades to empty, never crashes.
- Per-package estimate = AVERAGE of the stored times (the array exists so one
  bad measurement can't distort the estimate).

Pure logic lives here (storage, qlop-output parsing, estimation, ETA text);
the actual subprocess execution of qlop lives in gentoo_update.runner, which
runs it suspended on the real terminal so the sudo password prompt works.

HARD RULE (SPEC/AGENTS): during development qlop is NEVER run against the
real /var/log/emerge.log — parsing is developed and tested against synthetic
qlop stdout / fixture logs only.
"""

import json
from pathlib import Path

from gentoo_update.command_builder import _sudo_prefix, split_exclude_atoms

# "Program folder" = the project root (parent directory of this package),
# same approach as SETTINGS_PATH in settings.py. Gitignored (round 10).
BUILD_TIMES_PATH = Path(__file__).resolve().parent.parent / "build_times.json"

#: How many recorded merge times are kept per package (oldest dropped).
MAX_TIMES = 5

#: Default ETA text on the main screen (no check-updates run yet this session).
DEFAULT_ETA_TEXT = "Next emerge update ETA: run check updates"

#: Separator/header shown inside the preview block on both screens (round 10,
#: manager interpretation of the developer's mockup — see SPEC).
PREVIEW_HEADER = "Current settings"


# -- storage ----------------------------------------------------------------


def load_build_times() -> dict[str, list[float]]:
    """Load build_times.json; degrade to {} on missing/corrupt/wrong-shape.

    Never raises (same graceful philosophy as settings.json). Values are
    coerced to float and trimmed to the last MAX_TIMES entries, so even a
    hand-edited oversize array is handled.
    """
    try:
        raw = json.loads(BUILD_TIMES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    result: dict[str, list[float]] = {}
    for key, times in raw.items():
        if not isinstance(key, str) or not isinstance(times, list):
            continue
        clean = [
            float(t)
            for t in times
            if isinstance(t, (int, float)) and not isinstance(t, bool) and float(t) >= 0
        ]
        if clean:
            result[key] = clean[-MAX_TIMES:]
    return result


def save_build_times(data: dict[str, list[float]]) -> None:
    """Write build_times.json (pretty-printed, same style as settings.json)."""
    payload = {key: list(times)[-MAX_TIMES:] for key, times in data.items()}
    BUILD_TIMES_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def merge_times(data: dict[str, list[float]], new_times: dict[str, list[float]]) -> dict[str, list[float]]:
    """Append newly recorded times to the arrays, in place; keep the LAST 5.

    ``new_times`` maps category/package -> list of seconds (in the order they
    happened). Oldest entries are dropped once more than MAX_TIMES are kept.
    """
    for key, times in new_times.items():
        array = data.setdefault(key, [])
        array.extend(float(t) for t in times)
        if len(array) > MAX_TIMES:
            del array[:-MAX_TIMES]  # keep only the LAST 5 (oldest dropped)
    return data


# -- qlop ----------------------------------------------------------------------


def parse_qlop_output(text: str) -> dict[str, list[float]]:
    """Parse qlop's flat machine output into {category/package: [seconds]}.

    Expected line shape (from the invocation in ``qlop_command``:
    ``qlop -C -q -M -t -m [-l]`` against an emerge.log):

        category/package: <elapsed seconds>

    One line per completed merge occurrence, in log order. Keys are already
    category/package WITHOUT version (qlop's default atom format prints
    CATEGORY/PN). Malformed/empty lines are skipped; a package merged more
    than once yields one entry per line, in order.
    """
    result: dict[str, list[float]] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.rpartition(":")
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        try:
            seconds = float(value)
        except ValueError:
            continue
        if seconds < 0:
            continue
        result.setdefault(key, []).append(seconds)
    return result


def qlop_command(settings: dict, is_root: bool, *, last_action: bool) -> list[str]:
    """The qlop invocation used to collect merge times (pure — never run here).

    Chosen from qlop's documented flags (portage-utils 0.97.1, verified
    against a synthetic fixture log during development):

    - ``-C`` no color (parse-safe even if qlop thinks it has a tty)
    - ``-q`` quiet: flat ``category/package: seconds`` lines, no timestamps/
      symbols — exactly the storage key format, no version (CATEGORY/PN)
    - ``-M`` machine: elapsed time in plain seconds, no formatting
    - ``-t`` show the time taken to complete each action
    - ``-m`` merge history ONLY (without any mode flag qlop would also list
      unmerges and syncs, which must not pollute the arrays)
    - ``-l`` (auto-recording only) limit selection to the LAST Portage emerge
      action — i.e. exactly the update that just completed. The manual
      "Record build times (qlop)" settings option imports the FULL qlop
      history instead (bootstrap/seeding), so it runs without ``-l``.

    sudo is prepended per the existing rules (non-root + sudo setting on);
    qlop needs it to read /var/log/emerge.log on this system (developer is
    not in the portage group). Root needs none.
    """
    flags = ["-C", "-q", "-M", "-t", "-m"]
    if last_action:
        flags.append("-l")
    return [* _sudo_prefix(settings, is_root), "qlop", *flags]


# -- atom keys / estimation --------------------------------------------------


def atom_to_key(atom: str) -> str:
    """Normalize a package atom to the ``category/package`` storage key.

    Handles the shapes seen in ``emerge --pretend`` output: an optional
    operator prefix (=, ~, <, >, !), an optional ``::repo`` suffix and an
    optional slot (``:0``), and strips the version/revision suffix (the part
    from the first ``-`` followed by a digit in the package name) so entries
    stay general across versions. Best-effort: anything unexpected is returned
    trimmed, never raises.
    """
    text = atom.strip().lstrip("=~<>!")
    # "::repo" suffix first, then a possible ":slot".
    text = text.split("::", 1)[0]
    text = text.split(":", 1)[0]
    if "/" in text:
        category, _, name = text.rpartition("/")
        # Strip "-<digit>..." (version, revision, suffix) from the name.
        cut = -1
        for index, char in enumerate(name):
            if char == "-" and index + 1 < len(name) and name[index + 1].isdigit():
                cut = index
                break
        if cut >= 0:
            name = name[:cut]
        text = f"{category}/{name}"
    return text


def filter_excluded(atoms: list[str], settings: dict) -> tuple[list[str], int]:
    """Round 23: PURE partition of a pending-update atom list by the settings
    exclude field.

    Returns ``(pending_atoms, excluded_count)``: the atoms NOT matched by the
    exclude field (in order) and the number of DISTINCT pending packages the
    field currently matches.

    Matching rule — the SAME one the Show updates screen's ``[e]`` marker uses
    (round 20): both sides are normalized with ``atom_to_key`` and compared by
    exact category/name; parsing reuses ``command_builder.split_exclude_atoms``
    (nothing is parsed or normalized a second time). A hand-typed bare entry
    without a category (``gcc``) is therefore a bare name: it matches only a
    pending atom whose normalized key is exactly ``gcc``, never
    ``app-portage/gcc``. Duplicate pending atoms that are excluded count ONCE
    (the count is of distinct packages); an empty field matches nothing.

    Chosen to live HERE (build_times) rather than command_builder because
    build_times owns ``atom_to_key`` (the normalizer both sides go through)
    and ``format_eta_text`` (the renderer that folds the count into the ETA
    line) — and build_times already imports command_builder, so the dependency
    stays one-directional.
    """
    excluded_keys = {atom_to_key(part) for part in split_exclude_atoms(settings)}
    kept: list[str] = []
    matched: set[str] = set()
    for atom in atoms:
        key = atom_to_key(atom)
        if key in excluded_keys:
            matched.add(key)
        else:
            kept.append(atom)
    return kept, len(matched)


def average(times: list[float]) -> float | None:
    """Average of the recorded times, or None when there are none."""
    if not times:
        return None
    return sum(times) / len(times)


def estimate_totals(
    data: dict[str, list[float]], atoms: list[str]
) -> tuple[float, int, int]:
    """(total seconds, recorded packages, unrecorded packages) for an atom list.

    total = sum of per-package AVERAGES over the atoms that HAVE recorded
    times; unrecorded counts atoms with no entry (the "(+N not recorded
    packages)" part of the ETA line). Duplicate atoms are counted once.
    """
    seen: dict[str, None] = {}
    for atom in atoms:
        seen.setdefault(atom_to_key(atom), None)
    total = 0.0
    recorded = 0
    unknown = 0
    for key in seen:
        mean = average(data.get(key, []))
        if mean is None:
            unknown += 1
        else:
            total += mean
            recorded += 1
    return total, recorded, unknown


def humanize_duration(seconds: float) -> str:
    """Compact human-readable duration: "45 sec" / "30 min" / "1 hour 45 min".

    Follows the developer's example wording ("1 hour 45 min"): hours spelled
    out, minutes as "min", sub-minute as "sec". Minutes are only shown when
    there are hours; seconds only below a minute.
    """
    total = int(round(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        text = f"{hours} hour" + ("" if hours == 1 else "s")
        if minutes:
            text += f" {minutes} min"
        return text
    if minutes:
        return f"{minutes} min"
    return f"{secs} sec"


def format_eta_text(
    data: dict[str, list[float]],
    atoms: list[str],
    note: str | None = None,
    excluded: int = 0,
) -> str:
    """The main-screen ETA line for a check-updates run's update list.

    - Empty update list: "Next emerge update ETA: no updates available"
    - No package has recorded times yet: "Next emerge update ETA: no recorded build
      times yet" (the "(+N not recorded)" suffix would be 100% redundant)
    - Otherwise: "Next emerge update ETA: <humanized total>" plus
      " (+N not recorded packages)" when some packages have no entry.

    Round 18: ``note`` (the update_state staleness note, e.g.
    "[checked 14:32]") is appended at the end of the line — same single
    line, same style. None -> no note (the default-state line never has one).

    Round 23: ``excluded`` is the number of pending packages the settings
    exclude field currently matches (``filter_excluded``'s count — callers
    pass the ALREADY-FILTERED ``atoms`` plus this count). When it is > 0 the
    count is folded into the line's parenthesis: "(+1 not recorded packages,
    +1 excluded)", or "(+1 excluded)" when there is no not-recorded part to
    fold it into. The hint appears on ALL check-derived variants when N > 0
    (developer-approved semantics: a genuine no-updates check has N = 0 —
    nothing pending to exclude — so the hint naturally never appears there).
    """
    if not atoms:
        text = "Next emerge update ETA: no updates available"
        parts = [f"+{excluded} excluded"] if excluded else []
    else:
        total, recorded, unknown = estimate_totals(data, atoms)
        if recorded == 0:
            text = "Next emerge update ETA: no recorded build times yet"
            parts = [f"+{excluded} excluded"] if excluded else []
        else:
            text = f"Next emerge update ETA: {humanize_duration(total)}"
            parts = []
            if unknown:
                parts.append(f"+{unknown} not recorded packages")
            if excluded:
                parts.append(f"+{excluded} excluded")
    if parts:
        text += " (" + ", ".join(parts) + ")"
    if note:
        text += f" {note}"
    return text