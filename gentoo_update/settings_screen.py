"""Settings screen (build step 3, restructured round 10).

ONE box with non-selectable section header rows (developer point 7):
``- Emerge options -`` (Ask, Verbose, Quiet, Update, Deep, New use, Changed
use, Sudo, Exclude packages), then ``- Flatpak -`` (Auto-confirm), then
``- Other -`` (Record build times (qlop), Go back to main menu). Round 14
developer directive: ``- Other -`` is ALWAYS the last section. Navigation
skips the headers; space/enter/escape keep their existing meanings. The
exclude-packages Input renders directly under its row (the old detached
"Exclude packages:" label is gone). Every change
is persisted immediately to settings.json in the program folder (see
gentoo_update.settings).
"""

from rich.markup import escape
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center, Horizontal, Vertical
from textual.events import Resize
from textual.screen import Screen
from textual.widgets import Input, Static

from gentoo_update import runner
from gentoo_update.command_builder import build_preview_lines, format_preview_block
from gentoo_update.settings import save_settings


def _format_row_text(kind: str, key: str | None, label: str, settings: dict) -> str:
    """Plain display text of a settings row, WITHOUT box decoration.

    Module-level so the box width can be computed at import time (below) —
    the row texts have fixed length at runtime (checkbox marks "[x]"/"[ ]"
    are both 3 chars), so the settings box geometry is a constant.
    """
    if kind == "bool":
        mark = "[x]" if settings.get(key) else "[ ]"
        return f"{mark} {label}"
    if kind == "header":
        # Section header: rendered with the box decoration but never
        # selectable/highlighted (navigation skips it).
        return label
    return f"    {label}"  # text/action/back rows: aligned, no marker


# Row definitions: (kind, settings key, label). Kinds:
#   "header" — non-selectable section header row (navigation skips it)
#   "bool"   — checkbox toggled with space
#   "text"   — the exclude-packages text field (Enter/Space focuses it; the
#              Input widget renders directly under this row)
#   "action" — user-triggered action row (Enter runs it)
#   "back"   — go back to the main menu (Enter activates it)
ROWS = [
    ("header", None, "- Emerge options -"),
    ("bool", "ask", "Ask (-a)"),
    ("bool", "verbose", "Verbose (-v)"),
    ("bool", "quiet", "Quiet (-q)"),
    ("bool", "update", "Update (--update / -u)"),
    ("bool", "deep", "Deep (--deep / -D)"),
    ("bool", "newuse", "New use (--newuse / -N)"),
    ("bool", "changed_use", "Changed use (--changed-use)"),
    ("bool", "sudo", "Sudo"),
    ("text", "exclude_packages", "Exclude packages"),
    # Round 13 added the flatpak section; round 14 (developer directive) moved
    # it directly after '- Emerge options -' so '- Other -' is ALWAYS last.
    ("header", None, "- Flatpak -"),
    ("bool", "flatpak_auto_confirm", "Auto-confirm (-y)"),
    ("header", None, "- Other -"),
    ("action", None, "Record build times (qlop)"),
    ("back", None, "Go back to main menu"),
]

# Content width of the settings box (row texts + the "= " prefix and the
# closing "="). Round 11: the exclude field row must match this width exactly
# so the box reads as ONE continuous '='-bordered column through the field.
_BOX_WIDTH = max(len(_format_row_text(*row, {})) for row in ROWS) + 4
# Widget width of the box Statics = content + padding: 0 1 (one column each
# side). #exclude-row matches this so its '=' flanks land in the box's '='
# columns.
_BOX_WIDGET_WIDTH = _BOX_WIDTH + 2


class ExcludeInput(Input):
    """Text field for the comma-separated exclude-packages list.

    While focused it captures up/down/enter/escape itself so that the screen's
    list-navigation bindings don't interfere with typing. Enter or Escape blurs
    the field, returning to list navigation. Printable keys (including space)
    are consumed by Input automatically — Textual filters matching screen/app
    bindings while this widget has focus.
    """

    BINDINGS = [
        Binding("up", "noop", show=False),
        Binding("down", "noop", show=False),
        Binding("enter", "leave_field", show=False),
        Binding("escape", "leave_field", show=False),
    ]

    def action_noop(self) -> None:
        """Swallow up/down while typing so the list selection stays put."""

    def action_leave_field(self) -> None:
        self.blur()


class SettingsScreen(Screen):
    """Sectioned checkbox list + exclude text field; edits persist to settings.json."""

    # Disable Textual's auto-focus so the screen's own bindings (arrow keys,
    # space, enter) drive list navigation first. The exclude field only gets
    # focus when its row is activated (Enter/Space) or clicked.
    AUTO_FOCUS = "#__no_auto_focus__"

    BINDINGS = [
        Binding("up", "previous", show=False),
        Binding("down", "next", show=False),
        Binding("space", "toggle", show=False),
        Binding("enter", "activate", show=False),
        # Escape is a global back key here (developer decision 2026-12-26).
        # While the exclude field has focus, the widget's own escape binding
        # wins and only blurs the field (see ExcludeInput).
        Binding("escape", "go_back", show=False),
    ]

    # f-string: {_BOX_WIDGET_WIDTH} interpolates the constant box width so
    # the exclude field row matches the box Statics exactly.
    CSS = f"""
    /* Shrink-to-content so the Screen's align: center middle (app CSS)
       can centre the whole block; a 1fr wrapper would fill the screen
       and pin everything to the top-left. */
    #settings-wrap {{
        width: auto;
        height: auto;
    }}

    /* Round 10: the box is rendered as TWO Statics (top section above the
       exclude field row, bottom section below it) sharing one width, so the
       column stays uniform: header/rows, the field row, then the sections
       below it (round 14 order: "- Flatpak -", then "- Other -" last). */
    #settings-box,
    #settings-box-bottom {{
        width: auto;
        height: auto;
        padding: 0 1;
    }}

    /* Round 11 (developer): the exclude field row must carry '=' borders on
       BOTH sides like the other box rows, so the box reads as one continuous
       bordered column. The Input itself goes borderless (compact=True) and
       is flanked by "=" Statics inside this Horizontal row. The row width
       matches the box widget width (content width + 1 padding column each
       side), and the row's own padding: 0 1 puts the flanking '=' exactly
       in the box's '=' columns. */
    #exclude-row {{
        width: {_BOX_WIDGET_WIDTH};
        height: 1;
        padding: 0 1;
    }}

    #exclude-row > Static {{
        width: 1;
        height: 1;
    }}

    /* Round 14 (developer): the field's content must start at the SAME
       column as the "[x]"/"[ ]" markers of the box rows (one space between
       the left '=' and the content) and leave one space before the right
       '='. The rows carry a space after their '=' ("= {{text}}" format), so
       the field gets a one-column margin on BOTH sides: its content area is
       then exactly as wide as the rows' content column (between the two '='
       flanks) and starts one column in, matching the marker column. */
    #exclude-input {{
        width: 1fr;
        margin: 0 1;
    }}

    /* Round 6 live preview, round 8: the preview block lives OUTSIDE the
       shrink-to-content settings column (its own single-child Center on the
       screen), width: auto shrink-wraps the longest line so nothing wraps —
       it looks exactly like the main-menu preview: one left-aligned block,
       centered as a whole in the console. */
    #preview-box {{
        width: auto;
        height: auto;
        margin-top: 1;
    }}
    """

    def __init__(self, settings: dict) -> None:
        super().__init__()
        # The live settings dict owned by the App; mutated in place and saved
        # to settings.json on every change.
        self._settings = settings
        # Round 10: start on the first SELECTABLE row (ROWS[0] is a header).
        self._selected = next(
            index for index, row in enumerate(ROWS) if row[0] != "header"
        )

    def compose(self) -> ComposeResult:
        # Round 8: each centered block gets its OWN single-child Center.
        # Round 10: the settings column is split around the exclude field row
        # so the field renders directly under its row (inside the column),
        # and the detached "Exclude packages:" label is gone.
        # Round 11: the field row is a Horizontal with '=' flanks matching the
        # box rows, so the box reads as one continuous bordered column.
        with Center():
            with Vertical(id="settings-wrap"):
                yield Static(self._render_top(), id="settings-box")
                with Horizontal(id="exclude-row"):
                    yield Static("=", id="exclude-border-left")
                    yield ExcludeInput(
                        placeholder="comma-separated, e.g.: firefox, gcc",
                        id="exclude-input",
                        value=str(self._settings.get("exclude_packages", "")),
                        compact=True,
                    )
                    yield Static("=", id="exclude-border-right")
                yield Static(self._render_bottom(), id="settings-box-bottom")
        with Center():
            yield Static(self._render_preview(), id="preview-box")

    def on_mount(self) -> None:
        self._refresh_preview()

    def _wrap_width(self) -> int:
        """Round 24: the effective wrap width — min(console width,
        TITLE_ART_WIDTH), the SAME rule the main menu uses (both previews
        must look the same, round-8 rule). TITLE_ART_WIDTH is derived from
        TITLE_ART in menu_screen; the import is function-level because
        menu_screen imports this module at module level (circular import).
        """
        from gentoo_update.menu_screen import TITLE_ART_WIDTH

        return min(self.app.size.width, TITLE_ART_WIDTH)

    def on_resize(self, event: Resize) -> None:
        # Round 24: the preview block wraps at the effective width —
        # re-render on resize so the wrapping follows the window live
        # (same mechanism as MenuScreen.on_resize).
        self._refresh_preview()

    def _render_preview(self) -> str:
        """What each action will actually run, from the real command builder.

        Single source of truth: command_builder.build_preview_lines (which
        calls the very functions used for real execution), reflecting runtime
        facts (root, eix detection). Updates live on every settings change.
        Round 10: wrapped with the 'Current settings' header + dashed
        separator — identical to the main-menu preview block.
        Round 24: content lines wrap at the effective width (word-boundary
        breaks + hanging indent) — identical to the main-menu preview block.
        """
        lines = build_preview_lines(
            self._settings,
            is_root=runner.is_root(),
            eix_available=runner.eix_sync_available(),
        )
        lines = format_preview_block(lines, self._wrap_width())
        return "\n".join(escape(line) for line in lines)

    def _refresh_preview(self) -> None:
        self.query_one("#preview-box", Static).update(self._render_preview())

    # -- rendering ---------------------------------------------------------

    def _row_text(self, kind: str, key: str | None, label: str) -> str:
        return _format_row_text(kind, key, label, self._settings)

    def _render_rows(self, indices: list[int], width: int, *, top: bool, bottom: bool) -> str:
        lines: list[str] = []
        if top:
            lines.append("=" * width)
        for index in indices:
            text = self._row_text(*ROWS[index])
            # Pad on the plain text first (display width), then escape so that
            # the literal "[x]"/"[ ]" checkbox markers survive Rich markup
            # parsing instead of being eaten as style tags.
            line = f"= {text}".ljust(width - 1) + "="
            line = escape(line)
            if index == self._selected:
                line = f"[reverse]{line}[/]"
            lines.append(line)
        if bottom:
            lines.append("=" * width)
        return "\n".join(lines)

    def _box_width(self) -> int:
        # Constant at runtime (see _BOX_WIDTH): the box widget is 2 columns
        # wider than the content (padding: 0 1) — #exclude-row matches that.
        return _BOX_WIDTH

    def _render_top(self) -> str:
        """Top box half: everything up to and including the exclude row."""
        stop = next(index for index, row in enumerate(ROWS) if row[0] == "text")
        return self._render_rows(
            list(range(stop + 1)), self._box_width(), top=True, bottom=False
        )

    def _render_bottom(self) -> str:
        """Bottom box half: everything after the exclude row."""
        stop = next(index for index, row in enumerate(ROWS) if row[0] == "text")
        return self._render_rows(
            list(range(stop + 1, len(ROWS))), self._box_width(), top=False, bottom=True
        )

    def _refresh(self) -> None:
        self.query_one("#settings-box", Static).update(self._render_top())
        self.query_one("#settings-box-bottom", Static).update(self._render_bottom())

    # -- navigation -------------------------------------------------------

    def _move_selection(self, step: int) -> None:
        """Round 10: move to the next/previous SELECTABLE row (headers skipped)."""
        selectable = [index for index, row in enumerate(ROWS) if row[0] != "header"]
        current = selectable.index(self._selected)
        self._selected = selectable[(current + step) % len(selectable)]
        self._refresh()

    def action_previous(self) -> None:
        self._move_selection(-1)

    def action_next(self) -> None:
        self._move_selection(1)

    # -- activation -------------------------------------------------------

    def action_toggle(self) -> None:
        """Space: toggle a checkbox (no-op on header/action/back rows)."""
        kind, key, _label = ROWS[self._selected]
        if kind == "bool":
            self._settings[key] = not self._settings[key]
            self._save_and_refresh()
        elif kind == "text":
            # Space on the text-field row focuses it, same as Enter.
            self.query_one("#exclude-input", ExcludeInput).focus()

    def action_activate(self) -> None:
        """Enter: activate the selected entry."""
        kind = ROWS[self._selected][0]
        if kind == "text":
            self.query_one("#exclude-input", ExcludeInput).focus()
        elif kind == "action":
            # Round 10: user-triggered qlop import/seeding of build_times.json
            # (full history — no -l). Runs suspended so the sudo password
            # prompt works; best-effort, silent on failure (app philosophy).
            runner.collect_build_times(self.app, last_action=False)
        elif kind == "back":
            self.app.pop_screen()

    def action_go_back(self) -> None:
        """Escape: return to the main menu from anywhere on this screen."""
        self.app.pop_screen()

    def _save_and_refresh(self) -> None:
        save_settings(self._settings)
        self._refresh()
        self._refresh_preview()

    # -- exclude field events ------------------------------------------------

    def on_input_changed(self, event: Input.Changed) -> None:
        """Persist the exclude list as it is typed."""
        if event.input.id == "exclude-input":
            self._settings["exclude_packages"] = event.value
            save_settings(self._settings)
            self._refresh_preview()

    def on_input_focused(self, event: Input.Focused) -> None:
        """Keep the list highlight in sync when the field gets focus (e.g. by click)."""
        if event.input.id == "exclude-input":
            for index, row in enumerate(ROWS):
                if row[0] == "text":
                    self._selected = index
                    break
            self._refresh()