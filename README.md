---
kind: guide
status: active
last_verified: 2026-11-30
---

# Agent Practice Writing Code

Agent Practice Writing Code is part of Agent Practices.

Give your coding agent language-specific rules and a concrete way to verify its work. Agent Practice Writing Code helps the agent find and run the checks that matter. The agent reports which checks passed and which still need evidence.

## Why use it?

- **Keep your project's checks.** The plugins discover existing lint, type-check, build, and test commands. A project can also declare its commands explicitly.
- **Get evidence you can follow.** The agent reports what it ran and what happened. Optional agent hooks can flag problems early. The required project checks supply the evidence for completion.
- **Install the languages you use.** Pick Bash, POSIX shell, C++, Python, Rust, or TypeScript. The TypeScript plugin also includes React and application-state skills.

For example, in a Python project with a `justfile`, the writing-python skill can resolve the project's Ruff, type-check, and test recipes. The agent can then run those commands and report the results for a change.

## Install your first plugin

Clone this repository with an account that has access. From the checkout, run `just build` with Python 3.12 or newer. The build creates local marketplaces for Claude Code and Codex. Register the marketplace for your host and install the plugin you want.

**Claude Code**

```sh
claude plugin marketplace add "$PWD/dist/claude-local"
claude plugin install writing-python@agent-practice-writing-code-local
```

**Codex**

```sh
codex plugin marketplace add "$PWD/dist/codex-local"
codex plugin add writing-python@agent-practice-writing-code-local
```

Start a new agent session in the project you want to work on. Try asking, “Use the writing-python skill. Find this project's checks and tell me what you would run before calling a Python change done.”

## How it fits with Agent Practices

Each language plugin can run on its own with the project's tools. The companion projects cover other parts of the work and can be adopted independently.

| If you need to… | Use |
| --- | --- |
| Give agents, contributors, and CI the same build and test commands | Agent Practice Builds helps you define shared `just` recipes. Writing Code can discover compatible recipes in that `justfile`. [Agent Practice Builds manual](https://github.com/sengine-team/agent-practice-builds/blob/main/docs/manual.md) |
| Decide how a user flow, interface, or module should work | Agent Practice Architecture helps you design and verify it. Writing Code supplies language checks for the implementation. [Agent Practice Architecture guide](https://github.com/sengine-team/agent-practice-architecture/blob/main/README.md) |
| Search project docs and check their links and status | Agent Practice Docs provides the Markdown index and checks. [Agent Practice Docs manual](https://github.com/sengine-team/agent-practice-docs/blob/master/docs/user-manual.md) |
| Track code growth or enforce module boundaries | Agent Practice Sprawl checks size, complexity, duplication, and imports across modules. [Agent Practice Sprawl usage](https://github.com/sengine-team/agent-practice-sprawl/blob/master/docs/usage.md) |
| Draw a flow, dependency, or design decision | Agent Practice Diagramming provides PlantUML skills for discussion and documentation. [Agent Practice Diagramming guide](https://github.com/sengine-team/agent-practice-diagramming) |

## Language manuals and contributor guides

- Choose a plugin, connect your project's checks, or enable advisory hooks. [User manual](docs/manual.md)
- Edit shared hook templates in `marketplace/shared/hooks/` and run `just hooks` to regenerate the committed copies. Each plugin directory owns its manifests, skills, hooks, and tests. [Shared hook architecture](docs/architecture/shared-hook-layer.md)
- Run `just check` to build and validate the marketplaces. With mise and uv installed, run `just test` to exercise all six plugin suites.
