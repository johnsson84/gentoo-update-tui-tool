# AGENTS.md — rules for AI agents working on this project

## Rules (set by the developer)
- Don't add features the developer hasn't asked for. If you come up with something, ask before implementing it.
- The developer wants to know what is happening so communication is key. Explain decisions and open questions clearly.
- NEVER run ANY system-mutating or credential-prompting command at any stage of building or testing this app — this includes, at minimum: `emerge`, `eix-sync`, `sudo`, `eselect news read`, and `flatpak update` (developer rule, strengthened 2026-12-27 after one accidental `flatpak update` run by a worker: "We cant have accidental violations, make sure that never happens again"). The rule is CATEGORICAL, not a checklist: if a command can change system state, prompt for a password, or update anything, it is forbidden during development — even when piped with `n`, even when "cancelled at the prompt", even "just to verify". The developer tests real behavior himself in the finished app and reports back. Verify command assembly as pure logic only.
- ALLOWED during development (read-only, no state change): `--help`/`--version` flags, `flatpak list`, `flatpak remotes`, reading module sources and man pages, and the full test suite (tests must be hermetic — subprocess patched everywhere).
- If an agent believes a real command is absolutely unavoidable, it must STOP and ask the developer first. No self-justification, no exceptions.
- These rules apply to EVERY agent session working on this project — manager and workers alike.
- Debug scripts must NEVER launch the real app or press real menu keys in a way that could reach `_execute`/subprocess (round 24, 2026-12-29: a worker's debug script pressed "3" on the live menu and attempted a real update-system run; the developer's command approval caught it). Reproduce layout/geometry issues with the hermetic test harness (patched subprocess + patched state paths) or pure-function calls, never by driving the real app interactively.
- If the developer tells more rules, add them here.
- **Test hermeticity rule (2026-12-28, after a leak overwrote the developer's real settings.json):** ANY test that calls a function which saves state (`save_settings`, `toggle_exclude`, `update_state.save_state/clear_state`, build-times writers, …) MUST patch the corresponding `*_PATH` constant (`SETTINGS_PATH`, `UPDATE_STATE_PATH`, `BUILD_TIMES_PATH`) to a temp path — including synchronous "pure logic" tests, not just the async app-session ones. A leaking test silently rewrites the developer's live settings/state files on every suite run. When adding a state-writing function, add its path to the patch list in every test that touches it.

## Manager workflow (how the manager session coordinates worker sessions)
Agreed with the developer 2026-12-29: coder + independent reviewer, manager owns git. Modes by round size:
- **Tiny rounds** (single function / cosmetic): the manager implements directly in its own session. No worker, no reviewer.
- **Normal and big rounds**: coder worker → manager check → reviewer worker → (fix loop if needed) → manager commits.
- Roles are strictly separated and each worker gets a precise brief stating its role and limits, ending with "If anything is ambiguous, STOP and ask — do not loop or improvise":
  - **Coder**: implements ONLY the briefed change (no extra features, no refactors beyond what the brief names). Must self-check before declaring done: run the full suite + hermeticity check, review its own diff against the brief, report what it did. NEVER commits, pushes, or touches git state — changes stay in the working tree for the manager.
  - **Reviewer**: READ-ONLY (never edits, never commits, never runs the app or any banned command; may run the test suite). Reviews the working-tree diff against a fixed checklist: scope creep vs the brief, AGENTS.md rule compliance, tests that actually test what they claim, missed edge cases, SPEC.md/README truthfulness. Reports findings severity-tagged (blocker / should-fix / nit) to the manager; it does not fix anything itself.
  - **Manager**: writes the briefs (for big rounds, pin exact files/functions), monitors both workers via `introspection.wait_for_session` (proactively, checks every 30–60s — developer rule, 2026-12-28), runs its own independent verification (full suite, hermeticity md5s, diff review, branch state), triages reviewer findings, and is the ONLY session that commits and pushes to origin dev. Master is never touched except on the developer's explicit instruction.
- Fix-loop cap: at most 2 coder-fix cycles per review; if findings remain, the manager escalates to the developer with the open points instead of looping.
- Every worker session (coder and reviewer alike) is archived immediately after its round is verified; one worker at a time (single GPU), fresh session per round.

## Project layout
- `SPEC.md` — the functional specification (what to build). Keep it up to date as decisions are made; never delete core information written by the developer.
- This file (`AGENTS.md`) holds only the working rules for agents.

## History note
This project started as a single AGENTS.md containing both rules and spec. It was split into these two files on 2026-12-10 with the developer's approval; no original information was lost.