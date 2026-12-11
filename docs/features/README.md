---
kind: process
status: active
last_verified: 2026-12-11
---

# Writing Code feature map

Choose a task below. The [verification skill](../../.agents/skills/verify-app/SKILL.md) explains how to repeat it in a disposable project.

| Feature | What you can verify | Actors | Surfaces |
| --- | --- | --- | --- |
| [Install and activate plugins](install-plugins.md) | Build, register, install, refresh and remove a local plugin. | human | cli, tui |
| [Choose project checks](choose-project-checks.md) | Invoke the language, React and app-state skills and find the project gate. | human, llm | cli, skill |
| [Hand off a change](hand-off-a-change.md) | Delegate an edit and review the returned change. | human, llm | skill |
| [Check edits](check-edits.md) | Observe opt-in, after-edit feedback and the turn-end check. | human, llm | cli, hook |

## Coverage

All six plugins are mapped. The following results were observed on 2026-12-11.

| IDs | Result |
| --- | --- |
| `feat.install`, `feat.refresh` | Pass. Both hosts listed all six plugins. Claude checked for a Python update. Both hosts removed the Python plugin in scratch profiles. |
| `feat.activate` | Pass for twelve Codex role files and the Grok Python hook file. Unrun for interactive Codex hook approval in a fresh session. |
| `feat.resolve` | Pass. All six resolvers printed commands. TypeScript identified the owning npm package. |
| `feat.opt-in`, `feat.after-edit`, `feat.stop` | Pass for the Python hook programs. With the marker present, Ruff formatted the file and reported F401. The first Stop reported the fixture's typecheck failure and the second was quiet. The per-language fixture suites cover the other five plugins. |
| `feat.invoke`, `feat.react`, `feat.state`, `feat.delegate`, `feat.review` | Unrun (external side-effect). A live model turn uses an external service. |
