"""Parsing of ``emerge --pretend`` output into a short update summary (round 6).

Pure logic only — no subprocess, no files, no Textual. The runner tee-captures
the pretend step's output to a temp file in /tmp (pretend never prompts
interactively and never gets sudo, so piping it is safe; the sync step stays
fully native), then hands the captured text here and removes the file.

Typical package-listing lines (``emerge --pretend @world`` after a sync):

    [ebuild  N     ] app-misc/foo-1.0::gentoo  USE="..." 0 KiB
    [ebuild  U     ] dev-lang/python-3.14::gentoo ...
    [binary ...] ...

The summary format is our own: count + names, truncated gracefully when long.
"""

import re

# A package-listing line starts with a bracketed merge-type tag such as
# "[ebuild  U    ]" or "[binary ...]" followed by the package atom. The tag
# itself may contain spaces; the atom is the next whitespace-separated token
# (possibly prefixed with "=" / "~" / "<" etc.). Only "ebuild"/"binary" tags
# count — emerge also prints "[blocks ...]" conflict lines, which are not
# packages that would be merged.
_PACKAGE_LINE = re.compile(r"^\[(?:ebuild|binary)[^\]]*\]\s+(\S+)")

#: How many package names are listed in full before truncating.
MAX_NAMES = 10


def parse_pretend_output(text: str) -> list[str]:
    """Extract the package atoms that would be merged, in order of appearance.

    Handles the empty case naturally: output with no listing lines (e.g.
    "everything is up to date") yields [].
    """
    names: list[str] = []
    for line in text.splitlines():
        match = _PACKAGE_LINE.match(line.strip())
        if match:
            names.append(match.group(1))
    return names


def format_summary(names: list[str], max_names: int = MAX_NAMES) -> str:
    """Short human-readable summary of what can be updated.

    - No packages: "No updates available."
    - Up to ``max_names``: "N package(s) can be updated: a, b, ..."
    - More: the first ``max_names`` names, then "… and M more".
    """
    if not names:
        return "No updates available."
    count = len(names)
    if count <= max_names:
        listed = ", ".join(names)
        return f"{count} package(s) can be updated: {listed}"
    listed = ", ".join(names[:max_names])
    return (
        f"{count} package(s) can be updated: {listed}, "
        f"… and {count - max_names} more"
    )