---
name: writing-python
description: >
  Use when writing or editing Python under strict ruff + basedpyright gate conventions.
  Positive: implementing or changing Python, fixing typing or lint, adding or scoping tests,
  brownfield partial-strict work, running the mandatory gate.
  Negative: pure markdown or docs with no Python, non-Python languages, unrelated tooling,
  prose-only readability work (use write-readably / edit-for-readability).
---

# Writing Python

Conventions are enforced by ruff + basedpyright (strict) + `check_python_ast.py`. Project settings win (config-as-spec): resolve the gate, run it on touched code, fix what it reports.

**DONE** = resolved print-mode gate (lint + typecheck) + scoped tests on touched areas; targeted pytest alone is not DONE. `resolve_gate.sh --run <dir>` is the read-only backstop (`ruff check` + `basedpyright` + `check_python_ast.py`; not sufficient alone for DONE when the project gate differs). Hooks (opt-in via gitignored `.claude/writing-python-gate.local`, refused if tracked) are advisory only; silence/exit 2 is unknown, not green, never DONE.

## 1. Resolve the gate

Run `resolve_gate.sh <dir>` first (checks `python-conventions.toml` [see [python-conventions.sample.md](python-conventions.sample.md)], project runners, custom scripts, or `uv run`/bare defaults; malformed config exits 2). Tell the user if a runner was skipped or `candidate:`/`ask:` was emitted.

Prefer `uv run ...` whenever `.venv` or `uv.lock` is present; never bare pip/python. Check `requires-python` in `pyproject.toml` before version-sensitive syntax ([python-versions.md](python-versions.md)). Read `.python-conventions.md` if present. Opt-in hooks (PostToolUse style-autofix and one-shot Stop coarse typecheck): [references/hooks-and-subagents.md](references/hooks-and-subagents.md).

## 2. Run it — tiered

Run whole-tree lint + typecheck every workset; run tests SCOPED (`tests/<area>` or `-k`). Reserve the full suite for integration / before merge, run SERIALLY (never parallel `pytest -n auto` across multiple lanes). Re-run the exact failing gate after each fix. For deterministic performance tests on scanners/collectors/services, use `performance-budgets` (`agent-practice-perf`).

## 3. Type it right the first time (basedpyright strict)

Start modules with `from __future__ import annotations` (omit only on a 3.14-only floor) and put annotation-only imports under `if TYPE_CHECKING:`:

1. `@override` (`typing.override`, py312) on overriding methods.
2. Narrow (`if x is None` / `isinstance`), do not `cast()`.
3. Wrap untyped third-party boundaries once with a `Protocol`/typed adapter; use `dataclass`/`TypedDict`/`NamedTuple` instead of `dict[str, Any]` (`check_python_ast.py` enforces on signatures).
4. Read-only `collections.abc.Sequence`/`Mapping` params, concrete returns, full annotations including `-> None`.

## 4. Suppression policy — rarely, ever — and judgment

Fix errors instead of silencing them. `strict-config.toml` (`PGH003`, `PGH004`, `RUF100`, ignore-comment rules) and `check_python_ast.py` enforce against bare, blanket, or unreasoned suppressions. When unavoidable (untyped boundary or checker bug), isolate in one typed wrapper with narrowest form and reason: `# pyright: ignore[specificRule]  # why`.

Mechanical safety rules (`S110`, `S112`, `BLE001`, `B006`, `ASYNC210`–`ASYNC251`, `check_python_ast.py`) are gate-enforced. Apply five judgment habits:

1. Closed string sets -> `Literal` / `Enum`.
2. Keep `@property` and dunders O(1); heavy work is a method.
3. Keep boundary `Any` / `cast()` localized and narrowed immediately.
4. Test real logic across fakes/seams; do not overmock internals ([python-testing.md](python-testing.md)).
5. Follow the project's backup-exclusion marker policy for rebuildable output directories.

## Load only the needed reference

- Hooks, Stop command ownership, subagent setup: [references/hooks-and-subagents.md](references/hooks-and-subagents.md)
- Advanced typing: [python-typing-advanced.md](python-typing-advanced.md) | Behavior: [python-behavior.md](python-behavior.md) | Testing: [python-testing.md](python-testing.md)
- Brownfield: [python-brownfield.md](python-brownfield.md) | FastAPI: [python-fastapi.md](python-fastapi.md) | CLI: [python-cli.md](python-cli.md)
- Contracts: [python-contracts.md](python-contracts.md) | Pre-mortem: [python-premortem.md](python-premortem.md) | Ruff/uv how-to: [python-astral.md](python-astral.md)
- Versions: [python-versions.md](python-versions.md) | Iteration: [python-iteration.md](python-iteration.md) | Data structures: [python-datastructures.md](python-datastructures.md) | Idioms: [python-idioms.md](python-idioms.md)

## Review and subagent dispatch

After the mandatory gate (Ruff, basedpyright, scoped tests), read [../../review-policy.json](../../review-policy.json). Skip review only for a positively established tiny mechanical change; otherwise review via `local-code-review` or `python-reviewer` (1 reviewer default, max 2 unasked). High-severity findings block completion; re-run the exact gate after fixes.

Never rely on subagent auto-discovery: always run the resolved gate + scoped tests (and `resolve_gate.sh --run <dir>`) on `python-implementer` output. Host setup (Claude and Codex `~/.codex/agents/` personal scope only): [references/hooks-and-subagents.md](references/hooks-and-subagents.md).
