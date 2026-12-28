"""Round 12: eselect news integration tests.

HARD RULE honoured: NO test ever runs the real ``eselect news read``, sudo,
emerge, eix-sync, or qlop — every subprocess call is patched, and the parsers
are exercised against SYNTHETIC fixtures that mimic eselect's documented list
format (verified read-only against the real ``eselect news list`` output
shape during development, but the tests never depend on it).

Fixtures mimic /usr/share/eselect/modules/news.eselect's do_list output:
``  [n]`` + eselect's padding + the entry text; unread entries carry the 'N'
marker column right after the bracket's padding, read entries carry blanks.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import news, runner  # noqa: E402
from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.command_builder import news_read_command  # noqa: E402
from gentoo_update.menu_screen import MenuScreen  # noqa: E402
from gentoo_update.news import NewsItem  # noqa: E402
from gentoo_update.news_screen import NewsScreen  # noqa: E402
from gentoo_update.settings_screen import SettingsScreen  # noqa: E402
from rich.console import Console  # noqa: E402
from textual.widgets import Static  # noqa: E402


def settings_with(**overrides) -> dict:
    from gentoo_update.settings import DEFAULTS

    settings = dict(DEFAULTS)
    settings.update(overrides)
    return settings


# Synthetic fixture mimicking eselect news list: three items, eselect's OWN
# numbering (sparse — never a renumbering 1..n on our side), the middle one
# read. Spacing mimics the real output (bracket padding + entry text).
SPARSE_LIST_OUTPUT = """\
News items:
  [21]   N  2024-01-18  Merging of installkernel-gentoo and installkernel-sys
  [22]      2024-02-01  Some read item
  [26]   N  2024-03-15  New OpenRC display manager initializers
  [33]   N  2024-05-02  PipeWire sound server migration
"""

# The same list with ANSI colour around the unread marker (eselect highlights
# it when attached to a tty; the app captures via a pipe, but the parser must
# cope either way).
COLOURED_LIST_OUTPUT = (
    "News items:\n"
    "  [21]\x1b[31m   N\x1b[0m  2024-01-18  Merging of installkernel\n"
    "  [22]      2024-02-01  Some read item\n"
)

EMPTY_LIST_OUTPUT = """\
News items:
  (none found)
"""


def _static_content(widget: Static) -> str:
    return str(getattr(widget, "_Static__content", ""))


class ParseNewsListTest(unittest.TestCase):
    def test_parses_numbers_unread_flags_and_text(self):
        items = news.parse_news_list(SPARSE_LIST_OUTPUT)
        self.assertEqual([item.number for item in items], [21, 22, 26, 33])
        self.assertEqual([item.unread for item in items], [True, False, True, True])
        # The 'N' marker never appears in the parsed text; the date + title do.
        self.assertEqual(items[0].text, "2024-01-18  Merging of installkernel-gentoo and installkernel-sys")
        self.assertEqual(items[1].text, "2024-02-01  Some read item")

    def test_eselect_numbering_is_preserved_not_renumbered(self):
        # CRITICAL (developer): eselect's own list positions survive parsing —
        # [21]/[26]/[33] stay [21]/[26]/[33], never 1..n.
        items = news.parse_news_list(SPARSE_LIST_OUTPUT)
        unread = [item for item in items if item.unread]
        self.assertEqual([item.number for item in unread], [21, 26, 33])
        self.assertNotIn(1, [item.number for item in unread])

    def test_ansi_colour_is_stripped(self):
        items = news.parse_news_list(COLOURED_LIST_OUTPUT)
        self.assertEqual([(item.number, item.unread) for item in items],
                         [(21, True), (22, False)])

    def test_empty_output_yields_no_items(self):
        self.assertEqual(news.parse_news_list(EMPTY_LIST_OUTPUT), [])
        self.assertEqual(news.parse_news_list(""), [])

    def test_lines_without_a_number_bracket_are_ignored(self):
        # The 'News items:' header and '(none found)' carry no [n] bracket.
        items = news.parse_news_list("News items:\n  (none found)\n")
        self.assertEqual(items, [])


class UnreadItemsTest(unittest.TestCase):
    """news.unread_items() runs `eselect news list` — patched here, never real.
    Detection needs NO sudo (world-readable state files)."""

    def _run_with_subprocess(self, fake_run):
        with patch.object(news.subprocess, "run", fake_run):
            return news.unread_items()

    class _Proc:
        def __init__(self, returncode: int, stdout: str = ""):
            self.returncode = returncode
            self.stdout = stdout

    def test_list_command_needs_no_sudo_even_for_non_root(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            return self._Proc(0, SPARSE_LIST_OUTPUT)

        self._run_with_subprocess(fake_run)
        # No sudo anywhere in the detection command — and not even a root check.
        self.assertEqual(calls, [["eselect", "news", "list"]])

    def test_missing_eselect_is_graceful(self):
        def fake_run(command, **kwargs):
            raise FileNotFoundError(2, "No such file or directory: 'eselect'")

        self.assertEqual(self._run_with_subprocess(fake_run), [])

    def test_failing_eselect_without_output_is_graceful(self):
        def fake_run(command, **kwargs):
            return self._Proc(1)

        self.assertEqual(self._run_with_subprocess(fake_run), [])

    def test_eselect_exit_code_is_ignored_when_items_exist(self):
        # REAL-WORLD QUIRK (developer hit this in round 12): eselect's news
        # module ends do_list with `[[ ${n} -eq 0 ]] && ...`, and a function's
        # exit status is its LAST command's — so `eselect news list` exits 1
        # exactly WHEN news items exist. Detection must therefore key on
        # STDOUT, never the exit code, or the News menu hides when there is
        # news to read.
        def fake_run(command, **kwargs):
            return self._Proc(1, SPARSE_LIST_OUTPUT)

        items = self._run_with_subprocess(fake_run)
        self.assertEqual([item.number for item in items], [21, 26, 33])

    def test_only_unread_items_are_returned(self):
        def fake_run(command, **kwargs):
            return self._Proc(0, SPARSE_LIST_OUTPUT)

        items = self._run_with_subprocess(fake_run)
        self.assertEqual([item.number for item in items], [21, 26, 33])


class NewsReadCommandTest(unittest.TestCase):
    """command_builder.news_read_command — the sudo rules, verbatim numbers."""

    def test_sudo_rules(self):
        self.assertEqual(
            news_read_command(settings_with(sudo=True), is_root=False, number=21),
            ["sudo", "eselect", "news", "read", "21"],
        )
        self.assertEqual(
            news_read_command(settings_with(sudo=False), is_root=False, number=21),
            ["eselect", "news", "read", "21"],
        )
        # Root needs no sudo (same rule as every other command).
        self.assertEqual(
            news_read_command(settings_with(sudo=True), is_root=True, number=21),
            ["eselect", "news", "read", "21"],
        )

    def test_number_is_passed_verbatim(self):
        # eselect's own list position — never renumbered, even for 1-digit
        # numbers that LOOK like a position: [21] stays "21".
        tokens = news_read_command(settings_with(), is_root=True, number=21)
        self.assertEqual(tokens[-1], "21")


class _StubApp:
    """Minimal app stand-in for runner.read_news_item (headless app.suspend
    raises SuspendNotSupported, so the flow is tested against this stub)."""

    def __init__(self, settings: dict):
        self.settings = settings
        self.suspend_calls = 0

    @contextlib.contextmanager
    def suspend(self):
        self.suspend_calls += 1
        yield


class ReadNewsItemFlowTest(unittest.TestCase):
    """runner.read_news_item: temp-file redirect, less invocation, sudo rules,
    temp-file cleanup — every subprocess call patched, nothing real runs."""

    def _run_read(self, *, is_root, sudo, returncode=0, settings=None):
        calls: list[tuple] = []
        tmp_dir = tempfile.TemporaryDirectory(prefix="gentoo-update-test-")
        self.addCleanup(tmp_dir.cleanup)
        news_path = Path(tmp_dir.name) / "news-item.txt"

        def fake_mkstemp(prefix, suffix):
            # Deterministic, known temp path (the real mkstemp shape).
            fd = os.open(news_path, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600)
            return fd, str(news_path)

        def fake_run(command, **kwargs):
            calls.append((command, kwargs))
            stdout = kwargs.get("stdout")
            if stdout is not None:
                stdout.write("news item content\n")
            return runner.subprocess.CompletedProcess(command, returncode)

        stub = _StubApp(settings_with(sudo=sudo) if settings is None else settings)
        with (
            patch.object(runner.subprocess, "run", fake_run),
            patch.object(runner.tempfile, "mkstemp", fake_mkstemp),
            patch.object(runner, "is_root", lambda: is_root),
        ):
            runner.read_news_item(stub, 21)
        return calls, news_path, stub

    def test_stdout_is_redirected_to_a_temp_file_then_less_shows_it(self):
        calls, news_path, stub = self._run_read(is_root=True, sudo=True)
        # First command: the read, with stdout redirected to the temp file.
        self.assertEqual(calls[0][0], ["eselect", "news", "read", "21"])
        self.assertTrue(hasattr(calls[0][1]["stdout"], "write"))
        # Second command: less over the temp file — and it is removed after.
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][0], ["less", str(news_path)])
        self.assertFalse(news_path.exists())
        # The app was suspended for the terminal handoff.
        self.assertEqual(stub.suspend_calls, 1)

    def test_sudo_prepended_per_the_existing_rules(self):
        calls, _path, _stub = self._run_read(is_root=False, sudo=True)
        self.assertEqual(calls[0][0][0], "sudo")
        calls, _path, _stub = self._run_read(is_root=False, sudo=False)
        self.assertEqual(calls[0][0], ["eselect", "news", "read", "21"])
        calls, _path, _stub = self._run_read(is_root=True, sudo=True)
        self.assertEqual(calls[0][0], ["eselect", "news", "read", "21"])

    def test_failed_read_never_opens_less_and_cleans_up(self):
        calls, news_path, _stub = self._run_read(is_root=True, sudo=True, returncode=1)
        # Only the read command ran — no less over a partial/empty file.
        self.assertEqual(len(calls), 1)
        self.assertFalse(news_path.exists())


class _NewsSession:
    """Headless app session with the news state faked: startup check returns
    ``items``; each read_news_item call removes that item (simulating eselect's
    read-state update). Nothing real is ever spawned."""

    def __init__(self, items: list[NewsItem]):
        self.state = {"items": list(items)}

    def unread_items(self):
        return list(self.state["items"])

    def read_news_item(self, app, number):
        self.state["items"] = [i for i in self.state["items"] if i.number != number]

    @asynccontextmanager
    async def session(self):
        with tempfile.TemporaryDirectory() as tmp:
            with (
                patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"),
                patch("gentoo_update.news.unread_items", self.unread_items),
                # Round 13: hermetic — flatpak detection faked off; the
                # "Update flatpak" entry would shift the number keys these tests press.
                patch("gentoo_update.flatpak.binary_present", lambda: False),
                patch("gentoo_update.update_state.UPDATE_STATE_PATH", Path("/nonexistent-hermetic-update-state.json")),
                patch.object(runner, "read_news_item", self.read_news_item),
            ):
                app = GentooUpdateApp()
                async with app.run_test() as pilot:
                    await pilot.pause()
                    yield app, pilot


def sparse_unread_items() -> list[NewsItem]:
    return [item for item in news.parse_news_list(SPARSE_LIST_OUTPUT) if item.unread]


class DynamicMenuTest(unittest.IsolatedAsyncioTestCase):
    """Round 12: the main menu is dynamic — 'News : N' sits at position 2
    while unread news exists; number keys map to CURRENT positions."""

    async def _menu_content(self, app) -> str:
        return _static_content(app.screen.query_one("#menu-box", Static))

    async def test_news_item_appears_at_position_2_and_renumbers(self):
        session = _NewsSession(sparse_unread_items())
        async with session.session() as (app, pilot):
            content = await self._menu_content(app)
            self.assertIn("1. Check updates", content)
            self.assertIn("2. News : 3", content)  # developer's format
            self.assertIn("3. Update system", content)
            self.assertIn("4. Settings", content)
            self.assertIn("5. Exit", content)

    async def test_without_unread_news_the_menu_has_four_items(self):
        session = _NewsSession([])
        async with session.session() as (app, pilot):
            content = await self._menu_content(app)
            self.assertNotIn("News", content)
            self.assertIn("2. Update system", content)
            self.assertIn("4. Exit", content)
            self.assertNotIn("5.", content)

    async def test_number_keys_map_to_current_positions(self):
        calls: list[str] = []
        session = _NewsSession(sparse_unread_items())
        with (
            patch.object(runner, "run_check_updates", lambda app: calls.append("check")),
            patch.object(runner, "run_update_system", lambda app: calls.append("update")),
        ):
            async with session.session() as (app, pilot):
                # '2' is the News entry while unread news exists...
                await pilot.press("2")
                await pilot.pause()
                self.assertIsInstance(app.screen, NewsScreen)
                # ...'3' is Update system, '4' Settings, '1' Check updates.
                await pilot.press("escape")  # leave the news screen
                await pilot.press("3")
                await pilot.pause()
                self.assertIsInstance(app.screen, MenuScreen)
                self.assertEqual(calls, ["update"])
                await pilot.press("1")
                await pilot.pause()
                self.assertIsInstance(app.screen, MenuScreen)
                self.assertEqual(calls, ["update", "check"])
                await pilot.press("4")
                await pilot.pause()
                self.assertIsInstance(app.screen, SettingsScreen)

    async def test_five_key_is_ignored_without_the_news_entry(self):
        session = _NewsSession([])
        async with session.session() as (app, pilot):
            await pilot.press("5")  # out of range: only four entries
            await pilot.pause()
            self.assertTrue(app.is_running)
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_five_key_selects_exit_with_the_news_entry(self):
        session = _NewsSession(sparse_unread_items())
        async with session.session() as (app, pilot):
            await pilot.press("5")  # fifth entry = Exit
            await pilot.pause()
            self.assertFalse(app.is_running)

    async def test_check_updates_refreshes_the_news_count(self):
        # News arrives with the tree sync: after a SUCCESSFUL check-updates run
        # the app's news state is refreshed (here: from empty to the fixture).
        session = _NewsSession([])
        with patch.object(runner, "_execute", lambda app, commands, action, **kw: None):
            async with session.session() as (app, pilot):
                self.assertEqual(app.news_items, [])
                # Simulate the sync having brought news in: flip the fake state.
                session.state["items"] = sparse_unread_items()
                await pilot.press("1")
                await pilot.pause()
                self.assertEqual(
                    [item.number for item in app.news_items], [21, 26, 33]
                )


class NewsScreenTest(unittest.IsolatedAsyncioTestCase):
    async def _box_content(self, app) -> str:
        return _static_content(app.screen.query_one("#news-box", Static))

    async def test_rows_show_eselect_numbering_without_the_n_marker(self):
        session = _NewsSession(sparse_unread_items())
        async with session.session() as (app, pilot):
            await pilot.press("2")  # the News entry
            await pilot.pause()
            self.assertIsInstance(app.screen, NewsScreen)
            content = await self._box_content(app)
            # eselect's OWN numbers — [21]/[26]/[33], never renumbered 1..n.
            self.assertIn("[21] 2024-01-18", content)
            self.assertIn("[26] 2024-03-15", content)
            self.assertIn("[33] 2024-05-02", content)
            # No 'N' marker column anywhere in the rows.
            self.assertNotIn("N  2024", content)
            # ...and the back row, like the settings screen.
            self.assertIn("Go back to main menu", content)

    async def test_selected_row_renders_as_reverse_not_literal_markup(self):
        # Regression (developer-reported, round 12): the news box applied
        # escape() AFTER wrapping the selected row in [reverse]...[/] tags,
        # escaping the tags themselves — the screen then showed the literal
        # text "[reverse]" / "[/]". Render the box like Textual does and
        # check the PLAIN text: no literal tags, eselect numbering intact.
        session = _NewsSession(sparse_unread_items())
        async with session.session() as (app, pilot):
            await pilot.press("2")
            await pilot.pause()
            raw = await self._box_content(app)
            console = Console(
                file=io.StringIO(),
                width=200,
                force_terminal=False,
                color_system=None,
            )
            console.print(raw)
            plain = console.file.getvalue()
            self.assertNotIn("[reverse]", plain)
            self.assertNotIn("[/]", plain)
            # eselect's own numbering still renders as literal text (digit
            # brackets are never markup tags for Rich).
            self.assertIn("[21]", plain)
            self.assertIn("[33]", plain)

    async def test_escape_returns_to_the_menu(self):
        session = _NewsSession(sparse_unread_items())
        async with session.session() as (app, pilot):
            await pilot.press("2")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_reading_items_refreshes_rows_then_pops_when_empty(self):
        items = sparse_unread_items()
        self.assertEqual([item.number for item in items], [21, 26, 33])
        session = _NewsSession(items)
        async with session.session() as (app, pilot):
            await pilot.press("2")
            await pilot.pause()
            # Read the first item (eselect number 21 — verbatim): the row goes.
            await pilot.press("enter")
            await pilot.pause()
            content = await self._box_content(app)
            self.assertNotIn("[21]", content)
            self.assertIn("[26]", content)
            self.assertIn("[33]", content)
            # Read the next two: after the LAST unread item the screen pops
            # back to the main menu...
            await pilot.press("enter")
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)
            # ...where the news entry is gone and everything renumbered back.
            menu = _static_content(app.screen.query_one("#menu-box", Static))
            self.assertNotIn("News :", menu)
            self.assertIn("2. Update system", menu)

    async def test_navigation_wraps_including_the_back_row(self):
        session = _NewsSession(sparse_unread_items())
        async with session.session() as (app, pilot):
            await pilot.press("2")
            await pilot.pause()
            # Up from the first row wraps to the LAST row (the back row).
            await pilot.press("up")
            await pilot.pause()
            content = await self._box_content(app)
            highlighted = [line for line in content.splitlines() if "[reverse]" in line]
            self.assertEqual(len(highlighted), 1)
            self.assertIn("Go back to main menu", highlighted[0])
            # Down wraps back to the first news row.
            await pilot.press("down")
            await pilot.pause()
            content = await self._box_content(app)
            highlighted = [line for line in content.splitlines() if "[reverse]" in line]
            self.assertEqual(len(highlighted), 1)
            self.assertIn("[21]", highlighted[0])


if __name__ == "__main__":
    unittest.main()