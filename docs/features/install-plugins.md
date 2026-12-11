---
kind: feature
status: draft
last_verified: 2026-12-11
actors: [human]
surfaces: [cli, tui]
---

# Install and activate a language plugin

## Sub-features

- `feat.install` (human / cli) — Build a marketplace and install a language in Claude Code or Codex.
- `feat.activate` (human / cli, tui) — Make roles and hooks available in a new session.
- `feat.refresh` (human / cli) — Update or remove a plugin and its separately installed files.

## How to get to it

Run `just build` from the checkout. Choose writing-bash, writing-posix-shell, writing-cpp,
writing-python, writing-rust or writing-typescript. The commands below use Python.

## Driving it

| Host | Register the marketplace | Install and check |
| --- | --- | --- |
| Claude Code | `claude plugin marketplace add "$PWD/dist/claude-local"` | Run `claude plugin install writing-python@agent-practice-writing-code-local`, then `claude plugin list`. |
| Codex | `codex plugin marketplace add "$PWD/dist/codex-local"` | Run `codex plugin add writing-python@agent-practice-writing-code-local`, then `codex plugin list`. |

Both lists should show the local plugin enabled. For Codex, run
`bash dist/codex-local/plugins/writing-python/hooks/codex/install_codex_hooks.sh`.
Look for the two Python roles in the host's agents directory. Start a fresh session
and approve changed hook definitions in Codex with `/hooks`.

For Grok hooks, run `bash dist/claude-local/plugins/writing-python/hooks/grok/install_grok_hooks.sh`.
Look for `writing-python-gate.json` in the Grok hooks directory. Start a new session.

Follow the [update](../manual.md#update-the-plugins) or [removal](../manual.md#remove-the-plugins)
steps for your host. After removal, check the plugin list and run the separate agents or hooks installer with `--uninstall` where applicable.

## Gotchas

An edited Codex agent file survives reinstall. The installer reports it and exits 1.
Grok hook definitions point into the build directory. Keep the build available while they are active.
