"""Pure command assembly from settings (build step 4).

No Textual imports and no side effects here — everything is plain data, so the
assembled commands can be unit-tested without executing anything. Execution
(suspend/resume on the real terminal) lives in gentoo_update.runner.

Per SPEC.md:
- The emerge command is assembled at runtime from the settings checkboxes.
- ``--exclude`` is wired in (round 6): when the exclude box is non-empty its
  atoms are appended to BOTH assembled emerge commands, as ONE joined
  space-separated argument (see build_exclude_tokens for the source evidence).
- sudo is prepended to the sync command and to the update-system emerge only
  when running as non-root AND the sudo setting is enabled; never to the
  pretend check. When euid == 0 there is no sudo anywhere.
"""

import shlex

# SPEC.md flag mapping, in settings-screen row order so assembled commands are
# stable and readable. Round 6: "oneshot" removed from the schema entirely —
# a stale oneshot key in settings.json is simply not a known key any more
# (same pattern as sync_method, round 5).
#
# Round 7: each entry now carries BOTH spellings — the long form used for real
# execution and the short form used ONLY for the live preview display
# (None when emerge has no short option, e.g. changed-use). Single source of
# truth: the display shortening is derived from this same table, never a
# duplicated flag list.
FLAG_MAP = [
    ("ask", "--ask", "-a"),
    ("verbose", "--verbose", "-v"),
    ("quiet", "--quiet", "-q"),
    ("update", "--update", "-u"),
    ("deep", "--deep", "-D"),
    ("newuse", "--newuse", "-N"),
    ("changed_use", "--changed-use", None),  # no short option in emerge
]

# Display-only lookup: long boolean flag -> short form (round 7).
_LONG_TO_SHORT = {long: short for _key, long, short in FLAG_MAP if short}


def build_emerge_flags(settings: dict) -> list[str]:
    """Map enabled boolean settings to emerge flags, in FLAG_MAP order.

    These are the LONG forms — the tokens actually handed to the runner.
    The short display forms (round 7) live in shorten_flag_tokens.
    """
    return [flag for key, flag, _short in FLAG_MAP if settings.get(key)]


def shorten_flag_tokens(tokens: list[str]) -> list[str]:
    """DISPLAY-ONLY shortening of assembled emerge tokens (round 7).

    Long boolean flag tokens are replaced by their short forms and consecutive
    short forms are clustered into ONE grouped token, in FLAG_MAP order
    (e.g. ``--ask --update --deep --newuse`` -> ``-audN``).
    Flags without a short option (``--changed-use``) keep their long form as a
    separate token. Every other token (``emerge``, ``sudo``, ``time``,
    ``--pretend``, ``--exclude``, ``@world``, ``eix-sync``, ...) passes
    through unchanged.

    NEVER used for real execution — the runner keeps receiving the current
    unambiguous long-form tokens from build_emerge_flags.
    """
    out: list[str] = []
    cluster: list[str] = []
    for token in tokens:
        short = _LONG_TO_SHORT.get(token)
        if short is not None:
            # Cluster the letters under ONE leading dash: "-a" + "-v" -> "-av"
            # (emerge accepts clustered single-letter short options).
            cluster.append(short.lstrip("-"))
        else:
            if cluster:
                out.append("-" + "".join(cluster))
                cluster = []
            out.append(token)
    if cluster:
        out.append("-" + "".join(cluster))
    return out


def split_exclude_atoms(settings: dict) -> list[str]:
    """Split the exclude box value into individual atoms.

    Comma-separated input, whitespace-trimmed, empties dropped (round 6).
    """
    raw = str(settings.get("exclude_packages") or "")
    return [atom for atom in (part.strip() for part in raw.split(",")) if atom]


def build_exclude_tokens(settings: dict) -> list[str]:
    """The ``--exclude`` token pair to append to an emerge command, or [].

    TOKEN FORMAT: the atoms go into ONE joined space-separated argument
    (``"--exclude"``, ``"firefox gcc"``), NOT as separate argv tokens.

    Source evidence (portage 3.0.83, read-only inspection):
    - ``_emerge/main.py`` parses the command line with argparse; ``--exclude``
      is registered with ``action="append"`` and no ``nargs``, so argparse
      consumes exactly ONE token per occurrence. A separate-tokens invocation
      ``emerge --exclude firefox gcc`` would therefore bind only "firefox" to
      the flag and silently treat "gcc" as a positional atom to merge — the
      asymmetric failure mode warned about in round 6.
    - ``_emerge/depgraph.py`` then does
      ``" ".join(str(a) for a in myopts.get("--exclude", [])).split()`` —
      so a single joined argument is split back into the individual atoms and
      behaves exactly as the man page documents ("a space separated list").

    The joined form therefore works unambiguously, while the separate-tokens
    form is silently wrong for everything after the first atom.
    """
    atoms = split_exclude_atoms(settings)
    if not atoms:
        return []
    return ["--exclude", " ".join(atoms)]


def _sudo_prefix(settings: dict, is_root: bool) -> list[str]:
    """["sudo"] only when running as non-root AND the sudo setting is on."""
    if not is_root and settings.get("sudo"):
        return ["sudo"]
    return []


def sync_command(
    settings: dict, *, is_root: bool, eix_available: bool
) -> list[str]:
    """Return the command tokens for the repository sync.

    Round 5 (developer decision 2026-12-26): no user setting — auto-detection
    at runtime. If the ``eix-sync`` binary is on PATH (the ``eix_available``
    flag, detected per action by the runner), use it; otherwise fall back to
    ``emerge --sync`` silently. sudo is prepended per the sudo rules above.
    """
    prefix = _sudo_prefix(settings, is_root)
    if eix_available:
        return [*prefix, "eix-sync"]
    return [*prefix, "emerge", "--sync"]


def check_updates_commands(
    settings: dict, *, is_root: bool, eix_available: bool
) -> list[list[str]]:
    """Commands for the "Check updates" action, in execution order.

    1. the auto-detected sync command (sudo per the sudo rules), then
    2. ``emerge <assembled flags> --pretend @world`` — never with sudo: a
       pretend check needs no root privileges (SPEC.md).

    Round 6: when the exclude box is non-empty, its atoms are appended to the
    pretend command as a single joined ``--exclude`` argument (after @world,
    matching the SPEC's example ordering).
    """
    sync = sync_command(settings, is_root=is_root, eix_available=eix_available)
    pretend = [
        "emerge",
        *build_emerge_flags(settings),
        "--pretend",
        "@world",
        *build_exclude_tokens(settings),
    ]
    return [sync, pretend]


def update_system_command(settings: dict, *, is_root: bool) -> str:
    """Shell command string for the "Update system" action.

    The assembled emerge command without ``--pretend``, wrapped in the shell's
    ``time`` keyword so the length of the update can be viewed afterwards
    (SPEC.md). sudo prepended per the sudo rules.

    Returned as a single shell string because ``time`` is a shell builtin/
    keyword, not an executable on a default Gentoo system; it is run via
    /bin/sh (bash on Gentoo), which provides the keyword.

    Round 6: when the exclude box is non-empty, its atoms are appended as a
    single joined ``--exclude`` argument (after @world). shlex.quote keeps
    the joined value as one shell word.
    """
    tokens = [
        *_sudo_prefix(settings, is_root),
        "emerge",
        *build_emerge_flags(settings),
        "@world",
        *build_exclude_tokens(settings),
    ]
    return f"time {' '.join(shlex.quote(token) for token in tokens)}"


def format_command(command: list[str] | str, *, short: bool = False) -> str:
    """Human-readable, shell-copyable form of an assembled command.

    Token lists are quoted with shlex.join (same representation the error log
    uses); shell strings (the ``time``-wrapped update command) are as-is.
    Used by the live preview lines so they show exactly what will run.

    Round 7: ``short=True`` renders the DISPLAY short form — boolean flags
    become their clustered short token (``-avuDN`` in FLAG_MAP order), via
    shorten_flag_tokens. Display-only: real execution tokens are unaffected.
    """
    if isinstance(command, str) and not short:
        return command
    if isinstance(command, str):
        command = shlex.split(command)
    if short:
        command = shorten_flag_tokens(command)
    return shlex.join(command)


#: Round 10: header line shown inside the preview block on BOTH screens
#: (manager interpretation of the developer's mockup — see SPEC round 10).
#: The separator under it is a dashed rule of the same length.
PREVIEW_HEADER = "Current settings"


def wrap_logical_line(text: str, width: int) -> list[str]:
    """Round 24: wrap ONE logical display line into lines of <= width columns.

    Developer-approved rules (option B — word-boundary wrapping):

    - Wrapped lines break at the nearest space BEFORE the wrap width, so
      package names/atoms are never split mid-token.
    - A single token is hard-split ONLY when it cannot fit on a line by
      itself (longer than the width). Chunks are ``width`` columns; the
      algorithm always makes forward progress — no infinite loops, no empty
      lines (width is clamped to >= 1).
    - Hanging indent: when the line has a 'label: ' shape (a colon followed
      by a space), continuation lines are indented to align with the text
      AFTER that colon — e.g. 'Next emerge update ETA: 15 min …' wraps so
      the tail sits under '15 min' (the column right after ': '). Lines
      without a colon wrap with word-boundary rules and NO hanging indent.
      The indent applies only while it leaves room for content
      (colon + 2 < width); on very narrow widths the line wraps plainly.

    Pure function: text in, display lines out. No state, no side effects.
    """
    width = max(1, width)
    if len(text) <= width:
        return [text]
    words = text.split()
    if not words:
        return [text]
    # Hanging indent: the column right after the line's OWN label colon (the
    # first ': ' in the line — 'Check updates : …' uses ' : ' before the
    # colon, and its continuation still aligns under the text after the
    # colon). Only meaningful while it leaves >= 1 content column.
    colon = text.find(": ")
    indent = colon + 2 if colon != -1 and colon + 2 < width else 0
    # Content capacity of the line being built: the FIRST line starts at
    # column 0 and may hold `width` columns; continuation lines start at
    # column `indent` and may hold width - indent.
    cont_capacity = width - indent
    lines: list[str] = []
    current: list[str] = []
    current_len = 0  # content columns used on the current line (no indent)
    capacity = width
    for word in words:
        word_len = len(word)
        if current and current_len + 1 + word_len <= capacity:
            current.append(word)
            current_len += 1 + word_len
            continue
        # The word does not fit on the current line: flush it and start a
        # fresh line with this word.
        if current:
            lines.append(_join_line(current, indent if lines else 0))
            current = []
            current_len = 0
            capacity = cont_capacity if indent else width
        # Fresh line: place the word, hard-splitting an over-long token into
        # capacity-sized chunks (each full chunk becomes its own line; the
        # remainder continues the line being built).
        while word_len > capacity:
            lines.append(_join_line([word[:capacity]], indent if lines else 0))
            word = word[capacity:]
            word_len = len(word)
            capacity = cont_capacity if indent else width
        if word_len:
            current = [word]
            current_len = word_len
    if current:
        lines.append(_join_line(current, indent if lines else 0))
    return lines


def _join_line(words: list[str], indent: int) -> str:
    """Join words with single spaces, prefixing the hanging indent."""
    return (" " * indent if indent else "") + " ".join(words)


def format_preview_block(lines: list[str], width: int | None = None) -> list[str]:
    """Round 10: wrap the preview lines with the 'Current settings' header.

    The developer's mockup shows a ``Current settings`` header row plus a
    dashed separator inside the preview block. Both screens render the header
    identically (round-8 rule: both previews look the same). Markup-escaping
    of the command lines themselves stays with the callers.

    Round 24: when ``width`` is given (the effective wrap width —
    min(console width, TITLE_ART_WIDTH), computed by the screens), each
    content line is wrapped via :func:`wrap_logical_line` so the block breaks
    at word boundaries with a hanging indent instead of hard-wrapping at the
    console edge. The header/separator stay single-line (fixed short
    strings). width=None keeps the old unwrapped behaviour.
    """
    if width is not None:
        lines = [part for line in lines for part in wrap_logical_line(line, width)]
    return [PREVIEW_HEADER, "-" * len(PREVIEW_HEADER), *lines]


def news_read_command(settings: dict, *, is_root: bool, number: int) -> list[str]:
    """Round 12: ``eselect news read <n>`` tokens.

    ``number`` is the number eselect ITSELF gives the item in its list
    output — passed through verbatim, never renumbered on our side
    (``eselect news read <n>`` expects eselect's own list positions; see
    news.NewsItem). sudo is prepended per the SAME rules as every other
    command (non-root + setting on); root needs none. The developer will not
    join the portage group, so reading news — which updates the read-state
    files — needs root on this system.
    """
    return [*_sudo_prefix(settings, is_root), "eselect", "news", "read", str(number)]


def build_preview_lines(
    settings: dict, *, is_root: bool, eix_available: bool
) -> list[str]:
    """The live preview lines shown below the menu / settings list.

    Round 6: computed from the very same command_builder functions used for
    real execution (check_updates_commands / update_system_command) — single
    source of truth, reflecting runtime facts (sudo only when non-root +
    setting enabled; eix detection for the sync line). The "Check updates"
    line shows the FULL truth: sync command && pretend emerge command.
    (SPEC round 7 keeps this full-truth form as the DEFAULT — the developer's
    mockup showed a sync-only variant; that remains an OPEN QUESTION.)

    Round 7: DISPLAY-ONLY short flag forms — the emerge flag tokens are shown
    clustered (``emerge -avuDN @world``) per the developer's request, derived
    from the same FLAG_MAP table via shorten_flag_tokens. The sync command and
    every non-flag token (sudo, --pretend, --exclude, @world) are unchanged;
    the runner never sees these display forms.

    Round 9: the shell's ``time`` wrapper is stripped from the DISPLAYED
    "Update system:" line only — the developer decided it is not essential
    for the user to see. ``update_system_command`` keeps returning the real
    ``time ...`` string (the runner executes it unchanged).
    """
    sync, pretend = check_updates_commands(
        settings, is_root=is_root, eix_available=eix_available
    )
    update = update_system_command(settings, is_root=is_root)
    update_display = format_command(update, short=True)
    if update_display.startswith("time "):
        update_display = update_display.removeprefix("time ")
    return [
        f"Check updates : {format_command(sync)} && {format_command(pretend, short=True)}",
        f"Update system: {update_display}",
    ]