# AGENTS.md — rules for AI agents working on this project

## Rules (set by the developer)
- Don't add features the developer hasn't asked for. If you come up with something, ask before implementing it.
- The developer wants to know what is happening so communication is key. Explain decisions and open questions clearly.
- NEVER run ANY system-mutating or credential-prompting command at any stage of building or testing this app — this includes, at minimum: `emerge`, `eix-sync`, `sudo`, `eselect news read`, and `flatpak update` (developer rule, strengthened 2026-12-27 after one accidental `flatpak update` run by a worker: "We cant have accidental violations, make sure that never happens again"). The rule is CATEGORICAL, not a checklist: if a command can change system state, prompt for a password, or update anything, it is forbidden during development — even when piped with `n`, even when "cancelled at the prompt", even "just to verify". The developer tests real behavior himself in the finished app and reports back. Verify command assembly as pure logic only.
- ALLOWED during development (read-only, no state change): `--help`/`--version` flags, `flatpak list`, `flatpak remotes`, reading module sources and man pages, and the full test suite (tests must be hermetic — subprocess patched everywhere).
- If an agent believes a real command is absolutely unavoidable, it must STOP and ask the developer first. No self-justification, no exceptions.
- These rules apply to EVERY agent session working on this project — manager and workers alike.
- If the developer tells more rules, add them here.

## Manager workflow (how the manager session coordinates worker sessions)
- One worker session per round of implementation; the manager briefs it with a self-contained prompt and ends the brief with "If anything is ambiguous, STOP and ask — do not loop or improvise".
- The manager MUST proactively detect worker completion: right after creating a worker session, call `introspection.wait_for_session` on it (this blocks until the worker goes idle and relays any question it asks to the user). Never wait for the developer to prompt the check — developer rule, 2026-12-28: "This should work automatically and I think you should do a check between 30 to 60 seconds."
- After the worker goes idle, the manager verifies independently (runs the full test suite, reviews the diff, checks branch state) before reporting to the developer.
- Worker sessions are archived after their round is verified; a fresh worker session is created per round.

## Project layout
- `SPEC.md` — the functional specification (what to build). Keep it up to date as decisions are made; never delete core information written by the developer.
- This file (`AGENTS.md`) holds only the working rules for agents.

## History note
This project started as a single AGENTS.md containing both rules and spec. It was split into these two files on 2026-12-10 with the developer's approval; no original information was lost.