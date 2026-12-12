---
kind: feature
status: active
last_verified: 2026-12-12
actors: [human]
surfaces: [cli, tui]
---

# Install and activate a language plugin

## Sub-features

- `feat.install` (human / cli) — Stage local marketplaces and register selected language plugins in Claude Code, Codex, Grok or Antigravity via `./install.sh`.
- `feat.activate` (human / cli, tui) — Make roles and hooks available in a new session across hosts.
- `feat.refresh` (human / cli) — Update or remove a plugin and its separately installed host files without breaking active sessions.

## How to get to it

Run `./install.sh --help` from the checkout or from another working directory (or run `just install --help` from the checkout).
Select languages with `--lang python` or `--lang python,rust` (`all` is the default and selects all nine shipped plugins: `python`, `rust`, `typescript`, `cpp`, `bash`, `posix-shell`, `js`, `css`, `html`).
Select hosts with `--host auto` (default: every supported CLI found on `PATH`), `--host all` (require all four), `--host none` (stage local marketplaces only), or a comma-separated list from `claude`, `codex`, `grok`, `agy`.

## Driving it

1. Preview the host and language plan without modifying disk or calling host CLIs:
   `./install.sh --host claude,codex,grok,agy --lang python --dry-run`
2. Stage only the local marketplaces (`claude-local`, `codex-local`, `agy-local`) into a disposable `XDG_DATA_HOME`:
   `XDG_DATA_HOME=/tmp/stage ./install.sh --host none`
3. Install into every detected host with `./install.sh --lang python`, or require specific hosts with `--host claude,codex`.
   The installer writes immutable builds under `${XDG_DATA_HOME:-$HOME/.local/share}/agent-practices/agent-practice-writing-code/releases/` and atomically flips `<host>-local` symlinks so running sessions keep valid hook paths.
4. Confirm registration on each host:
   - **Claude Code:** `claude plugin list` shows `writing-python@agent-practice-writing-code-local`. If the marketplace previously pointed at another path, the installer replaces it and re-registers already-installed plugins from this marketplace.
   - **Codex:** `codex plugin list` shows `writing-python@agent-practice-writing-code-local`, `~/.codex/agents/` holds `python-implementer.toml` and `python-reviewer.toml`, and `agent-ops trust-codex-hooks` runs when available.
   - **Grok:** the installer first publishes an adapted copy under `releases/` and retargets the `grok-local/plugins/<plugin>` symlink, then removes duplicate `repo_key` entries before `grok plugin install <staged> --trust`. A leftover copied plugin directory is moved into `releases/` before that retarget. The staged Grok copy omits Codex `agents/*.toml` files and drops non-Grok `model:` front matter so subagents inherit the session Grok model. `~/.grok/hooks/writing-python-gate.json` is written from that copy, and a failed restage leaves the previous release in place.
   - **Antigravity:** `agy plugin validate <staged> --strict` runs before `agy plugin install <staged>`. Staged skills above Antigravity's 24 KiB loader limit are trimmed with full guidance preserved in `antigravity-skill-reference.md`.
5. Start a fresh session. If Codex reports that hooks need review, open `/hooks`.
6. Repeat the install command to update, or append `--uninstall` (for example `./install.sh --host codex --lang python --uninstall`) to remove the registration, unchanged Codex agent files, or managed Grok hook files. Uninstall works even if the staged marketplace folder was already deleted.

## Gotchas

- `--lang qml` fails with exit 1 before staging or calling any host because this release does not ship `writing-qml`.
- An edited Codex agent file survives both reinstall and uninstall; reinstall reports it and exits 1.
- A failed Codex marketplace registration stops before `codex plugin add`, and a failed Antigravity strict validation stops before `agy plugin install`.
- Grok executes the staged hook scripts via `~/.grok/hooks/<plugin>-gate.json`; keep the staged release tree available while hooks are active.
