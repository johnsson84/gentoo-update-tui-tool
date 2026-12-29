"""Round 24: tidy wrapping of the preview lines and the ETA line.

Developer-approved rules (option B — word-boundary wrapping):
- effective wrap width = min(console width, TITLE_ART_WIDTH);
- wrapped lines break at the nearest space BEFORE the wrap width, so
  package names/atoms are never split mid-token;
- a single token is hard-split ONLY when it is longer than the width;
- hanging indent: continuation lines of a 'label: ' line align with the
  text AFTER that line's own colon;
- lines without a colon wrap with word-boundary rules and no indent.

Covered here: the PURE function command_builder.wrap_logical_line
(word-boundary break, hard-split of an over-long token, hanging indent,
no-colon lines, width edge cases, no infinite loop / no empty lines) and
the rendering-level behaviour on both screens (narrow wrap, wide cap at
TITLE_ART_WIDTH, live re-wrap on resize, ETA line wrap).

Hermeticity (AGENTS.md rule): every app-level test patches SETTINGS_PATH /
UPDATE_STATE_PATH / BUILD_TIMES_PATH to temp paths and fakes news + flatpak
detection off; runtime facts (root, eix) are pinned for determinism. No real
emerge/eix-sync/sudo/qlop/eselect/flatpak command is ever started.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -q
"""

import html
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import build_times  # noqa: E402
from gentoo_update import runner  # noqa: E402
from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update import update_state  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.command_builder import (  # noqa: E402
    build_preview_lines,
    wrap_logical_line,
)
from gentoo_update.menu_screen import TITLE_ART_WIDTH, MenuScreen  # noqa: E402
from textual.widgets import Static  # noqa: E402


def _static_content(widget: Static) -> str:
    return str(getattr(widget, "_Static__content", ""))


def _preview_content(app) -> str:
    """The preview-box content with Rich markup entities resolved, so line
    lengths are DISPLAY columns (the raw content carries &amp; for &&)."""
    return html.unescape(_static_content(app.screen.query_one("#preview-box", Static)))


def _eta_content(app) -> str:
    return html.unescape(_static_content(app.screen.query_one("#eta-box", Static)))


class TestWrapLogicalLinePure(unittest.TestCase):
    """The pure wrapping function — no app, no state, no I/O."""

    def test_text_that_fits_is_untouched(self):
        # No wrapping at all when the line fits: byte-identical single line.
        self.assertEqual(wrap_logical_line("hello world", 80), ["hello world"])
        self.assertEqual(wrap_logical_line("exact fit!", 10), ["exact fit!"])

    def test_word_boundary_break_never_splits_a_token(self):
        text = "Check updates : eix-sync && emerge -avuDN --pretend @world"
        lines = wrap_logical_line(text, 30)
        self.assertGreater(len(lines), 1)
        for line in lines:
            # Every emitted line is within the width ...
            self.assertLessEqual(len(line), 30)
            # ... and every word on it is a WHOLE word of the original.
            for word in line.split():
                self.assertIn(word, text.split())
        # Nothing was lost: joining the lines back reproduces the words.
        self.assertEqual(" ".join(lines).split(), text.split())

    def test_break_at_nearest_space_before_width(self):
        # 'aaa bbb ccc ddd' at width 7: 'aaa bbb' (7) fits, 'ccc' does not.
        self.assertEqual(wrap_logical_line("aaa bbb ccc ddd", 7), ["aaa bbb", "ccc ddd"])
        # Width 8 fits 'aaa bbb' (7) but not 'aaa bbb c' (9) — same result.
        self.assertEqual(wrap_logical_line("aaa bbb ccc ddd", 8), ["aaa bbb", "ccc ddd"])

    def test_hard_split_of_over_long_single_token(self):
        # A token longer than the width is the ONLY mid-token split allowed.
        self.assertEqual(wrap_logical_line("x" * 25, 10), ["x" * 10, "x" * 10, "x" * 5])
        # ...and it never produces an empty line, even at width 1.
        self.assertEqual(wrap_logical_line("abc", 1), ["a", "b", "c"])
        # An over-long token mixed with normal words keeps the words whole.
        lines = wrap_logical_line("ab " + "y" * 30 + " cd", 8)
        self.assertEqual(lines[0], "ab")
        self.assertEqual("".join(lines).replace(" ", ""), "ab" + "y" * 30 + "cd")

    def test_hanging_indent_aligns_under_text_after_the_colon(self):
        # The developer's example shape: 'Next emerge update ETA: 15 min …'
        # wraps so the tail sits under '15 min' — the column right after
        # 'Next emerge update ETA: ' (= 24 columns).
        text = "Next emerge update ETA: " + "word " * 12 + "[checked 17:38]"
        indent = len("Next emerge update ETA: ")
        self.assertEqual(indent, 24)
        lines = wrap_logical_line(text, 40)
        self.assertGreater(len(lines), 1)
        for line in lines[1:]:
            # Continuation lines start with exactly the hanging indent.
            self.assertTrue(line.startswith(" " * indent), msg=repr(line))
            self.assertLessEqual(len(line), 40)
        # First line carries the label and starts at column 0.
        self.assertTrue(lines[0].startswith("Next emerge update ETA: "))

    def test_hanging_indent_for_space_before_colon_shape(self):
        # 'Check updates : …' uses ' : ' before the colon — the continuation
        # still aligns under the text following the colon (column 16).
        text = "Check updates : " + " ".join(f"cat{i}/pkg{i}" for i in range(8))
        lines = wrap_logical_line(text, 40)
        self.assertGreater(len(lines), 1)
        for line in lines[1:]:
            self.assertTrue(line.startswith(" " * 16), msg=repr(line))

    def test_no_colon_line_wraps_without_indent(self):
        self.assertEqual(
            wrap_logical_line("aaa bbb ccc ddd eee", 9),
            ["aaa bbb", "ccc ddd", "eee"],
        )
        for line in wrap_logical_line("aaa bbb ccc ddd eee", 9):
            self.assertFalse(line.startswith(" "))

    def test_width_edge_cases(self):
        # Width <= 0 is clamped to 1 — never an infinite loop, never empty.
        self.assertEqual(wrap_logical_line("abc", 0), ["a", "b", "c"])
        self.assertEqual(wrap_logical_line("abc", -5), ["a", "b", "c"])
        # Empty text stays a single (empty) line.
        self.assertEqual(wrap_logical_line("", 10), [""])
        # Whitespace-only text is not word-wrapped into empties.
        self.assertEqual(wrap_logical_line("   ", 2), ["   "])
        # A label whose colon sits beyond the width: no hanging indent is
        # possible, the line wraps plainly (terminates, no empty lines).
        self.assertEqual(wrap_logical_line("label: word", 3), ["lab", "el:", "wor", "d"])

    def test_no_empty_lines_and_terminates_for_many_widths(self):
        text = ("Next emerge update ETA: 15 min (+3 not recorded, 3 excluded) "
                "[checked 17:38]")
        for width in range(1, 60):
            lines = wrap_logical_line(text, width)
            self.assertTrue(lines)
            for line in lines:
                self.assertNotEqual(line.strip(), "", msg=f"width={width}")
        # A pathological over-long token at width 1 terminates too.
        self.assertEqual(len(wrap_logical_line("z" * 50, 1)), 50)


class TestWrapWidthRendering(unittest.IsolatedAsyncioTestCase):
    """Rendering-level: the preview block and the ETA line wrap at
    min(console width, TITLE_ART_WIDTH) on BOTH screens, and re-wrap live
    on resize."""

    def _hermetic_patches(self, tmp: Path):
        return [
            patch.object(settings_module, "SETTINGS_PATH", tmp / "settings.json"),
            patch.object(update_state, "UPDATE_STATE_PATH", tmp / "update_state.json"),
            patch.object(build_times, "BUILD_TIMES_PATH", tmp / "build_times.json"),
            patch.object(runner, "collect_build_times", lambda app, *, last_action: None),
            # Deterministic runtime facts for the preview lines (the same
            # pattern tests/test_preview_ui.py uses).
            patch.object(runner, "is_root", lambda: True),
            patch.object(runner, "eix_sync_available", lambda: True),
            patch("gentoo_update.news.unread_items", lambda: []),
            patch("gentoo_update.flatpak.binary_present", lambda: False),
        ]

    @staticmethod
    def _content_lines(text: str) -> list[str]:
        return text.split("\n")

    async def test_narrow_console_wraps_preview_at_word_boundaries(self):
        # A long exclude list makes the check-updates line exceed any narrow
        # console: it must wrap at word boundaries, never mid-atom.
        with tempfile.TemporaryDirectory() as tmp:
            patchers = self._hermetic_patches(Path(tmp))
            for p in patchers:
                p.start()
            try:
                app = GentooUpdateApp()
                async with app.run_test(size=(40, 24)) as pilot:
                    await pilot.pause()
                    app.settings["exclude_packages"] = ",".join(
                        f"cat{i}/package-name-{i}" for i in range(6)
                    )
                    app.screen._refresh_preview()
                    await pilot.pause()
                    lines = self._content_lines(_preview_content(app))
                    check_lines = [
                        ln for ln in lines if "package-name" in ln
                    ]
                    self.assertGreater(len(check_lines), 1, msg=lines)
                    expected_words = build_preview_lines(
                        app.settings, is_root=True, eix_available=True
                    )[0].split()
                    for ln in check_lines:
                        # Wrapped at the console width (40 < 96): every line
                        # fits, and no atom is split mid-token — every word on
                        # a rendered line is a whole word of the logical line.
                        self.assertLessEqual(len(ln), 40)
                        for word in ln.split():
                            self.assertIn(word, expected_words)
            finally:
                for p in patchers:
                    p.stop()

    async def test_wrap_width_capped_at_title_art_width_on_wide_console(self):
        # Developer's rule: when the art is visible, the art's edges ARE the
        # design edges — on a 120-column console the wrap width is 96, not 120.
        self.assertEqual(TITLE_ART_WIDTH, 96)
        with tempfile.TemporaryDirectory() as tmp:
            patchers = self._hermetic_patches(Path(tmp))
            for p in patchers:
                p.start()
            try:
                app = GentooUpdateApp()
                async with app.run_test(size=(120, 24)) as pilot:
                    await pilot.pause()
                    app.settings["exclude_packages"] = ",".join(
                        f"cat{i}/package-name-with-a-long-suffix-{i}" for i in range(8)
                    )
                    app.screen._refresh_preview()
                    await pilot.pause()
                    lines = self._content_lines(_preview_content(app))
                    check_lines = [
                        ln for ln in lines if "package-name-with-a-long-suffix" in ln
                    ]
                    # The logical line is far longer than 96 columns here, so
                    # it MUST wrap even though the console is 120 wide.
                    self.assertGreater(len(check_lines), 1, msg=lines)
                    for ln in check_lines:
                        self.assertLessEqual(len(ln), TITLE_ART_WIDTH)
            finally:
                for p in patchers:
                    p.stop()

    async def test_settings_screen_preview_wraps_like_the_menu(self):
        # Round-8 rule: both previews look the same — the settings-screen
        # preview obeys the same wrap width and word-boundary rules.
        with tempfile.TemporaryDirectory() as tmp:
            patchers = self._hermetic_patches(Path(tmp))
            for p in patchers:
                p.start()
            try:
                app = GentooUpdateApp()
                async with app.run_test(size=(40, 24)) as pilot:
                    await pilot.pause()
                    app.settings["exclude_packages"] = ",".join(
                        f"cat{i}/package-name-{i}" for i in range(6)
                    )
                    app.screen._refresh_preview()
                    await pilot.pause()
                    menu_lines = self._content_lines(_preview_content(app))
                    await pilot.press("3")  # settings screen
                    await pilot.pause()
                    settings_lines = self._content_lines(_preview_content(app))
                    self.assertEqual(
                        [ln for ln in settings_lines if "package-name" in ln],
                        [ln for ln in menu_lines if "package-name" in ln],
                    )
            finally:
                for p in patchers:
                    p.stop()

    async def test_resize_rewraps_preview_live(self):
        # 'Refresh on resize like the rest of the app already does': narrowing
        # the console wraps the preview more; widening it back unwraps.
        with tempfile.TemporaryDirectory() as tmp:
            patchers = self._hermetic_patches(Path(tmp))
            for p in patchers:
                p.start()
            try:
                app = GentooUpdateApp()
                async with app.run_test(size=(120, 24)) as pilot:
                    await pilot.pause()
                    app.settings["exclude_packages"] = ",".join(
                        f"cat{i}/package-name-{i}" for i in range(6)
                    )
                    app.screen._refresh_preview()
                    await pilot.pause()
                    wide = [ln for ln in self._content_lines(_preview_content(app))
                            if "package-name" in ln]
                    self.assertTrue(wide)
                    for ln in wide:
                        self.assertLessEqual(len(ln), min(120, TITLE_ART_WIDTH))
                    await pilot.resize_terminal(40, 24)
                    await pilot.pause()
                    narrow = [ln for ln in self._content_lines(_preview_content(app))
                              if "package-name" in ln]
                    self.assertGreater(len(narrow), len(wide))
                    for ln in narrow:
                        self.assertLessEqual(len(ln), 40)
                    await pilot.resize_terminal(120, 24)
                    await pilot.pause()
                    back = [ln for ln in self._content_lines(_preview_content(app))
                            if "package-name" in ln]
                    self.assertEqual(back, wide)
            finally:
                for p in patchers:
                    p.stop()

    async def test_eta_line_wraps_with_hanging_indent(self):
        # The ETA line obeys the same rules: word-boundary breaks and a
        # hanging indent aligned under the text after its own colon.
        with tempfile.TemporaryDirectory() as tmp:
            patchers = self._hermetic_patches(Path(tmp))
            for p in patchers:
                p.start()
            try:
                app = GentooUpdateApp()
                async with app.run_test(size=(40, 24)) as pilot:
                    await pilot.pause()
                    self.assertIsInstance(app.screen, MenuScreen)
                    app.eta_text = (
                        "Next emerge update ETA: 1 hour 45 min "
                        "(+3 not recorded packages, +2 excluded) [checked 17:38]"
                    )
                    app.screen._refresh_eta()
                    await pilot.pause()
                    lines = self._content_lines(_eta_content(app))
                    self.assertGreater(len(lines), 1)
                    for ln in lines:
                        self.assertLessEqual(len(ln), 40)
                    indent = len("Next emerge update ETA: ")
                    for ln in lines[1:]:
                        self.assertTrue(ln.startswith(" " * indent), msg=repr(ln))
                    # The raw app.eta_text is untouched (display-only wrap).
                    self.assertIn("1 hour 45 min", app.eta_text)
            finally:
                for p in patchers:
                    p.stop()

    async def test_eta_line_not_wrapped_when_it_fits(self):
        # No wrap when the line fits the effective width: byte-identical.
        with tempfile.TemporaryDirectory() as tmp:
            patchers = self._hermetic_patches(Path(tmp))
            for p in patchers:
                p.start()
            try:
                app = GentooUpdateApp()
                async with app.run_test(size=(80, 24)) as pilot:
                    await pilot.pause()
                    app.eta_text = build_times.DEFAULT_ETA_TEXT
                    app.screen._refresh_eta()
                    await pilot.pause()
                    self.assertEqual(_eta_content(app), build_times.DEFAULT_ETA_TEXT)
            finally:
                for p in patchers:
                    p.stop()


if __name__ == "__main__":
    unittest.main()
