---
kind: feature
status: active
last_verified: 2026-12-12
actors: [human, llm]
surfaces: [skill]
---

# Hand off a change and review the result

## Sub-features

- `feat.delegate` (human, llm / skill) — Give a language implementer a bounded edit and collect gate evidence.
- `feat.review` (llm / skill) — Give a read-only reviewer the diff and gate results and resolve its findings.

## How to get to it

Use a session authorized to dispatch subagents. Each host loads roles from its staged format:

- **Claude Code:** loads `agents/*.md` directly from the installed plugin.
- **Codex:** reads `agents/*.toml` copied into `~/.codex/agents/` by [installing the plugin](install-plugins.md).
- **Grok:** loads installed `agents/*.md` after the Grok install path drops non-Grok `model:` front matter and omits Codex `.toml` files, so a spawned role inherits the session Grok model.
- **Antigravity:** loads staged `agents/*.md` with normalized `tools: [...]` and `model: inherit` front matter (`.toml` files are omitted).

Append `-implementer` or `-reviewer` to the role prefix for the language:

| Language | Bash | POSIX shell | C++ | Python | Rust | TypeScript | JavaScript | CSS | HTML |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Role prefix | bash | posix-shell | cpp | python | rust | ts | js | css | html |

## Driving it

In a disposable project, ask “Have python-implementer fix this failing test. Return the changed paths, gate commands and results.” Run the project gate on the returned change. Give the diff, paths, test results and intended behavior to the reviewer. Expect a read-only punchlist. Fix accepted findings and rerun affected checks.

Each plugin ships a `review-policy.json` controlling reviewer count and review angles. For Python, Rust and C++, the post-gate review normally uses `adversarial-review-reviewer` from the separate adversarial-review plugin. A proven tiny mechanical change can skip that review. If the separate review plugin is missing, use a fresh generic agent with the skill's review instructions, or report an incomplete review if the host cannot start one.

## Gotchas

- Installing a plugin exposes its roles; session authorization controls whether dispatch is allowed.
- Keep the implementer's report and the parent agent's own verification distinct.
- Verify each reviewer finding against the current diff before turning it into an edit.
