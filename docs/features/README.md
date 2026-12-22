---
kind: process
status: active
last_verified: 2026-12-11
---

# Writing Code feature map

Choose a task below. The [verification skill](../../.agents/skills/verify-app/SKILL.md) explains how to repeat it in a disposable project.

| Feature | What you can verify | Actors | Surfaces |
| --- | --- | --- | --- |
| [Install and activate plugins](install-plugins.md) | Stage local marketplaces and register, refresh or remove plugins across Claude, Codex, Grok and Antigravity. | human | cli, tui |
| [Choose project checks](choose-project-checks.md) | Invoke the language, React and app-state skills, discover the project gate, and verify cross-language outbound contracts. | human, llm | cli, skill |
| [Hand off a change](hand-off-a-change.md) | Delegate an edit to an implementer and review the returned change. | human, llm | skill |
| [Check edits](check-edits.md) | Observe opt-in, after-edit feedback, debug output and the turn-end check across hosts. | human, llm | cli, hook |

## Coverage

Nine plugins and all four installer hosts are mapped. The following results were observed on 2026-12-11 for the original six plugins.

| IDs | Result |
| --- | --- |
| `feat.install`, `feat.refresh` | Pass. `./install.sh --host none` staged `claude-local`, `codex-local` and `agy-local` with atomic release symlinks; `./install.sh --dry-run` previewed all four hosts without mutating disk; modular installer tests (`test_install_cli.py`, `test_install_hosts.py`, `test_install_stage.py`) passed across all four hosts including uninstall and error paths. |
| `feat.activate` | Pass for Codex agent installation/hash protection and Grok hook generation in disposable homes. Unrun for interactive Codex `/hooks` UI approval in a live session. |
| `feat.resolve` | Pass. All six built resolvers printed expected commands for a disposable project (`justfile` for Python, package ownership for TypeScript). |
| `feat.contracts` | Pass. Executable outbound deadline and bounded-concurrency contract tests passed for Python (`test_client_contract.py`), Rust (`rust-async.md`), and TypeScript (`typescript-async.md` and `proofs/`). |
| `feat.opt-in`, `feat.after-edit`, `feat.stop` | Pass across all six plugins' hook fixture suites (including split Codex adapter/installer and Python coarse session/typecheck suites). |
| `feat.invoke`, `feat.react`, `feat.state`, `feat.delegate`, `feat.review` | Unrun (external side-effect). A live model turn calls an external LLM service. |
