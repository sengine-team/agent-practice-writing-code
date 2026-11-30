---
name: writing-posix-shell
description: Use when writing or editing POSIX shell scripts or libraries, /bin/sh programs, shell portability fixes, or multi-shell behavioral tests. Excludes Bash-specific code and interactive shell configuration.
---

# Writing POSIX shell

Target POSIX.1-2017 shell language and utilities by default. Executables start
with `#!/bin/sh` and `set -eu` before operational commands. Critical commands
and pipeline stages still need explicit status checks. Sourced libraries preserve
caller options at load time. Test changed failure behavior before adding strict
options to existing scripts.

Route Bash-specific work to `writing-bash`. Bats source belongs to that plugin's
static checks, even when its tests launch POSIX children. This skill does not cover
zsh, fish, or interactive desktop configuration. Do not infer a dialect from `.sh`.

## Resolve the project's contract

Run `bash resolve_gate.sh <root>` from this skill directory to print discovery
without executing project code. Use `bash resolve_gate.sh --classify <root> <file>`
for unclear ownership. Resolve `candidate:` / `ask:` ambiguity before executing a
gate. Explicit file settings win over shebangs; conflicting evidence needs a choice.
ShellCheck directives count only in the initial blank/comment header of extensionless,
`.sh`, `.bash` or `.bats` candidates, or files with a recognized shell shebang.
Late directives need an explicit `[files]` entry. A recognized project gate stays
selected when its runner is missing; `--full` reports incomplete.

Preserve existing harnesses, project EditorConfig and ShellCheck configuration.
[shell-conventions.sample.toml](shell-conventions.sample.toml) documents exact-path
file and library settings. A reasoned `strict_overrides` entry replaces only that
executable's header requirements. It does not waive syntax, lint, format, or tests.
Sourced libraries preserve caller options. Literal read-only `set` queries, including
supported `command` wrappers, are allowed. Changes fail; dynamic arguments need review.

New unconfigured projects default to ShellSpec. The default matrix is dash plus
busybox-ash. Record actual versions and interpreter
argv. Bash POSIX mode is supplementary. POSIX.1-2024 requires explicit configuration,
compatible deployed shells and compatible checking tools; selecting it alone proves
nothing. Do not require `pipefail` for the 2017 contract.

## Read the reference for the work

| Work | Reference |
| --- | --- |
| Status propagation, substitutions, critical pipeline stages | [posix-errors.md](posix-errors.md) |
| Arguments, patterns, expansion, redirections | [posix-quoting.md](posix-quoting.md) |
| Cleanup, signals, publication, working directories | [posix-processes.md](posix-processes.md) |
| Standards, utilities, newline-safe enumeration | [posix-portability.md](posix-portability.md) |
| Harness selection, configuration, completion evidence | [posix-testing.md](posix-testing.md) |

## Completion needs static and runtime evidence

`bash resolve_gate.sh --run <root> [file ...]` is a read-only static backstop.
It checks header policy, each target's syntax, formatting and lint. It does not
execute target scripts, tests or project recipes. `--full <root>` explicitly runs
the resolved project gate and behavioral tests under every required interpreter.
For a narrow change, run the printed project commands plus relevant scoped tests
with verified interpreter selection for all required targets.

DONE means the project gate plus relevant behavioral tests on the complete required
matrix. Missing tools, missing tests, unresolved ownership or matrix gaps mean
incomplete, exit 2. Hooks are advisory; hook silence never establishes completion.
Never install tools without existing task authorization or weaken checks for green.

Follow [review-policy.json](../../review-policy.json): one reviewer by default,
at most two unasked, with a second only for cross-component, public API or persistence
migration changes. Dispatch requires current session authorization; installing this
plugin grants none. Reviewers inspect supplied paths and evidence, report findings,
and do not edit. Report commands, statuses, versions and unrun checks honestly.
