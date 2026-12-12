---
kind: guide
status: active
last_verified: 2026-12-01
---

# Agent Practice Writing Code

Agent Practice Writing Code is part of Agent Practices.

Give your coding agent language-specific rules and a concrete way to verify its work. Agent Practice Writing Code helps the agent find and run the checks that matter. The agent reports which checks passed and which still need evidence.

## Why use it?

- **Keep your project's checks.** The plugins discover existing lint, type-check, build, and test commands. A project can also declare its commands explicitly.
- **Get evidence you can follow.** The agent reports what it ran and what happened. Optional agent hooks can flag problems early. The required project checks supply the evidence for completion.
- **Install the languages you use.** Pick Bash, POSIX shell, C++, CSS, HTML, JavaScript, Python, Rust, or TypeScript. The TypeScript plugin also includes React and application-state skills.

For example, in a Python project with a `justfile`, the writing-python skill can resolve the project's Ruff, type-check, and test recipes. The agent can then run those commands and report the results for a change.

## Install a plugin

Run the installer from this checkout. By default it registers all nine language plugins with each
supported CLI it finds on your PATH. To preview a Python and Rust install for Codex and Grok,
then apply it, run:

```sh
./install.sh --host codex,grok --lang python,rust --dry-run
./install.sh --host codex,grok --lang python,rust
```

Use `--host all` to require Claude Code, Codex, Grok and Antigravity, or `--host none` to build
the local artifacts only. `just install` accepts the same arguments. Use `--lang posix-shell`
for POSIX shell. This release has no QML plugin.

The installer stages each marketplace under
`${XDG_DATA_HOME:-$HOME/.local/share}/agent-practices/agent-practice-writing-code/`.
You can move the checkout afterward. Run the same command to update, or add `--uninstall` to
remove the selected registrations. Existing sessions can still use the staged files.

### What you need first

- Git and an account that can read this repository.
- Python 3.12 or newer, to run the build. The gate resolvers inside the plugins need Python 3.11
  or newer.
- [just](https://github.com/casey/just), for the manual build and repository checks. The installer can run directly with Python.
- The CLI for each host you select.
- The tools your language uses, such as Ruff and basedpyright for Python or Cargo for Rust. The
  plugins call your project's tools; they do not install them. The Python hooks also need `uvx`
  from [uv](https://docs.astral.sh/uv/).

### Build the marketplaces manually

Clone the repository and build:

```sh
git clone https://github.com/sengine-team/agent-practice-writing-code.git
cd agent-practice-writing-code
just build
```

`just build` writes four folders under `dist/`. You need only the `-local` one for your host:

| Folder | Use it for |
| --- | --- |
| `dist/claude-local` | Installing into Claude Code from this checkout |
| `dist/codex-local` | Installing into Codex from this checkout |
| `dist/claude-repo`, `dist/codex-repo` | Marketplaces named `agent-practice-writing-code-repo`. They copy the same checkout files as the local builds and point at `./plugins/<name>` inside the folder, not at a Git URL or tag. Only the version differs: it comes from the builder's `--repo-ref` option, which defaults to `v0.1.0`, so every plugin is stamped `0.1.0` whatever the checkout holds. Most users can ignore them. |

Each local folder is a marketplace named `agent-practice-writing-code-local`. Run the commands
below from the checkout, because they use `$PWD`.

### Install into Claude Code

```sh
claude plugin marketplace add "$PWD/dist/claude-local"
claude plugin install writing-python@agent-practice-writing-code-local
```

Replace `writing-python` with any of `writing-bash`, `writing-cpp`, `writing-css`,
`writing-html`, `writing-js`, `writing-posix-shell`, `writing-rust` or `writing-typescript`.
Repeat the install line for each language you want.
`claude plugin install` installs for your user by default. Add `--scope project` to install for
one project only.

### Install into Codex

```sh
codex plugin marketplace add "$PWD/dist/codex-local"
codex plugin add writing-python@agent-practice-writing-code-local
```

Every install changes the content hash Codex keeps for the plugin's hooks, so a new Codex session
stops at "Hooks need review" until you trust them again. If you have `agent-ops`, trust them
right after the install line:

```sh
agent-ops trust-codex-hooks --plugin writing-python@agent-practice-writing-code-local
```

Run it for each plugin you add. Add `--dry-run` to see what it would trust without changing
anything.

Codex reads custom agents only from `~/.codex/agents/`, and `codex plugin add` does not put them
there. Run the plugin's Codex installer to copy the `python-implementer` and `python-reviewer`
agents in:

```sh
bash dist/codex-local/plugins/writing-python/hooks/codex/install_codex_hooks.sh
```

The installer honors `CODEX_HOME`. It never replaces an agent file you edited: it keeps the file,
says so, and exits with status 1. It also removes the hook block an older install left in
`~/.codex/config.toml`. Run it once for each plugin you add.

This picture answers where each host keeps the installed plugin, and what it reads in your
project:

![Where the files live after install. Claude Code and Codex each copy a versioned snapshot of
the plugin from dist/ into their own plugin cache. The Codex installer copies the agent files
into ~/.codex/agents. Grok runs a global hook file in ~/.grok/hooks that points back at
dist/claude-local. All three read the project's opt-in marker and gate files.](docs/diagrams/deployment.svg)

### Check that the install worked

1. List what is installed. Look for `writing-python@agent-practice-writing-code-local`.

   ```sh
   claude plugin list
   codex plugin list
   ```

2. Start a new agent session in a project you want to work on. A session that was already open
   does not see the new plugin.
3. Ask the agent: “Use the writing-python skill. Find this project's checks and tell me what you
   would run before calling a Python change done.” The agent should run the skill's
   `resolve_gate.sh` and answer with `lint:`, `typecheck:` and `test:` commands.

If any step fails, see [troubleshooting](docs/manual.md#fix-common-problems) in the manual.

### Next steps

The [user manual](docs/manual.md) explains how a project chooses its checks, how to turn on the
optional hooks, and how to update or remove the plugins.

## How it fits with Agent Practices

Each language plugin can run on its own with the project's tools. One optional link crosses
plugins: after the gate, writing-python, writing-rust and writing-cpp ask for review by
`adversarial-review-reviewer`, an agent from the separate adversarial-review plugin. Without that
plugin, they give the same review instructions to a fresh generic agent. If the host cannot start
one, the skill marks the review incomplete. The companion projects cover other parts of the work and can be adopted independently.

| If you need to… | Use |
| --- | --- |
| Give agents, contributors, and CI the same build and test commands | Agent Practice Builds helps you define shared `just` recipes. Writing Code can discover compatible recipes in that `justfile`. [Agent Practice Builds manual](https://github.com/sengine-team/agent-practice-builds/blob/master/docs/manual.md) |
| Decide how a user flow, interface, or module should work | Agent Practice Architecture helps you design and verify it. Writing Code supplies language checks for the implementation. [Agent Practice Architecture guide](https://github.com/sengine-team/agent-practice-architecture/blob/master/README.md) |
| Search project docs and check their links and status | Agent Practice Docs provides the Markdown index and checks. [Agent Practice Docs manual](https://github.com/sengine-team/agent-practice-docs/blob/master/docs/user-manual.md) |
| Track code growth or enforce module boundaries | Agent Practice Sprawl checks size, complexity, duplication, and imports across modules. [Agent Practice Sprawl usage](https://github.com/sengine-team/agent-practice-sprawl/blob/master/docs/usage.md) |
| Draw a flow, dependency, or design decision | Agent Practice Diagramming provides PlantUML skills for discussion and documentation. [Agent Practice Diagramming guide](https://github.com/sengine-team/agent-practice-diagramming) |

## Language manuals and contributor guides

- Choose a plugin, connect your project's checks, or enable advisory hooks. [User manual](docs/manual.md)
- Browse shipped features and local verification checks. [Feature map](docs/features/README.md)
- Edit shared hook templates in `marketplace/shared/hooks/` and run `just hooks` to regenerate the committed copies. Each plugin directory owns its manifests, skills, hooks, and tests. [Shared hook architecture](docs/architecture/shared-hook-layer.md)
- Learn how the plugins, hooks, gate resolvers and build fit together, with diagrams. [Architecture overview](docs/architecture/overview.md)
- Install mise and uv, then run `just setup` to install the pinned tools. Run `just check` to check script formatting, lint, and types, verify the generated hooks and agent hashes, build and validate the marketplaces, and check docs and code growth. The docs and growth checks need `agent-practice-docs` and `agent-practice-sprawl`. `just build` alone needs only Python and just.
- Run `just test` for the nine plugin suites and build script tests, or `just pytest <paths>` for a subset. `just ci` runs both `just check` and `just test`. To use a scratch disk for test files, set `BUILD_SCRATCH_ROOT=/absolute/path` in a `.env.just` file at the repo root. Git ignores this file. `just clean` removes finished runs from that disk.
