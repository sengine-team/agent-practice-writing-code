---
kind: architecture
status: built
created: 2026-12-01
last_verified: 2026-12-01
---

# How the Writing Code plugins fit together

This repository builds six language plugins from one source tree. Each plugin gives a coding
agent four things. They are a skill with the language's rules, two helper agents, a resolver that
finds the project's checks, and optional hooks that comment on each edit. Shared hook code is written once
as templates and copied into every plugin. A build script then stages the plugins into four
marketplaces that Claude Code and Codex install from.

## Agent Index

- **Kind:** architecture
- **Status:** built
- **Read when:** starting contributor work, adding a language plugin, changing how hooks or gate
  discovery behave, or explaining how one agent edit reaches the project's checks.
- **Search terms:** architecture overview, plugin structure, skills, implementer agent, reviewer
  agent, hooks per host, shared hook templates, gate discovery, resolve_gate, build marketplace,
  validate marketplace, components.toml, edit flow, diagrams

## The system and the people around it

Two kinds of people use this repository. A developer installs plugins into an agent host and
asks for code changes in their own project. A contributor changes the plugins here and rebuilds
them.

The plugins depend on three agent hosts and on the developer's project. Claude Code and Codex
install the plugins from a built marketplace. Grok runs only the hook scripts that a plugin's Grok
installer copies into its global hook folder. The developer's project owns the lint, typecheck and
test commands. The plugins read those commands but do not define them.

![System context](../diagrams/context.svg)

## The parts of this repository

The repository has seven parts, shown in the [container diagram](../diagrams/container.svg):

| Part | Where it lives | What it does |
| --- | --- | --- |
| Language plugins | `marketplace/plugins/writing-*` | The shipped content: skills, agents, hooks and tests for one language each. |
| Shared hook templates | `marketplace/shared/hooks/` | One source for hook plumbing every plugin needs, with a manifest of per-plugin values. |
| Hook renderer | `scripts/render_hooks.py`, run by `just hooks` | Fills in each template and writes the result into each plugin. |
| Plugin registry | `components.toml` | Lists the plugins in build order and names each plugin's test command. |
| Marketplace builder | `scripts/build_marketplace.py`, run by `just build` | Copies the plugins into a marketplace for one host and one mode. |
| Marketplace validator | `scripts/validate_marketplace.py` | Checks the four built marketplaces. |
| Built marketplaces | `dist/` | Build output, not committed. |

![Containers in this repository](../diagrams/container.svg)

## Inside one language plugin

Every plugin has the same shape. Writing-python is the example below; the others differ in their
language rules and checks, not in their structure. The
[component diagram](../diagrams/component-plugin.svg) shows how the pieces call each other.

![Inside one language plugin](../diagrams/component-plugin.svg)

### Manifests tell each host what the plugin contains

Each plugin has two manifests. `.claude-plugin/plugin.json` is for Claude Code and
`.codex-plugin/plugin.json` is for Codex. Both give the name, version and skills folder. The Codex
manifest also points at the Codex hook file and carries the text Codex shows in its interface.
The Claude manifest's version is the base version for both hosts.

### The skill holds the rules and the definition of done

`skills/<plugin>/SKILL.md` is what the agent loads when a task matches. It states the language's
rules, how to find and run the gate, when to ask for review, and how to hand work to a subagent.
Longer reference files sit beside it and are loaded only when the skill points to them.
Writing-typescript ships two more skills, for React and for application state.

### The resolver finds the project's gate

`resolve_gate.sh` prints the project's lint, typecheck and test commands as `key: value` lines.
It reads files only. It never runs a project command while it looks.

All six plugins get the same discovery module, rendered from the shared templates. The two shell
plugins add their own shell logic on top of it. The module has these responsibilities:

- Read a declared `[gate]` from the language's conventions file. Stop with exit code 2 if that
  file is broken.
- Recognize task runners in a fixed order: Makefile, justfile, mise, Taskfile, then the
  language's own runners. Skip a runner whose program is not installed, and say so in a `note:`.
- Report weaker evidence, such as scripts, CI steps and README commands, as `candidate:` lines.
  Print `ask:` when the choice is unclear.
- Leave the language's default commands to the calling script, which prints them when nothing
  else matched.

The [gate discovery diagram](../diagrams/gate-discovery.svg) shows the order and its branches.
Each resolver also has a `--run` mode, a read-only backstop check. The skills say it never counts
as the gate.

![How a plugin finds a project's gate](../diagrams/gate-discovery.svg)

### The implementer and reviewer agents carry the rules into subagents

Each plugin ships an implementer agent and a reviewer agent, in two formats. `agents/*.md` is for
Claude Code and `agents/*.toml` is for Codex. A subagent may not load the skill on its own, so
each agent file repeats the key rules. The implementer must run the gate before it reports done.
The reviewer is read-only and returns a list of problems.

`review-policy.json` sets how many reviewers to use and which review angles to cover. Every
plugin's skill reads it. Only the writing-bash and writing-posix-shell agents also read it; the
other four plugins' agents rely on the skill and do not open the file.

This picture answers how one task moves through the main agent, the implementer and the reviewer,
and where it loops back.

![One coding task with the writing-python skill: resolve the gate, write the code or dispatch
python-implementer, run the gate until it passes without suppressions, review unless the change
is a proven tiny mechanical edit, fix accepted findings, then report the gate
results.](../diagrams/agent-task.svg)

### Hooks give early, advisory feedback on each host

Each plugin has two hooks. The after-edit hook runs after the agent writes a file. The
end-of-turn hook runs when the agent stops. Both always exit 0, so they never block the agent.
Both do nothing until the project opts in with a local marker file.

Each host wires the same hook bodies in its own way:

| Host | Hook file | How it reaches the shared body |
| --- | --- | --- |
| Claude Code | `hooks/hooks.json` | Runs `hooks/common/post_edit.sh` and the end-of-turn script directly. |
| Codex | `hooks/codex/hooks.json`, named in the Codex manifest | Runs a Codex adapter that reads Codex's event format, calls the shared body, and turns its output into a Codex warning. |
| Grok | `~/.grok/hooks/<plugin>-gate.json`, written by `hooks/grok/install_grok_hooks.sh` | Runs a Grok adapter. Grok ignores what an after-edit hook prints, so only on-disk formatting has an effect. |

This picture answers where each host's files live after install, including the edit records, the
Codex agents and Grok's global hook file.

![Where the files live after install: each host's plugin cache, its plugin data folder for edit
records, ~/.codex/agents and ~/.codex/config.toml for Codex, ~/.grok/hooks for Grok, the shared
fallback and lock folders, and the project files the plugin reads.](../diagrams/deployment.svg)

The hook code splits into two kinds. The language bodies, such as `post_edit.sh` and the
end-of-turn check, run different tools in each plugin and are written by hand. The plumbing is
shared and generated: the opt-in check, the edit record, the Codex and Grok adapters and
installers, and the gate discovery module.

The edit record makes the end-of-turn check run only after a real edit. The after-edit hook
records that this host and session edited a file of the language in this project. The end-of-turn
hook uses that record once and then deletes it. With no record, it stays silent.

This picture answers when an edit record exists and what removes it.

![The edit record for one host, project and session. An after-edit "record" creates it or
replaces its token. The end-of-turn hook's "consume" deletes it when the tokens match and lets
the check go on; with no record, consume fails and the check stays silent. Pruning removes
records older than 7 days, the oldest records past a cap of 256, and records with mismatched
tokens. Separately, the shell plugins "forget" the record of a deleted script.](../diagrams/touch-ledger.svg)

## How one edit flows through the parts

One Python edit in Claude Code, with hooks turned on, runs like this:

1. The developer asks for a change. Claude Code loads the writing-python skill.
2. The agent runs `resolve_gate.sh` and learns the project's lint, typecheck and test commands.
3. The agent edits a `.py` file. Claude Code runs the after-edit hook with the event as JSON.
4. The hook records the edit, checks the opt-in marker, and checks for Ruff configuration.
5. The hook formats the file and sorts imports with a pinned Ruff, then lints it read-only. It
   tells the agent what changed and what remains.
6. The agent runs the gate and reports the results.
7. When the turn ends, the end-of-turn hook uses the edit record. It asks the resolver for the
   `typecheck:` command and runs it as advice.

On Codex the same steps run through the Codex adapter, and the hook's message goes to the
interface instead of the model. On Grok they run through the Grok adapter.

These three pictures answer which script runs at each step on each host, and where each one goes
quiet:

- [Claude Code](../diagrams/hooks-claude-code.svg): the host runs `post_edit.sh` and
  `coarse_typecheck.sh` directly.
- [Codex](../diagrams/hooks-codex.svg): `codex_post_edit.sh` splits a patch into files, calls
  `post_edit.sh` once per file, and joins the results into one `systemMessage`.
- [Grok](../diagrams/hooks-grok.svg): `grok_post_edit.sh` maps Grok's camelCase event to the
  shared body, and Grok ignores the output.

![Claude Code hooks for one Python edit: post_edit.sh records the edit, checks the opt-in marker
and Ruff config, formats and lints the file, and reports only when something changed or remains.
At the end of the turn, coarse_typecheck.sh consumes the record and checks the opt-in marker. It
then runs the typecheck: command from resolve_gate.sh and reports only a failure.](../diagrams/hooks-claude-code.svg)

## From source to installed marketplace

A contributor's change reaches the hosts through rendering, building and validation. This
picture answers what a contributor runs after a change, and where they loop back to fix a
failure:

![The contributor loop: edit a template and run just hooks, or edit a plugin's own files; run
just check, then just test; fix and repeat until both pass; then commit the source change with
the regenerated hook files.](../diagrams/contributor-loop.svg)

The [build pipeline diagram](../diagrams/build-pipeline.svg) answers what `just check` runs, in
what order, and where it stops:

![What just check runs: hooks-check, then four builds that each refuse an unsafe target, stage
every plugin and swap into place, with the Codex builds stopping on a missing agent digest; then
validation. Hooks-check and validation stop on any error. The docs check and the growth report
follow.](../diagrams/build-pipeline.svg)

### Rendering copies the shared plumbing into each plugin

A plugin cannot read another plugin's files at run time, so each one ships its own copy of the
shared hook code. `just hooks` fills in each template's `@TOKEN@` placeholders from
`manifest.toml` and writes the result into each plugin. Generated files carry a header saying not
to edit them, and they are committed. The renderer stops with an error rather than skip a broken
entry. The [shared hook layer](shared-hook-layer.md) explains the templates, tokens and file modes
in full.

### Building stages each plugin for one host and one mode

`just build` runs the builder four times, for Claude and Codex in local and repo mode. For each
plugin in `components.toml` order, the builder does four things:

1. It copies the plugin's skills, agents, hooks and other run-time folders into the marketplace.
2. It stamps a version. Local builds add `+local.` and a digest of the plugin's files, so the
   version changes only when the content does. Repo builds take the version from
   `--repo-ref`, default `v0.1.0`, and copy the same checkout files with local `./plugins/<name>`
   sources. They do not fetch or check out that ref.
3. It writes the host's plugin manifest with that version. For Codex it removes the agent list,
   which the Codex manifest format does not accept.
4. For Codex it also writes `agents/agent-hashes.txt`. This file lists every digest each shipped
   agent file has had, taken from `release/agent-hashes.json`. The plugin's
   `hooks/codex/install_codex_hooks.sh` uses it to tell an old shipped copy in
   `~/.codex/agents/` from a user's own edit, so it refreshes only the former. The build stops
   if an agent file's current digest is missing from the registry;
   `scripts/build_agent_hash_registry.py --write` updates it.

Last, the builder writes the marketplace file: `.claude-plugin/marketplace.json` for Claude, or
`.agents/plugins/marketplace.json` for Codex. It also writes a marker file. Without that marker,
the builder refuses to delete an existing folder outside `dist/`.

### Validation checks the built marketplaces, not the source

The validator reads all four folders under `dist/` and reports every error it finds. Its checks
fall into three groups:

- **Marketplace.** Each folder has its build marker and a well-formed marketplace file. The plugin
  set and order match `components.toml`.
- **Plugins.** Each plugin entry points at `./plugins/<name>`. That folder has a manifest of the
  right shape and a skills or agents folder. Its agents are in the host's format: Markdown for
  Claude, TOML for Codex.
- **Codex hooks.** Each hook file has the expected events and matchers, and every script a hook
  command names exists in the plugin.

`just check` runs the build and validation, then the documentation check (`just docs`) and the
growth report (`just agent-practice-sprawl`).

### Tests run per plugin from the registry

`just test` prepares the pinned test tools with mise, then runs each plugin's test command from
`components.toml`. Each plugin's `tests/run.bash` runs pytest through `uvx`. The suites cover the
skill text, manifests, agents, gate discovery and each host's hook behavior. They read the
committed hook files straight from the source tree, which is one reason the generated files are
committed.

## Evidence

- Code read on 2026-12-01: `justfile`, `components.toml`, `scripts/build_marketplace.py`,
  `scripts/validate_marketplace.py` and its `marketplace_validation` package,
  `scripts/render_hooks.py`, `scripts/test_tools.bash`, and the writing-python plugin's manifests,
  hooks, skill and agents.
- Checked by running: `just build` and the validator passed on 2026-12-01. The committed
  writing-python resolver printed the outputs described here for a justfile, a `[gate]` table,
  scripts, CI-only evidence and an empty project.
- Gate discovery and validation were being split into smaller modules at the time of writing. This
  page describes their responsibilities, which the split does not change.
- Diagrams: [docs/diagrams/README.md](../diagrams/README.md).
