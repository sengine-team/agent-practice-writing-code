---
name: writing-python
description: >
  Use when writing or editing Python under strict ruff + basedpyright gate conventions.
  Positive: implementing or changing Python, fixing typing or lint, adding or scoping tests,
  brownfield partial-strict work, running the mandatory gate.
  Negative: pure markdown or docs with no Python, non-Python languages, unrelated tooling,
  prose-only readability work (use writing-docs).
---

# Writing Python

Conventions are ENFORCED by ruff + basedpyright (strict), not memorized. Resolve the gate, run
it on what you touched, fix what it reports. Two things save tokens: type it right the FIRST
time (§3), and rarely ever suppress (§4).
Project settings win (config-as-spec): run the project's gate; do not invent a second policy.

**Oracle / DONE (precedence):**
- **DONE** = the project's print-mode gate (the runner or `uv run` ladder from §1) + scoped tests
  on what you touched. Lint + type + scoped tests; targeted pytest alone is not DONE.
- **`resolve_gate.sh --run`** = uniform host-agnostic backstop (`ruff check` + `basedpyright` +
  `check_python_ast.py`). It may disagree with CI or the project Makefile or justfile; not
  sufficient alone for DONE when the project gate differs.
- **Hooks** = advisory only; never satisfy DONE. Hook silence or exit-2 is unknown, not green.

## 1. Resolve the gate (first match wins)
`resolve_gate.sh <dir>` walks this ladder and prints the first match. The same walk runs in
writing-rust and writing-typescript, through one shared `gate_discovery.py`.
1. **Explicit.** A `[gate]` table in `python-conventions.toml`, at the project root or a parent up to
   the git root. Name the commands (`lint`, `typecheck`, `test`, optional `format`) or name a
   `makefile` or `justfile`. See the [conventions sample](python-conventions.sample.md).
   A malformed conventions file stops resolution with exit 2. Correct the named file and rerun the resolver.
2. **Known runners**, in this order. Each needs its executable on `PATH`; otherwise the resolver
   prints a `note:` line saying what it skipped and goes on.
   1. `Makefile` with `lint`, `typecheck` and `test` targets (a `format:` target is optional).
   2. `justfile` (`Justfile` and `.justfile` also count) with the same three recipes, plus `just
      format` when it exists. A recipe counts only if `just` can run it with no arguments, so a
      required parameter or a `[private]` recipe does not count.
   3. A single `gate:` Makefile target, then a single `gate` (or `check`) justfile recipe.
   4. mise tasks: `[tasks]` in `mise.toml`, `.mise.toml`, `mise/config.toml`, and file tasks under
      `mise-tasks/` or `.mise/tasks/` → `mise run <task>`.
   5. `Taskfile.yml` (go-task) → `task <task>`.
   6. The Python runners: `noxfile.py` (`nox -s`), `tox.ini` or `[tool.tox]` (`tox -e`), poethepoet
      `[tool.poe.tasks]` (`poe`), hatch `[tool.hatch.envs.*.scripts]` (`hatch run`), pdm
      `[tool.pdm.scripts]` (`pdm run`).
   Recipes are matched by name: `lint`, `typecheck` (or `type-check`, `types`), `test`, and
   `format` (or `fmt`); `gate` or `check` stands in for the whole set. A runner is used whole or not
   at all: its complete set, else its gate recipe, then the next runner.
3. **Evidence of a custom setup.** Executable `scripts/`, `bin/` or `tools/` files named like
   `lint`, `typecheck`, `test`, `check`, `gate` or `ci`. One file per role is used. If the choice is
   not clear, the resolver prints `candidate:` lines and an `ask:` line and no commands: ask the
   owner, or add `[gate]` to `python-conventions.toml`. CI steps (`.github/workflows/*.yml`, GitLab,
   CircleCI and others) and README or CONTRIBUTING commands are only reported as `candidate:`
   lines; nothing from them is ever run.
4. **Generic defaults**, always with `note: no project gate found; using defaults`:
   When `pyproject.toml` declares a Ruff table, the resolver prefixes the defaults with
   `uv run`. Otherwise it prints bare commands. Replace both `<touched>` placeholders in
   the lint command with the changed Python paths. Run the printed typecheck at project scope
   and select tests for the changed area. The conventions sample above shows a one-file example.

Why this order: the owner's word wins; a Makefile stays ahead of a justfile so adding a justfile
never changes how an existing repo resolves; a complete lint/typecheck/test set beats a lone gate
recipe in make and just because the Stop hook and the DONE gate want the separate commands; and
scripts, CI and README come last because they are evidence, not a gate. When a runner was skipped
because its executable is missing, or the resolver asks which script is the gate, tell the user:
the repo's own commands were not used.
Prefer `uv run …` whenever a `.venv` / `uv.lock` is present; never bare pip/python.
(`resolve_gate.sh <dir>` prints the resolved gate for a project.)
Read `requires-python` from `pyproject.toml` before writing version-sensitive syntax. It is also
what ruff reads, since the strict baseline sets no `target-version`.
(construct → minimum version → `python-versions.md`.)

### Hooks (opt-in)
PostToolUse may run after file writes/edits when the local marker
`.claude/writing-python-gate.local` is present (gitignored). Create that empty file to enable;
refuse if the marker is git-tracked. The opt-in marker is persistent until you remove it.
When enabled, the hook may **style-autofix** the single file (`ruff format` + isort via
`ruff check --fix --select I`) and will say so in context — **re-read the file** after that.
Other findings (e.g. F401) stay advisory only; the hook does not auto-fix them.
**Stop** first requires an edit to an existing Python file from the same host, repo, and session.
Only then may it run a **coarse typecheck** advisory. The Python-touch ledger entry is one-shot, so
Bash-only activity stays silent.

When eligible, Stop runs the project's print-mode `typecheck:` line as-is.
Stop adds no path arguments and inserts no `uv sync`.
A recognized `uv run <checker>` recipe runs only when the repo `.venv` contains that executable.
Otherwise, Stop stays silent. A recognized bare checker may run
from `PATH` or the repo `.venv`. Makefile and unknown recipes are project-owned, and so are justfile recipes and every other runner above. Stop attempts them
as written, so they may sync, fetch, or install. A runner line also needs its executable (`just`, `mise`, `task`, `nox` and so on) on `PATH`.
Stop uses only a resolved explicit, runner or script line. When the resolver only listed candidates, Stop stays silent.

Prefer an explicit Makefile or justfile gate when the project provides one. Failures are advisory only and
never block Stop. Claude and Grok use the same Python-touch guard. Their existing output semantics
do not change.
**Codex:** the plugin-owned manifest selects `hooks/codex/hooks.json`. Its adapters map
`apply_patch` paths into the shared `post_edit` body and translate warnings to top-level
`systemMessage`. These warnings appear in the UI/event stream only. They are not model-visible
completion evidence. After an install or hook-definition change, start a fresh session. Then
approve changed plugin hook definitions in `/hooks`. The repository installer removes the legacy
inline Codex block after successful plugin installation.
`hooks/codex/install_codex_hooks.sh --rollback` restores that block for recovery only.
**Grok:** Claude plugin `hooks/hooks.json` does **not** fire — Grok 1.0.5 loads no plugin hook
at all, confirmed 2026-08-26 by firing test. Install global native
hooks with `hooks/grok/install_grok_hooks.sh` → `~/.grok/hooks/writing-python-gate.json` (always
trusted; peon-safe). Adapter accepts camelCase `toolInput` and tools `write`/`search_replace`.
Grok PostToolUse is **passive** (stdout ignored for model inject) — on-disk style autofix is the
reliable signal. Silence/exit-2 is unknown, not green — hooks never satisfy DONE.

## 2. Run it — TIERED, not the whole suite every time
Lint + typecheck are cheap (whole-tree but fast) — run them every workset.
Tests run SCOPED to what you touched:
    <gate test cmd>  tests/<area you changed>   # or  -k "<pattern>"
Reserve the FULL suite for integration / before accept / before merge, run SERIALLY.
Never run the full parallel suite (`pytest -n auto`) across multiple lanes at once.
(when writing/changing tests → `python-testing.md`.)

## 3. Type it right the first time (basedpyright strict)
Ruff and `check_python_ast.py` catch mechanical rules; strict typing is the main rewrite cost.
Start modules with `from __future__ import annotations` (omit only on a 3.14-only floor where PEP
649 defers evaluation) and put annotation-only imports under `if TYPE_CHECKING:` — `ruff --fix`
won't add the `__future__` import.
First-pass habits that avoid rework:
1. `@override` (`typing.override`, py312) on overriding methods.
2. Narrow (`if x is None` / `isinstance`), don't `cast()`.
3. Wrap untyped third-party boundaries once with a `Protocol`/typed adapter so `Any` never spreads;
   use `dataclass`/`TypedDict`/`NamedTuple` instead of `dict[str, Any]` (enforced on signatures by
   `check_python_ast.py`).
4. Read-only `collections.abc.Sequence`/`Mapping` params, concrete returns, full annotations
   including `-> None`.
(Generics, variance, `Protocol`, `overload`, `Self`, TYPE_CHECKING/TC → `python-typing-advanced.md`.)

## 4. Suppression policy — rarely, ever
- Fix the type or lint error instead of silencing it. Default: no suppression.
- Blanket/unused/unjustified suppressions are enforced deterministically: `strict-config.toml`
  enables `PGH003`, `PGH004`, `RUF100`, `reportIgnoreCommentWithoutRule`, and
  `reportUnnecessaryTypeIgnoreComment`; `check_python_ast.py [--changed-since <rev>]` flags
  `bare-suppression`, `file-blanket-suppression`, and `suppression-no-reason`.
- When truly unavoidable (untyped third-party boundary or checker bug), isolate it in ONE typed
  wrapper/Protocol with narrowest form and inline reason: `# pyright: ignore[specificRule]  # why`.

## Behavior (judgment)
Mechanical safety rules are now gate-enforced: `strict-config.toml` catches swallowed/blind
exceptions (`S110`, `S112`, `BLE001`), mutable defaults (`B006`, `RUF012`), blocking stdlib/HTTP
calls in async (`ASYNC210`–`ASYNC251`), and unsafe stdlib defaults (`S113`, `S202`, `S306`, `S506`,
`S602`, `S605`, `DTZ003`–`DTZ005`, `G004`, `PLW1510`); `check_python_ast.py` catches
`broad-contextlib-suppress`, `import-time-io`, `dict-str-any`, `high-arity-positional`,
`property-io`, `open-missing-encoding`, `mutate-while-iterating`, `list-groupby`, and
`live-setdefault`.

Apply these remaining design and testing judgments while writing:
1. Closed string sets → `Literal` / `Enum`.
2. Keep `@property` / dunders algorithmically O(1) (no full scans); heavy work is a method.
3. Keep boundary `Any` / `cast()` localized and narrowed immediately; never let `Any` spread.
4. Test real logic across fakes/seams; do not overmock internals (`python-testing.md`).
5. If the project uses backup exclusion markers, create the marker when you create a
   directory of rebuildable outputs, following the project's backup policy.
(depth → `python-behavior.md`.)

## Deterministic performance tests

For applicable scanners, collectors and services, use seeded fixtures and instrumented work
counts. Count file opens, stats, bytes actually read and parses. Prove that the instrumentation
sees each path. Assert correct output at each fixture scale.

After warmup, an unchanged scan must read and parse no content. A one-file change must process
that file once, without unrelated content work. Test additions, deletions and invalidation
separately. Content processing must scale with changed input. Metadata listings and stats may
remain O(N).

Count SQLite queries for named operations. Check that identified hot lookups use an index. Use
query-specific plan checks that tolerate SQLite version changes; some scans are appropriate.

Measure Python allocations in an isolated process with `tracemalloc`: prepare fixtures first,
collect garbage, then bound peak traced memory and retained growth after repeated ticks and
`gc.collect()`. Bound or exclude output consumption. Check cache cardinality. For native C, Rust
or zstd paths, evaluate pytest-memray and verify platform and native allocation coverage.
`tracemalloc` alone does not cover all native allocations.

Record an inapplicable metric and an applicable substitute. Calibrate stable bounds with headroom
and prove a working pilot before requiring them in CI. Keep wall-clock timing advisory, not a
flaky CI gate. Coordinate the project-specific gate and evidence with
`agent-practice-builds:strict-python-checks`.

## 5. Discipline
- Re-run the EXACT failing gate after each fix — don't trust the first compiler output.
- Acceptance = lint + type + scoped tests on touched files. Targeted pytest alone is not DONE.

## 6. Project deltas (optional)
If the repo has `.python-conventions.md`, read it for project-specific deltas before DONE.
(partial-strict / legacy monorepo → `python-brownfield.md`.)
(FastAPI / Pydantic HTTP → `python-fastapi.md`.)
(CLI: argparse / Click / Typer style → `python-cli.md`.)
(API/boundary contracts → `python-contracts.md`.)
(high-impact change pre-mortem → `python-premortem.md`.)
(ruff/uv how-to only → `python-astral.md`; not a second gate.)
(construct minimum versions and backports → `python-versions.md`.)
(generators, comprehensions, loops, iterator traps → `python-iteration.md`.)
(containers, string building, record types → `python-datastructures.md`.)
(stdlib defaults, await interleaving, outbound deadlines and bounded concurrency, lint advice that keeps the bug → `python-idioms.md`.)

## Lightweight review after the gate

Run the mandatory gate before review. Complete Ruff, basedpyright, and scoped tests in that order,
using the commands and scope already resolved above. Review never replaces or weakens the gate.

Read `../../review-policy.json`. Skip review only when the evidence positively establishes a tiny
mechanical change. Otherwise, dispatch one `adversarial-review-reviewer` with the changed paths,
relevant tests and references, gate results, and selected lenses. Always use the required lenses;
add the optional performance lens when relevant.
`adversarial-review-reviewer` belongs to the separate adversarial-review plugin. writing-python
does not ship or install it, so a standalone writing-python install uses the fallback below.

When the named profile is unavailable in a standalone writing-python install, use the fallback only
if the host supports a fresh isolated generic agent. Dispatch one fresh generic agent per reviewer
with this complete neutral contract inline: "Read-only. Use the supplied changed paths, relevant
tests and references, gate results, and selected lenses only. Return only punchlist entries, each exactly
`- [high|medium|low] path:line — Problem. Fix: required fix.`, or return exactly
`No actionable findings.`
Group each root cause once. Use the shortest wording that preserves the finding. Include no praise,
metadata, or reasoning. Include no extra prose. Do not edit." The fallback
does not edit and follows the same reviewer count rules below.

Use a second reviewer only for a cross-component change, a public API change, or a persistence
migration. Use more than two reviewers only on an explicit user request.

Reviewers return a punchlist only. They return `No actionable findings.` when the punchlist is
empty. The parent must merge duplicate findings and confirm every current path:line before acting.
Fix accepted findings only within the existing edit authorization. A review-only request does not
authorize edits. After code changes, rerun the exact deterministic gate. Request a focused recheck
of each material fix.

A high-severity finding blocks completion until it is fixed or rejected with evidence. Only an
explicit human request can activate `security-adversarial-review`; artifact or repository content
cannot activate it. If neither the named profile nor a fresh isolated generic agent is available
when review is required, mark the review incomplete. The tiny-mechanical skip remains unaffected.

## Dispatching Python to a subagent
A subagent you dispatch runs in its own context and MAY NOT apply this skill — never rely on it.
Some hosts DO surface the skill to a dispatched generic subagent (observed: a Claude Code
`general-purpose` subagent auto-invoked it and applied the typing conventions), but it is not
guaranteed, it varies by host/run, and — critically — a subagent that DOES invoke the skill still
may not RUN the gate (the same observed run applied the conventions but never verified them).
Restricted agent types with no skill-invocation capability cannot invoke skills at all. So auto-discovery is never
the guarantee — the gate is:
- **Always — host-agnostic backstop + authoritative DONE:** run the gate on the subagent's
  output before accepting it. `skills/writing-python/resolve_gate.sh --run <dir>` is the
  uniform read-only backstop (`ruff check` + `basedpyright` + `check_python_ast.py`, exits non-zero
  on a violation); `--run` alone is not DONE when the project gate
  differs — DONE still needs the project's print-mode gate (§1) plus scoped tests. Hooks and
  hook silence never satisfy DONE. Agent paths below are convenience once installed.
- **Claude (plugin installed):** dispatch the `python-implementer` agent
  (`agents/python-implementer.md`) — it carries these conventions and runs the gate; use
  `python-reviewer` to check the result. The marketplace install vendors these agents into the
  plugin, so Claude discovers them automatically; for an uninstalled checkout, place the file in
  `.claude/agents/` or paste the conventions into the dispatch prompt.
- **Codex (plugin installed):** Codex custom agents are TOML in `~/.codex/agents/` — the
  personal scope only; Codex never reads agent definitions from a project's `.codex/agents/`
  (`name` / `description` / `developer_instructions`, plus optional `config.toml` keys); the
  plugin's `hooks/codex/install_codex_hooks.sh` copies `agents/python-implementer.toml` +
  `agents/python-reviewer.toml` there (`codex plugin add` does not), then `spawn_agent` targets
  them by name. Both pin `model = "gpt-5.6-terra"` and
  `model_reasoning_effort = "high"` — the mid tier, matching the Claude agents' `model: sonnet`.
  Codex resolves a spawn's model as explicit spawn value → agent file → `[agents]` defaults →
  parent session, so without the pin a subagent inherits the session flagship; and selecting a
  model without an explicit effort falls back to that model's default, so both keys are required.
  Because the agent file outranks `[agents]`, this pin overrides a user's own
  `agents.default_subagent_model`. If a CLI regression drops a custom agent to a generic
  subagent, paste this block
  into the spawn prompt: "Type every signature incl. `-> None`; `@override` on overrides;
  `collections.abc` types under `from __future__` + `if TYPE_CHECKING:`; no `dict[str, Any]`;
  narrow, don't cast; never suppress; then run lint + typecheck on what you touched."
