"""eselect news integration (round 12): detection and output parsing.

Pure logic lives here (parsing ``eselect news list`` output); command
ASSEMBLY for the read action lives in command_builder (it reuses the one
sudo-rule helper), and EXECUTION (suspend/temp-file/less) lives in runner —
the established architecture split.

DETECTION (developer decision round 12): ``eselect news list`` — needs NO
sudo (the news state files /var/lib/gentoo/news/news-*.{unread,read} are
world-readable). eix-sync provides nothing news-related; eselect is the
source. News arrives with the tree sync, so checks happen at app startup and
after the sync step of check-updates. Update-system does not sync → no news
check there.

GRACEFUL: eselect missing or the command failing → no news menu item, no
crash (same philosophy as the eix fallback).

HARD RULE honoured: ``eselect news read`` (mutates system state) is NEVER
run during development — tests parse SYNTHETIC fixtures only; the developer
verifies the real read flow in the finished app.
"""

import re
import subprocess
from dataclasses import dataclass

# eselect highlights the unread 'N' marker with ANSI colour when attached to
# a tty. The app captures via a pipe, so colour is normally absent — stripping
# is cheap insurance and keeps the parser correct either way.
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# An eselect list entry line: leading spaces, the item's eselect number in
# [brackets], then the entry text. The 'News items:' header and the
# '(none found)' line carry no bracket and are ignored by this pattern.
_ENTRY_RE = re.compile(r"^\s*\[(\d+)\](.*)$")


@dataclass(frozen=True)
class NewsItem:
    """One entry of ``eselect news list``.

    ``number`` is the number eselect ITSELF gives the item (e.g. [21],
    [26], [33]) — never renumbered on our side, because
    ``eselect news read <n>`` expects eselect's own list positions
    (verified in /usr/share/eselect/modules/news.eselect: do_read indexes
    the very same find_items list that do_list numbers).
    """

    number: int
    unread: bool
    text: str  # the entry text WITHOUT the 'N' marker: "date  title"


def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences (colour) from eselect output."""
    return _ANSI_RE.sub("", text)


def parse_news_list(output: str) -> list[NewsItem]:
    """Parse ``eselect news list`` stdout into its entries.

    Lines look like::

        News items:
          [1]      2018-08-07  Migration required for OpenSSH with LDAP
          [2]   N  2019-05-23  Change of ACCEPT_LICENSE default

    Read items have blanks where unread items carry the 'N' marker column
    (right after the [n] bracket, separated by eselect's own padding).
    ``NewsItem.text`` is the entry text without the 'N' marker — the
    submenu shows exactly this, so the 'N' never appears there.
    """
    items: list[NewsItem] = []
    for line in strip_ansi(output).splitlines():
        match = _ENTRY_RE.match(line)
        if match is None:
            continue
        number = int(match.group(1))
        rest = match.group(2)
        # The marker column: unread entries carry 'N' after the bracket's
        # padding; read entries carry blanks there.
        stripped = rest.lstrip()
        unread = stripped.startswith("N") and (
            len(stripped) == 1 or stripped[1].isspace()
        )
        text = stripped[1:].lstrip() if unread else stripped
        items.append(NewsItem(number=number, unread=unread, text=text))
    return items


def unread_items() -> list[NewsItem]:
    """Run ``eselect news list`` and return the UNREAD items.

    Needs NO sudo (world-readable state files). Graceful by design: eselect
    missing (OSError) simply yields no items — the news menu item then stays
    hidden, exactly like the eix fallback.

    The EXIT CODE IS DELIBERATELY IGNORED (bug fix, developer-tested round 12):
    eselect's news module ends do_list with
    ``[[ ${n} -eq 0 ]] && ... write_kv_list_entry ...`` — a function's exit
    status is its last command's, so ``eselect news list`` exits 1 exactly
    WHEN NEWS ITEMS EXIST (and 0 when there are none). Gating on the exit
    code therefore hid the News menu whenever there was news to read.
    STDOUT is the source of truth: the parser only matches '[n]' entry lines,
    so error output without entries still yields [] gracefully.
    """
    try:
        proc = subprocess.run(
            ["eselect", "news", "list"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return [item for item in parse_news_list(proc.stdout) if item.unread]