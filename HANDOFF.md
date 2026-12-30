# HANDOFF — state of the gentoo-update TUI project

Last updated: 2026-12-30, by the manager session (which the developer may delete after LM Studio restructuring).
This file exists so a fresh manager session can pick up with zero loss. Read it together with AGENTS.md and SPEC.md.

## Where we are
- **v1.3 released 2026-12-30.** `master` = `dev` = tag `v1.3`. Tags: v1.0, v1.1, v1.2, v1.3.
- **Feature backlog is EMPTY.** Every deferred item is either shipped or explicitly closed by the developer:
  - per-package timing display UI beyond the ETA line — developer decided NOT needed (2026-12-30);
  - database-style build history — not planned;
  - exclude-everything edge case — developer decided: keep `no updates available (+N excluded)` (2026-12-30).
- The developer has real-world tested and confirmed working: check updates, update system, exclude flag (real update test), Show updates screen, ETA + staleness note, news submenu, flatpak entry, preview wrapping/alignment.
- Tests: 303 OK (`.venv/bin/python -m unittest discover -s tests -q`, ~45 s). Hermeticity is verified each round via md5 of the three state files.

## How to resume (for a future manager session)
1. Read AGENTS.md (hard rules + the coder/reviewer workflow) and SPEC.md (the full decision diary, rounds 1–24 + releases). SPEC.md is authoritative for WHAT and WHY; never delete developer-written content from it.
2. New feature request from the developer → discuss the design with him FIRST ("before doing anything we discuss"), then run a round per the AGENTS.md workflow: tiny → manager implements directly; normal/big → coder worker → manager verification → reviewer worker → manager commits/pushes to `dev`. Master only on explicit instruction (release = version bump + README changelog + merge + tag).
3. The developer tests the finished app himself and reports back, often with screenshots. Treat his reports as ground truth for real behavior.

## Standing developer preferences (his own words/decisions, condensed)
- Native language is not English; he may phrase things imperfectly — ask for clarification rather than assuming.
- Informal, light reading; discuss design before implementing.
- Categorical ban during development on running emerge / eix-sync / sudo / eselect news read / flatpak update (plus anything else state-mutating). He caught violations twice; the approval prompts caught them. Keep hermetic tests as the only execution path.
- One worker session at a time (single GPU, RTX 5090 32 GB); manager polls worker completion via introspection every 30–60 s, never waits passively.
- Settings/state live in the program folder, all gitignored: settings.json, update_state.json, build_times.json, logs/.

## Key repo facts
- Remote: github.com/johnsson84/gentoo-update-tui-tool.git. Branches: master (stable, tagged releases only), dev (staging).
- App entry: ./gentoo-update launcher script in the project folder.
- Modules: runner.py (command execution + error logging), command_builder.py (command assembly, preview lines, wrap_logical_line), build_times.py (ETA text, filter_excluded), update_state.py (pending-update persistence + staleness note), menu_screen.py (main menu, title art), updates_screen.py (Show updates), settings_screen.py (sectioned settings), news.py/news_screen.py, flatpak.py, app.py.
- SPEC.md holds the round-by-round decision diary including judgment calls; append each round there.