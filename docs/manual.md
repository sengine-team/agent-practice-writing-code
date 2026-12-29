---
kind: guide
status: active
last_verified: 2026-12-01
---

# Use Writing Code in a project

A Writing Code plugin teaches your coding agent one language's rules and makes it prove each
change with your project's own checks. You install the plugin once, the agent finds your checks,
and you can turn on optional hooks that give early feedback after each edit. This manual covers
each of those steps, then updating, removing and fixing problems. To install a plugin first, see
the [installation steps](../README.md#install-a-plugin).

## Pick a language plugin

Install the plugin for each language you change. Each skill explains its checks and project
configuration, and links to detailed references for that language.

| Plugin | What the skill checks |
| --- | --- |
| [writing-bash](../marketplace/plugins/writing-bash/skills/writing-bash/SKILL.md) | Bash syntax, strict options, format, lint, and behavior on the project's Bash version. |
| [writing-posix-shell](../marketplace/plugins/writing-posix-shell/skills/writing-posix-shell/SKILL.md) | POSIX shell syntax, format, lint, and behavior under each required interpreter. |
| [writing-cpp](../marketplace/plugins/writing-cpp/skills/writing-cpp/SKILL.md) | Format, strict compiler warnings, clang-tidy, and tests. |
| [writing-python](../marketplace/plugins/writing-python/skills/writing-python/SKILL.md) | Ruff, strict type checking, and tests. |
| [writing-rust](../marketplace/plugins/writing-rust/skills/writing-rust/SKILL.md) | Cargo format, Clippy with pedantic lints, and tests. |
| [writing-typescript](../marketplace/plugins/writing-typescript/skills/writing-typescript/SKILL.md) | Lint, type checking, and tests in the package that owns the file. The plugin also ships the [React skill](../marketplace/plugins/writing-typescript/skills/writing-react/SKILL.md) and the [application-state skill](../marketplace/plugins/writing-typescript/skills/writing-app-state/SKILL.md). |
| [writing-js](../marketplace/plugins/writing-js/skills/writing-js/SKILL.md) | oxlint, `node --check`, and optional JSDoc typing for standalone JavaScript and inline HTML scripts. |
| [writing-css](../marketplace/plugins/writing-css/skills/writing-css/SKILL.md) | stylelint and biome for web-app, Standard Ebooks EPUB, and print CSS. |
| [writing-html](../marketplace/plugins/writing-html/skills/writing-html/SKILL.md) | HTML5 and XHTML5 well-formedness, accessibility, and the project markup gate. |

## A change is done only when the gate passes

The skills call your project's required checks the *gate*: lint, type checking and the tests that
cover the change. A change is done only when the agent has run the gate and it passed. Hooks,
quiet hooks, or a passing build do not count.

Ask the agent to load the skill and find the gate before it edits code. After the change, ask for
the commands it ran, their results, and any check it could not run. A missing tool or a gate the
agent could not find leaves the work unverified.

## Let the plugin find your project's checks

Each plugin ships a resolver script, `resolve_gate.sh`, that reads your project's files and
prints the gate. It never runs a project command while it looks. The agent runs it for you, but
you can run it yourself to see what the agent will see.

### Run the resolver yourself

From your checkout of this repository, point the resolver at your project:

```sh
bash dist/claude-local/plugins/writing-python/skills/writing-python/resolve_gate.sh /path/to/project
```

For a project with a `justfile` that has `lint`, `typecheck` and `test` recipes, the output is:

```text
source: justfile
lint:      just lint
typecheck: just typecheck
test:      just test
```

The TypeScript resolver accepts a file or a directory. Pass the file you changed, so it finds the
package that owns that file: `resolve_gate.sh <touched-file>`.

### The resolver takes the first match

The resolver checks these places in order and stops at the first match:

1. **A declared gate.** A conventions file with a `[gate]` table, in the project or a parent
   folder up to the Git root. A broken conventions file stops the resolver with exit code 2 and
   names the file.
2. **A known task runner.** A Makefile, then a justfile, then mise tasks, then a Taskfile, then
   the language's own runners, such as nox or tox for Python. A runner counts only when it has the
   full lint, typecheck and test set, or a single `gate` or `check` recipe. Its program must also be
   on `PATH`. The resolver prints a `note:` line for each runner it skipped.
3. **Scripts.** Executable files under `scripts/`, `bin/` or `tools/` with names like `lint`,
   `typecheck` or `test`. If the right choice is unclear, the resolver prints `candidate:` and
   `ask:` lines and no commands. The agent then asks you which command is the gate.
4. **Defaults.** The language's standard commands, with `note: no project gate found`. Commands
   found in CI files or a README appear only as `candidate:` lines. The resolver never runs them.

The [gate discovery diagram](diagrams/gate-discovery.svg) shows the same order with its branches.
The two shell plugins and TypeScript follow the same idea with small differences that their skills
describe.

![How a plugin finds a project's gate](diagrams/gate-discovery.svg)

### Declare the gate when discovery picks the wrong commands

Add a conventions file when the resolver asks, falls back to defaults, or picks the wrong
commands. Each plugin reads its own file:

| Plugin | File | Table | Sample in the skill folder |
| --- | --- | --- | --- |
| writing-python | `python-conventions.toml` | `[gate]` | `python-conventions.sample.md` |
| writing-rust | `rust-conventions.toml` | `[gate]` | `rust-conventions.sample.md` |
| writing-cpp | `cpp-conventions.toml` | `[gate]` | `cpp-conventions.sample.md` |
| writing-typescript | `typescript-conventions.toml`, in the package | `[gate]` | `typescript-conventions.sample.toml` |
| writing-bash | `shell-conventions.toml` | `[bash.gate]` | `shell-conventions.sample.toml` |
| writing-posix-shell | `shell-conventions.toml` | `[posix.gate]` | `shell-conventions.sample.toml` |
| writing-css | `css-conventions.toml` | `profile` | `css-conventions.sample.toml` |

writing-js and writing-html resolvers do not read a conventions file. writing-js looks at
`package.json`, `jsconfig.json` and `tsconfig.json`. writing-html prints its markup backstop.

For example, a Python project that keeps its checks in a `ci/` folder can declare them in
`python-conventions.toml` at the project root:

```toml
[gate]
lint = "./ci/lint"
typecheck = "./ci/typecheck"
test = "./ci/test"
```

The resolver then prints `source: explicit` and these commands. Instead of naming commands, a
Python, Rust, C++ or TypeScript `[gate]` table can name a runner file, such as
`justfile = "justfile"`. It cannot do both. Read
the sample file for your language before you write one.

Agent Practice Builds can help you write shared recipes for contributors, CI, and coding agents.
Writing Code discovers those recipes, so it also works with an existing compatible `justfile`.
[Agent Practice Builds manual](https://github.com/sengine-team/agent-practice-builds/blob/master/docs/manual.md)

## Turn on the hooks for early feedback

The hooks are optional and off by default. When on, they run a quick check after each edit and a
coarse check when the agent finishes its turn. They only advise; they never block the agent and
never replace the gate. Turn them on only in a project you trust, because the end-of-turn check
can run the project's own commands.

### Prepare the host

Claude Code and Codex load the hooks from the installed plugin. Grok needs one extra step.

- **Claude Code.** Nothing to do. The plugin's hooks load with it.
- **Codex.** Start a new session after you install or update a plugin. Then run `/hooks` in Codex
  and approve the plugin's hook definitions.
- **Grok.** Grok does not load plugin hooks. Run the plugin's Grok installer, which writes a global
  hook file to `~/.grok/hooks/`, then start a new Grok session:

  ```sh
  bash dist/claude-local/plugins/writing-python/hooks/grok/install_grok_hooks.sh
  ```

The picture below answers where each host's copy of the plugin lives after install, and which
project files the plugin reads. Grok's hook file points back into your checkout's
`dist/claude-local` folder, so keep that folder in place.

![Where the files live after install. Claude Code and Codex each copy a versioned snapshot of
the plugin into their own plugin cache and keep edit records in their plugin data folder. The
Codex installer copies the agent files into ~/.codex/agents. Grok runs a global hook file in
~/.grok/hooks whose commands point at dist/claude-local. All three read the project's opt-in
marker and its gate files.](diagrams/deployment.svg)

### Opt in one project

Each project opts in with an empty marker file named for the plugin. Create it at the project
root and keep it out of Git:

```sh
mkdir -p .claude
touch .claude/writing-python-gate.local
echo '.claude/writing-python-gate.local' >> .git/info/exclude
```

The marker for each plugin is `.claude/<plugin>-gate.local`, for example
`.claude/writing-rust-gate.local`. The same marker turns the hooks on for Claude Code, Codex and
Grok. The hooks refuse a marker that Git tracks. Delete the marker to turn the hooks off again.

### Hooks act only on files the language owns

A hook does nothing unless the edited file belongs to a project it recognizes:

| Plugin | The hook acts when |
| --- | --- |
| writing-python | A `ruff.toml`, `.ruff.toml`, or `pyproject.toml` with a `[tool.ruff…]` table is in the file's folder or a parent. |
| writing-rust | A `Cargo.toml` is in the file's folder or a parent. |
| writing-cpp | A `CMakeLists.txt`, `compile_commands.json`, `meson.build`, `.clang-tidy` or `.clang-format` is in the file's folder or a parent. A build file sets the project root when there is one. |
| writing-typescript | The nearest `package.json` sits beside a `tsconfig.json` and an `eslint.config.*` file. |
| writing-bash, writing-posix-shell | The file is a shell script of that dialect. No configuration file is needed. |
| writing-js | The file is `.js`, `.mjs`, `.cjs` or `.html`. |
| writing-css | The file is `.css`. |
| writing-html | The file is `.html`, `.htm` or `.xhtml`. |

## What happens on each edit

After the agent writes or edits a file, the host runs the plugin's after-edit hook. With hooks
turned on, the sequence for one Python edit in Claude Code is:

1. The hook reads the edited path. It stops at once unless the file is a Python file that exists.
2. It records that this session edited a Python file in this project. This record is used once,
   at the end of the turn.
3. It checks the opt-in marker. With no marker, or a marker Git tracks, it stops silently.
4. It formats the file and sorts its imports with a pinned Ruff run through `uvx`.
5. It lints the file without changing it, and tells the agent what it fixed and what remains. If
   the file was reformatted, the agent must re-read it.
6. The agent runs the gate: lint, type checking and the tests for the change.
7. When the turn ends, the end-of-turn hook uses the edit record from step 2. If there was a Python
   edit and the project opted in, it asks the resolver for the `typecheck:` command and runs it as
   written. It skips the check silently when the command's program is not installed, or when a
   `uv run` command has no project `.venv`. The result is advice only.

This picture answers what each hook script runs, and where it goes quiet, for one Python edit in
Claude Code. The [Codex](diagrams/hooks-codex.svg) and [Grok](diagrams/hooks-grok.svg) versions
show the same steps through each host's adapter.

![Claude Code hooks for one Python edit. After the edit, post_edit.sh records the edit, checks the opt-in marker and Ruff config, formats the file with pinned Ruff, lints
it through resolve_gate.sh --run-file, and reports only when something changed or remains. At the
end of the turn, coarse_typecheck.sh consumes the record and checks the opt-in marker. It then
gets the typecheck: line from resolve_gate.sh, runs it, and reports only a failure. Every path
exits 0.](diagrams/hooks-claude-code.svg)

The other plugins follow the same steps. Step 4 differs by language:

| Plugin | After-edit hook |
| --- | --- |
| writing-python | Formats the file and sorts imports, then reports remaining Ruff findings. |
| writing-rust | Formats the file, then reports Clippy and format findings for its crate. |
| writing-cpp | Formats the file with clang-format, then reports clang-format and clang-tidy findings. |
| writing-typescript | Reports ESLint findings. It never changes the file. |
| writing-bash, writing-posix-shell | Runs the resolver's read-only static checks. It never runs the script. |
| writing-js | Reports oxlint findings. It never changes the file. |
| writing-css | Reports the fast CSS checker findings. It never changes the file. |
| writing-html | Reports the fast markup checker findings. It never changes the file. |

Codex shows hook warnings in its interface, not to the model, so the agent may not see them. Grok
ignores what an after-edit hook prints, so there only the formatting on disk has an effect. On every
host, a quiet hook means "unknown", not "passed".

## Hand work to the implementer and reviewer agents

Each plugin ships two agents. The implementer writes code under the skill's rules and runs the
gate. The reviewer checks a change and returns a list of problems. Writing-python's are
`python-implementer` and `python-reviewer`; the other plugins follow the same naming.

Claude Code finds them in the installed plugin. Codex finds them only in `~/.codex/agents/`, where
the plugin's Codex installer copies them; see the [Codex install steps](../README.md#install-into-codex). Even when an agent says it ran the gate,
run the gate on its output before you accept it.

The skill's own review after the gate uses a different agent in three plugins. Writing-python,
writing-rust and writing-cpp dispatch `adversarial-review-reviewer`, which comes from the separate
adversarial-review plugin and is not installed with them. Without that plugin, the skill gives
the same read-only review instructions to a fresh generic agent. If the host cannot start a fresh
agent, the skill marks the review incomplete and does not claim it passed. Writing-bash,
writing-posix-shell, writing-typescript, writing-js, writing-css and writing-html do not use it.

This picture answers how one task moves from your request to a finished change, and where it
loops back.

![One coding task with the writing-python skill. The main agent loads the skill and resolves
the gate, asking you when the resolver prints ask: lines. It writes the code itself, or hands it
to python-implementer when dispatch is authorized. It then runs the gate until it passes without
suppressions. Unless the change is a proven tiny mechanical edit, one reviewer (two for
cross-component, public API or persistence migration changes) returns a punchlist, and accepted findings are fixed and the gate rerun. The agent reports the gate
commands and results.](diagrams/agent-task.svg)

## Update the plugins

Pull the latest source, rebuild, and refresh the host:

```sh
git pull
just build
claude plugin marketplace update agent-practice-writing-code-local
claude plugin update writing-python@agent-practice-writing-code-local
```

Restart every open Claude Code session afterwards. For Codex, rebuild the same way, start a new
session, and approve any changed hooks in `/hooks`. Check `codex plugin list` for the new version.
Then run each plugin's Codex installer again to refresh its agents in `~/.codex/agents/`:
`bash dist/codex-local/plugins/writing-python/hooks/codex/install_codex_hooks.sh`. It replaces only
a file that matches a version the plugin shipped. It keeps an agent file you edited and exits with
status 1; move that file aside and run the installer again to take the new version.

A rebuild gives a plugin a new version only when its content changed. The version ends in
`+local.` and a short digest of the plugin's files.

## Remove the plugins

Remove each plugin, then the marketplace:

```sh
claude plugin uninstall writing-python@agent-practice-writing-code-local
claude plugin marketplace remove agent-practice-writing-code-local

codex plugin remove writing-python@agent-practice-writing-code-local
codex plugin marketplace remove agent-practice-writing-code-local
```

Then clean up what lives outside the plugin:

- Delete each project's `.claude/<plugin>-gate.local` marker.
- For Codex, run each plugin's Codex installer with `--uninstall`:
  `bash dist/codex-local/plugins/writing-python/hooks/codex/install_codex_hooks.sh --uninstall`.
  It deletes the plugin's agents from `~/.codex/agents/` unless you edited them. Delete an edited
  one yourself.
- For Grok, run the installer with `--uninstall`:
  `bash dist/claude-local/plugins/writing-python/hooks/grok/install_grok_hooks.sh --uninstall`.

## Fix common problems

**`just build` fails with a syntax error.** The build needs Python 3.12 or newer. Check
`python3 --version`.

**The host cannot find the plugin.** Check that the marketplace is registered under the name
`agent-practice-writing-code-local` with `claude plugin marketplace list` or
`codex plugin marketplace list`. Use that name after the `@` in the install command.

**Two copies of a plugin are installed.** Another marketplace may ship a plugin with the same name.
`claude plugin list` shows each copy with its marketplace. Disable the one you do not want, for
example `claude plugin disable writing-python@<other-marketplace>`.

**The resolver prints `candidate:` and `ask:` lines.** It found several possible commands and
would not guess. Tell the agent which command is the gate, or declare it in the conventions file.
See [declare the gate](#declare-the-gate-when-discovery-picks-the-wrong-commands).

**The resolver prints `note:` lines about a skipped runner.** The project has a Makefile, justfile
or other runner, but its program is not on `PATH`. Install the program, or declare the gate.

**The resolver exits with code 2.** The conventions file is malformed. The error names the file.
Fix it and run the resolver again.

**The resolver says Python 3.11 or newer is required.** The resolvers run on `python3`. Put
Python 3.11 or newer first on `PATH`.

**The hooks stay silent.** Ask the hook why. Set `WRITING_<LANGUAGE>_HOOK_DEBUG=1` in the
environment that starts your agent, for example `WRITING_PYTHON_HOOK_DEBUG=1`. The names are
`WRITING_PYTHON`, `WRITING_RUST`, `WRITING_CPP`, `WRITING_TYPESCRIPT`, `WRITING_BASH` and
`WRITING_POSIX_SHELL`. Each hook then writes one line to stderr for every decision, such as
`writing-python hook: skip: not opted in (marker .claude/writing-python-gate.local missing)` or
`skip: path outside project`. Hook output and exit status do not change, and the hooks still
never block the host. Where your host shows hook stderr, the line names the failing condition.
Without the switch the hooks print nothing extra, with one exception: in Claude Code, the
end-of-turn hooks of Python, Rust and C++ name a conventions file that the resolver cannot read.
Their Codex and Grok adapters discard that message too, so set the switch there or run the
resolver. If the lines do not show, or you want to check by hand, go through each condition in
turn:

1. The marker `.claude/<plugin>-gate.local` exists at the project root and Git does not track it.
2. The project has the configuration the hook needs; see
   [hooks act only on files the language owns](#hooks-act-only-on-files-the-language-owns).
3. On Codex, you started a new session and approved the hooks in `/hooks`.
4. On Grok, you ran the Grok installer.
5. For Python, `uvx` is on `PATH`. Without it the hook cannot run Ruff and stays silent.
6. For the end-of-turn check, the typecheck program is installed. If the command starts with
   `uv run`, the project also needs a `.venv`.

**Hooks fail with exit code 127 after an update.** An open session can still point at the old
plugin folder. Restart the session.

**Codex runs each hook twice.** An older install left a hook block in `~/.codex/config.toml`. Run
the plugin's Codex installer to remove that block:
`bash dist/codex-local/plugins/writing-python/hooks/codex/install_codex_hooks.sh`.

**Codex cannot find the implementer or reviewer agent.** Run the plugin's Codex installer, as in
the [Codex install steps](../README.md#install-into-codex). It copies the agents into
`~/.codex/agents/`, or `$CODEX_HOME/agents/` when `CODEX_HOME` is set.

## Read the Rust lint measurements

Use the Rust skill for the current lint policy. The Clippy corpus measurement was rechecked on clippy 0.1.100 on 2026-12-01. It lives only in this repository; the installed skill restates the results it relies on. [Clippy corpus measurements](measurements/2026-08-21-clippy-levels.md)
