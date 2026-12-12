---
name: writing-posix-shell
description: Use when writing or editing POSIX shell scripts or libraries, /bin/sh programs, shell portability fixes, or multi-shell behavioral tests. Excludes Bash-specific code and interactive shell configuration.
---

# Writing POSIX shell

Default to POSIX.1-2017 shell language and utilities (`#!/bin/sh`, `set -eu`; no `pipefail`).
Sourced libraries preserve caller options at load time. Test behavior before adding strict
options to legacy scripts. Route Bash and Bats static checks to `writing-bash`; this skill
excludes zsh, fish, interactive setup, and dialect guesses from `.sh`.

## Resolve the contract

Run `bash resolve_gate.sh <root>` (read-only) for gate discovery and `--classify <root> <file>`
for ownership. Resolve `candidate:`/`ask:` ambiguity before running a gate. Preserve project
harnesses, EditorConfig, and ShellCheck config; see [shell-conventions.sample.toml](shell-conventions.sample.toml)
for exact-path file, library, and reasoned `strict_overrides` entries.

New unconfigured projects default to ShellSpec on the required `dash` + `busybox-ash` matrix;
Bash POSIX mode is supplementary. POSIX.1-2024 requires explicit config, compatible deployed
shells, and compatible checking tools. Utility stubs never prove BSD/macOS acceptance.

## Focused references

| Work | Reference |
| --- | --- |
| Conditional errexit, substitutions, pipeline stages | [posix-errors.md](posix-errors.md) |
| Argument lists, patterns, expansion, redirections | [posix-quoting.md](posix-quoting.md) |
| Signals, cleanup, publication, working directories | [posix-processes.md](posix-processes.md) |
| Standards, utilities, newline-safe enumeration | [posix-portability.md](posix-portability.md) |
| Harnesses, config schema, matrix evidence | [posix-testing.md](posix-testing.md) |

## Verify and complete

`bash resolve_gate.sh --run <root> [file ...]` is the read-only static backstop: header and
library policy, `dash`/`busybox-ash` `-n`, `shfmt`, ShellCheck (with strict optional checks),
and deterministic POSIX AST checks (GNU/BSD flags, unmatched globs, unchecked function `cd`,
exit-trap status, `eval`/`|| true`, `read` without `IFS=`, bare dot-source, `if !` `$?`).
`--full <root>` runs the project gate and behavioral tests across every required target.

DONE requires the project gate plus relevant behavioral tests on the full matrix. Missing
tools, tests, ownership, or matrix targets exit 2 (incomplete). Hooks are advisory only.
Never install tools without authorization or weaken checks. Follow
[review-policy.json](../../review-policy.json) (one reviewer by default, at most two unasked;
dispatch requires session authorization) and report commands, statuses, versions, and gaps.
