"""Round 20: the 'Show updates' main-menu entry and its screen.

Hermetic throughout: settings/update-state/build-times paths are redirected
to temp files, news + flatpak detection stubbed off (the standard pattern —
an unexpected extra menu entry would shift the number keys these tests
press). No real command is ever started.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import build_times, update_state  # noqa: E402
from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.menu_screen import MenuScreen  # noqa: E402
from gentoo_update.news_screen import NewsScreen  # noqa: E402
from gentoo_update.settings_screen import SettingsScreen  # noqa: E402
from gentoo_update.updates_screen import (  # noqa: E402
    HINT_TEXT,
    MARKER_EXCLUDED,
    RETURN_LABEL,
    UpdatesScreen,
    toggle_exclude,
)
from textual.widgets import Static  # noqa: E402


def _static_content(widget: Static) -> str:
    """The raw content string of a Static widget (Textual stores it privately)."""
    return str(getattr(widget, "_Static__content", ""))


def _row_texts(app) -> list[str]:
    """The updates-box rows as plain display text (reverse markup and the
    Rich escaping of the '[e]' markers undone) — navigation-agnostic."""
    content = _static_content(app.screen.query_one("#updates-box", Static))
    rows = []
    for line in content.split("\n"):
        line = line.replace("[reverse]", "").replace("[/]", "")
        if not line.strip("="):
            continue  # the top/bottom '=' border rows
        assert line.startswith("= ") and line.endswith("=")
        text = line[2:-1].rstrip()
        if text and set(text) == {"-"}:
            continue  # the round-21 dash separator row (display-only)
        rows.append(text)
    return rows


def _separator_rows(app) -> list[str]:
    """The dash-only separator rows of the updates box (round 21)."""
    content = _static_content(app.screen.query_one("#updates-box", Static))
    seps = []
    for line in content.split("\n"):
        line = line.replace("[reverse]", "").replace("[/]", "")
        if not line.strip("="):
            continue
        text = line[2:-1].rstrip()
        if text and set(text) == {"-"}:
            seps.append(text)
    return seps


@asynccontextmanager
async def _session(state_packages=None, *, exclude="", news_items=(), flatpak=False):
    """Headless app session with everything hermetic. ``state_packages``
    None -> no state file at all; a list -> update_state.json holding it."""
    with tempfile.TemporaryDirectory() as tmp:
        state_path = Path(tmp) / "update_state.json"
        with (
            patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"),
            patch.object(update_state, "UPDATE_STATE_PATH", state_path),
            patch.object(build_times, "BUILD_TIMES_PATH", Path(tmp) / "build_times.json"),
            patch("gentoo_update.news.unread_items", lambda: list(news_items)),
            patch("gentoo_update.flatpak.binary_present", lambda: flatpak),
        ):
            # INSIDE the patch context, so the state lands in the temp file —
            # never the developer's real update_state.json.
            if state_packages is not None:
                update_state.save_state(list(state_packages))
            app = GentooUpdateApp()
            if exclude:
                app.settings["exclude_packages"] = exclude
            async with app.run_test() as pilot:
                await pilot.pause()
                yield app, pilot


def _menu_content(app) -> str:
    return _static_content(app.screen.query_one("#menu-box", Static))


def _unescaped(text: str) -> str:
    """Undo the Rich escaping the box renderer applies (the '[e]' marker
    survives as literal escaped-bracket text, like the settings [x] marks)."""
    return text.replace("\\[", "[").replace("\\]", "]")


class TestMenuEntryVisibility(unittest.IsolatedAsyncioTestCase):
    """The entry appears iff the persisted state holds >=1 package."""

    async def test_hidden_without_state_file(self):
        async with _session(None) as (app, pilot):
            content = _menu_content(app)
            self.assertNotIn("Show updates", content)
            self.assertIn("1. Check updates", content)
            self.assertIn("2. Update system", content)

    async def test_hidden_with_empty_package_list(self):
        # An empty packages list counts as 'no state' (round 18 rule).
        async with _session([]) as (app, pilot):
            self.assertNotIn("Show updates", _menu_content(app))

    async def test_hidden_with_corrupt_state_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "update_state.json").write_text("{not json", encoding="utf-8")
            async with _session(None) as (app, pilot):
                # Re-point the state file at the corrupt one.
                with patch.object(update_state, "UPDATE_STATE_PATH", Path(tmp) / "update_state.json"):
                    self.assertNotIn("Show updates", _menu_content(app))

    async def test_visible_directly_after_check_updates_and_renumbers(self):
        packages = ["sys-block/io-scheduler-udev-rules-3", "dev-qt/qtbase-6.12.1-r3"]
        async with _session(packages) as (app, pilot):
            content = _menu_content(app)
            self.assertIn("1. Check updates", content)
            self.assertIn("2. Show updates", content)
            self.assertIn("3. Update system", content)
            self.assertIn("4. Settings", content)
            self.assertIn("5. Exit", content)

    async def test_number_keys_map_to_current_positions(self):
        packages = ["app-portage/gcc"]
        async with _session(packages) as (app, pilot):
            # '2' = Show updates -> opens the new screen.
            await pilot.press("2")
            await pilot.pause()
            self.assertIsInstance(app.screen, UpdatesScreen)
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)
            # '4' = Settings (shifted by the new entry).
            await pilot.press("4")
            await pilot.pause()
            self.assertIsInstance(app.screen, SettingsScreen)
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_number_key_mapping_with_news_entry_too(self):
        # check, show_updates, news, update, settings, exit = SIX entries;
        # '6' is out of range -> ignored; '7' likewise.
        from gentoo_update.news import NewsItem

        items = [NewsItem(number=21, unread=True, text="2026-12: something")]
        async with _session(["app-portage/gcc"], news_items=items) as (app, pilot):
            content = _menu_content(app)
            self.assertIn("1. Check updates", content)
            self.assertIn("2. Show updates", content)
            self.assertIn("3. News : 1", content)
            self.assertIn("4. Update system", content)
            self.assertIn("5. Settings", content)
            self.assertIn("6. Exit", content)
            await pilot.press("2")
            await pilot.pause()
            self.assertIsInstance(app.screen, UpdatesScreen)
            await pilot.press("escape")
            await pilot.pause()
            await pilot.press("3")
            await pilot.pause()
            self.assertIsInstance(app.screen, NewsScreen)

    async def test_out_of_range_number_keys_ignored(self):
        # Five entries at most with the state present (news/flatpak off):
        # '6'/'7' are ignored (the app keeps running on the menu).
        async with _session(["app-portage/gcc"]) as (app, pilot):
            await pilot.press("6")
            await pilot.pause()
            await pilot.press("7")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)


class TestRowRendering(unittest.IsolatedAsyncioTestCase):
    async def _open_screen(self, app, pilot):
        await pilot.press("2")
        await pilot.pause()
        self.assertIsInstance(app.screen, UpdatesScreen)

    async def test_rows_show_bare_names_without_version(self):
        packages = [
            "sys-kernel/gentoo-kernel-bin-6.18.71_p1",
            "dev-qt/qtbase-6.12.1-r3::gentoo",
            "virtual/dist-kernel-6.18.71_p1",
        ]
        async with _session(packages) as (app, pilot):
            await self._open_screen(app, pilot)
            rows = _row_texts(app)
            self.assertEqual(
                rows[:-1],
                [
                    # The SHARED normalizer (build_times.atom_to_key) strips
                    # versions, revisions and ::repo suffixes.
                    "sys-kernel/gentoo-kernel-bin",
                    "dev-qt/qtbase",
                    "virtual/dist-kernel",
                ],
            )

    async def test_rows_keep_state_file_order(self):
        packages = ["zeta/pkg-1", "alpha/pkg-2", "mid/pkg-3"]
        async with _session(packages) as (app, pilot):
            await self._open_screen(app, pilot)
            rows = _row_texts(app)
            self.assertEqual(
                rows[:-1], ["zeta/pkg", "alpha/pkg", "mid/pkg"]
            )  # order as in the state file, not sorted

    async def test_exclude_marker_prefix(self):
        packages = ["app-portage/gcc", "app-editors/vim"]
        async with _session(packages, exclude="app-editors/vim") as (app, pilot):
            await self._open_screen(app, pilot)
            rows = [_unescaped(row) for row in _row_texts(app)]
            self.assertEqual(rows[0], "app-portage/gcc")
            # The marker prefixes excluded rows (like the settings screen's
            # [x]/[ ] marks, which the renderer escapes the same way).
            self.assertEqual(rows[1], f"{MARKER_EXCLUDED} app-editors/vim")

    async def test_exclude_marker_tolerates_spaces_around_commas(self):
        packages = ["app-portage/gcc", "app-editors/vim"]
        async with _session(packages, exclude=" app-portage/gcc , app-editors/vim ") as (app, pilot):
            await self._open_screen(app, pilot)
            rows = [_unescaped(row) for row in _row_texts(app)]
            self.assertEqual(rows[0], f"{MARKER_EXCLUDED} app-portage/gcc")
            self.assertEqual(rows[1], f"{MARKER_EXCLUDED} app-editors/vim")

    async def test_hint_line_and_return_row(self):
        async with _session(["app-portage/gcc"]) as (app, pilot):
            await self._open_screen(app, pilot)
            hint = _static_content(app.screen.query_one("#hint-box", Static))
            self.assertEqual(hint, HINT_TEXT)
            rows = _row_texts(app)
            self.assertEqual(rows[-1], RETURN_LABEL)

    async def test_separator_row_between_packages_and_return(self):
        # Round 21 (developer): the return row is separated from the package
        # rows by exactly one dash separator row — the same mechanism the
        # finish screen uses (round 19). Display-only: not selectable.
        packages = ["app-portage/gcc", "app-editors/vim"]
        async with _session(packages) as (app, pilot):
            await self._open_screen(app, pilot)
            seps = _separator_rows(app)
            self.assertEqual(len(seps), 1)
            # The dash run spans the box's inner content width.
            rows = _row_texts(app)
            self.assertEqual(len(seps[0]), max(len(row) for row in rows))

    async def test_no_separator_without_package_rows(self):
        # Degraded/empty state: only the return row exists — nothing to
        # separate it from, so no separator is drawn.
        async with _session([]) as (app, pilot):
            app.push_screen(UpdatesScreen())
            await pilot.pause()
            self.assertEqual(_separator_rows(app), [])
            self.assertEqual(_row_texts(app), [RETURN_LABEL])

    async def test_navigation_skips_the_separator(self):
        # The separator is display-only: from the last package row, one
        # 'down' lands on the return row (never on the separator), and
        # Enter there goes back — the selection model is unchanged.
        packages = ["app-portage/gcc", "app-editors/vim"]
        async with _session(packages) as (app, pilot):
            await self._open_screen(app, pilot)
            await pilot.press("down")  # onto vim
            await pilot.pause()
            await pilot.press("down")  # onto the return row
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)


class TestToggle(unittest.IsolatedAsyncioTestCase):
    """'e' toggles the highlighted package in the exclude field."""

    async def _open_screen(self, app, pilot):
        await pilot.press("2")
        await pilot.pause()
        self.assertIsInstance(app.screen, UpdatesScreen)

    def test_toggle_exclude_pure_logic(self):
        # HERMETIC FIX (round 21 leak): toggle_exclude() saves via the
        # module-level SETTINGS_PATH. Without patching it, this test wrote
        # its final state ('dev-lang/python') into the developer's REAL
        # settings.json on every suite run. Patched here like everywhere else.
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(settings_module, "SETTINGS_PATH", Path(tmp) / "settings.json"):
                settings = {"exclude_packages": ""}
                toggle_exclude(settings, "app-portage/gcc-9.9")  # normalized to bare
                self.assertEqual(settings["exclude_packages"], "app-portage/gcc")
                toggle_exclude(settings, "dev-lang/python-3.12")
                self.assertEqual(settings["exclude_packages"], "app-portage/gcc, dev-lang/python")
                # Removing works even when the field was hand-typed with spaces.
                settings["exclude_packages"] = " app-portage/gcc , dev-lang/python "
                toggle_exclude(settings, "app-portage/gcc")
                self.assertEqual(settings["exclude_packages"], "dev-lang/python")

    async def test_e_add_remove_round_trip_through_settings(self):
        async with _session(["app-portage/gcc"]) as (app, pilot):
            await self._open_screen(app, pilot)
            await pilot.press("e")
            await pilot.pause()
            self.assertEqual(app.settings["exclude_packages"], "app-portage/gcc")
            # Persisted immediately (settings save on every change, as today).
            saved = settings_module.load_settings()
            self.assertEqual(saved["exclude_packages"], "app-portage/gcc")
            # The row now carries the [e] marker.
            self.assertIn(MARKER_EXCLUDED, _unescaped(_row_texts(app)[0]))
            await pilot.press("e")
            await pilot.pause()
            self.assertEqual(app.settings["exclude_packages"], "")

    async def test_duplicate_names_toggle_as_one_entry(self):
        packages = ["app-portage/gcc", "app-portage/gcc"]
        async with _session(packages) as (app, pilot):
            await self._open_screen(app, pilot)
            await pilot.press("e")
            await pilot.pause()
            self.assertEqual(app.settings["exclude_packages"], "app-portage/gcc")
            await pilot.press("e")
            await pilot.pause()
            self.assertEqual(app.settings["exclude_packages"], "")

    async def test_hand_typed_entry_without_category_only_matches_bare_name(self):
        # Documented rule (SPEC round 20): both sides normalize via
        # atom_to_key and match by exact category/name — a bare 'gcc'
        # never matches the row 'app-portage/gcc'.
        async with _session(["app-portage/gcc"], exclude="gcc") as (app, pilot):
            await self._open_screen(app, pilot)
            self.assertNotIn(MARKER_EXCLUDED, _unescaped(_row_texts(app)[0]))

    async def test_e_on_return_row_is_a_no_op(self):
        async with _session(["app-portage/gcc"]) as (app, pilot):
            await self._open_screen(app, pilot)
            await pilot.press("down")  # wrap onto the return row
            await pilot.pause()
            await pilot.press("e")
            await pilot.pause()
            self.assertEqual(app.settings["exclude_packages"], "")
            self.assertIsInstance(app.screen, UpdatesScreen)


class TestNavigation(unittest.IsolatedAsyncioTestCase):
    async def test_enter_on_package_row_does_nothing(self):
        # Deliberate developer decision (round 20): only 'e' toggles.
        async with _session(["app-portage/gcc", "app-editors/vim"]) as (app, pilot):
            await pilot.press("2")
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, UpdatesScreen)
            self.assertEqual(app.settings["exclude_packages"], "")

    async def test_enter_on_return_row_goes_back(self):
        async with _session(["app-portage/gcc"]) as (app, pilot):
            await pilot.press("2")
            await pilot.pause()
            await pilot.press("down")  # onto the return row
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_escape_returns_to_the_menu_from_anywhere(self):
        async with _session(["app-portage/gcc"]) as (app, pilot):
            await pilot.press("2")
            await pilot.pause()
            await pilot.press("down")
            await pilot.press("up")
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)

    async def test_navigation_wraps_including_the_return_row(self):
        async with _session(["app-portage/gcc"]) as (app, pilot):
            await pilot.press("2")
            await pilot.pause()
            # Up from the first package row wraps onto the return row;
            # Enter there pops back to the menu.
            await pilot.press("up")
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)


class TestPreviewRefresh(unittest.IsolatedAsyncioTestCase):
    async def test_preview_reflects_exclude_toggle_after_returning(self):
        # The brief: verify, don't assume — the existing preview-refresh path
        # (MenuScreen.on_screen_resume) must pick up the toggle.
        async with _session(["app-portage/gcc"]) as (app, pilot):
            before = _static_content(app.screen.query_one("#preview-box", Static))
            self.assertNotIn("--exclude", before)
            await pilot.press("2")
            await pilot.pause()
            await pilot.press("e")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)
            after = _static_content(app.screen.query_one("#preview-box", Static))
            self.assertIn("--exclude", after)
            self.assertIn("app-portage/gcc", after)

    async def test_preview_reflects_exclude_toggle_back(self):
        async with _session(["app-portage/gcc"]) as (app, pilot):
            await pilot.press("2")
            await pilot.pause()
            await pilot.press("e")
            await pilot.pause()
            await pilot.press("e")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            after = _static_content(app.screen.query_one("#preview-box", Static))
            self.assertNotIn("--exclude", after)


if __name__ == "__main__":
    unittest.main()
