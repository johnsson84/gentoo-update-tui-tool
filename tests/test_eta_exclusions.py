"""Round 23: the exclusion-aware main-menu ETA line.

The displayed ETA is computed from the pending-update list MINUS the packages
currently matched by the settings exclude field, and carries a '(+N excluded)'
hint folded into the line's parenthesis when N > 0. Covered here:

- the PURE partition function build_times.filter_excluded (matching rule
  incl. the bare-name edge, duplicates, empty field, spaces around commas);
- the rendered ETA line for excluded / not-excluded combinations and the
  folded-parenthesis format (build_times.format_eta_text);
- the LIVE re-render paths: 'e' toggle on the Show updates screen, the
  settings exclude field, the check-updates run itself, and startup-from-state.

Hermeticity (AGENTS.md rule): EVERY test that touches a state-saving function
(save_settings via the 'e' toggle / settings screen, update_state.save_state,
build_times.save_build_times) patches SETTINGS_PATH / UPDATE_STATE_PATH /
BUILD_TIMES_PATH to temp paths. No real emerge/eix-sync/sudo/qlop/eselect/
flatpak command is ever started.

Run from the project root with:
    .venv/bin/python -m unittest discover -s tests -v
"""

import datetime
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gentoo_update import build_times  # noqa: E402
from gentoo_update import runner  # noqa: E402
from gentoo_update import settings as settings_module  # noqa: E402
from gentoo_update import update_state  # noqa: E402
from gentoo_update.app import GentooUpdateApp  # noqa: E402
from gentoo_update.menu_screen import MenuScreen  # noqa: E402
from gentoo_update.settings_screen import ExcludeInput  # noqa: E402
from gentoo_update.updates_screen import UpdatesScreen  # noqa: E402
from rich.markup import escape  # noqa: E402
from textual.widgets import Static  # noqa: E402

#: The staleness-note clock is pinned (same pattern as tests/test_eta_ui.py)
#: so the '[checked HH:MM]' suffix is deterministic.
PINNED_NOW = datetime.datetime(
    2026, 12, 28, 14, 32, tzinfo=datetime.timezone(datetime.timedelta(hours=1))
)
PINNED_NOTE = "[checked 14:32]"


def _static_content(widget: Static) -> str:
    return str(getattr(widget, "_Static__content", ""))


class TestFilterExcludedPure(unittest.TestCase):
    """build_times.filter_excluded — the pure partition of a pending-update
    atom list by the settings exclude field."""

    def test_exact_category_name_match(self):
        # The exclude entry matches by normalized key: the versioned pending
        # atom is filtered out by the bare category/name entry.
        settings = {"exclude_packages": "app-misc/foo"}
        kept, count = build_times.filter_excluded(
            ["app-misc/foo-1.0", "dev-lang/bar-2.0"], settings
        )
        self.assertEqual(kept, ["dev-lang/bar-2.0"])
        self.assertEqual(count, 1)

    def test_bare_name_rule(self):
        # Developer-approved round-20 rule, reused verbatim: a hand-typed
        # bare 'gcc' matches a pending atom whose key is exactly 'gcc' —
        # never 'app-portage/gcc'.
        settings = {"exclude_packages": "gcc"}
        kept, count = build_times.filter_excluded(
            ["app-portage/gcc-13.2", "gcc"], settings
        )
        self.assertEqual(kept, ["app-portage/gcc-13.2"])
        self.assertEqual(count, 1)

    def test_operator_and_repo_suffixes_normalize(self):
        settings = {"exclude_packages": "app-misc/foo"}
        kept, count = build_times.filter_excluded(
            ["=app-misc/foo-1.0::gentoo", "~app-misc/foo-2.0:0"], settings
        )
        self.assertEqual(kept, [])
        self.assertEqual(count, 1)  # both rows are the SAME package key

    def test_duplicate_pending_atoms_count_once(self):
        # Two pending atoms normalizing to the same key count as ONE excluded
        # package (the count is of distinct packages).
        settings = {"exclude_packages": "app-misc/foo"}
        kept, count = build_times.filter_excluded(
            ["app-misc/foo-1.0", "app-misc/foo-2.0"], settings
        )
        self.assertEqual(kept, [])
        self.assertEqual(count, 1)

    def test_duplicate_exclude_entries_count_once(self):
        settings = {"exclude_packages": "app-misc/foo, app-misc/foo"}
        kept, count = build_times.filter_excluded(["app-misc/foo-1.0"], settings)
        self.assertEqual(kept, [])
        self.assertEqual(count, 1)

    def test_empty_field_matches_nothing(self):
        kept, count = build_times.filter_excluded(
            ["app-misc/foo-1.0"], {"exclude_packages": ""}
        )
        self.assertEqual(kept, ["app-misc/foo-1.0"])
        self.assertEqual(count, 0)

    def test_missing_field_key_matches_nothing(self):
        kept, count = build_times.filter_excluded(["app-misc/foo-1.0"], {})
        self.assertEqual(kept, ["app-misc/foo-1.0"])
        self.assertEqual(count, 0)

    def test_spaces_around_commas(self):
        # split_exclude_atoms already tolerates spaces — the filter inherits it.
        settings = {"exclude_packages": " app-misc/foo , dev-lang/bar "}
        kept, count = build_times.filter_excluded(
            ["app-misc/foo-1.0", "dev-lang/bar-2.0", "cat/pkg-1"], settings
        )
        self.assertEqual(kept, ["cat/pkg-1"])
        self.assertEqual(count, 2)

    def test_unmatched_exclude_entries_do_not_inflate_the_count(self):
        settings = {"exclude_packages": "sys-kernel/linux, app-portage/gcc"}
        kept, count = build_times.filter_excluded(["app-misc/foo-1.0"], settings)
        self.assertEqual(kept, ["app-misc/foo-1.0"])
        self.assertEqual(count, 0)

    def test_empty_pending_list(self):
        kept, count = build_times.filter_excluded(
            [], {"exclude_packages": "app-misc/foo"}
        )
        self.assertEqual(kept, [])
        self.assertEqual(count, 0)


class TestFormatEtaTextExcluded(unittest.TestCase):
    """build_times.format_eta_text — the folded-parenthesis rendering."""

    def test_excluded_only(self):
        # Every kept package has recorded times: no not-recorded part, so the
        # parenthesis carries ONLY the excluded hint.
        text = build_times.format_eta_text(
            {"app-misc/foo": [60.0]}, ["app-misc/foo-1.0"], excluded=1
        )
        self.assertEqual(
            text, "Next emerge update ETA: 1 min (+1 excluded)"
        )

    def test_both_parts_folded_into_one_parenthesis(self):
        text = build_times.format_eta_text(
            {"app-misc/foo": [60.0, 240.0]},
            ["app-misc/foo-1.0", "dev-lang/bar-2.0"],
            excluded=1,
        )
        self.assertEqual(
            text,
            "Next emerge update ETA: 2 min (+1 not recorded packages, +1 excluded)",
        )

    def test_all_pending_excluded_renders_the_empty_list_variant(self):
        # The caller filtered everything out: the atoms list is empty, but the
        # count is NOT zero — the hint still shows (developer rule: N > 0 =>
        # the line shows the count).
        text = build_times.format_eta_text(
            {"app-misc/foo": [60.0]}, [], excluded=3
        )
        self.assertEqual(
            text, "Next emerge update ETA: no updates available (+3 excluded)"
        )

    def test_no_recorded_times_variant_carries_the_hint(self):
        text = build_times.format_eta_text({}, ["app-misc/foo-1.0"], excluded=1)
        self.assertEqual(
            text, "Next emerge update ETA: no recorded build times yet (+1 excluded)"
        )

    def test_note_still_appended_last(self):
        text = build_times.format_eta_text(
            {"app-misc/foo": [60.0]},
            ["app-misc/foo-1.0"],
            note=PINNED_NOTE,
            excluded=2,
        )
        self.assertEqual(
            text, f"Next emerge update ETA: 1 min (+2 excluded) {PINNED_NOTE}"
        )

    def test_excluded_zero_is_the_old_behaviour(self):
        # Backwards compatibility: excluded defaults to 0 — every pre-round-23
        # line is unchanged.
        self.assertEqual(
            build_times.format_eta_text({}, ["app-misc/foo-1.0"]),
            "Next emerge update ETA: no recorded build times yet",
        )
        self.assertEqual(
            build_times.format_eta_text({"app-misc/foo": [60.0]}, []),
            "Next emerge update ETA: no updates available",
        )


def _hermetic_patches(tmp: Path):
    """The standard patch set (AGENTS.md hermeticity rule): every state file
    path redirected to temp files; news + flatpak detection faked off (an
    unexpected extra menu entry would shift the number keys these tests
    press); the staleness-note clock pinned."""
    return [
        patch.object(settings_module, "SETTINGS_PATH", tmp / "settings.json"),
        patch.object(update_state, "UPDATE_STATE_PATH", tmp / "update_state.json"),
        patch.object(build_times, "BUILD_TIMES_PATH", tmp / "build_times.json"),
        patch.object(update_state, "now_local", lambda: PINNED_NOW),
        patch.object(runner, "collect_build_times", lambda app, *, last_action: None),
        patch("gentoo_update.news.unread_items", lambda: []),
        patch("gentoo_update.flatpak.binary_present", lambda: False),
    ]


@asynccontextmanager
async def _session(state_packages=None, *, build_data=None, exclude=""):
    """Headless app session, everything hermetic. ``state_packages`` None ->
    no state file at all; a list -> update_state.json holding it (checked_at
    pinned). ``exclude`` seeds the settings exclude field BEFORE startup."""
    with tempfile.TemporaryDirectory() as tmp:
        patchers = _hermetic_patches(Path(tmp))
        for p in patchers:
            p.start()
        try:
            # INSIDE the patch context, so nothing leaks to the real files.
            if build_data is not None:
                build_times.save_build_times(build_data)
            if exclude:
                settings_module.save_settings({"exclude_packages": exclude})
            if state_packages is not None:
                update_state.save_state(list(state_packages), when=PINNED_NOW)
            app = GentooUpdateApp()
            async with app.run_test() as pilot:
                await pilot.pause()
                yield app, pilot
        finally:
            for p in patchers:
                p.stop()


class TestLiveExclusionAwareEta(unittest.IsolatedAsyncioTestCase):
    """The displayed ETA drops/rises live with the exclude field — via the
    Show updates 'e' toggle, the settings field, the check-updates run and
    startup-from-state."""

    BOTH_RECORDED = {"app-misc/foo": [60.0], "dev-lang/bar": [120.0]}
    PACKAGES = ["app-misc/foo-1.0", "dev-lang/bar-2.0"]

    async def test_startup_from_state_reflects_the_exclude_field(self):
        # Exclusions made BEFORE a restart are reflected from the very first
        # render: foo (60 s) excluded -> only bar (120 s) remains.
        async with _session(
            self.PACKAGES, build_data=self.BOTH_RECORDED, exclude="app-misc/foo"
        ) as (app, pilot):
            self.assertEqual(
                app.eta_text,
                f"Next emerge update ETA: 2 min (+1 excluded) {PINNED_NOTE}",
            )
            eta = _static_content(app.screen.query_one("#eta-box"))
            self.assertIn(
                f"Next emerge update ETA: 2 min (+1 excluded) {escape(PINNED_NOTE)}",
                eta,
            )

    async def test_toggle_e_in_show_updates_drops_and_restores_live(self):
        async with _session(self.PACKAGES, build_data=self.BOTH_RECORDED) as (app, pilot):
            # Startup: foo 60 s + bar 120 s = 3 min, no hint.
            self.assertEqual(
                app.eta_text, f"Next emerge update ETA: 3 min {PINNED_NOTE}"
            )
            # '2' = Show updates (menu: check, show_updates, update,
            # settings, exit — news/flatpak faked off).
            await pilot.press("2")
            await pilot.pause()
            self.assertIsInstance(app.screen, UpdatesScreen)
            # 'e' on the first (highlighted) row: app-misc/foo excluded.
            await pilot.press("e")
            await pilot.pause()
            self.assertEqual(app.settings["exclude_packages"], "app-misc/foo")
            await pilot.press("escape")  # back to the menu -> resume
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)
            # The estimate dropped live: only bar (120 s) remains + the hint.
            self.assertEqual(
                app.eta_text,
                f"Next emerge update ETA: 2 min (+1 excluded) {PINNED_NOTE}",
            )
            eta = _static_content(app.screen.query_one("#eta-box"))
            self.assertIn(
                f"Next emerge update ETA: 2 min (+1 excluded) {escape(PINNED_NOTE)}",
                eta,
            )
            # Toggle back: 'e' again removes the entry -> estimate rises again.
            await pilot.press("2")
            await pilot.pause()
            await pilot.press("e")
            await pilot.pause()
            await pilot.press("escape")
            await pilot.pause()
            self.assertEqual(app.settings["exclude_packages"], "")
            self.assertEqual(
                app.eta_text, f"Next emerge update ETA: 3 min {PINNED_NOTE}"
            )

    async def test_settings_exclude_field_path(self):
        # Typing into the settings exclude field and returning to the menu
        # re-renders the ETA line live (same on_screen_resume hook).
        async with _session(self.PACKAGES, build_data=self.BOTH_RECORDED) as (app, pilot):
            self.assertEqual(
                app.eta_text, f"Next emerge update ETA: 3 min {PINNED_NOTE}"
            )
            # '4' = Settings (menu shifted by the Show updates entry).
            await pilot.press("4")
            await pilot.pause()
            app.screen.query_one("#exclude-input", ExcludeInput).focus()
            for ch in "app-misc/foo":
                await pilot.press(ch)
            await pilot.pause()
            self.assertEqual(app.settings["exclude_packages"], "app-misc/foo")
            await pilot.press("escape")  # blur the field
            await pilot.press("escape")  # back to the menu -> resume
            await pilot.pause()
            self.assertIsInstance(app.screen, MenuScreen)
            self.assertEqual(
                app.eta_text,
                f"Next emerge update ETA: 2 min (+1 excluded) {PINNED_NOTE}",
            )

    async def test_check_updates_line_is_exclusion_aware(self):
        # A check-updates run reflects exclusions ALREADY in the field (the
        # check never clears it — round 22), right in app.eta_text.
        pretend_output = (
            "[ebuild  U     ] app-misc/foo-1.0::gentoo  USE=\"\" 100 KiB\n"
            "[ebuild  U     ] dev-lang/bar-2.0::gentoo  USE=\"\" 200 KiB\n"
        )

        def fake_execute(app, commands, action, **kwargs):
            Path(kwargs["capture_path"]).write_text(pretend_output, encoding="utf-8")
            return None  # success

        with patch.object(runner, "_execute", fake_execute):
            async with _session(None, build_data={"app-misc/foo": [120.0]},
                                 exclude="dev-lang/bar") as (app, pilot):
                await pilot.press("1")  # check updates (stubbed)
                await pilot.pause()
                # foo recorded (120 s -> '2 min'); bar excluded -> hint, no
                # not-recorded part (bar is the only unrecorded one and it is
                # excluded, not estimated).
                self.assertEqual(
                    app.eta_text,
                    f"Next emerge update ETA: 2 min (+1 excluded) {PINNED_NOTE}",
                )

    async def test_no_updates_variant_never_shows_the_hint(self):
        # Developer-approved semantics: a genuine no-updates check has N = 0
        # (nothing pending to exclude), so the hint never appears there — even
        # with a NON-EMPTY exclude field. This falls out of the filter (empty
        # pending list -> count 0), it is not special-cased.
        def fake_execute(app, commands, action, **kwargs):
            Path(kwargs["capture_path"]).write_text(
                ">>> All requested packages are already installed.\n",
                encoding="utf-8",
            )
            return None

        with patch.object(runner, "_execute", fake_execute):
            async with _session(None, exclude="app-portage/gcc") as (app, pilot):
                await pilot.press("1")
                await pilot.pause()
                self.assertEqual(
                    app.eta_text,
                    f"Next emerge update ETA: no updates available {PINNED_NOTE}",
                )
                self.assertNotIn("excluded", app.eta_text)

    async def test_default_line_is_untouched_without_state(self):
        # No state file -> derive_eta_text returns None -> the stored default
        # line stays as-is no matter what the exclude field holds.
        async with _session(None, exclude="app-portage/gcc") as (app, pilot):
            self.assertEqual(app.eta_text, build_times.DEFAULT_ETA_TEXT)

    async def test_successful_update_clears_the_field_and_the_hint(self):
        # Round 22 behaviour preserved: a successful update clears the field
        # AND the state — the ETA line falls back to the default, no hint.
        async with _session(self.PACKAGES, build_data=self.BOTH_RECORDED) as (app, pilot):
            with patch.object(
                runner, "_execute", lambda app_, commands, action, **kw: None
            ):
                await pilot.press("3")  # update system (menu shifted)
                await pilot.pause()
            self.assertEqual(app.settings["exclude_packages"], "")
            self.assertEqual(app.eta_text, build_times.DEFAULT_ETA_TEXT)
            await pilot.press("escape")  # finish screen -> menu
            await pilot.pause()
            self.assertEqual(app.eta_text, build_times.DEFAULT_ETA_TEXT)
            eta = _static_content(app.screen.query_one("#eta-box"))
            self.assertIn(build_times.DEFAULT_ETA_TEXT, eta)


if __name__ == "__main__":
    unittest.main()