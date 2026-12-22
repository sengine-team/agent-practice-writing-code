---
kind: feature
status: active
last_verified: 2026-12-11
actors: [human, llm]
surfaces: [skill, cli]
---

# Choose skills and find the project's checks

## Sub-features

- `feat.invoke` (human, llm / skill) — Ask the agent to apply the language rules to a change.
- `feat.resolve` (llm, human / cli) — Discover the lint, typecheck and test checks that apply to a project or package.
- `feat.react` (llm / skill) — Use writing-react for components, hooks, routes and UI tests.
- `feat.state` (llm / skill) — Use writing-app-state to choose who owns application state.
- `feat.contracts` (llm / skill) — Apply cross-language outbound deadline, cancellation and bounded-concurrency rules in Python, Rust and TypeScript.

## How to get to it

In a fresh session, ask “Use writing-python and show me the checks for this project.”
Substitute `writing-bash`, `writing-posix-shell`, `writing-cpp`, `writing-rust`, `writing-typescript`, `writing-js`, `writing-css` or `writing-html` for other languages.
For direct discovery, run the language's `resolve_gate.sh` from its skill folder with the project path.
For TypeScript, pass the touched file so the resolver selects the owning package.

## Driving it

1. Give the Python resolver a project with a `justfile` defining `lint`, `typecheck` and `test`.
   Expect `source: justfile` and the commands `just lint`, `just typecheck` and `just test`.
2. Give a project an explicit conventions file (`python-conventions.toml`, `rust-conventions.toml`, `cpp-conventions.toml`, `typescript-conventions.toml`, or `shell-conventions.toml`). Expect `source: explicit` (or exit 2 if the conventions file is malformed).
3. For a runner that defines only part of the gate, expect a `note:` naming the file, the recipes found and the recipes missing.
4. For React, ask “Use writing-react to display a total derived from props in a TSX component.”
   Expect the agent to derive the total during render and apply `writing-typescript`'s package gate.
5. For app state, ask “Use writing-app-state to make a filter survive sharing the page URL.”
   Expect the URL or router to own the filter. The TypeScript gate still applies.
6. For cross-language outbound contracts, verify the shipped executable proofs in `writing-python` (`python-idioms.md` via `tests/test_client_contract.py`), `writing-rust` (`rust-async.md` and `rust-services.md`), and `writing-typescript` (`typescript-async.md` and `tests/proofs/`).

## Gotchas

- Discovery prints commands; running them and checking exit statuses supplies gate evidence. Each resolver's `--run` mode is a read-only backstop and never counts as the gate.
- When discovery prints `candidate:` and `ask:` lines, resolve the ambiguity before accepting a gate.
- Bash and POSIX shell share `shell-conventions.toml` but read separate `[bash.gate]` and `[posix.gate]` tables.
- The [manual](../manual.md#declare-the-gate-when-discovery-picks-the-wrong-commands) lists every plugin's conventions file and sample.
