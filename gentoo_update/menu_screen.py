"""Main menu screen: bordered, navigable list; Exit quits (build step 2).

Moved out of the App class in build step 3 so its key bindings live on this
screen only — they must not fire while another screen (e.g. Settings) is open.

Build step 4: items 1-2 now run real commands via gentoo_update.runner
(suspend/resume execution assembled from settings).
"""

from rich.markup import escape
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center
from textual.events import Resize, ScreenResume
from textual.screen import Screen
from textual.widgets import Static

from gentoo_update import build_times, runner, update_state
from gentoo_update.command_builder import (
    build_preview_lines,
    format_preview_block,
    wrap_logical_line,
)
from gentoo_update.news_screen import NewsScreen
from gentoo_update.settings_screen import SettingsScreen
from gentoo_update.updates_screen import UpdatesScreen

# Round 12: the menu is DYNAMIC. The base entries, in order; a 'news' entry
# ('News : N', the developer's format) is inserted at POSITION 2 whenever
# unread eselect news exists, and round 13 adds an 'Update flatpak' entry
# (always visible while the flatpak binary exists) directly after Update
# system. Both push Settings/Exit down and renumber every label. Number-key
# bindings map to positions in the CURRENT entry list (see
# action_select_index / the '5' and '6' bindings).
_MENU_LABELS = {
    "check": "Check updates",
    # Round 20: visible ONLY while the persisted update state holds >=1
    # package (update_state.json) — inserted directly after 'check'.
    "show_updates": "Show updates",
    "update": "Update system",
    "settings": "Settings",
    "exit": "Exit",
}

# Inner width of the menu box (matches the ASCII mockup in SPEC.md).
_BOX_WIDTH = 22


def derive_eta_text(settings: dict) -> str | None:
    """Round 23: the main-menu ETA line DERIVED from the live sources —
    the persisted state file, build_times.json and the settings exclude field.

    This is the single exclusion-aware ETA derivation: the startup path
    (app.py) and every menu refresh (``MenuScreen._refresh_eta``, which
    runs on mount and on every screen resume) go through it, so the line
    can never disagree with the state file or the exclude field — excluding
    a pending package (Show updates 'e' toggle, settings field edit) drops
    it from the estimate live and un-excluding raises it again.

    Returns None when no persisted state exists: the stored ``app.eta_text``
    (the default line, or a same-session 'no updates available' line the
    runner set) is then left alone — the app never derives one from nothing
    (round 18 rule: 'no updates' is never remembered).
    """
    state = update_state.load_state()
    if state is None:
        return None
    pending, excluded = build_times.filter_excluded(state["packages"], settings)
    return build_times.format_eta_text(
        build_times.load_build_times(),
        pending,
        note=update_state.staleness_note(
            state["checked_at"], update_state.now_local()
        ),
        excluded=excluded,
    )


def _pending_updates_present() -> bool:
    """Round 20: True while the persisted update state holds >=1 package.

    The state FILE is the single source of truth (load_state already degrades
    missing/corrupt/empty-list to None) — the same source the startup ETA
    line uses, so the menu entry and the ETA line can never disagree."""
    return update_state.load_state() is not None


# Round 16 (developer): the main-menu title is the developer-supplied
# 6-line ASCII-art block reading 'Gentoo Update Tool', embedded VERBATIM
# as a raw triple-quoted string (the art contains backslashes; r""" keeps
# them literal — no escaping games, and tests/test_menu_title.py checks the
# constant byte-for-byte against an inlined expected copy). The art's own
# leading spaces keep the letter shapes intact; widest line: 96 columns.
# Single source of truth: swapping the title style later = replacing this
# constant.
TITLE_ART = r"""   ______           __                  __  __          __      __          ______            __
  / ____/__  ____  / /_____  ____      / / / /___  ____/ /___ _/ /____     /_  __/___  ____  / /
 / / __/ _ \/ __ \/ __/ __ \/ __ \    / / / / __ \/ __  / __ `/ __/ _ \     / / / __ \/ __ \/ /
/ /_/ /  __/ / / / /_/ /_/ / /_/ /   / /_/ / /_/ / /_/ / /_/ / /_/  __/    / / / /_/ / /_/ / /
\____/\___/_/ /_/\__/\____/\____/    \____/ .___/\__,_/\__,_/\__/\___/    /_/  \____/\____/_/
                                         /_/"""

# Round 17 (developer): the art is clipped at the right edge on terminals
# narrower than its widest line. The title is WIDTH-ADAPTIVE: below the art's
# width a plain bold text line is shown instead. The threshold is DERIVED
# from TITLE_ART itself (its longest line) — no magic number.
TITLE_ART_WIDTH = max(len(line) for line in TITLE_ART.splitlines())
FALLBACK_TITLE = "[bold]Gentoo Update Tool[/bold]"


class MenuScreen(Screen):
    """Main menu: arrow keys to move, Enter/number key to select."""

    CSS = """
    /* Round 15 (developer): the app's name above the menu box — centered,
       NOT selectable (a plain Static: not focusable, and the number-key
       bindings map to _menu_kinds() positions, which it never touches).
       Round 16: the content is the 6-line ASCII-art TITLE_ART constant.
       Its own single-child Center, same as every other block. */
    #title-box {
        width: auto;
        height: auto;
        margin-bottom: 1;
    }

    #menu-box {
        width: auto;
        height: auto;
        padding: 0 1;
    }

    /* Round 6 live preview: shown below the menu box. Round 8 (developer):
       the two lines form ONE left-aligned text block, centered as a whole —
       width: auto shrink-wraps the longest line (no per-line centering), and
       the block's own single-child Center wrapper centers it in the console,
       exactly like the menu box above. */
    #preview-box {
        width: auto;
        height: auto;
        margin-top: 1;
        padding: 0 1;
    }

    /* Round 11 (developer): the ETA line sits between the menu box and the
       preview block and reads as part of the preview's visual family — plain
       text, same shrink-to-fit styling, sharing the preview block's LEFT EDGE
       (both Statics live in ONE Center, so they start at the same column).
       It is no longer a separately-bordered '=' box. */
    #eta-box {
        width: auto;
        height: auto;
        margin-top: 1;
        padding: 0 1;
    }
    """

    BINDINGS = [
        Binding("up", "previous", show=False),
        Binding("down", "next", show=False),
        Binding("enter", "select", show=False),
        Binding("1", "select_index(0)", show=False),
        Binding("2", "select_index(1)", show=False),
        Binding("3", "select_index(2)", show=False),
        Binding("4", "select_index(3)", show=False),
        # Round 12: with unread news the menu has FIVE entries — '5' selects
        # the last (Exit). Without the news entry the index is out of range
        # and the key is simply ignored (action_select_index guards it).
        Binding("5", "select_index(4)", show=False),
        # Round 13: with the flatpak entry too (and news), the menu has SIX
        # entries — '6' selects Exit; out-of-range presses are ignored.
        Binding("6", "select_index(5)", show=False),
        # Round 20: with the 'Show updates' entry too (and news + flatpak),
        # the menu has SEVEN entries — '7' selects Exit; out-of-range
        # presses are ignored (action_select_index guards them).
        Binding("7", "select_index(6)", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._selected = 0

    def compose(self) -> ComposeResult:
        # Round 8: each centered block gets its OWN single-child Center.
        # Textual's container `align` shifts a GROUP of children by one common
        # offset (see textual/_arrange.py) — it never centers children
        # individually — so a container holding more than one widget can only
        # center them as a block. One Center per block is the reliable way to
        # center each block independently (verified headlessly in the tests).
        #
        # Round 11: the ETA line and the preview block share ONE Center —
        # both shrink-to-fit Statics then start at the group's left edge, so
        # the ETA line shares the preview block's left column exactly
        # (verified headlessly: same x for both widgets).
        with Center():
            yield Static(self._title_content(), id="title-box")
        with Center():
            yield Static(self._render_menu(), id="menu-box")
        with Center():
            yield Static(self._render_eta(), id="eta-box")
            yield Static(self._render_preview(), id="preview-box")

    def on_mount(self) -> None:
        self._refresh_preview()
        self._refresh_eta()

    def _title_content(self) -> str:
        """Round 17: the width-adaptive main-menu title. Below the art's
        width (TITLE_ART_WIDTH, derived from TITLE_ART's longest line) a plain
        bold text line 'Gentoo Update Tool' is shown instead of the art; at or
        above it, the art. Main-menu only."""
        if self.app.size.width < TITLE_ART_WIDTH:
            return FALLBACK_TITLE
        return TITLE_ART

    def _refresh_title(self) -> None:
        self.query_one("#title-box", Static).update(self._title_content())

    def on_resize(self, event: Resize) -> None:
        # Round 17: live swap on window resize, BOTH directions — narrow ->
        # text line, wide -> art. (Also refreshed on screen resume, in case
        # the terminal was resized while another screen was open.)
        # Round 24: the preview block and the ETA line wrap at the effective
        # width (min(console width, TITLE_ART_WIDTH)) — re-render them too
        # so the wrapping follows the window live.
        self._refresh_title()
        self._refresh_preview()
        self._refresh_eta()

    def _wrap_width(self) -> int:
        """Round 24: the effective wrap width for the preview block and the
        ETA line — min(console width, TITLE_ART_WIDTH). Developer's rule:
        when the ASCII art is visible, the art's edges ARE the design edges;
        when the window is too small for the art, the window width is the
        edge. TITLE_ART_WIDTH is derived from TITLE_ART itself — no magic
        number."""
        return min(self.app.size.width, TITLE_ART_WIDTH)

    def on_screen_resume(self, event: ScreenResume) -> None:
        # Round 6: settings may have changed while the settings screen was
        # open — refresh the live preview on the way back. Round 10: also
        # refresh the ETA box (a check-updates run may have updated it).
        # Round 12: the news entry may have appeared/disappeared while another
        # screen was open (news read, or check-updates refreshed the count)
        # — clamp the selection and re-render the menu from the CURRENT list.
        self._selected = min(self._selected, max(0, len(self._menu_kinds()) - 1))
        self._refresh_menu()
        self._refresh_title()
        self._refresh_preview()
        self._refresh_eta()

    def _menu_kinds(self) -> list[str]:
        """The CURRENT menu entries, in order (round 12: dynamic — the 'news'
        entry sits at position 2 while unread news exists; round 13: the
        'flatpak' entry sits directly after Update system whenever the flatpak
        binary is present, regardless of the update count)."""
        kinds = ["check"]
        if _pending_updates_present():
            # Round 20: directly after 'Check updates' (developer-approved
            # position). Source of truth: the state FILE itself — so the entry
            # appears/disappears exactly with the persisted state (check
            # writes it, a successful update-system clears it, corrupt/empty
            # degrades to hidden).
            kinds.append("show_updates")
        if self.app.news_items:
            kinds.append("news")
        kinds.append("update")
        if getattr(self.app, "flatpak_present", False):
            kinds.append("flatpak")
        return kinds + ["settings", "exit"]

    def _render_preview(self) -> str:
        """What each action will actually run, from the real command builder.

        Single source of truth: the lines come from command_builder's
        build_preview_lines (which calls the very functions used for real
        execution), reflecting runtime facts (root, eix detection). Escaped so
        that atoms containing markup-sensitive characters render literally.
        """
        lines = build_preview_lines(
            self.app.settings,
            is_root=runner.is_root(),
            eix_available=runner.eix_sync_available(),
        )
        # Round 10: 'Current settings' header + dashed separator inside the
        # preview block (both screens — format_preview_block).
        # Round 24: content lines wrap at the effective width (word-boundary
        # breaks + hanging indent) instead of hard-wrapping at the console
        # edge mid-token.
        lines = format_preview_block(lines, self._wrap_width())
        return "\n".join(escape(line) for line in lines)

    def _render_eta(self) -> str:
        """Round 11: the ETA line — plain text, same family as the preview.

        The developer: the ETA line must look like the preview block and share
        its left edge — no longer a separate "="-bordered box. The text itself
        lives on the App (``app.eta_text``); the runner sets it after
        check-updates (real estimate) and resets it after a successful
        update-system run. Left-edge sharing comes from the layout: this
        Static sits in the SAME Center as #preview-box (see compose), so both
        shrink-to-fit widgets start at the group's left edge.

        Round 24: the line obeys the same wrap rules as the preview lines —
        effective width min(console width, TITLE_ART_WIDTH), word-boundary
        breaks, hanging indent aligned under the text after the line's own
        label colon (developer: 'even the ETA line if it ever gets to long').
        """
        text = getattr(self.app, "eta_text", "")
        return "\n".join(escape(line) for line in wrap_logical_line(text, self._wrap_width()))

    def _refresh_eta(self) -> None:
        # Round 23: while a persisted state exists, the line is DERIVED from
        # the live sources on every refresh — the exclude field may have
        # changed since the last computation (Show updates 'e' toggle, the
        # settings exclude field), so the estimate and the '(+N excluded)'
        # hint follow immediately on screen resume. With no state file the
        # stored app.eta_text (default line, or a same-session 'no updates
        # available' line) is left untouched — derive_eta_text returns None.
        derived = derive_eta_text(self.app.settings)
        if derived is not None:
            self.app.eta_text = derived
        self.query_one("#eta-box", Static).update(self._render_eta())

    def _refresh_preview(self) -> None:
        self.query_one("#preview-box", Static).update(self._render_preview())

    def _menu_content_width(self) -> int:
        """Row width of the menu box: the fixed _BOX_WIDTH, widened only when
        a label needs more room (round 13: 'Update flatpak: no updates
        available' is longer than the classic four entries). Same formula as
        the settings box: content + '= ' prefix + closing '='."""
        widest = max(
            len(f"{index + 1}. {self._menu_label(kind)}")
            for index, kind in enumerate(self._menu_kinds())
        )
        return max(_BOX_WIDTH, widest + 4)

    def _render_menu(self) -> str:
        width = self._menu_content_width()
        border = "=" * width
        kinds = self._menu_kinds()
        lines = [border]
        for index, kind in enumerate(kinds):
            # Labels are numbered from the CURRENT list — renumbering back
            # happens automatically when the news entry disappears.
            label = self._menu_label(kind)
            line = f"= {index + 1}. {label}".ljust(width - 1) + "="
            if index == self._selected:
                line = f"[reverse]{line}[/]"
            lines.append(line)
        lines.append(border)
        return "\n".join(lines)

    def _menu_label(self, kind: str) -> str:
        if kind == "news":
            # Developer's format (SPEC round 12): "News : N" — the count of
            # unread items; refreshed after each read.
            return f"News : {len(self.app.news_items)}"
        if kind == "flatpak":
            # Developer's exact wording (SPEC round 13): the entry is ALWAYS
            # visible while flatpak exists; the label reflects the background
            # check state.
            count = getattr(self.app, "flatpak_updates", 0)
            if count > 0:
                return f"Update flatpak: {count} available"
            return "Update flatpak: no updates available"
        return _MENU_LABELS[kind]

    def _refresh_menu(self) -> None:
        self.query_one("#menu-box", Static).update(self._render_menu())

    def action_previous(self) -> None:
        self._selected = (self._selected - 1) % len(self._menu_kinds())
        self._refresh_menu()

    def action_next(self) -> None:
        self._selected = (self._selected + 1) % len(self._menu_kinds())
        self._refresh_menu()

    def action_select_index(self, index: int) -> None:
        # Round 12: number keys map to positions in the CURRENT entry list —
        # e.g. '2' means the News entry while unread news exists, and
        # Update system otherwise. Out-of-range presses (e.g. '5' while the
        # news entry is absent) are ignored.
        kinds = self._menu_kinds()
        if not 0 <= index < len(kinds):
            return
        self._selected = index
        self._refresh_menu()
        self.action_select()

    def action_select(self) -> None:
        kind = self._menu_kinds()[self._selected]
        if kind == "exit":
            self.app.exit()
        elif kind == "settings":
            # Open the settings screen; going back pops it and returns here
            # (ScreenResume refreshes the preview lines on the way back).
            self.app.push_screen(SettingsScreen(self.app.settings))
        elif kind == "news":
            # Round 12: the unread-news submenu (dynamic menu entry).
            self.app.push_screen(NewsScreen())
        elif kind == "show_updates":
            # Round 20: the pending-updates list ('e' toggles the exclude
            # field; Enter on a package row is a deliberate no-op).
            self.app.push_screen(UpdatesScreen())
        elif kind == "flatpak":
            # Round 13: the real `flatpak update -u` (+ -y when the settings
            # toggle is on) — a single action, no submenu (unlike news).
            runner.run_flatpak_update(self.app)
        elif kind == "check":
            runner.run_check_updates(self.app)
        elif kind == "update":
            runner.run_update_system(self.app)
