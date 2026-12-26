# AGENTS.md — rules for AI agents working on this project

## Rules (set by the developer)
- Don't add features the developer hasn't asked for. If you come up with something, ask before implementing it.
- The developer wants to know what is happening so communication is key. Explain decisions and open questions clearly.
- NEVER run `eix-sync`, `emerge`, or `sudo` at any stage of building or testing this app (developer rule, 2026-12-26). Real command execution has system side effects; the developer tests those himself in the finished app and reports back. Verify command assembly as pure logic only.
- If the developer tells more rules, add them here.

## Project layout
- `SPEC.md` — the functional specification (what to build). Keep it up to date as decisions are made; never delete core information written by the developer.
- This file (`AGENTS.md`) holds only the working rules for agents.

## History note
This project started as a single AGENTS.md containing both rules and spec. It was split into these two files on 2026-12-10 with the developer's approval; no original information was lost.