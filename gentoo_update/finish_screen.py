"""Finish flow screen (build step 6).

Per SPEC.md: after "check updates" or "update system" finishes, ask whether to
go back to the main menu or exit. Shown by gentoo_update.runner once the
suspend/resume command execution has returned.

For update-system runs only, the elapsed wall-clock time is shown here as well
(developer decision round 3: the time summary must be visible at the end of an
update-system run before returning to the main menu). The shell's own ``time``
output appears on the terminal during execution, but Textual's resume redraws
over it — so the app measures and re-displays the duration inside this screen.
Time is NOT shown for check-updates (round-3 decision).

Navigation mirrors the main menu: arrow keys to move, Enter/number key to
select; Escape acts as a global back key (→ main menu), per round 2.
"""

from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center
from textual.screen import Screen
from textual.widgets import Static

OPTIONS = ["1. Main menu", "2. Exit"]


def format_duration(seconds: float) -> str:
    """Compact human-readable duration, e.g. "1h 2m 3s" / "0m 7s"."""
    total = int(round(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    return f"{minutes}m {secs}s"


class FinishScreen(Screen):
    """Asks: back to the main menu, or exit the app."""

    CSS = """
    #finish-box {
        width: auto;
        height: auto;
        padding: 0 1;
    }
    """

    BINDINGS = [
        Binding("up", "previous", show=False),
        Binding("down", "next", show=False),
        Binding("enter", "select", show=False),
        Binding("1", "select_index(0)", show=False),
        Binding("2", "select_index(1)", show=False),
        # Escape is a global back key (developer decision round 2) — here it
        # means "back to the main menu".
        Binding("escape", "go_back_to_menu", show=False),
    ]

    def __init__(
        self,
        title: str,
        duration_seconds: float | None = None,
        error_log_path: Path | None = None,
        summary: str | None = None,
    ) -> None:
        super().__init__()
        self._title = title
        self._duration = duration_seconds
        # Round-4 decision: when a command failed, the finish prompt mentions
        # the error-log path that was written (None on success).
        self._error_log_path = error_log_path
        # Round 6: check-updates shows what can be updated (count + names,
        # truncated gracefully); None for update-system runs. Round 18: the
        # summary may be MULTI-LINE — the package-name list is wrapped at
        # roughly 2/3 of the console width (update_summary
        # .format_summary_wrapped); each line becomes its own box row.
        self._summary = summary
        self._selected = 0

    def compose(self) -> ComposeResult:
        with Center():
            # NB: method is deliberately NOT named _render — Widget._render()
            # is an internal Textual hook that must return a Visual.
            yield Static(self._render_box(), id="finish-box")

    def _lines(self) -> list[str]:
        lines = [self._title]
        if self._summary is not None:
            # Round 18: the wrapped summary arrives as multiple lines.
            lines.extend(self._summary.splitlines())
        if self._duration is not None:
            lines.append(f"Finished in {format_duration(self._duration)}.")
        if self._error_log_path is not None:
            lines.append(f"Error log written: {self._error_log_path}")
        return lines

    def _render_box(self) -> str:
        texts = self._lines() + OPTIONS
        width = max(len(text) for text in texts) + 4
        border = "=" * width
        rendered = [border]
        # Title/duration lines are plain info; the options are selectable.
        for index, text in enumerate(texts):
            is_option = index >= len(self._lines())
            line = f"= {text}".ljust(width - 1) + "="
            if is_option and (index - len(self._lines())) == self._selected:
                line = f"[reverse]{line}[/]"
            rendered.append(line)
        rendered.append(border)
        return "\n".join(rendered)

    def _refresh(self) -> None:
        self.query_one("#finish-box", Static).update(self._render_box())

    def action_previous(self) -> None:
        self._selected = (self._selected - 1) % len(OPTIONS)
        self._refresh()

    def action_next(self) -> None:
        self._selected = (self._selected + 1) % len(OPTIONS)
        self._refresh()

    def action_select_index(self, index: int) -> None:
        self._selected = index
        self._refresh()
        self.action_select()

    def action_select(self) -> None:
        if OPTIONS[self._selected] == "2. Exit":
            self.app.exit()
        else:
            self.action_go_back_to_menu()

    def action_go_back_to_menu(self) -> None:
        """Pop this screen; the main menu underneath is already showing."""
        self.app.pop_screen()