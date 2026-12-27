"""Settings screen (build step 3).

A list navigable with arrow keys; space toggles/marks options with a checkbox
on the left, per SPEC.md. Includes the "Exclude packages" text field and a
"go back to main menu" entry. Every change is persisted immediately to
settings.json in the program folder (see gentoo_update.settings).
"""

from rich.markup import escape
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center, Vertical
from textual.screen import Screen
from textual.widgets import Input, Label, Static

from gentoo_update import runner
from gentoo_update.command_builder import build_preview_lines
from gentoo_update.settings import save_settings

# Row definitions: (kind, settings key, label). Kinds:
#   "bool" — checkbox toggled with space
#   "text" — the exclude-packages text field (Enter focuses it)
#   "back" — go back to the main menu (Enter activates it)
ROWS = [
    ("bool", "ask", "Ask (-a)"),
    ("bool", "verbose", "Verbose (-v)"),
    ("bool", "quiet", "Quiet (-q)"),
    ("bool", "update", "Update (--update / -u)"),
    ("bool", "deep", "Deep (--deep / -D)"),
    ("bool", "newuse", "New use (--newuse / -N)"),
    ("bool", "changed_use", "Changed use (--changed-use)"),
    ("text", "exclude_packages", "Exclude packages"),
    ("bool", "sudo", "Sudo"),
    ("back", None, "Go back to main menu"),
]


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
    """Checkbox list + exclude text field; edits persist to settings.json."""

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

    CSS = """
    /* Shrink-to-content so the Screen's align: center middle (app CSS)
       can centre the whole block; a 1fr wrapper would fill the screen
       and pin everything to the top-left. */
    #settings-wrap {
        width: auto;
        height: auto;
    }

    #settings-box {
        width: auto;
        height: auto;
        padding: 0 1;
    }

    #exclude-label {
        width: auto;
        margin-top: 1;
    }

    /* 100% of the shrink-to-content wrapper, so box/label/input form one
       uniform column that the Screen centres as a whole. */
    #exclude-input {
        width: 100%;
    }

    /* Round 6 live preview, round 8: the preview block lives OUTSIDE the
       shrink-to-content settings column (its own single-child Center on the
       screen), width: auto shrink-wraps the longest line so nothing wraps —
       it looks exactly like the main-menu preview: one left-aligned block,
       centered as a whole in the console. */
    #preview-box {
        width: auto;
        height: auto;
        margin-top: 1;
    }
    """

    def __init__(self, settings: dict) -> None:
        super().__init__()
        # The live settings dict owned by the App; mutated in place and saved
        # to settings.json on every change.
        self._settings = settings
        self._selected = 0

    def compose(self) -> ComposeResult:
        # Round 8: two independently centered blocks, each in its own
        # single-child Center (Textual's container align shifts a GROUP of
        # children by one common offset — it never centers children
        # individually, so a Center with extra siblings would pin them to the
        # group's left edge). The settings column keeps its shrink-to-content
        # width; the preview becomes its own width:auto block, matching the
        # main-menu preview exactly.
        with Center():
            with Vertical(id="settings-wrap"):
                yield Static(self._render_list(), id="settings-box")
                yield Label("Exclude packages:", id="exclude-label")
                yield ExcludeInput(
                    placeholder="comma-separated, e.g.: firefox, gcc",
                    id="exclude-input",
                    value=str(self._settings.get("exclude_packages", "")),
                )
        with Center():
            yield Static(self._render_preview(), id="preview-box")

    def on_mount(self) -> None:
        self._refresh_preview()

    def _render_preview(self) -> str:
        """What each action will actually run, from the real command builder.

        Single source of truth: command_builder.build_preview_lines (which
        calls the very functions used for real execution), reflecting runtime
        facts (root, eix detection). Updates live on every settings change.
        """
        lines = build_preview_lines(
            self._settings,
            is_root=runner.is_root(),
            eix_available=runner.eix_sync_available(),
        )
        return "\n".join(escape(line) for line in lines)

    def _refresh_preview(self) -> None:
        self.query_one("#preview-box", Static).update(self._render_preview())

    # -- rendering ---------------------------------------------------------

    def _row_text(self, kind: str, key: str | None, label: str) -> str:
        if kind == "bool":
            mark = "[x]" if self._settings[key] else "[ ]"
            return f"{mark} {label}"
        if kind == "text":
            return f"    {label}"
        return f"    {label}"  # back

    def _render_list(self) -> str:
        texts = [self._row_text(*row) for row in ROWS]
        width = max(len(text) for text in texts) + 4
        border = "=" * width
        lines = [border]
        for index, text in enumerate(texts):
            # Pad on the plain text first (display width), then escape so that
            # the literal "[x]"/"[ ]" checkbox markers survive Rich markup
            # parsing instead of being eaten as style tags.
            line = f"= {text}".ljust(width - 1) + "="
            line = escape(line)
            if index == self._selected:
                line = f"[reverse]{line}[/]"
            lines.append(line)
        lines.append(border)
        return "\n".join(lines)

    def _refresh(self) -> None:
        self.query_one("#settings-box", Static).update(self._render_list())

    # -- navigation -------------------------------------------------------

    def action_previous(self) -> None:
        self._selected = (self._selected - 1) % len(ROWS)
        self._refresh()

    def action_next(self) -> None:
        self._selected = (self._selected + 1) % len(ROWS)
        self._refresh()

    # -- activation -------------------------------------------------------

    def action_toggle(self) -> None:
        """Space: toggle a checkbox."""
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