# Gentoo Update Tool

A small terminal UI (TUI) for keeping a Gentoo system up to date. Built with Python and [Textual](https://textual.textualize.io/).

The idea is simple: updating Gentoo means running `emerge`, and `emerge` is perfectly usable from a terminal — but a tidy menu removes the day-to-day friction of typing the right flags, remembering sudo, and wondering how long the update will take. The app assembles the emerge command for you from your settings, shows you exactly what it is going to run before it runs it, tracks how long packages take to build on YOUR machine, and estimates the next update from that history.

## What it looks like

```
======================
= 1. Check updates   =
= 2. Update system   =
= 3. Settings        =
= 4. Exit            =
======================

Next emerge update ETA: 1 hour 45 min (+3 not recorded packages)
Current settings
---------------
Check updates: sudo eix-sync && emerge -avuDN --pretend @world
Update system: sudo emerge -avuDN @world
```

The two lines at the bottom always show the real commands the app would run, built from your current settings. No surprises.

When your system has unread Gentoo news, the menu grows a fifth entry — `2. News : N` (N = how many) — and everything below it shifts down. And when a check has left pending updates behind (they survive a restart), a `Show updates` entry appears directly after Check updates. The number keys always map to the menu as it is on screen.

## Features

- **Check updates** — syncs the repository tree, then runs `emerge --pretend` so you see exactly what would change. Afterwards you get a summary of what can be updated (the package-name list wraps to fit narrow windows) and an ETA for the real update. The pending updates survive an app restart (see below).
- **Show updates** — appears whenever pending updates are remembered: one row per package (`category/name`, no versions, in check order). Press **'e'** to add or remove the highlighted package from your exclude list — instant, saved like every other settings change. Enter deliberately does nothing on a package row, so nothing gets excluded by accident; packages that are already excluded carry an `[e]` prefix. The entry disappears when a successful Update system clears the state.
- **eselect news** — unread news items get their own menu entry (`News : N`) whenever there are any. The submenu lists them with eselect's own numbering; selecting one runs `eselect news read` (under sudo when needed) and shows the item in `less`. Reading the last unread item makes the entry disappear. News is checked at startup and after every check-updates run — news arrives with the tree sync.
- **Update system** — runs the real update, wrapped in `time`, and tells you how long it took when it finishes.
- **Update flatpak** — when the `flatpak` binary exists, the menu shows `Update flatpak: N available` (or `no updates available`). The entry is always visible when flatpak is installed — it proves flatpak is supported, even with nothing to update. Selecting it runs the real `flatpak update -u` on your terminal.
- **Settings-driven commands** — every emerge flag is a checkbox; the app assembles the command from them. Short forms are used in the display (`-avuDN`), unambiguous long forms are what actually run.
- **Exclude packages** — a comma-separated field; whatever you put there is passed to emerge as `--exclude`. Exclusions are a per-update action: a successful Update system clears the field automatically, so a forgotten exclusion can never silently skip a package forever.
- **Build-time tracking** — after every successful update, the app records how long each package took to merge (via `qlop`) and keeps the last 5 measurements per package in `build_times.json`. The ETA is the sum of per-package averages, so one weird measurement can't ruin your estimate.
- **Smart sudo** — running as root? No sudo anywhere. Running as a user with the sudo option on? `sudo` is prepended exactly where it's needed (sync, real updates, and reading news — never the pretend check).
- **eix-aware** — if `eix-sync` is installed, it's used for the sync step (it keeps your eix cache fresh too); otherwise the app falls back to `emerge --sync` silently.
- **Honest failure handling** — if a command fails, the output stops right there so you can see what went wrong and fix it the normal way. There is no automatic retry, by design: a failed emerge usually means you need to make a decision. Failed runs are written to `logs/errorlogDDMMYYYY.log`.

## Requirements

- Gentoo with Portage (that's the point 🙂)
- Python 3.10+
- `qlop` for build-time tracking — it ships with `app-portage/portage-utils`, which is an indirect @system dependency, so you almost certainly already have it
- `eselect` for the news feature — `app-admin/eselect` is part of every Gentoo base system, so nothing extra to install
- Optional: `eix` / `eix-sync` (auto-detected, not required)
- root, or a user with sudo for the sync and update steps

## Installation

```sh
git clone https://github.com/johnsson84/gentoo-update-tui-tool.git
cd gentoo-update-tui-tool   # you land on master — the stable, released version
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./gentoo-update
```

That's it. The launcher script works from any directory. If the virtualenv ever goes missing, the launcher prints the exact command to recreate it.

## Using it

Navigate with the arrow keys or the number keys (1–4, plus one more when the `News` entry appears, plus the `Update flatpak` entry when flatpak is installed, plus `Show updates` whenever pending updates are remembered — the number keys always map to the menu as it is on screen). In the settings screen, space toggles a checkbox, Enter activates a row, Escape goes back. On the Show updates screen, 'e' toggles a package in and out of the exclude list; Escape goes back from anywhere, Enter only activates the Return row.

When you pick **Check updates** or **Update system**, the app suspends itself and the command runs directly on your terminal — so emerge's own prompts, colors and progress behave exactly like a normal command line, and you can scroll back through the output. When it's done, the app offers to return to the menu or exit.

### Settings explained

| Setting | What it does |
|---|---|
| Ask (`-a`) | asks for confirmation before merging |
| Verbose (`-v`) | more information while resolving (e.g. USE flags per package) |
| Quiet (`-q`) | condenses the merge phase to one tidy line per package |
| Update (`-u`) | updates already-installed packages to newer versions |
| Deep (`-D`) | considers dependencies when deciding what to update |
| New use (`-N`) | reinstalls packages whose USE flags changed |
| Changed use (`--changed-use`) | reinstalls packages when their USE flags changed (newer portage spelling) |
| Sudo | prepend `sudo` where privileges are needed (ignored when running as root) |
| Exclude packages | comma-separated list passed to emerge as `--exclude`; cleared automatically after a successful Update system |
| Record build times (qlop) | one-off: imports your existing emerge.log history into `build_times.json` — handy when starting fresh on a machine that already has history |
| Auto-confirm (-y) (flatpak) | when on, appends `-y` to the flatpak update so it never asks; off by default, so you answer the Y/n prompt yourself |

Verbose and Quiet are not opposites: with both enabled you get rich information before the compile phase and a condensed view during it. That combination is a deliberate default-friendly choice.

### Flatpak

If `flatpak` is on your PATH, the main menu grows an `Update flatpak` entry right after `Update system`. It works on your **user installations only** — the app always passes `-u` explicitly, so it never touches system-scope installations and never needs sudo, no matter what. The label tells you what's waiting: `Update flatpak: N available` when the background check at startup finds updates, `Update flatpak: no updates available` when there's nothing to do. The entry stays visible whenever flatpak exists, updates or not. Selecting it runs the real `flatpak update -u` on your terminal; by default you answer its Y/n prompt yourself, or flip on the **Auto-confirm (-y)** setting (default off) to let it proceed without asking. Cancelling or a failed flatpak update is treated as a normal finish — the action is best-effort (user-scope, safe to re-run), so no error log is ever written for it and the availability label is refreshed after every run.

### News

Unread news (`eselect news list`) is checked when the app starts and after every check-updates run. When there are any, a `News : N` entry appears in the menu. The submenu lists each unread item exactly as eselect numbers it — selecting one runs `eselect news read` for that item (sudo per your settings), shows it in `less`, and marks it read. After you quit the pager the list refreshes; when the last unread item is read, the app returns to the main menu and the entry is gone.

## A note on the ETA

The ETA sums the average of the last five recorded build times for each package that an update would touch. It estimates compile/install time only — repository sync and dependency resolution add a bit on top, so expect the real run to be slightly longer. Packages with no recorded times yet are counted and shown (`+N not recorded packages`); after one successful update they start filling in automatically.

The line also tells you when it was last computed: a check done today appends `[checked 14:32]`; a state from an earlier day appends the date too, in the same `DDMMYYYY` format the error-log filenames use (e.g. `[checked 27122026 09:05]`). A successful check-updates run with pending updates remembers them across restarts via `update_state.json` — so after restarting the app the ETA line still reflects the last successful check, with that staleness note. A check that finds nothing, or a successful update system run, clears it (the app never remembers "no updates" across restarts).

The ETA only counts packages that will ACTUALLY be updated: packages currently listed in the Exclude packages setting (or toggled out with 'e' on the Show updates screen) are subtracted from the estimate live — the line drops when you exclude a pending package and rises again when you un-exclude it, and it reflects exclusions already in place at startup. When any pending packages are excluded, the count is folded into the line's parenthesis, e.g. `Next emerge update ETA: 2 min (+1 not recorded packages, +1 excluded) [checked 14:32]`, or just `(+1 excluded)` when there is no not-recorded part. An exclude entry matches by exact category/name (the same rule the Show updates screen's `[e]` markers use): a hand-typed bare `gcc` only matches a package whose name is exactly `gcc`, never `app-portage/gcc`.

## Files the app keeps

| File | What it is |
|---|---|
| `settings.json` | your settings, saved on every change |
| `build_times.json` | last 5 merge times per package (`category/package` keys) |
| `update_state.json` | the last successful check's pending update list + timestamp, so the ETA line survives a restart |
| `logs/errorlog*.log` | one file per failed run: timestamp, action, exit code, and the exact command (copy-pasteable) |

All of them live in the program folder and are safe to delete — the app recreates them with sensible defaults.

## For the curious / developers

- `SPEC.md` — the full functional specification, including every design decision and why it was made. It reads like a development diary; it is the source of truth for behavior.
- `AGENTS.md` — the working rules agreed with the AI agents that help maintain this project.
- Branches: `dev` is where development happens; `master` holds released versions (tagged, e.g. `v1.0`).
- Tests: `.venv/bin/python -m unittest discover -s tests` — the suite never runs emerge, eix-sync or sudo; command assembly is verified as pure logic.

## Version

**v1.3** — 2026-12-30

New in v1.3: a `Show updates` menu entry listing the pending updates from your last check (`category/name`, no versions) — press **'e'** on a row to add or remove it from the exclude list, with an `[e]` marker on already-excluded packages. Pending updates now survive an app restart, and the ETA line reflects exclusions live (`+N excluded`). The exclude field clears itself after a successful update, so a forgotten exclusion can never silently skip a package forever. Long lines (preview, ETA, summaries) now wrap tidily: breaks happen at word boundaries so package names are never split, and wrapped continuation lines align under the text after each line's label.

**v1.2** — 2026-12-28

New in v1.2: flatpak support — an `Update flatpak` menu entry (user scope only, never sudo, always visible when flatpak is installed), a background update-count check at startup, and an Auto-confirm (`-y`) setting. The ETA line was renamed to "Next emerge update ETA" to make clear it covers Portage only. The main menu also gets a big ASCII-art title, which gracefully becomes a plain text line on narrow windows.

**v1.1** — 2026-12-27

New in v1.1: eselect news integration — a dynamic `News : N` menu entry when unread news exists, with an in-app reader (eselect's own numbering, sudo-backed `eselect news read`, shown through `less`). Also fixes two bugs found while testing: the News menu not appearing (eselect's misleading exit code) and literal `[reverse]` tags showing on the selected news row.
