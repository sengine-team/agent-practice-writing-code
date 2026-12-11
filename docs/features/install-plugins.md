---
kind: feature
status: draft
last_verified: 2026-12-11
actors: [human]
surfaces: [cli, tui]
---

# Install and activate a language plugin

## Sub-features

- `feat.install` (human / cli) — Stage and install language plugins in Claude Code, Codex, Grok or Antigravity.
- `feat.activate` (human / cli, tui) — Make roles and hooks available in a new session.
- `feat.refresh` (human / cli) — Update or remove a plugin and its separately installed files.

## How to get to it

Run `./install.sh --help` from the checkout. Use `--lang python` to select Python or
`--lang python,rust` to select both. The default includes all six shipped plugins.

## Driving it

1. Preview the host and language selections with `./install.sh --lang python --dry-run`.
2. Run `./install.sh --lang python` to install into every detected host. To require specific
   hosts, add `--host claude,codex`, for example.
3. Run the host's `plugin list` command and look for `writing-python`. In Codex, check the
   agents directory for the Python implementer and reviewer. In Grok, check the hooks
   directory for `writing-python-gate.json`.
4. Start a fresh session. If Codex reports that its hooks need review, open `/hooks`.
5. To update one plugin, repeat its install command. To remove it from one host, run
   `./install.sh --host codex --lang python --uninstall`, substituting the host you use.

## Gotchas

An edited Codex agent file survives reinstall. The installer reports it and exits 1.
Grok uses the staged hook scripts. Keep the staged files available while the hooks are active.
