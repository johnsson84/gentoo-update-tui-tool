"""Pending-updates list screen (round 20).

The main menu grows a 'Show updates' entry whenever the persisted update
state (``update_state.json`` — see gentoo_update.update_state) holds >=1
package. Selecting it opens this screen, styled like the settings/news box
screens: one row per pending package, in state-file order.

Behaviour (all developer-approved, SPEC round 20):
- Rows show the package as bare ``category/name`` (NO version) — the atom
  normalization is REUSED from ``build_times.atom_to_key``, never duplicated.
- Rows for packages currently in the settings exclude field carry an ``[e]``
  prefix. The prefix mechanism is kept generic (``_marker`` below) so future
  markers (the developer anticipates shapes like ``[esx]``) can be added, but
  only ``[e]`` exists for now.
- ``e`` toggles the highlighted package in the settings exclude field: adds
  the bare category/name if absent, removes it if present. The toggle takes
  effect immediately (settings are saved on every change, as today).
- ENTER ON A PACKAGE ROW DOES NOTHING — a deliberate developer decision to
  minimize accidental excludes; only ``e`` toggles. Enter still activates the
  'Return to main menu' row, and Escape returns from anywhere.
"""

from rich.markup import escape
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center
from textual.screen import Screen
from textual.widgets import Static

from gentoo_update import update_state
from gentoo_update.build_times import atom_to_key
from gentoo_update.command_builder import split_exclude_atoms
from gentoo_update.settings import save_settings

#: The exclude marker (round 20, developer's choice of ``[e]``). Kept as a
#: single constant so a future marker set (``[esx]``-style composite markers)
#: can extend the mechanism without touching the rendering logic.
MARKER_EXCLUDED = "[e]"

#: The hint line under the box — the screen's only instruction.
HINT_TEXT = "Press 'e' to add/remove a package from the exclude list"

#: The bottom row, same pattern as the other box screens.
RETURN_LABEL = "Return to main menu"


def _marker(excluded: bool) -> str:
    """The row-prefix marker for a package row. Generic on purpose (round
    20): future markers can key off more than the one boolean; only the
    exclude marker exists for now."""
    return MARKER_EXCLUDED if excluded else ""


def toggle_exclude(settings: dict, atom: str) -> None:
    """Toggle a package in the settings exclude field, in place.

    Matching rule (round 20, documented in SPEC.md): BOTH sides are
    normalized with ``build_times.atom_to_key`` — the same normalizer the
    rows use — and matched by exact category/name. A hand-typed entry
    WITHOUT a category (e.g. ``gcc``) is therefore a bare name and only
    matches a row whose bare name is exactly ``gcc``; it never matches
    ``app-portage/gcc``. Toggling rewrites the field as a trimmed
    comma-separated list (entries added/removed as bare category/name).
    """
    target = atom_to_key(atom)
    parts = split_exclude_atoms(settings)  # trimmed, empties dropped
    keys = [atom_to_key(part) for part in parts]
    if target in keys:
        kept = [part for part, key in zip(parts, keys) if key != target]
    else:
        kept = [*parts, target]
    settings["exclude_packages"] = ", ".join(kept)
    save_settings(settings)


class UpdatesScreen(Screen):
    """One row per pending-updates package + a return row (box style)."""

    CSS = """
    /* Same shrink-to-fit '=' box look as the settings/news screens. */
    #updates-box {
        width: auto;
        height: auto;
        padding: 0 1;
    }

    /* The 'e'-key hint: plain text right under the box, shrink-to-fit and
       centered as a whole (its own single-child Center, the established
       one-Center-per-block pattern). */
    #hint-box {
        width: auto;
        height: auto;
    }
    """

    BINDINGS = [
        Binding("up", "previous", show=False),
        Binding("down", "next", show=False),
        Binding("enter", "activate", show=False),
        Binding("e", "toggle_excluded", show=False),
        # Escape is the back key here too (developer decision 2026-12-26).
        Binding("escape", "go_back", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._selected = 0

    @property
    def _packages(self) -> list[str]:
        """The pending package rows, in state-file order, normalized to bare
        category/name via the SHARED normalizer (build_times.atom_to_key —
        never a second one). Degraded state -> no rows (only the return
        row); the menu hides its entry in that case anyway."""
        state = update_state.load_state()
        if state is None:
            return []
        return [atom_to_key(name) for name in state["packages"]]

    def _excluded_keys(self) -> set[str]:
        """Normalized category/name keys currently in the exclude field."""
        return {
            atom_to_key(part)
            for part in split_exclude_atoms(self.app.settings)
        }

    def _row_texts(self) -> list[str]:
        """Box rows: one per pending package (marker + bare name), then the
        return row — same pattern as the news screen."""
        excluded = self._excluded_keys()
        rows = []
        for name in self._packages:
            marker = _marker(name in excluded)
            rows.append(f"{marker} {name}" if marker else name)
        rows.append(RETURN_LABEL)
        return rows

    def compose(self) -> ComposeResult:
        with Center():
            yield Static(self._render_box(), id="updates-box")
        with Center():
            yield Static(escape(HINT_TEXT), id="hint-box")

    def _render_box(self) -> str:
        rows = self._row_texts()
        n_packages = len(self._packages)
        # Round 21 (developer): separate the package rows from the return row
        # with a dash separator — the same mechanism the finish screen uses
        # (round 19). The separator is display-only: it is NOT part of the
        # selectable row model, so navigation never lands on it. Only drawn
        # when there is at least one package row to separate.
        if n_packages:
            inner = max(len(text) for text in rows)
            entries: list[tuple[str, int | None]] = [
                (text, index) for index, text in enumerate(rows[:n_packages])
            ]
            entries.append(("-" * inner, None))
            entries.append((rows[n_packages], n_packages))
        else:
            entries = [(text, index) for index, text in enumerate(rows)]
        width = max(len(text) for text, _ in entries) + 4
        lines = ["=" * width]
        for text, selectable in entries:
            line = f"= {text}".ljust(width - 1) + "="
            line = escape(line)
            if selectable is not None and selectable == self._selected:
                line = f"[reverse]{line}[/]"
            lines.append(line)
        lines.append("=" * width)
        return "\n".join(lines)

    def _refresh(self) -> None:
        self.query_one("#updates-box", Static).update(self._render_box())

    # -- navigation -------------------------------------------------------

    def action_previous(self) -> None:
        self._selected = (self._selected - 1) % len(self._row_texts())
        self._refresh()

    def action_next(self) -> None:
        self._selected = (self._selected + 1) % len(self._row_texts())
        self._refresh()

    # -- activation -------------------------------------------------------

    def action_activate(self) -> None:
        """Enter: activates ONLY the return row — a deliberate developer
        decision (round 20): Enter on a package row does NOTHING, so the
        exclude toggle can never happen by accident."""
        if self._selected < len(self._packages):
            return  # package row: no-op by design
        self.app.pop_screen()

    def action_go_back(self) -> None:
        """Escape: return to the main menu from anywhere on this screen."""
        self.app.pop_screen()

    def action_toggle_excluded(self) -> None:
        """'e': toggle the highlighted package in the exclude field."""
        packages = self._packages
        if not 0 <= self._selected < len(packages):
            return  # return row: nothing to toggle
        toggle_exclude(self.app.settings, packages[self._selected])
        self._refresh()
