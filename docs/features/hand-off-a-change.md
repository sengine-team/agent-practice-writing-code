---
kind: feature
status: draft
last_verified: 2026-12-11
actors: [human, llm]
surfaces: [skill]
---

# Hand off a change and review the result

## Sub-features

- `feat.delegate` (human, llm / skill) — Give an implementer a bounded edit and collect gate evidence.
- `feat.review` (llm / skill) — Give a reviewer the diff and gate results and resolve its findings.

## How to get to it

Use a session authorized to dispatch agents. Claude Code gets roles from the plugin.
For Codex, [install the role files](install-plugins.md) first. Append `-implementer`
or `-reviewer` to the role prefix for the language.

| Language | Bash | POSIX shell | C++ | Python | Rust | TypeScript |
| --- | --- | --- | --- | --- | --- | --- |
| Role prefix | bash | posix-shell | cpp | python | rust | ts |

## Driving it

In a disposable project, ask “Have python-implementer fix this failing test.
Return the changed paths, gate commands and results.” Run the project gate on the
returned change. Give the diff, paths, test results and intended behavior to the reviewer.
Expect a read-only punchlist. Fix accepted findings and rerun affected checks.

For Python, Rust and C++, the skill's post-gate review normally uses
`adversarial-review-reviewer`. A proven tiny mechanical change can skip that review.
If the separate review plugin is missing, use a fresh generic agent with the skill's
review instructions. Report an incomplete review if the host cannot start one.

## Gotchas

The install exposes roles. Session authorization controls dispatch.
Keep the implementer's report and the parent's verification distinct.
A reviewer finding needs checking against the current change before it becomes a fix.
