---
kind: architecture
status: built
created: 2026-11-07
last_verified: 2026-12-01
---

# Twenty-eight hook templates render into the language plugins that use them

Hook plumbing that every language plugin needs is written once, in
`marketplace/shared/hooks/`, and rendered into each plugin by `just hooks`. The rendered files are
committed. `just hooks-check` and a test in `scripts/tests/` fail when a committed file's content or
permission bits differ from a fresh render, or when a rendered file is missing. `just check` runs
the same check before it builds.

## Agent Index

- **Kind:** architecture
- **Status:** built
- **Read when:** editing any hook adapter, hook installer, touch ledger or gate-discovery file in a
  writing-* plugin, or adding a language plugin.
- **Search terms:** shared hook layer, render_hooks, just hooks, manifest.toml, templates, drift
  test, touch ledger, gate discovery, rendered file mode, do-not-edit header

## Plugins must each carry their own copy

A plugin cannot read another plugin's files at runtime on Claude, Codex or Grok. Each plugin
installs as a standalone directory, and `scripts/build_marketplace.py` copies each plugin's
`hooks/` tree as it is. So every shipped plugin carries every hook script it runs. Generation keeps
one source in the repository while still shipping a full copy in each plugin.

The copies used to be hand-maintained, and fixes stayed in the plugin where they landed. Two
writing-typescript fixes never reached writing-python and writing-rust: anchoring a deleted path
to its nearest existing directory, and writing the Grok gate JSON structurally so a plugin root
containing a quote stays valid.

## Templates, manifest and generator

- `marketplace/shared/hooks/*.tmpl` holds one template per shared file. Placeholders are
  `@TOKEN@`.
- `marketplace/shared/hooks/manifest.toml` gives each plugin's token values and each template's
  output path per plugin. Output paths differ per plugin because the file names differ, for
  example writing-rust's `coarse_check.sh` against `coarse_typecheck.sh` elsewhere.
- `scripts/render_hooks.py` does plain token replacement, with no templating library and no new
  dependency. `just hooks` runs it. `just hooks-check` runs it with `--check`, which renders in
memory, writes nothing and exits 1 listing each rendered file that is missing or differs in
content or mode. The check compares exact permission bits, so a checkout made under an unusual
umask reports a mode difference until `just hooks` runs.

`marketplace/shared/` is build input. It is not a plugin, is not in `components.toml` and is not
staged into any marketplace.

The generator refuses rather than skips. An unknown plugin in an entry's outputs, an unsafe output
path or plugin key, a token left unsubstituted, a malformed placeholder or a missing template all
raise.

## What each plugin receives

| Template | Rendered into |
| --- | --- |
| `opt_in.sh`, `grok_coarse.sh`, `codex_coarse.sh`, `grok_post_edit.sh`, `codex_post_edit.sh`, `install_grok_hooks.sh` | writing-python, writing-rust, writing-cpp, writing-typescript, writing-bash, writing-posix-shell and writing-js |
| `install_codex_hooks.sh` | those seven plugins, plus writing-css. writing-html ships its own Codex installer. |
| `hook_debug.sh` | the seven shared-hook plugins, mode `0644`. Sourced by the hook scripts; defines `hook_debug`, which prints a reason line only when `<ENV>_HOOK_DEBUG=1` |
| `hook_lib.sh` | the seven shared-hook plugins, mode `0644`. Sourced by the post-edit and end-of-turn bodies and by every Codex and Grok adapter. Holds the repeated steps: reading the edited path, finding the repository, recording and consuming the touch ledger, the opt-in test, running the print-mode lint or typecheck line, and the adapter start-up and temporary files |
| `hook_debug_tests.py` | the original six, mode `0644`, as `tests/test_hooks_debug.py` |
| `touch_ledger.py`, `ledger_files.py`, `ledger_prune.py`, `ledger_records.py`, `ledger_settings.py` | the seven shared-hook plugins, mode `0644` |
| `justfile_recipes.py`, `gate_discovery.py`, `gate_profiles.py`, `gate_runners.py`, `gate_explicit.py`, `gate_notes.py`, `gate_cmake.py`, `gate_runners_config.py`, `gate_runners_python.py`, `gate_cmake_presets.py`, and the `gate_search/` package: `custom.py`, `declared.py`, `evidence.py`, `ladder.py` | the original six, mode `0644` |
| `gate_discover.sh` | writing-python and writing-rust, mode `0644`. Sourced by `resolve_gate.sh`; asks `gate_discovery.py` for the gate |
| `touch_ledger_tests.py`, `gate_discovery_tests.py` | the original six, mode `0644`. The shell plugins render them as `test_*_touch_ledger_shared.py` and `test_gate_discovery_shared.py` beside their own tests |
| `hook_installer_tests.py` | the original six except writing-python, mode `0644`, as `tests/test_hooks_installers.py` |
| `shell_support.py`, `shell_config.py`, `shell_evidence.py`, `shell_values.py`, `shell_gate_common.py`, `shell_gate_cli.py`, `shell_headers.py`, `shell_library.py`, `shell_hooks.py`, `shell_file_predicate.py` | writing-bash and writing-posix-shell, mode `0644` |
| `shell_gate.sh` | writing-bash and writing-posix-shell, as `resolve_gate.sh` |

Hook scripts default to `0755` because hosts run them directly. Python files that an interpreter
reads set `mode = 0o644` in the manifest.

The generator rejects a mode without owner write, group read and other read. Owner write is needed
because the generator writes before it changes the mode. Group and other read allow the files to
be read by other users in a shared checkout.

A mode only governs what `just hooks` writes. Git records the executable bit and nothing else, so a
fresh clone's other bits follow the cloner's umask until `just hooks` runs.

## Tokens carry names and two prose notes

Most tokens are names: plugin name, environment prefix, installer prefix, the extension test, the
coarse body file, the ledger file, the touches directory, the language word, the suffix set and the
owned dialects. Two tokens are prose. `PASSIVITY_NOTE` and `GROK_NOTE` explain what Grok's passive
PostToolUse still does for that plugin. They stay per plugin because the true statement differs: a
formatter that writes still fixes files on disk, while writing-typescript's read-only `eslint`
does not.

## Language work stays in each plugin

`post_edit.sh`, the coarse bodies and the `has_*_config.sh` scripts run different tools against
different config files. They are not templated. The layer shares plumbing, not the checks. In
writing-python, writing-rust and writing-cpp the two bodies source `hook_lib.sh` for the plumbing
and keep only the file test, the config test, the tool call and the advisory text.
writing-typescript's bodies pick the repository and the gate root differently, so they keep their
own plumbing. The shell plugins' bodies wrap a Python hook and do not use the
library.

## Rendered files stay committed

Many plugin tests read hook scripts straight from the source tree as
`PLUGIN_DIR / "hooks" / "common" / ...`. Committing the output keeps those tests working and lets a
reader see a plugin's real hook behaviour without building. Each rendered file carries a
do-not-edit header naming its template. Run `just hooks` to regenerate the committed copies.

This picture answers what to run after changing a template, and where to go back when a check
fails:

![The contributor loop: edit the template or manifest.toml and run just hooks, or edit a plugin's
own files; run just check, whose first step, hooks-check, fails on any rendered file that differs
from its template; then run just test; repeat until both pass, and commit the source change with
the regenerated files.](../diagrams/contributor-loop.svg)

## Touch ledgers share one marker format

All ledgers write a three-field marker that records the touched path, and print it on consume. Only
writing-typescript acts on the path. The others discard the ledger's stdout, so their behaviour
did not change when the format was unified on 2026-08-28.

A marker from the old two-field writer fails closed. The consume step exits non-zero, the hook takes
its `|| exit 0` branch, one advisory check is skipped, and the next record rewrites the marker.

This picture answers when a record exists and what removes it:

![The edit record for one host, project and session. "record" creates it or replaces its token.
"consume" deletes it when the tokens match; with no record it exits 1 and the end-of-turn check
stays silent. Pruning removes records older than 7 days, the oldest records past a cap of 256,
and records with mismatched tokens. Separately, the shell plugins "forget" the record of a deleted
script.](../diagrams/touch-ledger.svg)

The ledger test suites render from `touch_ledger_tests.py.tmpl` with the same cross-plugin
isolation checks in each plugin.

## Adding a language plugin

Add a `[plugins.<name>]` table and the plugin's output paths to `manifest.toml`, then run
`just hooks`. Templates that branch by language need a profile entry too. writing-cpp needed a
per-language profile table in `gate_discovery.py.tmpl` and `gate_discovery_tests.py.tmpl` before
it could be added. The shell plugins added the four `shell_*` templates. writing-js uses the
shared hook plumbing and keeps its own resolver. writing-css and writing-html ship custom hook
bodies. writing-css still receives the shared Codex installer, because the unified installer
runs that script.

## Evidence

- Code: `scripts/render_hooks.py`, `marketplace/shared/hooks/manifest.toml`,
  `marketplace/shared/hooks/*.tmpl`, the `hooks/common/` trees of the writing-* plugins that
  receive rendered copies.
- Verified: 2026-11-30, manifest and generated files checked against this doc.
