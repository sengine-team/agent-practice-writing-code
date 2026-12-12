---
name: verify-app
description: Verify local plugin installation, skill selection, role handoff, cross-language contracts and hook behavior for Agent Practice Writing Code.
---

# Verify the writing plugins

Start at [the feature index](../../../docs/features/README.md). Choose the IDs you need to verify. Run these commands in Bash from the repository root.

## Doctor

Check the local tools and confirm the docs index passes strict validation.

```bash
for tool in git just mise uv python3 agent-practice-docs agent-practice-sprawl; do
  command -v "$tool" || { echo "Missing tool: $tool" >&2; exit 1; }
done
python3 --version
agent-practice-docs check --repo . --strict
```

The marketplace build and `./install.sh` require Python 3.12 or newer. For live host registration checks, locate the native `claude`, `codex`, `grok` or `agy` CLI rather than an account wrapper that ignores scratch config directories.

## Launch

```bash
repo=$PWD
proof=$(mktemp -d)
work=$(mktemp -d)
mkdir -p "$work"/{claude,codex,grok,stage,project}
git init -q "$work/project"
just build >"$proof/build.log" 2>&1
```

Use separate configuration directories for every host command, including list and removal. Set the variables only for the subprocess.

```bash
cc() { env CLAUDE_CONFIG_DIR="$work/claude" CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 claude "$@"; }
cx() { env CODEX_HOME="$work/codex" codex "$@"; }
```

## Drive

- For `feat.install`, `feat.activate` and `feat.refresh`:
  - Stage local marketplaces into a disposable `XDG_DATA_HOME` with `XDG_DATA_HOME="$work/stage" ./install.sh --host none` and verify `claude-local`, `codex-local` and `agy-local` symlinks and build markers.
  - Preview the four-host plan without mutating disk via `XDG_DATA_HOME="$work/stage-dry" ./install.sh --host claude,codex,grok,agy --lang python --dry-run` (note: requires all four CLIs on `PATH`; otherwise test the detected subset with `--host auto` and cover all four hosts via the fake-CLI suite below).
  - Run the modular installer suites from the checkout: `just pytest scripts/tests/test_install_cli.py scripts/tests/test_install_hosts.py scripts/tests/test_install_stage.py -v`.
  - When testing native CLIs directly, substitute `cc` and `cx` for the README's manual commands using `$repo/dist`, run Codex installers with `env CODEX_HOME="$work/codex" bash`, and run Grok installers with `env GROK_HOME="$work/grok" bash`.
- For `feat.resolve`, write the `justfile` fixture below, run the built Python resolver, and compare its printed commands with [Choose project checks](../../../docs/features/choose-project-checks.md).
- For `feat.contracts`, run the executable outbound-deadline and concurrency-limit tests in Python (`just pytest marketplace/plugins/writing-python/tests/test_client_contract.py -v`) and the Rust/TypeScript async reference suites.
- For `feat.invoke`, `feat.react`, `feat.state`, `feat.delegate` and `feat.review`, use the prompts and expected results on the linked feature pages. A live model turn calls an external LLM service; record it as `Unrun (external side-effect)` when not running live turns.
- For `feat.opt-in`, `feat.after-edit` and `feat.stop`, drive the shipped hook programs across all nine plugins with the disposable event fixtures below.

```bash
XDG_DATA_HOME="$work/stage" ./install.sh --host none >"$proof/stage.log" 2>&1
for host in claude codex agy; do
  test -L "$work/stage/agent-practices/agent-practice-writing-code/${host}-local"
done

printf 'lint:\n\ttrue\ntypecheck:\n\ttrue\ntest:\n\ttrue\n' > "$work/project/justfile"
bash "$repo/dist/claude-local/plugins/writing-python/skills/writing-python/resolve_gate.sh" \
  "$work/project" >"$proof/resolver.log"

just pytest scripts/tests/test_install_cli.py scripts/tests/test_install_hosts.py scripts/tests/test_install_stage.py -v \
  >"$proof/installer-tests.log" 2>&1
just pytest marketplace/plugins/writing-python/tests/test_client_contract.py -v \
  >"$proof/python-contracts.log" 2>&1

for suite in marketplace/plugins/writing-*/tests; do
  plugin=${suite%/tests}
  just pytest "$suite" -k 'hooks_opt_in or hooks_post_edit or hooks_coarse or hooks_adapters or hooks_codex_adapter or hooks_codex_installer or hooks_grok_adapter or hooks_claude' -v \
    >"$proof/${plugin##*/}.log" 2>&1 || { cat "$proof/${plugin##*/}.log"; exit 1; }
done
```

## Evidence

Record each feature ID, host, input, observed output and log path. Mark a matching observation Pass, a mismatch Fail, and a missing observation Unrun with the reason. Check each pytest summary for failures and skips. Record host UI approval (`/hooks`) and live agent handoffs separately from fixture results.

## Cleanup

Return to the repository. Remove only the scratch tree allocated above. Keep the evidence directory for the caller.

```bash
cd "$repo"
rm -rf -- "${work:?}"
ls "$proof"
```

## Helpers

Use `just pytest` for the pinned test tools and private fixtures. Use `just check` for formatting, lint, strict types, hook drift, marketplace build/validation, docs and enforce-mode Sprawl. Use `just ci` for `just check` plus all nine language suites and build script tests.

## Feature-to-Source Map

| Feature | Source paths relative to the repository root |
| --- | --- |
| [Install plugins](../../../docs/features/install-plugins.md) | `install.sh`, `scripts/install.py`, `scripts/install_hosts.py`, `scripts/install_host_cli.py`, `scripts/build_marketplace.py`, `marketplace/plugins/*/.claude-plugin/`, `marketplace/plugins/*/.codex-plugin/`, `marketplace/shared/hooks/` |
| [Choose project checks](../../../docs/features/choose-project-checks.md) | `marketplace/plugins/*/skills/`, `marketplace/shared/hooks/`, `marketplace/plugins/writing-python/tests/test_client_contract.py`, `marketplace/plugins/writing-typescript/tests/proofs/` |
| [Hand off a change](../../../docs/features/hand-off-a-change.md) | `marketplace/plugins/*/agents/`, `marketplace/plugins/*/skills/`, `marketplace/plugins/*/review-policy.json`, `scripts/build_marketplace.py` |
| [Check edits](../../../docs/features/check-edits.md) | `marketplace/plugins/*/hooks/`, `marketplace/shared/hooks/`, `marketplace/plugins/*/skills/`, `scripts/build_marketplace.py` |
