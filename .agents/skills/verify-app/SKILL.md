---
name: verify-app
description: Verify local plugin installation, skill selection, role handoff and hook behavior for Agent Practice Writing Code.
---

# Verify the writing plugins

Start at [the feature index](../../../docs/features/README.md). Choose the IDs you need to verify. Run these commands in Bash from the repository root.

## Doctor

Check the local tools and confirm the docs CLI accepts feature pages.

```bash
for tool in git just mise uv python3 agent-practice-docs; do
  command -v "$tool" || { echo "Missing tool: $tool" >&2; exit 1; }
done
python3 --version
agent-practice-docs new feature smoke --status draft --dry-run
```

The marketplace build needs Python 3.12 or newer. For installation checks, locate the native Claude or Codex CLI. An account wrapper may select the user's existing profile even when you supply a scratch configuration. Use the native executable for this check.

## Launch

```bash
repo=$PWD
proof=$(mktemp -d)
work=$(mktemp -d)
mkdir -p "$work"/{claude,codex,grok,project}
git init -q "$work/project"
just build >"$proof/build.log" 2>&1
```

Use separate configuration directories for every host command, including list and removal. Set the variables only for the subprocess. These examples assume the executable on PATH is the native CLI.

```bash
cc() { env CLAUDE_CONFIG_DIR="$work/claude" CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 claude "$@"; }
cx() { env CODEX_HOME="$work/codex" codex "$@"; }
cd "$work/project"
```

## Drive

- For `feat.install`, run the README's manual marketplace install commands, substituting `cc` and `cx` for the hosts and `$repo/dist` for the marketplaces. Run `just pytest scripts/tests/test_install.py` from the checkout to check the unified installer in disposable homes. Save both plugin lists. For `feat.activate`, run each Codex installer with `env CODEX_HOME="$work/codex" bash` and the Grok installer with `env GROK_HOME="$work/grok" bash`. Inspect the scratch agents and hooks directories. For `feat.refresh`, use only these scratch installations.
- For `feat.resolve`, write the fixture below. Run the built Python resolver. Compare its printed commands with the feature page.
- For `feat.invoke`, `feat.react`, `feat.state`, `feat.delegate` and `feat.review`, use the prompts and expected results on the linked pages. A live model turn may call a paid API. In that case record it as unrun. Inspecting role files or testing skill text proves packaging only.
- For `feat.opt-in`, `feat.after-edit` and `feat.stop`, drive the shipped hook programs with the existing disposable event fixtures. From the repository root, run the loop below. The fixtures supply paths, session IDs and controlled checker results. Record which host adapter and language ran. A fixture pass covers the subprocess contract.

```bash
printf 'lint:\n\ttrue\ntypecheck:\n\ttrue\ntest:\n\ttrue\n' > "$work/project/justfile"
bash "$repo/dist/claude-local/plugins/writing-python/skills/writing-python/resolve_gate.sh" \
  "$work/project" >"$proof/resolver.log"
cd "$repo"
for suite in marketplace/plugins/writing-*/tests; do
  plugin=${suite%/tests}
  just pytest "$suite" -k 'hooks_opt_in or hooks_post_edit or hooks_coarse or hooks_adapters or hooks_codex_adapter or hooks_grok_adapter or hooks_claude' -v \
    >"$proof/${plugin##*/}.log" 2>&1 || { cat "$proof/${plugin##*/}.log"; exit 1; }
done
```

## Evidence

Record each feature ID, host, input, observed output, and log path. Mark a matching observation Pass, a mismatch Fail, and a missing observation Unrun with the reason. Check each pytest summary for failures and skips. The first failing suite prints its log and stops the loop. Record host UI approval and actual agent handoffs separately from fixture results.

## Cleanup

Return to the repository. Remove only the scratch tree allocated above. Keep the evidence directory for the caller.

```bash
cd "$repo"
rm -rf -- "${work:?}"
ls "$proof"
```

## Helpers

Use `just pytest` for the pinned test tools and private fixtures. Use `just ci` for all six language suites, marketplace validation and repository checks.

## Feature-to-Source Map

| Feature | Source paths relative to the repository root |
| --- | --- |
| [Install plugins](../../../docs/features/install-plugins.md) | `install.sh`, `scripts/install.py`, `scripts/install_hosts.py`, `scripts/build_marketplace.py`, `marketplace/plugins/*/.claude-plugin/`, `marketplace/plugins/*/.codex-plugin/`, `marketplace/shared/hooks/` |
| [Choose project checks](../../../docs/features/choose-project-checks.md) | `marketplace/plugins/*/skills/`, `marketplace/shared/hooks/` |
| [Hand off a change](../../../docs/features/hand-off-a-change.md) | `marketplace/plugins/*/agents/`, `marketplace/plugins/*/skills/`, `marketplace/plugins/*/review-policy.json` |
| [Check edits](../../../docs/features/check-edits.md) | `marketplace/plugins/*/hooks/`, `marketplace/shared/hooks/`, `marketplace/plugins/*/skills/` |
