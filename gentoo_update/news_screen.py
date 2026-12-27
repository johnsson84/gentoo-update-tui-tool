"""Unread eselect news submenu (round 12).

Styled like the settings box (the '=' row look): one row per UNREAD news
item — formatted like eselect's own list output but WITHOUT the 'N' marker —
plus a "Go back to main menu" row. Navigation: arrows/Enter/Escape,
consistent with the settings screen.

CRITICAL (developer decision round 12): the number shown on each row is the
number eselect ITSELF gives the item ([21], [26], [33], ...), never a
renumbering 1..n — ``eselect news read <n>`` expects eselect's own list
positions (verified in the news.eselect module source: do_read indexes the
same find_items list that do_list numbers).

Selecting a row runs ``eselect news read <n>`` via runner.read_news_item
(sudo per the existing rules; the item's text is captured to a temp file and
shown through less, both suspended on the real terminal). After less exits
the unread list is re-run: the rows refresh, the menu-item count behind this
screen updates, and when no unread news remains the screen pops back to the
main menu — where the dynamic menu renumbers itself (item gone).
"""

from rich.markup import escape
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center
from textual.screen import Screen
from textual.widgets import Static

from gentoo_update import news, runner


class NewsScreen(Screen):
    """One row per unread news item (eselect's own numbering) + back row."""

    CSS = """
    /* Same shrink-to-fit '=' box look as the settings box / menu box. */
    #news-box {
        width: auto;
        height: auto;
        padding: 0 1;
    }
    """

    BINDINGS = [
        Binding("up", "previous", show=False),
        Binding("down", "next", show=False),
        Binding("enter", "activate", show=False),
        # Escape is the back key here too (developer decision 2026-12-26).
        Binding("escape", "go_back", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self._selected = 0

    @property
    def _items(self) -> list[news.NewsItem]:
        """Single source of truth: the app's news state (refreshed here after
        each read; the main menu reads the very same list)."""
        return list(self.app.news_items)

    def _row_texts(self) -> list[str]:
        """Box rows: one per unread item (eselect's number, no 'N' marker),
        then the back row — like the settings screen."""
        rows = [f"[{item.number}] {item.text}" for item in self._items]
        rows.append("Go back to main menu")
        return rows

    def compose(self) -> ComposeResult:
        with Center():
            yield Static(self._render_box(), id="news-box")

    def _render_box(self) -> str:
        rows = self._row_texts()
        width = max(len(text) for text in rows) + 4
        lines = ["=" * width]
        for index, text in enumerate(rows):
            line = f"= {text}".ljust(width - 1) + "="
            # Escape the CONTENT first, then wrap the escaped line in the
            # selection markup — the order matters (settings-screen pattern):
            # escaping AFTER adding the [reverse] tags would escape the tags
            # themselves, rendering the literal text "[reverse]" on screen
            # (developer-reported bug, round 12). Escaped brackets \[21\]
            # render as literal [21], so the eselect numbering survives.
            line = escape(line)
            if index == self._selected:
                line = f"[reverse]{line}[/]"
            lines.append(line)
        lines.append("=" * width)
        return "\n".join(lines)

    def _refresh(self) -> None:
        self.query_one("#news-box", Static).update(self._render_box())

    # -- navigation -------------------------------------------------------

    def action_previous(self) -> None:
        self._selected = (self._selected - 1) % len(self._row_texts())
        self._refresh()

    def action_next(self) -> None:
        self._selected = (self._selected + 1) % len(self._row_texts())
        self._refresh()

    # -- activation -------------------------------------------------------

    def action_activate(self) -> None:
        """Enter: read the selected news item, or go back (back row)."""
        items = self._items
        if self._selected < len(items):
            # The number passed to the runner is eselect's OWN list position
            # — verbatim, never renumbered on our side.
            runner.read_news_item(self.app, items[self._selected].number)
            self._refresh_after_read()
        else:
            self.app.pop_screen()

    def _refresh_after_read(self) -> None:
        """After less exited: re-run the list, refresh rows + menu count, and
        pop back to the main menu when no unread news remains (the dynamic
        menu item disappears there on resume, renumbering back)."""
        self.app.news_items = news.unread_items()
        self._selected = min(self._selected, max(0, len(self._row_texts()) - 1))
        self._refresh()
        if not self._items:
            self.app.pop_screen()

    def action_go_back(self) -> None:
        """Escape: return to the main menu from anywhere on this screen."""
        self.app.pop_screen()