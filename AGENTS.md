---
kind: process
status: active
last_verified: 2026-12-01
---

# Agent Practice Writing Code

This repo builds nine language plugins for Claude Code and Codex: writing-bash, writing-cpp,
writing-css, writing-html, writing-js, writing-posix-shell, writing-python, writing-rust and
writing-typescript. Read the [README](README.md) for installation and the [manual](docs/manual.md)
for how a project uses them.

## Layout

- `marketplace/plugins/<plugin>/` holds each plugin's skills, agents, hooks and tests.
- `marketplace/shared/hooks/` holds the hook templates. `just hooks` renders them into the
  plugins. Edit the template, never a file headed `# GENERATED FILE. Do not edit.` See
  [the shared hook layer](docs/architecture/shared-hook-layer.md).
- `scripts/` builds, validates and tests the marketplaces. `dist/` is build output.

## Commands

- `just check` checks script formatting, lint, and types, verifies the generated hooks, builds all
  four marketplaces, checks the agent hash registry, validates the marketplaces, then runs
  `just docs` and `just agent-practice-sprawl`. It takes about a minute.
- `just setup` installs the locked Python check tools with uv and the tools pinned in `mise.toml`.
- `just test` runs every plugin's tests and the build script tests. It takes about 12 minutes.
- `just pytest <paths> [options]` runs pytest on part of the tests with the same tools and
  scratch space, for example `just pytest marketplace/plugins/writing-bash/tests -k 'ledger or gate'`.
  Use it instead of calling pytest directly.
- `just clean` removes this checkout's finished test runs from the scratch disk.
- `just ci` runs both.
- `just agent-practice-sprawl --format json` prints growth findings as JSON.

## Scratch space for tests

`just test` and `just pytest` run through `scripts/with-build-scratch`. When the Git-ignored
`.env.just` sets `BUILD_SCRATCH_ROOT`, each run gets a private `TMPDIR` under that folder, so
suites running side by side never share pytest's temp folders. Without the setting, tests use the
usual temp folder. The offline pnpm store that the TypeScript tests read is reused between runs,
so it stays in the checkout at `.pnpm-store/writing-typescript`.

## Docs and growth checks

Read [Agent Practice Docs](AGENT-PRACTICE-DOCS.md) before changing indexed documents. Sprawl
runs in observe mode against `agent-practice-sprawl.toml` and `.agent-practice-sprawl/baseline.json`.
Never edit either file by hand to clear a finding.
