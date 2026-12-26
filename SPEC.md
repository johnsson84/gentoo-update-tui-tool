# SPEC.md — Gentoo update TUI

TUI app to update Gentoo.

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
- Oneshot → `--oneshot`
- Exclude packages → text field, e.g. `firefox, gcc`, split on commas into separate args: `emerge ... @world --exclude firefox gcc`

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
- Oneshot (`--oneshot`)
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

## Deferred features (do NOT implement unless the developer asks)

- Wiring `--exclude` into command assembly — the settings field persists its value only for now.
- Update-time tracking: recording update durations over time, per-package timing, and estimating expected update duration before running. Developer interest noted 2026-12-26; explicitly deferred to later.

## Settings persistence

Settings are saved in the program folder as `settings.json` (plain JSON, written/read with Python's built-in `json` module — no extra dependency). Chosen over TOML because JSON needs nothing beyond the standard library and is widely familiar. Created on first run with sensible defaults if missing.

Implemented schema (build step 3, 2026-12-26), saved on every change:
```json
{
  "ask": true, "verbose": true, "quiet": false,
  "update": true, "deep": true, "newuse": true,
  "changed_use": false, "oneshot": false,
  "exclude_packages": "",
  "sudo": true,
  "sync_method": "emerge --sync"
}
```
Defaults (developer-confirmed 2026-12-26): ask/verbose/update/deep/newuse ON, quiet OFF, changed_use OFF, oneshot OFF — i.e. the default emerge invocation matches `-avuDN`. `sudo` on (harmless when running as root — step 4 ignores it then). The former `sync_method` key was removed in round 5 (auto-detection replaced it); stale files containing it are handled gracefully and the key drops out on next save. Unknown keys in the file are ignored; a corrupt/unreadable file falls back to defaults without crashing.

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