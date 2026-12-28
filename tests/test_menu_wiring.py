"""Side-effect-free wiring test for menu items 1-2 (build step 4).

Verifies that selecting "Check updates" / "Update system" on the main menu
dispatches to the runner — with the runner's execution functions patched out,
so no real emerge/sync/sudo command is ever started.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update.app import GentooUpdateApp  # noqa: E402


class TestMenuWiring(unittest.IsolatedAsyncioTestCase):
    async def _press_and_collect(self, key: str) -> list[str]:
        """Press a key on the main menu; return which runner fn was called."""
        calls: list[str] = []

        def fake_check_updates(app):
            calls.append("check")

        def fake_update_system(app):
            calls.append("update")

        with (
            patch("gentoo_update.runner.run_check_updates", fake_check_updates),
            patch("gentoo_update.runner.run_update_system", fake_update_system),
            # Round 12: hermetic — the startup news check must never depend on
            # the machine's eselect state (an unread-news menu would shift the
            # number keys these tests press).
            patch("gentoo_update.news.unread_items", lambda: []),
            # Round 13: hermetic — flatpak detection faked off; the
            # "Update flatpak" entry would shift the number keys these tests press.
            patch("gentoo_update.flatpak.binary_present", lambda: False),
            patch("gentoo_update.update_state.UPDATE_STATE_PATH", Path("/nonexistent-hermetic-update-state.json")),
        ):
            app = GentooUpdateApp()
            async with app.run_test() as pilot:
                await pilot.press(key)
        return calls

    async def test_item_1_dispatches_to_check_updates(self):
        self.assertEqual(await self._press_and_collect("1"), ["check"])

    async def test_item_2_dispatches_to_update_system(self):
        self.assertEqual(await self._press_and_collect("2"), ["update"])


if __name__ == "__main__":
    unittest.main()