---
kind: process
status: active
last_verified: 2026-12-01
---

# Agent Practice Writing Code

This repo builds six language plugins for Claude Code and Codex: writing-bash, writing-cpp,
writing-posix-shell, writing-python, writing-rust and writing-typescript. Read the
[README](README.md) for installation and the [manual](docs/manual.md) for how a project uses them.

## Layout

- `marketplace/plugins/<plugin>/` holds each plugin's skills, agents, hooks and tests.
- `marketplace/shared/hooks/` holds the hook templates. `just hooks` renders them into the
  plugins. Edit the template, never a file headed `# GENERATED FILE. Do not edit.` See
  [the shared hook layer](docs/architecture/shared-hook-layer.md).
- `scripts/` builds, validates and tests the marketplaces. `dist/` is build output.

## Commands

- `just check` runs `just hooks-check`, builds all four marketplaces, checks the agent hash
  registry, validates the marketplaces, then runs `just docs` and `just agent-practice-sprawl`. It
  takes about a minute.
- `just test` runs every plugin's tests. It takes about 12 minutes.
- `just ci` runs both.
- `just agent-practice-sprawl --format json` prints growth findings as JSON.

## Docs and growth checks

Read [Agent Practice Docs](AGENT-PRACTICE-DOCS.md) before changing indexed documents. Sprawl
runs in observe mode against `agent-practice-sprawl.toml` and `.agent-practice-sprawl/baseline.json`.
Never edit either file by hand to clear a finding.
