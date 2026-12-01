---
name: writing-bash
description: Use when writing or editing Bash scripts, sourced Bash libraries, or Bats tests; fixing ShellCheck, shfmt, quoting, strict-mode or process-status failures. Excludes POSIX sh code, zsh/fish scripts, interactive shell customization, and unrelated Python or prose work.
---

# Writing Bash

Make failures observable before accepting shell changes. Executables default to a Bash
shebang and `set -euo pipefail` before operational code. Equivalent literal top-level
settings are accepted. Sourced libraries preserve caller options at source time.
Default target is Bash 5.2+; declare a higher floor for newer syntax.

## Resolve ownership and the project gate

Invoke the bundled launcher through Bash: `bash resolve_gate.sh <root>` from this
skill directory prints the gate without running tools or project code.
`bash resolve_gate.sh --classify <root> <file>` reports static ownership.
Explicit file configuration wins, then shebang, then `.bash`/`.bats`; a ShellCheck
directive in the initial blank/comment header can resolve an ambiguous library.
Directive-only ownership applies to extensionless files and `.sh`, `.bash` or `.bats` files.
Late directives need an explicit `[files]` entry. A bare `.sh` suffix proves no dialect.
Resolve conflicting evidence explicitly. Route POSIX scripts to writing-posix-shell;
exclude zsh, fish and interactive shell configuration. Bats is a harness, not an
executable needing a strict header or `bash -n`.

Project conventions win. Read the nearest `shell-conventions.toml` up to the Git
root; use [shell-conventions.sample.toml](shell-conventions.sample.toml) for supported
fields. Discovery prefers explicit `[bash.gate]`, recognized check-only runner
recipes, custom script candidates, then defaults. If `candidate:` and `ask:` leave
the gate unresolved, obtain a selection. A recognized gate stays selected when its
runner is missing; `--full` reports incomplete. Discovery never evaluates a candidate.
Project EditorConfig and ShellCheck configuration take precedence over defaults.

Preserve existing failure semantics while changing an established script: test them
before adding strict options. An intentional exception needs an exact-path
`strict_overrides` entry with `required_options` and a nonempty `reason`; report the
effective options and reason. An exception changes only header requirements.
Sourced libraries are declared in `[bash] libraries` and must preserve caller options.
Literal read-only `set` and `shopt` queries are allowed, including supported
`command`/`builtin` wrappers. Option changes fail; dynamic arguments need review.

## Completion evidence

**DONE = the resolved project gate plus relevant scoped behavioral tests.**
`bash resolve_gate.sh --run <root> [file ...]` is the read-only syntax, strict-header,
format and lint backstop. It never executes target programs, recipes or tests.
`bash resolve_gate.sh --full <root>` explicitly runs that backstop and the resolved
trusted project recipes, with discovered Bats tests as the behavioral default.
Preserve an existing Python or other test harness. Missing tests are incomplete.
Exit 0 means requested checks passed, exit 1 means findings, and exit 2 means
missing tools, unresolved inputs or incomplete checks. Report missing commands;
do not install tools without existing task authorization. Hooks are advisory and
never establish DONE; hook silence is unknown. Do not suppress findings to pass.

An older project floor needs syntax and behavioral tests on that actual Bash
version, selected on PATH for the resolver. Current-Bash syntax checks alone do
not establish compatibility; a missing required version leaves acceptance incomplete.

Read only the reference relevant to the change:

- [bash-errors.md](bash-errors.md): conditional errexit, substitutions and status handling.
- [bash-quoting.md](bash-quoting.md): arguments, filenames and command construction.
- [bash-processes.md](bash-processes.md): producers, pipelines, traps, publication and cleanup during active builds.
- [bash-testing.md](bash-testing.md): child-shell behavioral evidence and tool limits.
- [bash-portability.md](bash-portability.md): actual version and utility contracts.

When agent dispatch is authorized by the session, use bash-implementer or
bash-reviewer as appropriate. Installation does not grant dispatch authorization.
Apply [../../review-policy.json](../../review-policy.json): one reviewer by default,
at most two unasked under its stated conditions. Report unrun review as incomplete.
