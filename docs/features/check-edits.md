---
kind: feature
status: active
last_verified: 2026-12-11
actors: [human, llm]
surfaces: [hook, cli]
---

# See feedback after edits and at turn end

## Sub-features

- `feat.opt-in` (human / cli) — Enable a language's hooks in one trusted project.
- `feat.after-edit` (llm / hook) — Edit an eligible file and observe the language check.
- `feat.stop` (llm / hook) — Finish the turn and observe the advisory check for its edits.

## How to get to it

In a disposable Git project, create `.claude/<plugin>-gate.local` as an empty, untracked file.
For Python, use `.claude/writing-python-gate.local` and a Ruff configuration.
See [the ownership rules](../manual.md#hooks-act-only-on-files-the-language-owns) for the other languages.
Start a session with the host's hooks enabled. Set `WRITING_<LANG>_HOOK_DEBUG=1` to emit a single diagnostic stderr line explaining why a hook ran or stayed silent.

## Driving it

Edit a file with a format or lint issue. Compare its bytes and the reported findings.

| Plugin | Observable result on an eligible edit with the tools available |
| --- | --- |
| Bash and POSIX shell | Read-only static checks for the file's dialect report findings without executing the script. |
| C++ | clang-format can rewrite the file. The hook reports remaining format or clang-tidy findings. |
| Python | Ruff can format the file and sort imports. The hook reports remaining lint findings. |
| Rust | Formatting can change the file. The hook reports format or Clippy findings. |
| TypeScript | ESLint reports findings and leaves the file intact. |
| JavaScript | oxlint reports findings and leaves the file intact. |
| CSS | The fast CSS checker reports findings and leaves the file intact. |
| HTML | The fast markup checker reports findings and leaves the file intact. |

End the turn after the eligible edit. Bash and POSIX shell repeat static checks. Python, TypeScript and JavaScript run the resolved typecheck command. Rust and C++ run the resolved lint command. CSS and HTML run their coarse gate. A failing check produces advisory feedback while the hook exits zero. A second stop with no new edit stays quiet because the touch ledger consumes the session record once. Remove the marker and repeat the edit to observe opt-out.

Host wiring:

- **Claude Code:** runs `hooks/common/post_edit.sh` and the turn-end script directly from `hooks/hooks.json`.
- **Codex:** adapts patch/file events through `codex_post_edit.sh` and `codex_coarse_*.sh` into `systemMessage` warnings.
- **Grok:** runs `grok_post_edit.sh` and `grok_coarse_*.sh` from `~/.grok/hooks/<plugin>-gate.json`.
- **Antigravity:** stages a `hooks.json` PostToolUse handler matching `write_file|edit_file` (5 s timeout) that runs `hooks/common/post_edit.sh` with `<PLUGIN>_HOOK_HOST=agy`.

## Gotchas

- A tracked marker cannot opt in. A quiet hook supplies no gate result.
- Reread files after formatting. Codex presents warnings to the user rather than the model.
- On Grok, inspect the file for formatting changes because the model may receive no after-edit message.
