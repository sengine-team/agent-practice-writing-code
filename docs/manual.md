---
kind: guide
status: active
last_verified: 2026-11-30
---

# Use Writing Code in a project

Install the plugin for the language you are changing. Ask the agent to load its skill and identify the project checks before it edits code. For marketplace setup, see the [installation steps](../README.md#install-your-first-plugin).

## Pick a language plugin

Each skill explains its checks, project configuration, and links to detailed references for that language.

| Plugin | What the skill checks |
| --- | --- |
| [writing-bash](../marketplace/plugins/writing-bash/skills/writing-bash/SKILL.md) | Bash syntax, strict options, format, lint, and behavior on the project's Bash version. |
| [writing-posix-shell](../marketplace/plugins/writing-posix-shell/skills/writing-posix-shell/SKILL.md) | POSIX shell syntax, format, lint, and behavior under each required interpreter. |
| [writing-cpp](../marketplace/plugins/writing-cpp/skills/writing-cpp/SKILL.md) | Format, strict compiler warnings, clang-tidy, and tests. |
| [writing-python](../marketplace/plugins/writing-python/skills/writing-python/SKILL.md) | Ruff, strict type checking, and tests. |
| [writing-rust](../marketplace/plugins/writing-rust/skills/writing-rust/SKILL.md) | Cargo format, Clippy with pedantic lints, and tests. |
| [writing-typescript](../marketplace/plugins/writing-typescript/skills/writing-typescript/SKILL.md) | Lint, type checking, and tests in the package that owns the file. The plugin also ships the [React skill](../marketplace/plugins/writing-typescript/skills/writing-react/SKILL.md) and the [application-state skill](../marketplace/plugins/writing-typescript/skills/writing-app-state/SKILL.md). |

## Use the project's checks

1. Ask the agent to identify the affected package or project and resolve its checks. The language skill defines what counts as passing. It calls the set of required checks the *gate*.
2. Keep the project's existing commands. If discovery cannot pick a gate, use the language skill's conventions file to declare the commands. Several plugins can use compatible recipes in a `justfile`. Each skill describes its discovery order and recipe requirements.
3. After the change, ask for the commands that ran, their results, and any checks that could not run. Missing tools or unresolved commands leave the work unverified.

Agent Practice Builds can help you write shared recipes for contributors, CI, and coding agents. Writing Code discovers those recipes, so it also works with an existing compatible `justfile`. [Agent Practice Builds manual](https://github.com/sengine-team/agent-practice-builds/blob/main/docs/manual.md)

## Enable early feedback in a trusted project

The optional hooks can run lightweight checks during a session. Some hooks can also format a file after an edit. Read the language skill for the exact behavior and host setup.

For plugins with hooks, enable them in a project by creating the empty local marker named by the skill. For Python, that is `.claude/writing-python-gate.local`. Keep the marker out of Git. Remove it to turn the hooks off. On Codex, you may need to start a fresh session and approve plugin hooks in `/hooks`.

Use the project checks for completion even when the hooks stay quiet. For templates and host adapters, see the [shared hook architecture](architecture/shared-hook-layer.md).

## Read the Rust lint measurements

Use the Rust skill for the current lint policy. The Clippy corpus measurement is a historical draft. Its results describe the versions listed in the measurement. [Clippy corpus measurements](measurements/2026-08-21-clippy-levels.md)
