---
name: writing-bash
description: Use when writing or editing Bash scripts, sourced Bash libraries, or Bats tests; fixing ShellCheck, shfmt, quoting, strict-mode or process-status failures. Excludes POSIX sh code, zsh/fish scripts, interactive shell customization, and unrelated Python or prose work.
---

# Writing Bash

Executables default to a Bash shebang, `set -euo pipefail`, and Bash 5.2+. Sourced libraries
(`shell-conventions.toml` `[bash] libraries`) must preserve caller options at source time.

## Ownership and project gate

Run the bundled launcher through Bash from this skill directory:

- `bash resolve_gate.sh <root>` prints the resolved project gate without running tools or code.
- `bash resolve_gate.sh --classify <root> <file>` reports static ownership.
- `bash resolve_gate.sh --run <root> [file ...]` runs the read-only backstop: `bash -n`, strict
  headers, library option checks, shfmt formatting, AST safety checks, and ShellCheck (including
  masked returns and `which`).
- `bash resolve_gate.sh --full <root>` runs that backstop plus trusted project recipes (defaulting
  to discovered Bats tests).

Route POSIX scripts to writing-posix-shell; exclude zsh, fish, and interactive shell config. Bats
files use Bats-aware parsing, not `bash -n` or strict headers.

Project conventions win: nearest `shell-conventions.toml` (see
[shell-conventions.sample.toml](shell-conventions.sample.toml)), EditorConfig, and ShellCheck
config. Resolve `candidate:`/`ask:` ambiguity before running a project gate.

## Judgment and completion evidence

**DONE = the resolved project gate plus relevant scoped behavioral tests.** Exit 0 passes, exit 1
reports findings, and exit 2 means missing tools, unresolved inputs, or incomplete checks. Never
suppress findings or install tools without task authorization. Hooks are advisory and never prove
DONE; hook silence is unknown.

Static checks cannot judge domain semantics. Decide and test these explicitly:

- Legacy semantics: test existing failure behavior before tightening options. Intentional
  exceptions need an exact-path `strict_overrides` entry with `required_options` and a `reason`.
- Input and status contracts: validate unset/empty inputs, distinguish expected nonzero statuses
  (such as `grep` no-match) from errors, and test `TERM`/`INT` cleanup in child shells.
- Older floors: test syntax and behavior on the actual required Bash on PATH; current-Bash checks
  alone do not prove older-version compatibility.

Read only the reference needed:
[bash-errors.md](bash-errors.md) (status propagation),
[bash-quoting.md](bash-quoting.md) (arguments and paths),
[bash-processes.md](bash-processes.md) (producers, traps, publication),
[bash-testing.md](bash-testing.md) (child-shell tests),
[bash-portability.md](bash-portability.md) (version and utility contracts).

Use `bash-implementer` or `bash-reviewer` only with session dispatch authorization; follow
[../../review-policy.json](../../review-policy.json) (one reviewer default, max two unasked).
Report unrun review as incomplete.
