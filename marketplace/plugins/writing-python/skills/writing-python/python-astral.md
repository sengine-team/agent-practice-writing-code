# Astral tooling how-to (lazy)

Optional pointer to **how** ruff/uv behave — not a second gate and not a policy source.

## Hard non-goals

- No alternate lint/type policy. Project settings and the writing-python gate win.
- No required install of extra CLIs beyond what the project already uses.
- No always-on skill; open this only when debugging tool usage.

## When to open

- Ruff rule codes, `--fix` safety, config file discovery.
- `uv` / `uvx` / `uv run` differences, pins, isolation.
- Why the hook uses pinned `ruff@PIN` with `UV_NO_CONFIG=1` for per-file work.

## Official docs (prefer these over blog posts)

- Ruff: https://docs.astral.sh/ruff/
- uv: https://docs.astral.sh/uv/

## Relation to this plugin

- **DONE** = project print-mode gate + scoped tests (`SKILL.md` oracle).
- **Hooks** may use a pinned ruff for advisory/style; that pin can differ from CI until
  `resolve_gate.sh --run` / project tools align — silence is still not green.
- For type checkers other than basedpyright, print-mode discovery reads `[tool.mypy]` /
  `[tool.pyright]` / `[tool.ty]` (see `resolve_gate.sh`).
