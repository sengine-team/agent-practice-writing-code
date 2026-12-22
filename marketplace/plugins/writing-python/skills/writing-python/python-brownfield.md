# Python brownfield — gradual adoption (lazy)

Read only when the repo is partial-strict, mixed-annotated, or large and legacy.
Lazy by design. SKILL still owns DONE and config-as-spec; this file is how to
apply them without thrashing a monorepo of pre-existing debt.

## 1. ANN and gradual zones

The plugin baseline does **not** enable ruff `ANN`. Basedpyright (or the
project's type checker) owns annotations. Do not turn on `ANN` project-wide to
"catch up" a legacy tree — you will force `# noqa` and fight the no-suppression
policy.

Prefer **zones**:

- New or owned packages: strict basedpyright (or the project's highest bar).
- Legacy paths: keep a looser mode or path-specific overrides until rewritten.
- Tests: may stay looser when the product surface is the strict zone.

Example shape (project-owned; do not paste into a foreign config without review):

```toml
[tool.basedpyright]
typeCheckingMode = "basic"
# raise the bar only where you own the types
executionEnvironments = [
  { root = "src/owned_pkg", typeCheckingMode = "strict" },
]
```

Ruff per-path ignores are for genuine exceptions, not a plan to silence half the
tree. Widen strict one package or directory at a time; fix what you touch.

## 2. Do not chase whole-tree legacy on Stop

Coarse typecheck (Stop / SubagentStop / pre-accept, when present) should prefer
**touched or workset paths**. It must not force you to clear a dirty monorepo of
pre-existing errors on every turn.

Stop stays silent until the same host touched an existing Python file in the
same repo and session. This one-shot guard applies to Claude, Codex, and Grok,
so Bash-only activity cannot start the type gate.

- DONE remains lint + type + scoped tests on **what you touched**.
- Pre-existing failures outside your workset are backlog, not this turn's gate.
- Whole-tree clean is a deliberate campaign (or CI baseline), not the default
  per-edit job.
- Exact path flags for coarse check live in project deltas when the host needs
  them; the policy is still "no whole-tree thrash by default."
- Prefer the explicit Makefile or justfile type gate when the project provides one. The
  hook runs the resolver's print-mode command and must not invent a second gate.

If the project gate only supports whole-tree typecheck, report failures that
touch your change; do not open a rewrite of unrelated modules to silence the
run unless that is the assigned work.

## 3. known-first-party

Set first-party package names so isort and import grouping stay stable:

```toml
[tool.ruff.lint.isort]
known-first-party = ["your_package", "your_other_pkg"]
```

Record the same names in `.python-conventions.md` under project deltas. Without
`known-first-party`, first-party imports sort as third-party and reviews thrash
on churn. Agents should not invent package names — read the conventions file or
the existing ruff block.

## 4. Hook opt-in is local

Advisory PostToolUse hooks are **off by default**. Enable only with a
gitignored local marker:

```text
.claude/writing-python-gate.local
```

- Create an empty file to enable; do not commit it.
- If the marker is git-tracked, the hook refuses to run (command execution must
  not ride a tracked empty file).
- Each collaborator opts in on their machine. Project CI and DONE still use the
  print-mode gate, not hook silence.

Hooks never satisfy DONE. Silence or could-not-run is unknown, not green.

## 5. Project config wins on partial types

Config-as-spec still holds on brownfield:

- The live `[tool.basedpyright]` / `[tool.ruff]` (or Makefile or justfile gate) defines what
  fails. The plugin's `strict-config.toml` is a baseline for new or binding
  work, not a second oracle forced over a partial tree.
- If the project is `basic` or `recommended`, the gate reports **that** bar.
  Teach and write toward strict habits on new code; do not re-run a foreign
  strict config and call the project broken.
- Partial types and untyped third-party boundaries stay project-owned: narrow
  wrappers and Protocols (see `python-typing-advanced.md`), not scattered
  ignores, and not a plugin override of severity.

When binding or adopting strict, use the printed config diff and move zone by
zone. Do not demand whole-tree strict on the first touch of a legacy package.
