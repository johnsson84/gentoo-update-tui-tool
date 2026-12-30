# SPEC.md — Gentoo update TUI

TUI app to update Gentoo.

## RELEASE: v1.0 (2026-12-27)

Developer declared v1.0 after testing: `dev` merged into `master` and tagged `v1.0`. All rounds 1-11 included. Future development continues on `dev`; `master` is updated only when the developer explicitly says so.

## RELEASE: v1.2 (2026-12-28)

Developer declared v1.2 after testing rounds 13–17: `dev` merged into `master` and tagged `v1.2`. Adds flatpak support (rounds 13–14) and the width-adaptive ASCII-art main-menu title (rounds 16–17 + developer's slash fix). Versioning follows semver (MINOR bump for a new feature). Future development continues on `dev`; `master` is updated only when the developer explicitly says so.

## RELEASE: v1.1 (2026-12-27)

Developer declared v1.1 after testing the news feature: `dev` merged into `master` and tagged `v1.1`. Adds round 12 (eselect news integration) plus its two developer-reported bug fixes (eselect exit-code quirk, markup-escape order). Versioning follows semver (MINOR bump for a new feature). Future development continues on `dev`; `master` is updated only when the developer explicitly says so.

## Main menu (first page)

```
======================
= 1. Check updates   =
= 2. Update system   =
= 3. Settings        =
= 4. Exit            =
======================
```

When "check updates" or "update system" is chosen the app should run the chosen commands as if done regularly in a terminal. The command output must be displayed like a normal command line (streamed, scrollable).

## Commands

The final emerge command is assembled at runtime from the settings menu (confirmed by developer 2026-12-26). Flag mapping:
- Ask → `--ask` / `-a`
- Verbose → `--verbose` / `-v`
- Quiet → `--quiet` / `-q`
- Update → `--update` / `-u`
- Deep → `--deep` / `-D`
- New use → `--newuse` / `-N`
- Changed use → `--changed-use`
- ~~Oneshot → `--oneshot`~~ — REMOVED in round 6 (developer decision 2026-12-26).
- Exclude packages → text field, e.g. `firefox, gcc`, split on commas. TOKEN SHAPE (round 6, source-verified against portage 3.0.83): the atoms go into ONE joined space-separated argument (`--exclude 'firefox gcc'`), NOT separate argv tokens — portage parses options with argparse (`--exclude` has `action="append"`, no `nargs`, so it consumes exactly one token per occurrence) and `_emerge/depgraph.py` does `" ".join(...).split()`; a separate-tokens form would silently bind only the first atom and treat the rest as positional atoms.

Actions:
- **Check updates:** run the configured sync command (`emerge --sync` or `eix-sync`), then `emerge <assembled flags> --pretend @world`. The pretend output shows what would change — this is the point of the action.
- **Update system:** same assembled emerge command without `--pretend`, wrapped in `time` so the length of the update can be viewed afterwards.

### Sudo behavior (confirmed 2026-12-26)
- Sync and real updates need root privileges; a pretend check does not.
- If running as root: no sudo anywhere.
- If running as user with the sudo setting enabled: prepend `sudo` to the sync command and to the update-system emerge, but not to the pretend check. The password prompt appears naturally when needed.

### Sync method (researched 2026-12-26)
Difference found between the two options:
- `emerge --sync` updates the repositories (it delegates to `emaint sync --auto`, honoring repos.conf). It does NOT touch eix's cache — if you use eix, its database goes stale after a plain emerge --sync until eix-update runs.
- `eix-sync` is a shorthand for: `emerge --sync` + backup of previous eix database + `eix-update` + `eix-diff`. So it keeps the eix cache fresh and shows what changed in the tree.

Decision (round 1): offer both in settings as originally requested. Decision (SUPERSEDED — round 5, developer 2026-12-26): remove the sync-method setting entirely; the app auto-detects at runtime instead (see "Developer decisions round 5" below).

## Behavior

- After "update system" or "check updates" finishes, ask whether to go back to the main menu or exit.
- In case of error / failed emerge: write an error log to `./logs/errorlogDDMMYYYY.log` (e.g. `errorlog26122026.log`) — pinned to `<program folder>/logs/` regardless of launch CWD per round 4. If a log for that day already exists, append `-1`, `-2`, … before the extension (`errorlog26122026-1.log`). No retry — a failure means the user probably needs to make manual changes.

## Display approach (decision 2026-12-26)

Chosen: **suspend/resume**. When check updates or update system is chosen, suspend the Textual app so the command runs directly on the real terminal — prompts (`emerge -a` confirmation, sudo password), colors and progress all behave exactly like a normal command line. Output is tee'd to the error log when the command fails. After it finishes, resume the TUI and show the back-to-menu/exit question.

Rationale: satisfies "displayed as if run in a normal command line" with minimal code and zero risk around interactive stdin (sudo requires a real tty). A PTY-embedded terminal widget could keep output inside the TUI frame later if desired, but it is significantly more work; revisit only if the developer wants it.

## Settings menu

List navigable with arrow keys; space toggles/marks the option with a checkbox on the left. Must include a "go back to main menu" entry. Plus one text field (exclude packages).

Options:
- Ask (`-a`) / Verbose (`-v`) / Quiet (`-q`) — developer uses all three every time; kept as independent checkboxes. They are not mutually exclusive: per the developer's experience (and consistent with the emerge man page), -v adds informational output before/during resolution (e.g. USE flags used per package, shown with --pretend), while -q condenses the merge/compile phase to a tidy one-line-per-package display instead of full build chatter. Both together give: rich info up front + condensed compile output.
- Update (`--update` / `u`)
- Deep (`--deep` / `D`)
- New use (`--newuse` / `N`)
- Changed use (`--changed-use`)
- ~~Oneshot (`--oneshot`)~~ — REMOVED in round 6 (developer decision 2026-12-26: only relevant when installing single packages, not for system updates). Stale `oneshot` keys in settings.json are ignored gracefully and drop out on next save (same pattern as sync_method).
- Exclude packages — text field, comma-separated
- Sudo — see sudo behavior above
- ~~Sync method~~ — REMOVED in round 5 (developer decision 2026-12-26): replaced by runtime auto-detection of the `eix-sync` binary. The settings row no longer exists.

## Developer decisions 2026-12-26 (round 2)

- Escape acts as a global back key on screens that can go back (settings → main menu).
- Selecting an unimplemented menu item shows brief placeholder feedback ("not implemented yet").
- `--exclude` is NOT wired into command assembly yet — the settings field persists its value, but the flag becomes active only when the developer asks for that feature later.
- Menus must be centered in the console (fixed and verified 2026-12-26).

## Developer decisions 2026-12-26 (round 3)

- No on-screen notification for failed commands — silent stop is fine. The command output itself stops and shows what went wrong; the user examines it and acts manually (complex errors get solved the normal way in a terminal). This app is mostly used when things work as normal. Step 5's error log file is still written per spec.
- Scrollable output requirement: repo sync and emerge output can be quite long — the developer must be able to scroll up through output lines. With suspend/resume this should be native terminal scrolling while commands run; verify the behavior and flag it if insufficient (do not build extra viewer UI unrequested).
- Check-updates always runs sync first — confirmed by developer (that is how available updates are determined). Time command is NOT needed for check-updates.
- `time` summary: should be visible at the end of an update-system run, before going back to the main menu (step 6 finish flow handles this).

## Implementation notes: steps 5-6 (2026-12-26)

- **Error log content (step 5):** minimal — timestamp, which action failed (check updates / update system), exit code, and the command (shell-quoting token lists so they can be copy-pasted into a terminal). Command *output* is deliberately NOT captured: capturing would require piping the child's stdio, which breaks interactive prompts (sudo password, emerge -a confirmations read from the tty). Whether output should also be captured (would need PTY-based execution) is an open question for the developer.
- **Error logs location:** `./logs/` relative to the working directory (per spec wording); gitignored. Each failed run writes its own file per the naming rule (`errorlogDDMMYYYY.log`, then `-1`, `-2`, …). Writing is best-effort: a logging failure never crashes the TUI.
- **Time summary visibility (step 6):** with suspend/resume, the shell's `time` output appears on the terminal during execution but is covered by Textual's resume redraw. So for update-system runs the app measures wall-clock time itself and shows "Finished in Xm Ys." on the finish screen. The `time` wrapper stays (spec requires it; harmless). No duration shown for check-updates.
- **Finish flow (step 6):** after either action, a centered prompt asks "1. Main menu / 2. Exit" (arrow keys + Enter/number keys; Escape = back to main menu per round 2).

## Developer decisions 2026-12-26 (round 4)

- Runtime files belong inside the program folder: pin the error-log directory to `<program folder>/logs/` regardless of launch CWD (settings.json is already pinned this way). Developer: location "is not that important more than that it is saved within the programs folder".
- Launcher requirement: developer wants a single simple executable file in the project root to launch the app ("a script or whatever — simple and tidy"). It must work from any working directory and handle a missing .venv gracefully.
- Finish prompt should mention the error-log path when a command failed (approved). Time summary stays app-measured "Finished in Xm Ys." (current behavior confirmed).
- Error log content (timestamp/action/exit code/command) confirmed sufficient for now.
- Symlink of /var/log/emerge.log into the app's logs folder: raised by developer, awaiting decision after manager recommendation (manager recommends against auto-symlinking — see below). Not implemented until confirmed.

## Developer decisions 2026-12-26 (round 5)

- Sync method setting REMOVED from the settings menu. The app auto-detects at runtime: if the `eix-sync` binary is on PATH, use it; otherwise fall back to `emerge --sync` silently — no note needed, since this is now expected behavior rather than an exception. Developer rationale: eix is optional on Gentoo, so its presence means deliberate installation and desire to use it; eix-sync is a strict superset of emerge --sync (same underlying sync + cache refresh + diff), so nothing is lost.
- Detection must check for the `eix-sync` binary itself (`shutil.which("eix-sync")`), not merely `eix` — check for what is actually run. Detection happens per action, at runtime.
- Stale `sync_method` keys in existing settings.json files are ignored gracefully and drop out on next save (no migration step).
- Detection is presence-only: if `eix-sync` exists but fails at runtime, there is no fallback retry for that run — consistent with the app's no-retry philosophy (failures mean manual intervention). Confirmed by manager 2026-12-26.

## Developer decisions 2026-12-26 (round 6)

- Git workflow: branch `dev` hosts ALL future commits; `master` is updated only when the developer explicitly says so. Remote `origin` (GitHub) added by the developer; pushing is the developer's job — agents never push.
- Oneshot setting REMOVED from the settings menu (developer: only relevant when installing single packages, not for system updates). Stale `oneshot` key in settings.json is ignored gracefully and drops out on next save (same pattern as sync_method).
- `--exclude` wiring ACTIVATED (was deferred): confirmed real via the emerge man page (`--exclude, -X ATOMS`, "a space separated list of package names or slot atoms"). When the exclude box is non-empty, append the exclude atoms to BOTH assembled emerge commands (check-updates pretend AND update-system). Split on commas, trim, drop empties; box defaults to empty. TOKEN FORMAT must be determined from portage's option-parsing source (separate argv tokens vs one joined argument) — asymmetric risk: a wrong guess could silently turn a listed package into a positional atom. If source is ambiguous, use the joined single argument (fails loudly, not silently) and flag as an open question.
- Check-updates summary: after a check-updates run, show a summary of what can be updated (count + package names, truncated gracefully if long). Mechanism: tee-capture the pretend step's output ONLY (pretend never prompts and never gets sudo → safe to pipe; the sync step stays fully native). Parse the package listing lines; handle the empty case. Temp capture file in /tmp, removed after parsing.
- Live preview lines (developer's new feature): below the menu box on the main screen AND below the settings list on the settings screen, two lines showing what each action will actually run ("Check updates : …" / "Update system: …"). Manager default 2026-12-26 (adjustable by developer): show the FULL truth — for check-updates that is the sync command plus the pretend emerge command. Must be computed from the same command_builder functions used for real execution (single source of truth), reflecting runtime facts (sudo only when non-root + setting enabled; eix detection for the sync line). Updates live on every settings change. Long lines: wrap or truncate gracefully.
- Error logging verification (developer point 2): no code change — failure paths are covered by the test suite; real-world confirmation happens naturally on the first genuine failure.

## Implementation notes: round 6 (2026-12-27)

- **--exclude token format:** resolved from portage's source (see Commands section) — one joined space-separated argument. Asserted exactly in tests (`["--exclude", "firefox gcc"]` as two tokens; shell form `--exclude 'firefox gcc'`).
- **Check-updates summary:** the pretend step runs as `<tokens> 2>&1 | tee <tmpfile>; exit ${PIPESTATUS[0]}` via /bin/sh (bash on Gentoo — same assumption as the `time` keyword), so output stays live on the terminal AND is captured; the real exit code is preserved so error logging still works. Temp file in /tmp (mkstemp), removed after parsing. Parsing (`gentoo_update/update_summary.py`) picks `[ebuild ...]`/`[binary ...]` listing lines only (`[blocks ...]` conflict lines are not counted); summary shows "No updates available." or "N package(s) can be updated: …" with the first 10 names + "… and N more". Summary is shown only when the pretend step succeeded.
- **Live preview lines:** `command_builder.build_preview_lines()` calls the real `check_updates_commands`/`update_system_command` and formats via `shlex.join` — single source of truth. Shown below the menu box (refreshed on screen resume, so settings changes are reflected on the way back) and below the settings block (refreshed on every toggle/keystroke). Runtime facts: `runner.is_root()`, `runner.eix_sync_available()` (made public for this).
- **Oneshot:** removed from FLAG_MAP, DEFAULTS and the settings row; stale keys ignored (tested, same pattern as sync_method).

## Developer decisions 2026-12-27 (round 7)

- Live preview lines must use SHORT flag forms in the display (e.g. `emerge -avuDN @world`, not `emerge --ask --update --deep --newuse @world`) — developer: without the short version "the command gets really long and does not fit the screen". The short form clusters the boolean flags into one grouped token (`-avuDN`) in FLAG_MAP order.
- The two preview lines must be CENTERED in the console below their menus, extending from the center like the menu box does (not full-width top-left).
- OPEN QUESTION (defaulted, confirm with developer): the check-updates preview line currently shows the FULL truth (sync && pretend emerge, short form). The developer's mockup showed only `Check updates : eix-sync` — if he prefers the sync-only form, it is a one-line change.

## Implementation notes: round 7 (2026-12-27)

- **Short flag forms (display-only):** `FLAG_MAP` now carries both spellings per flag — `(key, long, short)`, with `None` short for `--changed-use` (emerge has no short option for it). `command_builder.shorten_flag_tokens()` maps long→short and clusters consecutive short forms into ONE grouped token under a single leading dash, in FLAG_MAP order (`-avuDN`; `-avquDN` with quiet). `format_command(..., short=True)` applies it; `build_preview_lines` uses it for the emerge parts only. The runner still receives the untouched long-form tokens from `build_emerge_flags`/`check_updates_commands`/`update_system_command` — no execution behavior changed. Non-flag tokens (`sudo`, `time`, `--pretend`, `--exclude '…'`, `@world`, the sync command) pass through unchanged, so the sync part of the check-updates line stays the full truth (`eix-sync` or `emerge --sync`) — the mockup's sync-only variant remains the OPEN QUESTION above.
- **Centering:** the preview boxes keep their geometry (full-width on the menu screen, column-width on the settings screen) and gained `text-align: center`, so each preview line is centered in the console. This also FIXED a round-6 regression: with two children in one `Center`, Textual aligns them as a block, which left the menu box hard against the left edge once the full-width preview sibling was added — the menu box now has its own nested `Center` wrapper and is centered again (verified headlessly via widget regions and SVG-screenshot text positions in `tests/test_preview_ui.py`).
- Tests: 83 (was 72) — short-form clustering/ordering/changed-use/pass-through, execution-tokens-unchanged, updated preview expectations, and centering geometry checks.

## Developer decisions 2026-12-27 (round 8)

- Preview lines must start at the SAME left position on both screens: both lines share one left edge (left-aligned text block), with the block as a whole centered in the console. No per-line centering — that made the shorter second line start further right than the first (developer: "i dont like how off they are from eachother").
- Settings-screen preview must look the same as the main-menu preview (no ugly wrapped/centered lines there).
- Developer has NOW authorized agents to push to origin (previously pushing was the developer's job). Agents still never push/force-push master.

## Implementation notes: round 8 (2026-12-27)

- **Shared-left-edge preview block:** round 7's per-line `text-align: center` is gone. Each preview is ONE Static whose `width: auto` shrink-wraps its longest line, so both lines share the block's left edge; the block is centered as a whole by its own single-child `Center` wrapper. Verified headlessly: both lines render at the same on-screen column on both screens (`tests/test_preview_ui.py` asserts the shared column, that it equals the centered position of the longest line, and that the menu/settings boxes stay centered).
- **Why one Center per block:** Textual's container `align` shifts a GROUP of children by one common offset (`textual/_arrange.py`) — it never centers children individually, and a shrink-to-content child sitting beside a full-width sibling gets pinned to the screen's left edge (the round-6 regression). A single-child Center is the only reliable per-block centering primitive, so both screens now compose as: `Center(menu/settings column)` + `Center(preview block)`.
- **Settings preview no longer wraps:** it moved OUT of the shrink-to-content `#settings-wrap` column (where `width: 100%` forced wrapping at the settings-box width) into its own Center sibling on the screen, `width: auto` — it now renders identically to the main-menu preview (same left column on both screens, asserted in tests).
- Round 7 behavior kept: short clustered flag forms (`-avuDN`), single source of truth (FLAG_MAP), execution tokens unchanged.

## Developer decisions 2026-12-27 (round 9)

- The displayed "Update system:" preview line must NOT show the shell `time` wrapper — developer: it is not essential for the user to see. DISPLAY-ONLY: `update_system_command` keeps returning the real `time ...` string and the runner executes it unchanged (the `time` keyword and the app-measured finish-screen duration are untouched).
- Implementation: `build_preview_lines` strips a leading `time ` from the formatted update-system line at the display layer only. Tests assert the displayed line has no `time` while the executed string still does.

## Developer decisions 2026-12-27 (round 10) — build-time tracking ACTIVATED

- **Storage:** ONE file `build_times.json` in the program folder (next to settings.json, gitignored): `{"category/package": [seconds, ...]}` — an array of the LAST 5 recorded merge times per package (oldest dropped). Keys are `category/package` (no version) so entries stay general across versions. JSON, same style as settings.json; corrupt/missing file degrades gracefully to empty.
- **Per-package estimate = AVERAGE** of the stored times (developer: the array exists so one bad measurement can't distort the estimate).
- **Automatic recording:** after an update-system run that COMPLETED SUCCESSFULLY (before the finish flow), the app collects that update's per-package merge times via qlop and appends them to the arrays. Only on success — a failed update's partial times must not pollute the data (developer point 4).
- **Manual option "Record build times (qlop)"** in settings (Other section): imports/seeds build_times.json from the existing qlop history — bootstrap for a system with prior emerge.log history (developer's current scenario; useful when starting on a new machine). User-choice feature, not automatic.
- **qlop needs sudo** to read /var/log/emerge.log on this system (developer is not in the portage group — verified: qlop gives Permission denied without it). The app prepends sudo per the existing sudo rules (non-root + setting on). BUILD-TIME RULE STILL APPLIES: agents never run sudo/qlop against the real log during development; parsing is developed and tested against SYNTHETIC fixture logs (`qlop -f <fixture>` or direct parsing), and the developer tests the real thing in the finished app.
- **ETA box (main screen only**, between the menu box and the preview block, styled like the menu box):
  - Default text: `Next update ETA: run check updates`.
  - After a check-updates run: `Next update ETA: <humanized total> (+N not recorded packages)` where total = sum of per-package AVERAGES over the packages in that check's update list, and N counts packages with no recorded times yet. Empty update list → graceful text (e.g. no-updates case).
  - After a SUCCESSFUL update-system run: back to the default text. In-session scope; resets on app restart (no check has run in a new session).
- **Settings restructure (developer point 7):** ONE box containing section header rows — `- Emerge options -` (Ask, Verbose, Quiet, Update, Deep, New use, Changed use, Sudo, Exclude packages) and `- Other -` (Record build times (qlop), Go back to main menu). Section headers are non-selectable label rows; navigation skips them.
- **Exclude field move:** the input renders directly under the "Exclude packages" row; the detached "Exclude packages:" label above the old field box is removed.
- **"Current settings" header:** the developer's hand-built mockup shows a `Current settings` header row + dashed separator inside the preview block. INTERPRETATION (manager, confirm with developer): add that header to the preview block on BOTH screens (round-8 rule: both previews look identical). Easy to revert if unwanted.

## Implementation notes: round 10 (2026-12-27)

- **Storage:** new module `gentoo_update/build_times.py` owns `build_times.json` (program folder, gitignored): `{"category/package": [seconds, ...]}`, arrays trimmed to the LAST 5 (oldest dropped) on merge AND on load (a hand-edited oversize file is handled). Missing/corrupt/wrong-shape files degrade to `{}` — never crashes. `BUILD_TIMES_PATH` is a module-level constant (same patchable pattern as `SETTINGS_PATH`).
- **qlop invocation (chosen from documented flags, verified against a SYNTHETIC fixture log during development — never the real log):** `qlop -C -q -M -t -m [-l]`.
  - `-C` no color (parse-safe), `-q` quiet → flat `category/package: <seconds>` lines (qlop's default atom format is CATEGORY/PN — exactly the storage key shape, no version), `-M` machine → plain elapsed seconds, `-t` → per-action elapsed time, `-m` → merge history ONLY (without any mode flag qlop would also list unmerges/syncs, which must not pollute the arrays).
  - `-l` (automatic recording only) limits selection to the LAST Portage emerge action — i.e. the update that just completed; verified with a two-action synthetic fixture that `-l` selects exactly the last action.
  - The manual "Record build times (qlop)" settings option runs the same flags WITHOUT `-l` → imports/seeds from the FULL qlop history (bootstrap).
  - sudo prepended per the existing rules (non-root + setting on); root needs none. Execution happens suspended on the real terminal (`runner.collect_build_times`) so the sudo password prompt works naturally.
- **Recording:** ONLY after a SUCCESSFUL update-system run (before the finish flow); failed updates record nothing (tested both ways). Best-effort: qlop missing/denied/unreadable log records nothing silently — recording never breaks the update flow.
- **ETA box (main screen only):** menu-box-styled box between the menu box and the preview block; text lives on the App (`app.eta_text`, in-session). Variants: default `Next update ETA: run check updates`; after check-updates `Next update ETA: <humanized> (+N not recorded packages)` — the (+N) suffix is shown only when N > 0, and when NO package has recorded times yet the text is `Next update ETA: no recorded build times yet` (the suffix would be 100% redundant); empty update list → `Next update ETA: no updates available`. Humanize wording follows the developer's example ("1 hour 45 min"): hours spelled out, minutes as "min", sub-minute as "sec".
- **Settings restructure:** one box rendered as TWO Statics sharing one width, with the exclude Input between them (directly under its row); the detached "Exclude packages:" label is removed. Section headers (`- Emerge options -`, `- Other -`) are non-selectable rows; navigation skips them (wraps among selectable rows only). Sudo moved above Exclude packages per the brief's order. The "Record build times (qlop)" row activates on Enter.
- **"Current settings" header:** added inside the preview block on BOTH screens (`command_builder.format_preview_block`: header + dashed rule of the same length) — manager interpretation of the mockup, confirm with developer.
- Tests: 131 (was 84) — storage/trim/corrupt, qlop-output parsing, qlop command shape + sudo rules, atom→key normalization, estimation, humanize, ETA text cases, settings sections navigation/placement, ETA flow (set/reset/failed), preview header, and two tests running the REAL qlop binary against a synthetic fixture log (skipped when qlop is absent).

## Developer decisions 2026-12-27 (round 11)

- Main menu ETA line must LOOK LIKE the preview block and share its LEFT EDGE (same left-aligned column, same styling). It is no longer a separate visually distinct box.
- Settings screen exclude field: the field row must have '=' borders on BOTH sides like the other box rows so the box looks whole (currently the field breaks the box edge).
- Developer confirmed round 10 behavior works: manual qlop import filled build_times.json; ETA estimate reasonable (ffmpeg avg ~71.5s estimated vs 1m42s actual — difference is sync/resolution overhead, expected); "no updates available" ETA text after a successful update accepted as correct.

## Implementation notes: round 11 (2026-12-27)

- **Main-menu ETA line:** now plain text — the '='-bordered box is gone. It shares the preview block's LEFT EDGE by layout: `#eta-box` and `#preview-box` live in ONE `Center`, and Textual's group alignment puts both shrink-to-fit children at the group's left edge, so the ETA line and the preview lines start at the same on-screen column. The `#eta-box` id is kept (tests query it). All ETA text logic (default/check/empty cases, `app.eta_text`, runner set/reset) is unchanged.
- **Settings exclude field row:** the Input now uses Textual's built-in borderless/compact style (`compact=True`: no border, height 1). The field row is a `Horizontal` `#exclude-row` — width equal to the box widget width (`_BOX_WIDTH + 2`, a constant at runtime since row texts have fixed length), `padding: 0 1` — flanked by "=" Statics. The flanking '=' therefore land in exactly the box's '=' columns, so the settings box reads as ONE continuous bordered column through the field. Focus/typing behavior is unchanged (the Input widget itself is untouched; only its decoration).
- **Verification:** headless geometry tests on the rendered SVG screenshot assert (a) the ETA line's on-screen column equals the preview block's on the main screen, and (b) every settings-box row — including the field row — carries '=' at the same left and right on-screen columns. Tests: 134 (was 131). This commit also includes the developer's uncommitted round-11 decisions section above.

## Developer decisions 2026-12-27 (round 12) — eselect news integration

- **Detection:** `eselect news list` (needs NO sudo — state files /var/lib/gentoo/news/news-gentoo.{unread,read} are world-readable). eix-sync provides nothing news-related; eselect is the source. News arrives with the tree sync, so checks happen: at app startup AND after the sync step of check-updates (eix-sync or emerge --sync, auto-detected). Update-system does not sync → no news check there.
- **Menu item:** appears ONLY when unread news exists, in position 2 (pushing Update system to 3, etc.; numbering adapts). Label shows the count: `2. News : 4` (developer's format). Count refreshes after each read; when the last unread item is read → return to main menu and the item disappears (renumbering back).
- **News submenu:** styled like the settings menu box; one row per unread news item, formatted like eselect's list output but WITHOUT the 'N' marker (the submenu only shows unread items anyway). The row number is the number eselect itself gives the item (developer: keep eselect's numbering, e.g. [21]/[26]/[33] — never renumber 1..n on our side; eselect news read expects its own list positions). Plus a "Go back to main menu" row like settings. Navigation: arrows/Enter/Escape as elsewhere.
- **Reading an item:** select a row → the app runs `eselect news read <n>` (sudo prepended per the existing sudo rules — developer will NOT join the portage group, so root is always needed for root things) with stdout redirected to a temp file, then displays the temp file via `less` (suspended, real terminal). WHY the temp file: eselect news read has NO pager of its own; piping it directly into less risks SIGPIPE killing eselect before it updates its read-state files, leaving items unread forever. The temp file lets eselect complete cleanly. Temp file removed after viewing.
- **After viewing (less exited):** re-run the list; refresh submenu rows + menu-item count; if no unread news remains → back to main menu, news item gone.
- **Graceful:** if eselect news list fails or eselect is missing → no menu item, no crash (same philosophy as the eix fallback).
- **Development rule:** agents may run `eselect news list` (read-only) for fixture/verification work but NEVER `eselect news read` (it mutates system state — the developer tests that in the finished app), and never sudo.

## Implementation notes: round 12 (2026-12-27)

- **New module `gentoo_update/news.py`:** pure parsing of `eselect news list` output (`parse_news_list`: eselect's OWN numbering preserved verbatim, 'N' marker column detected after the bracket padding, ANSI colour stripped) plus the graceful `unread_items()` (runs `eselect news list` with NO sudo — the state files are world-readable; eselect missing or non-zero exit → empty list, no crash). Output shape verified against the real eselect-news module source: `do_read <n>` indexes the SAME `find_items` list that `do_list` numbers, so eselect's list positions are exactly what `read <n>` expects — we never renumber.
- **Detection points:** app startup (`GentooUpdateApp.__init__`) and after a SUCCESSFUL check-updates run (`runner.run_check_updates` — news arrives with the tree sync). Update-system does not sync → no check there. INTERPRETATION (confirm): the post-check refresh happens only when the whole check succeeds; if sync succeeded but the pretend step failed, the count refreshes at the next successful check/restart.
- **Dynamic menu:** `MenuScreen` builds its entries from a kind list — a 'news' entry ('News : N', the developer's format) is inserted at position 2 only while unread news exists. Number-key bindings stay static class-level Bindings ("1".."5") but map to POSITIONS in the current entry list: with the news entry, "2" means News and "5" means Exit; without it, "2" is Update system again and "5" is ignored (`action_select_index` guards out-of-range presses). Labels renumber from the current list; on screen resume the selection is clamped and the menu re-rendered, so the item appears/disappears with correct numbering.
- **News submenu (`gentoo_update/news_screen.py`):** '=' box rows styled like the settings box; one row per unread item as `[{eselect number}] {date}  {title}` (no 'N' marker) + a "Go back to main menu" row; arrows/Enter/Escape like the settings screen. INTERPRETATION (confirm): eselect's extra bracket padding is not reproduced — the row shows the number and the entry text, one space apart.
- **Read flow (`runner.read_news_item`):** `eselect news read <n>` (sudo per the existing rules; root needs none) with STDOUT REDIRECTED TO AN mkstemp TEMP FILE, then `less` over that file — both steps suspended on the real terminal (the sudo prompt works naturally). The temp file is removed afterwards whatever happens. WHY the temp file (developer): piping eselect straight into less risks SIGPIPE killing it before it updates its read-state files. After less exits the submenu re-runs the list: rows + menu count refresh; when no unread news remains it pops to the main menu (item disappears, numbering reverts). INTERPRETATION (confirm): a FAILED read (e.g. sudo denied) is silent — no error log, item stays unread (best-effort philosophy).
- **Hermetic tests:** EVERY app-level test file now patches `gentoo_update.news.unread_items` → [] — without that, a machine with unread news would shift the number keys those tests press (worst case: "2"/"3" dispatching to Update system and running real emerge). New `tests/test_news.py` (24 tests): parse fixtures (mixed N markers, ANSI colour, empty/(none found), sparse eselect numbering), graceful detection (missing/failing eselect, no-sudo command shape), sudo rules + verbatim numbers, read flow (subprocess patched: temp-file redirect, less invocation, cleanup, failure path), dynamic-menu mapping (appearance/disappearance, number keys, '5' guard), submenu rows (eselect numbering, no N marker) and the read-until-empty pop flow. Tests: 158 (was 134).

## Implementation notes: round 12 bug fix (2026-12-27, developer-reported)

- **eselect exit-code quirk:** eselect's news module ends `do_list` with `[[ ${n} -eq 0 ]] && ... write_kv_list_entry ...` — a bash function's exit status is its LAST command's, so `eselect news list` exits **1 exactly when news items exist** (and 0 when there are none). The original `unread_items()` gated on a non-zero exit code, which hid the News menu whenever there WAS news to read (developer hit this immediately). Fix: detection keys on STDOUT only — the parser matches '[n]' entry lines, so error output without entries still yields [] gracefully; the exit code is ignored for `news list`. Regression test added (`test_eselect_exit_code_is_ignored_when_items_exist`). Lesson for any future eselect integration: do not trust eselect's exit codes.
- **Markup-escape order bug (developer-reported, same day):** the news box applied `escape()` AFTER wrapping the selected row in `[reverse]...[/]` tags, escaping the tags themselves — the screen showed literal `[reverse]`/`[/]` text. Fix: escape the row CONTENT first, then wrap the escaped line in the selection tags (the settings screen's order). Regression test renders the box through a Rich Console and asserts no literal tags in the plain text.
- Tests: 160 (was 158).

## Developer decisions 2026-12-27 (round 13) — flatpak support

- **Menu entry `Update flatpaks`:** position after "Update system" (developer-approved). ALWAYS visible whenever the flatpak binary exists (developer: showing the entry proves flatpak is supported, even with nothing to update). Hidden only when flatpak is missing (shutil.which — same graceful philosophy as eix/news). Label reflects check state (developer's exact wording): `Update flatpak: N available` when the background check finds N updates; `Update flatpak: no updates available` when N == 0. Number-key mapping follows the existing dynamic-menu pattern (news entry may also be present → up to 6 entries).
- **Update-count check (detection):** flatpak has NO dry-run. Check = run `flatpak update -u` with `n` fed on stdin (cancel at the prompt), parse stdout: count lines matching the numbered-list pattern (`^\s*\d+\.`); "Nothing to do." / empty → 0. NEVER uses `-y` during the check. Runs in a background daemon thread at startup so app startup never blocks; the menu label updates when the check finishes. Graceful: flatpak missing, network failure, non-zero exit → treated as "no updates known", no crash, no error log noise (best-effort, same as news detection).
- **Scope: user only, `-u` explicit.** Developer said he normally runs bare `flatpak update`; verified empirically that bare == `-u` on his system (identical output: "Proceed with these changes to the user installation?"). App uses `-u` explicitly because bare defaults to SYSTEM scope — on a machine with system installations it would prompt for sudo, violating the "no sudo for flatpak" rule. `-u` guarantees user scope everywhere; zero downside.
- **Running the update:** the entry runs the real `flatpak update -u` (plus `-y` iff the settings toggle is on) via the existing suspend/resume runner (real terminal — the prompt, progress and sudo never needed). After a SUCCESSFUL flatpak update run, re-run the background check so the count/label refreshes (→ "no updates available").
- **Settings:** new third box section `- Flatpak -` with one toggle row `Auto-confirm (-y)` — when ON, `-y` is added to the real update command; when OFF (DEFAULT), the user answers the Y/n prompt themselves. Toggle persists via the existing settings JSON mechanism.
- **ETA rename:** the main-menu ETA line text becomes `Next emerge update ETA: …` (was "Next update ETA") — it stays Portage-only, flatpaks are NOT included (developer-approved). Update tests referencing the old string.
- **Docs:** README.md gains a flatpak section after implementation; version bump to 1.2 only when the developer declares it.

## Implementation notes: round 13 (2026-12-27)

- **New module `gentoo_update/flatpak.py`** (mirrors news.py): pure parsing + graceful detection. `binary_present()` = shutil.which('flatpak'); `count_updates_from_output(text)` counts lines matching `^\s*\d+\.` (single- and double-digit numbering; the Op column is irrelevant — every numbered row counts; "Nothing to do."/empty/error → 0); `check_updates()` runs `flatpak update -u` with a single `n` on stdin (capture_output, text, timeout=120 s), IGNORES the exit code (flatpak exit codes untrustworthy — the round-12 eselect lesson) and swallows ALL exceptions → 0. The check NEVER uses `-y`.
- **Background startup check (`app.py`):** when the binary exists, `on_mount` spawns a daemon thread running the check; the result travels back via a Textual `Message` + `post_message` (thread-safe, fire-and-forget — returns False once the app is closing, so a thread landing after shutdown is a silent no-op: no 'event loop is closed' tracebacks, no un-awaited-coroutine warnings). The handler stores the count and re-renders every MenuScreen. The runner calls `app.refresh_flatpak_count_async()` after a SUCCESSFUL flatpak update so the label refreshes (→ 'no updates available').
- **Dynamic menu:** `MenuScreen._menu_kinds()` inserts the flatpak entry directly after 'Update system' whenever `app.flatpak_present` (entry visible REGARDLESS of count — developer: it proves flatpak support; hidden only when the binary is missing). Label: `Update flatpak: N available` / `Update flatpak: no updates available` (developer's exact wording, singular 'flatpak'). Static number-key Bindings extended with "6"; presses map to POSITIONS in the current entry list (same guard pattern as round 12's news entry): with news+flatpak the order is check(1), news(2), update(3), flatpak(4), settings(5), exit(6); '6' is ignored when fewer entries are present. INTERPRETATION (confirm): the box content width grows to fit the longer flatpak label (`_menu_content_width` = max(classic 22-col width, widest row + 4)) so centering is preserved — the classic width is kept when all labels fit.
- **Action:** selecting the entry runs the real `flatpak update -u` (+ `-y` iff the settings toggle is on) via the existing suspend/resume runner — user scope, NO sudo ever. Failed runs go through the existing `_execute` error-logging path; success shows `FinishScreen("Flatpak update finished.")` like the other actions (INTERPRETATION: for consistency — confirm).
- **Settings:** third section header `- Flatpak -` + one toggle row `Auto-confirm (-y)` (`flatpak_auto_confirm`, DEFAULT OFF, persisted via the existing JSON mechanism; missing key in old files → default False). INTERPRETATION (confirm): the section was appended AFTER '- Other -', so 'Go back to main menu' is no longer the last row.
- **ETA rename:** `build_times.DEFAULT_ETA_TEXT` → `Next emerge update ETA: …` (stays Portage-only; flatpaks not included). Tests updated.
- **Hermetic tests:** flatpak EXISTS on the dev machine, so every app-level test file patches `gentoo_update.flatpak.binary_present` → False (same pattern as the news patches — otherwise the new entry shifts the number keys those tests press). New `tests/test_flatpak.py` (28 tests): parser (developer's real excerpt verbatim → 4; programmatic full 16-line list → 16; "Nothing to do."/empty/error → 0), check command shape (`flatpak update -u`, `n` on stdin, no `-y`, exit code ignored, FileNotFoundError/TimeoutExpired/PermissionError → 0), `update_command` ±`-y`, binary detection, menu visibility + both label states + background-thread landing, six-entry number-key mapping with news+flatpak, settings default/persistence (old config without the key), ETA rename. Tests: 189 (was 160).
- NOTE on the brief's fixture: the pasted real output shows only 4 numbered rows (1, 2, 5, 16) while the parenthetical says the real list had 16 — the excerpt is kept verbatim (count 4) AND a programmatic 16-row fixture asserts count 16.

## Developer decisions 2026-12-27 (round 14) — settings order, exclude field, flatpak cancel

- **Settings section order (developer):** `- Flatpak -` goes directly after the `- Emerge options -` section; `- Other -` is ALWAYS the last section (standing rule for any future sections). Order: Emerge options → Flatpak → Other. This resolves the round-13 INTERPRETATION (the worker had appended Flatpak after '- Other -').
- **Exclude field alignment (developer):** the exclude Input's content must start at the same column as the `[x]`/`[ ]` checkbox markers above (one space between the left '=' and the content) and leave one space before the right '=' — the row reads as part of the same '='-bordered column.
- **Flatpak cancel handling (CONFIRMED by developer 2026-12-27):** the flatpak update ACTION is best-effort — no error log for it ever, neutral finish message ("Flatpak update finished."), and the background count check re-runs after EVERY action (cancel or success) so the label always reflects reality. Facts established: cancelling `flatpak update -u` with 'n' exits with code 1 (observed in logs/errorlog27122026-2.log) — the SAME code flatpak uses for real failures, so exit code alone cannot distinguish a deliberate cancel from a failure; hence best-effort rather than exit-code classification. Trade-off accepted by the developer: real flatpak failures also write no error log (flatpak is user-scoped, safe to re-run, and its output is visible live in the terminal during the run).

## Implementation notes: round 14 (2026-12-27)

- **Settings section order (TASK 1):** `settings_screen.py` ROWS reordered to Emerge options → Flatpak → Other, so '- Other -' is ALWAYS the last section (standing rule). The two-Static box split (_render_top/_render_bottom around the first 'text' row) is unaffected — the bottom half now renders '- Flatpak -', Auto-confirm, '- Other -', Record, Go back. Navigation tests updated to the new geometry: selectable order is now ask…sudo, exclude, auto_confirm, record, back (still 12 selectable rows, so the wrap test is unchanged); auto_confirm moved from 11→9 downs, record 9→10, back 10→11 (tests/test_settings_sections.py + tests/test_flatpak.py).
- **Exclude field alignment (TASK 2):** `#exclude-input` gained `margin: 0 1` — the one-column margins put the field's content column exactly on the rows' content column (checkbox-marker column, i.e. one space between the left '=' and the content) and leave exactly one space before the right '=' (the field's content area is now _BOX_WIDTH - 4 columns, matching the rows between the '=' flanks). Verified on the rendered SVG: content x == marker x, right '=' one column after the content.
- **New tests (2):** `test_exclude_field_content_column_matches_checkbox_column` (SVG-rendered column alignment: field content starts at the checkbox-marker column, fills exactly the rows' content-column width, right '=' exactly one column after the content; typed content also starts at the marker column) and `test_section_order_emerge_flatpak_other_last` (header order in the rendered box). Updated geometry assertions: field is now 6 columns narrower than the box widget (1 padding + 1 '=' flank + 1 margin per side). Tests: 191 (was 189).
- **Flatpak cancel handling (TASK 3, developer-confirmed mid-round, implemented):** the flatpak update ACTION is now best-effort — its outcome is NEVER classified. `runner._execute` gained a `log_errors: bool = True` keyword; `run_flatpak_update` passes `log_errors=False`, so NO error log is ever written for the flatpak action regardless of exit code (cancelling with 'n' exits 1 — the same code as real failures, so the code is unclassifiable). The finish screen is always the neutral "Flatpak update finished." with `error_log_path=None`. `app.refresh_flatpak_count_async()` is now called after EVERY flatpak action (the old success-only condition removed), so the menu label always reflects reality. README flatpak section notes the best-effort behaviour.
- **New tests (3):** in tests/test_flatpak.py (`FlatpakBestEffortActionTest`): no error log for exit codes 0/1/2/127; the count refresh fires after every action; the finish screen never mentions an error log. All run hermetically (subprocess.run and LOGS_DIR patched). Tests: 194 (was 191).

## Implementation notes: round 15 (2026-12-27)

- **App title on the main menu:** `menu_screen.py` now yields a `Static("[bold]Gentoo update tool[/bold]", id="title-box")` in its OWN single-child `Center` ABOVE `#menu-box` (the established one-Center-per-block pattern, so it centers as a whole independently). Bold markup for visual distinction; the widget is a plain, non-focusable Static — number-key bindings map to `_menu_kinds()` positions, which the title never touches, so the mappings and selection logic are unchanged. CSS: `width/height: auto` (shrink-to-fit, like the other blocks) plus `margin-bottom: 1` for breathing room. MAIN MENU only — settings/news/finish screens untouched.
- **New tests (4):** tests/test_menu_title.py (hermetic: settings/build-times temp files, news + flatpak stubbed): exact title text on the main menu; title horizontally centered as a whole (SVG-rendered midpoint vs console midpoint, within a cell); title absent on the settings screen (NoMatches) and number keys still work after a round trip through settings; title midpoint agrees with the menu box's border row midpoint (centering not disturbed). Tests: 198 (was 194).

## Developer decisions 2026-12-27 (round 15) — app title on the main menu

- **App name (developer):** the main menu is missing the app's name above the menu box. Add a centered title line reading exactly `Gentoo update tool` above the menu on the MAIN MENU screen only (settings/news/finish screens unchanged unless the developer asks). Style: match the app's look — centered as a whole in the console, visually distinct (e.g. bold), not selectable, and it must not disturb the existing centering of the menu box, preview lines, or ETA line.

## Developer decisions 2026-12-27 (round 16) — ASCII-art title

- **Bigger + ASCII style (developer):** the main-menu title 'Gentoo update tool' (round 15) should be BIGGER and rendered in ASCII-art style instead of a plain bold line. FINAL DECISION (developer pasted the exact art as a code block after the manager's font exploration proved too fiddly): embed the developer-supplied 6-line art block VERBATIM as a constant string (no new dependencies). The art reads 'Gentoo Update Tool' in title case, 6 lines, widest line 96 columns — it supersedes the round-15 single-line text title. Keep: main-menu only, own Center block, non-selectable, margin-bottom breathing room, centered as a whole. Width caveat recorded: on terminals narrower than 96 columns the art will wrap — developer watches for that in his terminal; no wrap-handling logic unless he asks.
- **Superseded exploration (kept for the record):** the manager experimentally derived dashed-outline/italic looks by outline-extracting filled fonts (thin-stroke bases produced noise; abandoned when the developer supplied the exact art). The art string is the single source of truth; swapping styles later = replacing the constant.

## Implementation notes: round 16 (2026-12-27)

- **ASCII-art title:** the round-15 single-line `"[bold]Gentoo update tool[/bold]"` Static content is replaced by the developer-supplied 6-line art, embedded VERBATIM as `TITLE_ART` — a raw triple-quoted string in `menu_screen.py` (`r"""` keeps the art's backslashes literal; no escaping games, no new dependencies). Everything about the title block is unchanged: main-menu only, its own single-child `Center`, plain non-selectable `Static`, `width/height: auto` + `margin-bottom: 1`. The multi-line Static renders 6 lines; the block shrink-wraps to the widest line (96 cols) and the `Center` centers the block as a whole (verified headlessly: all 6 lines share one left edge at `(width − 96)/2`). Settings/news/finish screens stay title-free; menu entries, number keys, settings, flatpak, news, ETA untouched.
- **Tests:** tests/test_menu_title.py updated — the exact-text test now checks the art (line count 6, first line, full block); the centering test is rewritten for the multi-line block (each of the 6 lines renders exactly once, all at the same left column = the block's centered left edge); the settings-absence test is unchanged. NEW test: the embedded constant matches an INLINED expected copy of the art byte-for-byte (hermetic — no fixture file read at runtime; also proves the backslash escaping: backslashes present, none doubled). The test session now runs at 120 columns so the 96-col art renders unwrapped (narrower real terminals wrap — recorded caveat). Tests: 199 (was 198).

## Developer decisions 2026-12-28 (round 17) — adaptive title width

- **Problem (developer-reported):** the 96-column ASCII-art title does not fit narrow windows — it is clipped at the right edge (developer screenshot, 2026-12-28). Developer's proposed fix, adopted: show a normal text line when the window is under a certain size.
- **Decision:** the main-menu title becomes width-adaptive. When the console width is BELOW the art's width (96 columns — derived from the TITLE_ART constant's longest line, not a magic number), the menu shows a plain bold text line reading `Gentoo Update Tool` instead of the art; at or above that width the art shows. The swap happens live on resize, in both directions. Main-menu only; everything else about the title block (own Center, non-selectable, margin) unchanged.

## Implementation notes: round 17 (2026-12-28)

- **Width-adaptive title (main menu only):** `menu_screen.py` gains two derived constants — `TITLE_ART_WIDTH = max(len(line) for line in TITLE_ART.splitlines())` (= 96; derived from the art constant itself, no magic number) and `FALLBACK_TITLE = "[bold]Gentoo Update Tool[/bold]"` (the plain bold text line the developer specified, title case matching the art's words). `MenuScreen._title_content()` picks the fallback when `app.size.width < TITLE_ART_WIDTH`, the art at or above it. The title `Static` keeps its exact block styling (own single-child `Center`, plain non-selectable `Static`, `width/height: auto` + `margin-bottom: 1`); only its content swaps. Settings/news/finish screens stay title-free; menu entries, number keys, settings, flatpak, news, ETA, preview lines untouched.
- **Live swap on resize:** an `on_resize(event: Resize)` handler on `MenuScreen` updates the title Static's content whenever the screen resizes — narrow → line, wide → art, both directions (Textual 8.2.8 delivers `Resize` to the screen). As insurance against resizing while another screen is open, `on_screen_resume` also refreshes the title.
- **Tests:** tests/test_menu_title.py — `_app_session` takes a `width` parameter (default 120, existing tests unchanged). NEW: (a) narrow console (80 cols) shows the fallback line and NOT the art; (b) wide console (120 cols) shows the art and NOT the line; (c) `pilot.resize_terminal` swaps both ways live (120→80→120) plus the exact boundary (96 = art, 95 = line). Tests: 202 (was 199).

## Fix note 2026-12-28 (post-round 17) — art slash fix synced

- The developer fixed the missing `/` on the `l` in "Tool" himself on GitHub (commit `7906dde`; L3 of TITLE_ART now 94 chars). The byte-exact inlined copy in `tests/test_menu_title.py` was stale and synced to match; full suite green (202 OK).

## Developer decisions 2026-12-28 (round 18)

- **Finish-screen summary: width-aware wrapping (option B, developer-approved).** The check-updates summary line ("N package(s) can be updated: a, b, …") no longer stretches the menu/finish box: the package-name list WRAPS at roughly 2/3 of the terminal width. The parsing/truncation rules are unchanged (max 10 names + "… and M more"). Applies ONLY to the finish-screen summary line — the main-menu ETA line, the preview lines and the news menu stay single-line as today. Implemented as pure logic (`update_summary.format_summary_wrapped(names, console_width)`); the finish screen only renders the lines.
- **update_state.json — pending updates persist across restarts.** New state file in the program folder (same family/pattern as settings.json and build_times.json, gitignored). Rules (developer-agreed):
  - Check updates succeeds with >=1 update -> WRITE the file (the package-list atoms as parsed from the pretend output + a timestamp).
  - Check updates succeeds with 0 updates -> CLEAR the file, so the ETA line falls back to the default "Next emerge update ETA: run check updates". The app must NEVER remember "no updates" across restarts — that was the whole point of this rule.
  - Update system succeeds -> CLEAR the file.
  - Check updates fails (sync error etc.) -> file untouched.
  - Corrupt/missing/unreadable file -> silently degrade to the default state, never crash (mirrors build_times.json).
  - At startup, if the file holds >=1 package, the main-menu ETA line behaves exactly as after a fresh check-updates run (same estimate computation via build_times, same "+N not recorded packages" part) PLUS the staleness note.
- **Staleness note on the ETA line.** When the ETA line reflects a persisted state (or a same-session check), a note is appended at the end of the line, same box/style, same single line: same calendar day -> `[checked 14:32]`; a different day -> the date is included as well, using the SAME date format the error-log filenames use (errorlogDDMMYYYY — mirrored exactly from `error_log.resolve_error_log_path`'s `%d%m%Y`): `[checked 27122026 09:05]`. The developer accepted that this can make the line long.

## Implementation notes: round 18 (2026-12-28)

- **Wrapped finish summary (`update_summary.format_summary_wrapped`):** pure function — names in, display lines out. Same truncation rules as `format_summary` (MAX_NAMES + "… and M more" as the final item); greedy ", "-join wrap at `int(console_width * WRAP_FRACTION)` (WRAP_FRACTION = 2/3). Names are never split mid-token; an over-long name simply gets a long line. The first line carries the "N package(s) can be updated: " prefix even when that alone exceeds the budget on very narrow terminals (names are never broken — chosen trade-off). `format_summary` itself is unchanged (still the single-line form, still tested). The runner joins the wrapped lines with newlines; `FinishScreen._lines()` splits the summary so each wrapped line becomes its own '='-box row — the box no longer stretches to the full name list.
- **New module `gentoo_update/update_state.py`:** owns `update_state.json` (program folder, gitignored): `{"packages": [...], "checked_at": "<ISO-8601 local>"}`. `load_state()` degrades to None on missing/corrupt/wrong-shape/empty-list (never raises — same philosophy as build_times). `save_state()`/`clear_state()` are best-effort (OSError swallowed — persisting state must never break the check/update flow). `UPDATE_STATE_PATH` is the module-level patchable constant (same pattern as SETTINGS_PATH / BUILD_TIMES_PATH); EVERY app-level test file now patches it to a temp/nonexistent path so the developer's real state file can never leak into a test run.
- **Runner wiring:** check-updates success writes the state (>=1 names) or clears it (0 names); a failed check leaves the file untouched (the write/clear only happens on the existing `error_log_path is None and capture_path.exists()` success path). Update-system success clears it next to the existing ETA reset; failure leaves it.
- **Staleness note:** `update_state.staleness_note(checked_at, now)` — pure; same local calendar day -> `[checked HH:MM]`, different day -> `[checked DDMMYYYY HH:MM]` (the error-log filename date format, `%d%m%Y`). Missing/unparseable timestamp -> no note, silently. `build_times.format_eta_text` gained an optional `note` parameter appended at the end of whichever variant it produces. INTERPRETATION (confirm with developer): the note is appended to ALL check-derived ETA variants (estimate, "no updates available", "no recorded build times yet") — every one of them reflects a check; the default "run check updates" line never carries one. For a different-day note both date AND time are shown (the brief says "include the date"; keeping the time too seemed strictly more informative on one line).
- **Startup ETA-from-state (`app.py`):** `GentooUpdateApp.__init__` loads the state; when it holds >=1 package the ETA line is rebuilt through the exact same `build_times.format_eta_text` path a fresh check uses (same estimate, same "+N not recorded packages" part) plus the note computed against the current local time. An empty packages list counts as no state (the "never remember no-updates" rule holds even against a hand-edited file).
- Tests: 231 (was 202) — new `tests/test_update_state.py` (29): staleness note (same-day/older-day/midnight-boundary/missing), storage round-trip + corrupt/wrong-shape/empty degradation, the runner write/clear/keep-on-failure rules for both actions, startup ETA-from-state (estimate + "+N", older-day date note, no-recorded-times, corrupt, empty), and the wrap logic (narrow/wide, truncation interplay, over-long names, 2/3 budget). `tests/test_eta_ui.py` expectations updated deliberately for the note (clock pinned via a patched `update_state.now_local`; the rendered box shows the Rich-escaped note). All app-level test files patch `update_state.UPDATE_STATE_PATH` hermetically.

## Developer decisions 2026-12-28 (round 19)

- **Finish-screen summary gets its own visual card (option A, developer-approved mockup).** On the check-updates finish screen the box looked crowded: title line, wrapped package summary lines and the menu items ran together. The summary block is now delimited by TWO separator rows — one between the "Check updates finished." line and the first summary line, one between the last summary line and the first menu item ("1. Main menu"). The no-updates case ("No updates available.") gets the same treatment for symmetry. The update-system finish screen has no summary block and is rendered EXACTLY as before — no separators there. Approved mockup:

  ```
  ============================
  = Check updates finished.
  = ------------------------ =
  = 5 package(s) can be updated: sys-block/io-scheduler-udev-rules-3, dev-qt/qtbase-6.12.1-r3
  = sys-kernel/gentoo-kernel-bin-6.18.71_p1, ...
  = ------------------------ =
  = 1. Main menu
  = 2. Exit
  ============================
  ```

## Implementation notes: round 19 (2026-12-28)

- **Separator rows (`finish_screen.py` only):** `FinishScreen._render_box` inserts the two separator rows when a summary is present (check-updates). The separators reuse the EXISTING box row format (`"= {text}".ljust(width - 1) + "="` — same prefix, padding and trailing "=" as every other row; no new CSS), with the text being a dash run whose length equals the box's inner content width (derived from the same `max(len(text))` the box width is computed from — no magic number). No new public API; `_lines()` is unchanged.
- **JUDGMENT CALL (glyph):** the brief said the separators must "match the existing box border style (the '=' rows)", while the approved mockup shows dash rows (`= ---- =`) inside the box. The MOCKUP was followed: dash separators, drawn through the exact same row-format mechanism as the '=' border rows. All-'=' separators would be indistinguishable from the box borders (the box would look like three stacked boxes), whereas the dash run gives the intended in-box visual card. One-character change if the developer prefers '='.
- **Tests:** tests/test_update_summary.py — new module-level helper `_separator_row_indexes` (finds rows whose inner content is dashes only) and new class `TestFinishSummarySeparators` (with-packages, wrapped multi-line, no-updates: exactly two separators, one directly under the title line and one directly above "1. Main menu"; update-system: zero separators), plus one runner-wired test asserting two separators on the real check-updates path for both capture cases. Tests: 236 (was 231).
- README unchanged: this is a pure in-app layout tweak; no user-facing description changes.

## Developer decisions 2026-12-28 (round 20) — the 'Show updates' menu entry

- **New main-menu item `Show updates`.** Visible whenever the persisted update state (`update_state.json`, round 18) holds >=1 package; hidden otherwise (missing/corrupt/empty-list all degrade to hidden — the existing lifecycle: check-updates writes the state, a successful update-system clears it). Position: DIRECTLY AFTER `Check updates` — the number keys auto-map to the menu as shown, so a seventh binding ('7') joins the existing 1–6; out-of-range presses stay ignored.
- **The screen** is styled like the settings/news box screens: one row per pending package, in state-file order; a `Return to main menu` row at the bottom (Enter on it activates; Escape returns from anywhere). Arrow keys move through rows (wrapping, like the other box screens).
- **Rows show the bare `category/name`** (e.g. `sys-kernel/gentoo-kernel-bin`, never the versioned atom). Normalization REUSES `build_times.atom_to_key` — the same function the build-times storage keys use — no second normalizer exists.
- **`[e]` prefix** marks rows whose package is currently in the settings exclude field. The prefix mechanism is deliberately generic (a single `_marker()` seam + a `MARKER_EXCLUDED` constant) so future markers like `[esx]` can extend it; only `[e]` is implemented.
- **Hint line** under the box: `Press 'e' to add/remove a package from the exclude list`.
- **'e' toggles** the highlighted package in the exclude field: adds the bare category/name if absent, removes it if present. Takes effect immediately (settings save on every change, as today). Enter on a package row does NOTHING — deliberate developer decision to minimize accidental excludes; only 'e' toggles.
- **MATCHING RULE (worker judgment call, documented per the brief):** both sides of the toggle match are normalized with `atom_to_key` and compared by exact category/name. A hand-typed exclude entry WITHOUT a category (e.g. `gcc`) is therefore treated as a bare name and only matches a row whose bare name is exactly `gcc` — it never matches `app-portage/gcc`. Rationale: it keeps one single normalization rule everywhere (rows, markers, build-times keys) instead of inventing a second, looser one; hand-typed entries behave the same way whether or not they carry a category. Toggling rewrites the field as a trimmed comma-separated list of bare names (spaces around commas in hand-typed content are dropped on the next toggle; existing parsing already tolerates them for command assembly).
- **Edge cases:** duplicate names in the state list render as separate rows but toggle as ONE entry (the match is by normalized name). State empty/corrupt -> the menu entry is hidden (existing degradation). Spaces around commas in the exclude field -> handled by the existing `split_exclude_atoms` parsing (verified by tests).

## Implementation notes: round 20 (2026-12-28)

- **New module `gentoo_update/updates_screen.py`:** `UpdatesScreen` (box styled exactly like the news screen: '=' rows, reverse-highlighted selection, wrapping arrow navigation) + the pure `toggle_exclude(settings, atom)` helper (reuses `command_builder.split_exclude_atoms` for parsing and `build_times.atom_to_key` for normalization — nothing new is parsed or normalized a second time). `UpdatesScreen._packages` reads `update_state.load_state()` fresh on every render, so the screen can never disagree with the state file.
- **Menu wiring (`menu_screen.py`):** the `show_updates` kind is inserted directly after `check` in `_menu_kinds()`, gated by the new module-level `_pending_updates_present()` — which is just `update_state.load_state() is not None`, the SAME source the startup ETA line uses, so the entry and the ETA line can never disagree. The state FILE is the single source of truth (no duplicated app-level state): it appears/disappears exactly with the persisted state. Binding '7' -> `select_index(6)` joins 1–6; out-of-range presses remain ignored (`action_select_index` guards them). With state + news + flatpak the menu has SEVEN entries.
- **Preview refresh:** verified (not assumed) — `MenuScreen.on_screen_resume` already re-renders the preview from the live settings dict, and `toggle_exclude` mutates that dict in place + saves, so the `--exclude` token shows up in the preview after returning. Covered by tests.
- **Existing tests updated (geometry only):** two tests in `tests/test_update_state.py` (`test_successful_update_clears_state`, `test_failed_update_leaves_state_untouched`) save state before pressing a number key; with the new entry at position 2, Update system moved to position 3 — the presses were updated (same precedent as the round-13/14 navigation-test updates).
- **Tests:** new `tests/test_updates_screen.py` (23): item visibility (absent/empty/corrupt/present), menu order + renumbering, number-key mapping with the item present (alone and with the news entry; out-of-range '6'/'7' ignored), row rendering (bare names via the shared normalizer incl. `::repo` suffixes, state-file order, `[e]` markers with/without spaces around commas, hint line, return row), 'e' add/remove round-trip through settings (live dict + persisted file), duplicate names toggle as one entry, the documented bare-name matching rule, Enter-on-package-row no-op, Enter-on-Return/Escape/wrap navigation, and preview-line refresh after toggle (both directions). Tests: 259 (was 236).

## Developer decisions 2026-12-28 (round 21) — separator on the Show updates screen

- **Dash separator between the package rows and the 'Return to main menu' row** on the Show updates screen — the same mechanism the finish screen uses (round 19). Display-only: it is NOT part of the selectable row model, so arrow-key navigation skips it (verified by test). Drawn only when there is at least one package row to separate from (a degraded/empty state shows just the return row, no separator).

## Implementation notes: round 21 (2026-12-28, manager session)

- `updates_screen.py` `_render_box()` builds an (text, selectable-index) entry list: package rows, one `"-" * inner` separator row (selectable=None), then the return row. The selection model (`_row_texts()` / `_selected`) is unchanged — navigation, Enter-no-op-on-packages, and 'e'-on-return-row no-op all behave exactly as in round 20; only the rendering gained a row.
- Tests: `tests/test_updates_screen.py` — the `_row_texts` helper now filters dash-only rows out (they are display chrome, like the '=' borders); new `_separator_rows` helper; three new tests (exactly one separator spanning the inner width, no separator without package rows, navigation skips the separator). Tests: 262 (was 259).
- **Hermeticity fix (same day, developer-reported):** `test_toggle_exclude_pure_logic` called `toggle_exclude()` — which saves via the module-level `SETTINGS_PATH` — WITHOUT patching that path, so every suite run overwrote the developer's real `settings.json` (its final asserted state, `dev-lang/python`, landed in the live exclude field). The test now patches `SETTINGS_PATH` to a temp dir like every other test. Verified: `settings.json`/`update_state.json`/`build_times.json` are byte-identical (md5) across full suite runs. Lesson recorded in AGENTS.md: any test touching a function that saves state must patch the corresponding *_PATH constant.

## Developer decisions 2026-12-28 (round 22) — the exclude field is a per-update action

- **A successful Update system clears the exclude field.** Developer decision: exclusions are a per-update action, not a standing setting — this closes the "forgotten exclusion" trap (a package excluded once would otherwise stay excluded forever, invisible to every future check). Rules: successful Update system -> field cleared (live settings dict + persisted file); failed update -> field untouched (retry with the same exclusions stays possible); check-updates -> field untouched (the user may want to re-check before committing).

## Implementation notes: round 22 (2026-12-28, manager session)

- `runner.py` `run_update_system` success branch: after `update_state.clear_state()`, clears `app.settings["exclude_packages"]` and calls `save_settings` — guarded so an already-empty field causes no write. The main-menu preview lines pick the change up via the existing `on_screen_resume` refresh.
- **Hermeticity fixes (same round):** the new `save_settings` call made three test setups leak-prone (they drove the update-success path without patching `SETTINGS_PATH`): `test_finish_flow.py` (both helpers now use a temp-dir `SETTINGS_PATH`), `test_update_state.py` (`_hermetic_patches` + `TestRunnerStateRules.setUp` now patch `SETTINGS_PATH`). Verified: all three state files md5-identical across suite runs.
- Tests: new `TestRunnerStateRules` cases — successful update clears the field (live dict + file), failed update keeps it, check-updates keeps it. Tests: 265 (was 262).

## Developer decisions 2026-12-28 (round 23) — the exclusion-aware ETA line

- **The main-menu ETA line reflects what will ACTUALLY be updated.** It is computed from the pending-update list MINUS the packages currently matched by the settings exclude field, and it re-renders live: excluding a pending package (Show updates screen 'e' toggle, or the settings exclude field) drops it from the estimate on return to the main menu; un-excluding raises it again. The startup ETA-from-state path is exclusion-aware too (exclusions made before a restart are reflected from the first render). Established behavior is unchanged: failed update keeps the exclude field, successful Update system clears it, check-updates never clears it; the staleness note ([checked HH:MM] / [checked DDMMYYYY HH:MM]) works as in rounds 18/20.
- **The '(+N excluded)' hint.** When N > 0 pending packages are currently excluded, the count is folded into the line's existing parenthesis: `Next emerge update ETA: 2 min (+1 not recorded packages, +1 excluded) [checked 14:32]`, or `(+1 excluded)` when there is no not-recorded part. Example final strings per variant:
  - estimate, nothing excluded: `Next emerge update ETA: 2 min (+1 not recorded packages) [checked 14:32]` (as before)
  - estimate, N excluded: `Next emerge update ETA: 2 min (+1 not recorded packages, +1 excluded) [checked 14:32]` / `… 2 min (+1 excluded) [checked 14:32]` when every kept package has recorded times
  - `no updates available` / `no recorded build times yet`: the hint appears ONLY when N > 0. A genuine no-updates check has N = 0 (nothing pending to exclude), so the hint never appears there — that falls out of the pure filter (empty pending list -> count 0), it is not special-cased. The one case where N > 0 meets an empty filtered list is 'the user excluded EVERY pending package': that renders `no updates available (+N excluded)` (developer rule 'N > 0 => the line shows the count', worker judgment call — see implementation notes).
- **Matching semantics (round 20 rules, reused verbatim).** An exclude-field entry matches a pending package the same way the Show updates screen's [e] marker does: both sides normalized via `build_times.atom_to_key`, matched by exact category/name; parsing reuses `command_builder.split_exclude_atoms`. A hand-typed bare 'gcc' matches only a pending atom whose key is exactly 'gcc', never 'app-portage/gcc'. No second parser or normalizer exists.

## Implementation notes: round 23

- **Pure partition function `build_times.filter_excluded(atoms, settings) -> (kept, excluded_count)`.** Chosen to live in build_times (not command_builder) because build_times owns `atom_to_key` (the normalizer both sides go through) and `format_eta_text` (the renderer), and build_times already imports command_builder — the dependency stays one-directional (command_builder cannot import build_times without a cycle). The count is of DISTINCT pending packages matched (duplicate pending atoms / duplicate exclude entries count once); an empty or missing field matches nothing.
- **`build_times.format_eta_text` gained `excluded: int = 0`.** When > 0 the count folds into the line's parenthesis: `(+{unknown} not recorded packages, +{excluded} excluded)` on the estimate variant, `(+{excluded} excluded)` standalone on the estimate (when every kept package has recorded times), the no-recorded-times and the empty-list variants. excluded=0 reproduces every pre-round-23 line byte-for-byte (existing tests unchanged).
- **Single derivation seam: `menu_screen.derive_eta_text(settings) -> str | None`.** Derives the line from the live sources (state file, build_times.json, exclude field) while a persisted state exists; returns None otherwise. THREE call sites share it/its logic: app startup (`GentooUpdateApp.__init__`), every `MenuScreen._refresh_eta` (runs on mount AND on every screen resume — the existing hook, extended, no parallel mechanism), and the check-updates runner path (which filters the freshly parsed names through `filter_excluded` so app.eta_text is exclusion-aware immediately, before any resume). With no state file the stored app.eta_text (default line, or a same-session 'no updates available' line) is left untouched — the round-18 'never remember no updates' rule holds.
- **JUDGMENT CALL (the all-excluded edge):** the brief's 'no-updates variant has N=0' holds for a genuine no-updates check, but NOT when the user excludes every pending package (filtered list empty, N>0). Resolution: the hint is rendered on ALL check-derived variants whenever N > 0 — the general rule 'N > 0 => the ETA line shows the count' wins over hiding the count there. One uniform rule, nothing special-cased.
- Tests: new `tests/test_eta_exclusions.py` (23): the pure filter (exact category/name match, bare-name rule, operator/::repo/slot normalization, duplicate pending atoms and duplicate exclude entries counting once, empty/missing field, spaces around commas, unmatched entries not inflating the count), the folded-parenthesis rendering (excluded-only, both parts, all-excluded, no-recorded-times, note-last, excluded=0 backwards compatibility), and the live paths (startup-from-state, 'e' toggle drop+restore, settings-field typing, check-updates with a pre-existing exclusion, no-updates hint absent, default line untouched, successful update clears field+hint). Tests: 288 (was 265). Hermeticity verified: the developer's real settings.json/update_state.json/build_times.json are md5-identical across full suite runs.

## Developer decisions 2026-12-29 (round 24) — tidy wrapping of the preview lines and the ETA line

- **Wrap width = min(console width, TITLE_ART_WIDTH).** TITLE_ART_WIDTH (96) is derived from TITLE_ART itself — no magic numbers. Developer's rule: when the ASCII art is visible, the art's edges ARE the design edges; when the window is too small for the art, the window width is the edge. Applies to the shared preview block on BOTH the main menu and the settings screen (the round-8/10 shared seam — format_preview_block — keeps that property: both previews look the same).
- **Word-boundary wrapping (developer chose option B).** Wrapped lines break at the nearest space BEFORE the wrap width, so package names/atoms are never split mid-token. A single token is hard-split ONLY when it is longer than the wrap width itself. No infinite loops, no empty lines (width clamped to >= 1).
- **Hanging indent.** When a line wraps, continuation lines align with the text AFTER that line's OWN label colon — developer's example: 'Next emerge update ETA: 15 min …' wraps so '[checked 17:38]' sits under '15 min' (column 24). Same rule for 'Check updates : …' (the ' : ' shape: the first ': ' in the line fixes the indent, column 16) and 'Update system: …'. Lines without a colon wrap with word-boundary rules and NO indent.
- **The ETA line is included** (developer: 'even the ETA line if it ever gets to long'). The wrap is display-only: app.eta_text itself stays raw.
- **Refresh on resize** like the rest of the app: both screens re-render the preview/ETA in on_resize, so the wrapping follows the window live in both directions.

## Implementation notes: round 24

- **Pure function `command_builder.wrap_logical_line(text, width) -> list[str]`.** Chosen to live in command_builder next to format_preview_block/build_preview_lines (the shared seam both screens already import from — no new module). Behaviour: width clamped to >= 1; `[text]` returned unchanged when it fits or is whitespace-only; hanging indent found at the FIRST ': ' in the line (indent = colon + 2, applied only while colon + 2 < width so >= 1 content column remains — on very narrow widths the line wraps plainly); greedy word wrap where the first line's capacity is `width` and continuation lines' capacity is `width - indent`; a token longer than the capacity is hard-split into capacity-sized chunks (the while loop always makes forward progress because capacity >= 1).
- **`format_preview_block(lines, width=None)`** gained an optional width: each CONTENT line is wrapped via wrap_logical_line; the 'Current settings' header and dashed separator stay single-line (fixed short strings). width=None keeps the old unwrapped behaviour (no other callers).
- **`MenuScreen._wrap_width()` / `SettingsScreen._wrap_width()`** = min(self.app.size.width, TITLE_ART_WIDTH). The settings_screen variant imports TITLE_ART_WIDTH at FUNCTION level — a module-level import would be circular (menu_screen imports settings_screen at module level).
- **ETA wrap:** `MenuScreen._render_eta` wraps the plain text FIRST, then escapes each wrapped line (round-12 markup-escape-order lesson). app.eta_text stays raw, so every test asserting on it is unaffected.
- **Inherent consequence of the feature (documented, not a bug):** on the settings screen the content sits at exactly viewport height (24); once a long exclude list makes the wrapped preview add a line, a vertical scrollbar appears and the centred column shifts one character. The round-14 invariant (exclude-field content column == checkbox marker column) still holds WITHIN any layout state; the round-14 test now measures both columns from the same post-type snapshot instead of comparing across the layout change.
- **Two pre-existing test repairs found by the full-suite run (not wrapping-logic bugs):**
  - tests/test_update_state.py: two startup-ETA tests hard-coded checked_at = 2026-12-28 as 'today' — they passed only on 2026-12-28 and failed from 2026-12-29 on (the app's staleness note compares against the REAL wall clock; verified failing on the untouched baseline too). New `_today_iso(hour, minute)` helper builds the timestamp from the actual current date — time-independent, same spirit as the *_PATH hermeticity rule in AGENTS.md.
  - tests/test_settings_sections.py: the exclude-field column test compared the marker column measured pre-type against the typed column post-type; per the consequence note above it now re-derives the marker column from the post-type snapshot.
- Tests: new `tests/test_wrap.py` (15): the pure function (fits-untouched, word-boundary break never splits a token, nearest-space break, hard-split of an over-long token, hanging indent for both the 'label: ' and ' : ' shapes, no-colon lines, width edge cases 0/-5/1/empty/whitespace, termination + no empty lines for widths 1–59) and the rendering level (narrow console wraps at word boundaries, wide console caps at TITLE_ART_WIDTH=96, settings-screen preview identical to the menu's, live re-wrap on resize 120→40→120, ETA line wraps with hanging indent, ETA untouched when it fits). Tests: 303 (was 288). Hermeticity verified: the developer's real settings.json/update_state.json/build_times.json are md5-identical across the full suite run.

## Deferred features (do NOT implement unless the developer asks)

- ~~Wiring `--exclude` into command assembly~~ — ACTIVATED in round 6 (see above).
- ~~Update-time tracking~~ — ACTIVATED in round 10 (see above). CLOSED by developer 2026-12-30: per-package timing display UI beyond the ETA line is NOT needed (the ETA + the last-5 arrays per package do the job); database-style history likewise not planned.
- ~~Exclude-everything edge case~~ — DECIDED by developer 2026-12-30: keep as-is; when every pending package is excluded the ETA shows `no updates available (+N excluded)` (general rule: N>0 ⇒ show the count).

## Settings persistence

Settings are saved in the program folder as `settings.json` (plain JSON, written/read with Python's built-in `json` module — no extra dependency). Chosen over TOML because JSON needs nothing beyond the standard library and is widely familiar. Created on first run with sensible defaults if missing.

Implemented schema (current as of round 13), saved on every change:
```json
{
  "ask": true, "verbose": true, "quiet": false,
  "update": true, "deep": true, "newuse": true,
  "changed_use": false,
  "exclude_packages": "",
  "sudo": true,
  "flatpak_auto_confirm": false
}
```
('Record build times (qlop)' is an action row, not a persisted setting — no key.)
(Removed keys handled gracefully: `sync_method` in round 5, `oneshot` in round 6 — stale files containing them load fine and the keys drop out on next save.)
Defaults (developer-confirmed 2026-12-26): ask/verbose/update/deep/newuse ON, quiet OFF, changed_use OFF — i.e. the default emerge invocation matches `-avuDN`. `sudo` on (harmless when running as root — step 4 ignores it then). The former `sync_method` key was removed in round 5 (auto-detection replaced it); stale files containing it are handled gracefully and the key drops out on next save. Unknown keys in the file are ignored; a corrupt/unreadable file falls back to defaults without crashing.

## Build order (agreed plan)

1. **Skeleton** — project layout in `/home/johan/Projects/gentoo-update`, dependencies declared (`textual`), app starts and exits cleanly.
2. **Main menu** — screen matching the ASCII mockup; navigation works; Exit quits.
3. **Settings** — checkbox list + exclude text field per spec; persisted to `settings.json`; loaded on startup with defaults.
4. **Command runner** — suspend/resume execution of check-updates and update-system commands assembled from settings; `time` wrapper for updates; sudo prepended only when needed (non-root + setting enabled); sync method choice with eix fallback.
5. **Error logging** — failed runs write `./logs/errorlogDDMMYYYY.log` (`-1`, `-2` suffixes for same-day repeats).
6. **Finish flow** — after check/update completes, ask back-to-menu or exit.
7. **Appearance polish** — btop-like styling pass once everything works.

Each step should be runnable/testable before moving to the next; communication with the developer at each stage per AGENTS.md rules.

## Running (from build step 1, 2026-12-26)

Dependencies live in a project-local virtualenv `.venv/` (system Python has no pip; keeps the Gentoo system environment clean). Run with:

```
./gentoo-update        # launcher script in the project root (round 4); works from any CWD
```

or directly:

```
.venv/bin/python -m gentoo_update
```

Recreate/install deps if needed: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.

## Framework & appearance

- **Framework: Python + Textual** (decided 2026-12-10).
- Appearance: professional look, similar to btop.
- If packages not installed on the system are needed, ask the developer about them first.