"""Fixture-based tests for the check-updates summary (round 6).

Pure-logic tests for the pretend-output parser and summary formatter, plus a
headless pilot check that the runner wires the tee-captured pretend output
into the finish screen — the runner's subprocess execution is patched out, so
no real emerge/sync/sudo command is ever started.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import runner  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.finish_screen import FinishScreen  # noqa: E402
from gentoo_update.update_summary import (  # noqa: E402
    format_summary,
    format_summary_wrapped,
    parse_pretend_output,
)


def _separator_row_indexes(box: str) -> list[int]:
    """Line indexes of round-19 separator rows: box rows whose inner content
    (between the leading "= " and the trailing "=") is dashes only. Content
    rows carry letters/digits and border rows start with "===", so neither
    matches."""
    indexes = []
    for index, line in enumerate(box.splitlines()):
        if line.startswith("= "):
            inner = line[2:].rstrip("=").rstrip()
            if inner and set(inner) == {"-"}:
                indexes.append(index)
    return indexes

# Realistic fixture: `emerge --update --deep --newuse @world --pretend`
# output after a sync, including the non-package lines emerge also prints.
PRETEND_OUTPUT = """\

>>> Emptied ebuild cache
>>> These are the packages that would be merged, in order:

Calculating dependencies... done!
[ebuild  N     ] app-misc/foo-1.0::gentoo  USE="X lua_target" 1234 KiB
[ebuild  U     ] dev-lang/python-3.14.1::gentoo  USE="ssl" 0 KiB
[binary  NS    ] =sys-libs/zlib-1.3.1-r1::gentoo 0 KiB
[blocks b      ] >=dev-libs/openssl-3:0=" too new"
Total: 3 packages (1 upgrade, 1 new, 1 reinstated), Size of downloads: 0 KiB

"""

PRETEND_OUTPUT_EMPTY = """\

>>> These are the packages that would be merged, in order:

Calculating dependencies... done!

Total: 0 packages, Size of downloads: 0 KiB

"""


class TestParsePretendOutput(unittest.TestCase):
    def test_extracts_package_atoms(self):
        names = parse_pretend_output(PRETEND_OUTPUT)
        self.assertEqual(
            names,
            [
                "app-misc/foo-1.0::gentoo",
                "dev-lang/python-3.14.1::gentoo",
                "=sys-libs/zlib-1.3.1-r1::gentoo",
            ],
        )

    def test_blocks_lines_are_not_packages(self):
        # The "[blocks b ...]" conflict line must not be counted.
        names = parse_pretend_output(PRETEND_OUTPUT)
        self.assertFalse(any("openssl" in name for name in names))

    def test_empty_case(self):
        self.assertEqual(parse_pretend_output(PRETEND_OUTPUT_EMPTY), [])
        self.assertEqual(parse_pretend_output(""), [])


class TestFormatSummary(unittest.TestCase):
    def test_no_updates(self):
        self.assertEqual(format_summary([]), "No updates available.")

    def test_few_names_all_listed(self):
        summary = format_summary(["a/pkg-1", "b/pkg-2"])
        self.assertEqual(
            summary, "2 package(s) can be updated: a/pkg-1, b/pkg-2"
        )

    def test_truncates_long_lists(self):
        names = [f"cat{i}/pkg-{i}" for i in range(25)]
        summary = format_summary(names)
        self.assertIn("25 package(s) can be updated:", summary)
        self.assertIn("cat0/pkg-0", summary)
        self.assertIn("cat9/pkg-9", summary)
        self.assertNotIn("cat10/pkg-10", summary)
        self.assertIn("… and 15 more", summary)

    def test_exactly_max_names_not_truncated(self):
        names = [f"cat{i}/pkg-{i}" for i in range(10)]
        summary = format_summary(names)
        self.assertIn("10 package(s)", summary)
        self.assertNotIn("more", summary)


class TestTeeWrapper(unittest.TestCase):
    """Round 6: the pretend step is tee-captured; the real exit code survives."""

    def test_token_list_becomes_shell_pipeline_preserving_exit_code(self):
        wrapped = runner._tee_shell_command(
            ["emerge", "--pretend", "@world"], Path("/tmp/x.log")
        )
        self.assertTrue(wrapped.startswith("emerge --pretend @world 2>&1 | tee "))
        # Exit code of the real command is preserved via bash PIPESTATUS
        # (/bin/sh is bash on Gentoo — same assumption as the `time` keyword).
        self.assertTrue(wrapped.endswith("; exit ${PIPESTATUS[0]}"))

    def test_capture_path_is_quoted(self):
        wrapped = runner._tee_shell_command(
            ["emerge", "--pretend"], Path("/tmp/with space.log")
        )
        self.assertIn("'/tmp/with space.log'", wrapped)


class TestRunnerWiring(unittest.IsolatedAsyncioTestCase):
    """The runner must parse the tee-captured pretend output and show the
    summary on the finish screen; the temp capture file must be removed."""

    async def _press_check_updates_with_capture(self, capture_text: str | None):
        """Run menu item 1 with _execute stubbed; return the FinishScreen.

        capture_text None simulates a failed/absent capture (no file written).
        """
        seen: list[FinishScreen] = []
        leftover: list[str] = []

        def fake_execute(app, commands, action, *, capture_index=None, capture_path=None):
            self.assertEqual(capture_index, 1)
            if capture_text is not None:
                Path(capture_path).write_text(capture_text, encoding="utf-8")
            leftover.append(str(capture_path))
            return None  # success

        with (
            patch.object(runner, "_execute", fake_execute),
            # Round 12: hermetic — no dependence on the machine's eselect state.
            patch("gentoo_update.news.unread_items", lambda: []),
            # Round 13: hermetic — flatpak detection faked off; the
            # "Update flatpak" entry would shift the number keys these tests press.
            patch("gentoo_update.flatpak.binary_present", lambda: False),
            patch("gentoo_update.update_state.UPDATE_STATE_PATH", Path("/nonexistent-hermetic-update-state.json")),
        ):
            app = GentooUpdateApp()
            async with app.run_test() as pilot:
                await pilot.press("1")
                self.assertIsInstance(app.screen, FinishScreen)
                seen.append(app.screen)
        # The temp capture file in /tmp is removed after parsing.
        for path in leftover:
            self.assertFalse(Path(path).exists())
        return seen[0]

    async def test_summary_shown_for_successful_pretend(self):
        screen = await self._press_check_updates_with_capture(PRETEND_OUTPUT)
        box = screen._render_box()
        self.assertIn("3 package(s) can be updated:", box)
        self.assertIn("app-misc/foo-1.0::gentoo", box)

    async def test_no_updates_case(self):
        screen = await self._press_check_updates_with_capture(PRETEND_OUTPUT_EMPTY)
        self.assertIn("No updates available.", screen._render_box())

    async def test_finish_screen_separators_wired_for_both_cases(self):
        # Round 19: the real runner path shows exactly two separator rows on
        # the check-updates finish screen — both the with-packages and the
        # no-updates case.
        for capture in (PRETEND_OUTPUT, PRETEND_OUTPUT_EMPTY):
            screen = await self._press_check_updates_with_capture(capture)
            self.assertEqual(len(_separator_row_indexes(screen._render_box())), 2)


class TestFinishSummarySeparators(unittest.TestCase):
    """Round 19 (Option A, developer-approved mockup): the check-updates
    finish screen's summary block is its own visual card — exactly one
    separator row above the first summary line and one below the last
    summary line. The update-system finish screen (no summary block) renders
    NO separators."""

    def _assert_two_separators(self, screen: FinishScreen) -> None:
        box = screen._render_box()
        rows = box.splitlines()
        separators = _separator_row_indexes(box)
        self.assertEqual(len(separators), 2)
        # First separator: directly below the "Check updates finished." line.
        title = next(
            i for i, line in enumerate(rows) if line.startswith("= Check updates finished.")
        )
        self.assertEqual(separators[0], title + 1)
        # Second separator: directly above the first menu item.
        first_option = next(
            i for i, line in enumerate(rows) if "1. Main menu" in line
        )
        self.assertEqual(separators[1], first_option - 1)
        # The summary lines sit between the two separators.
        self.assertEqual(first_option - separators[0], len(rows[separators[0] + 1 : separators[1]]) + 2)

    def test_with_packages_case(self):
        names = ["app-misc/foo-1.0", "dev-lang/python-3.14.1", "sys-libs/zlib-1.3.1-r1"]
        summary = "\n".join(format_summary_wrapped(names, 80))
        self._assert_two_separators(FinishScreen("Check updates finished.", summary=summary))

    def test_wrapped_multi_line_summary_case(self):
        # Narrow console -> the summary wraps onto several lines; the two
        # separators still bracket the whole block exactly once each.
        names = [f"cat{i}/pkg-{i}-1.0" for i in range(6)]
        summary = "\n".join(format_summary_wrapped(names, 40))
        self.assertGreater(len(summary.splitlines()), 1)  # sanity: it wrapped
        self._assert_two_separators(FinishScreen("Check updates finished.", summary=summary))

    def test_no_updates_case(self):
        self._assert_two_separators(
            FinishScreen("Check updates finished.", summary="No updates available.")
        )

    def test_update_system_finish_screen_has_no_separators(self):
        box = FinishScreen("Update system finished.", duration_seconds=65)._render_box()
        self.assertEqual(_separator_row_indexes(box), [])


if __name__ == "__main__":
    unittest.main()