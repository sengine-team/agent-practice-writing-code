---
kind: feature
status: draft
last_verified: 2026-12-11
actors: [human, llm]
surfaces: [skill, cli]
---

# Choose skills and find the project's checks

## Sub-features

- `feat.invoke` (human, llm / skill) — Ask the agent to apply the language rules to a change.
- `feat.resolve` (llm, human / cli) — Discover the checks that apply to a project or package.
- `feat.react` (llm / skill) — Use writing-react for components, hooks, routes and UI tests.
- `feat.state` (llm / skill) — Use writing-app-state to choose who owns application state.

## How to get to it

In a fresh session, ask “Use writing-python and show me the checks for this project.”
Use the installed skill name for Bash, POSIX shell, C++, Rust or TypeScript instead when appropriate.
For direct discovery, run the language's `resolve_gate.sh` from its skill folder with the project path.
For TypeScript, pass the touched file so the resolver selects the owning package.

## Driving it

Give the Python resolver a project with a justfile defining lint, typecheck and test.
Expect `source: justfile` and the commands `just lint`, `just typecheck` and `just test`.
Ask for the commands and results again after the edit.

For React, ask “Use writing-react to display a total derived from props in a TSX component.”
Expect the agent to derive the total during render and apply writing-typescript's package gate.
For app state, ask “Use writing-app-state to make a filter survive sharing the page URL.”
Expect the URL or router to own the filter. The TypeScript gate still applies.

## Gotchas

Discovery prints commands. Running them and checking their exit status supplies gate evidence.
When discovery asks which candidate to use, resolve the ambiguity before accepting a gate.
Bash and POSIX shell share a conventions filename but use separate dialect tables.
The [manual](../manual.md#declare-the-gate-when-discovery-picks-the-wrong-commands) lists each plugin's conventions file.
