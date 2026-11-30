# Python CLI — craft (lazy)

Read only when the work is a CLI (argparse, Click, Typer, or a thin `__main__` entry)
under writing-python. Lazy by design. SKILL still owns DONE, the gate, and no-suppression.
This file is how to type and structure CLI code without inventing a second product.

## Hard non-goals

This ref is **craft only**. It does **not**:

- ship a full app framework product (no plugin bus, no multi-command app shell, no
  “CLI platform” on top of Click/Typer/argparse)
- act as a packaging product guide (no wheel/PyPI/entry-points tutorial, no installer
  product, no distribution lifecycle as skill body)

Use the project’s existing package layout and entry points. Wire craft into that shape.
Do not invent packaging or a framework “while we are here.”

## 1. Exit codes

Return a process exit code the shell and CI can trust. Zero means success. Non-zero means
failure the caller should notice.

- Prefer `raise SystemExit(code)` or `return code` from `main` that `sys.exit` consumes.
- Map known failures to stable codes the project already uses (often `1` for user/ops
  error, `2` for usage when the library does not set it).
- Do not swallow errors and still exit 0. That breaks scripts and the gate’s trust.

```python
from __future__ import annotations

import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print("usage: tool <path>", file=sys.stderr)
        return 2
    path = Path(args[0])
    if not path.is_file():
        print(f"missing file: {path}", file=sys.stderr)
        return 1
    print(path.read_text(encoding="utf-8"), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

Keep `main` testable: take `argv` (and later streams) as parameters; only the
`if __name__ == "__main__"` block touches real process exit.

## 2. Typing argparse, Click, and Typer

Type every public entry and handler the same way as library code: full annotations,
including `-> None` or `-> int`. Prefer `from __future__ import annotations`.

**argparse:** build the parser in a function; annotate `main` / handlers; avoid untyped
`Namespace` bags when you can pass typed fields or a small dataclass/TypedDict at the
edge.

```python
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Options:
    path: Path
    verbose: bool


def parse_args(argv: list[str] | None = None) -> Options:
    parser = argparse.ArgumentParser(prog="tool")
    parser.add_argument("path", type=Path)
    parser.add_argument("-v", "--verbose", action="store_true")
    ns = parser.parse_args(argv)
    return Options(path=ns.path, verbose=ns.verbose)


def main(argv: list[str] | None = None) -> int:
    opts = parse_args(argv)
    if opts.verbose:
        print(f"reading {opts.path}", file=sys.stderr)
    print(opts.path.read_text(encoding="utf-8"), end="")
    return 0
```

**Click / Typer:** annotate command parameters and return `None` (or an int only if the
project’s pattern is exit-code returns). Prefer explicit types over bare defaults.

```python
from __future__ import annotations

from pathlib import Path

import click


@click.command()
@click.argument("path", type=click.Path(exists=True, path_type=Path))
@click.option("--verbose/--quiet", default=False)
def main(path: Path, verbose: bool) -> None:
    if verbose:
        click.echo(f"reading {path}", err=True)
    click.echo(path.read_text(encoding="utf-8"), nl=False)
```

Stay inside the library the project already chose. Do not add Typer on a Click codebase
or rewrite argparse “for style” without an explicit task.

## 3. No import-time I/O

Same rule as SKILL **Behavior**: module import stays pure. No open files, no network, no
env reads that can fail mid-import, no building a live client at module top level.

Wire config and resources inside `main`, a factory, or the command body after parse.

Bad:
```python
# runs on import — breaks tests, importlib, and parallel collection
CONFIG = Path("/etc/tool/config.toml").read_text()
```

Good:
```python
from __future__ import annotations

from pathlib import Path


def load_config(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def main() -> int:
    text = load_config(Path("config.toml"))
    print(text, end="")
    return 0
```

Decorators that only register commands (Click/`@app.command`) are fine at import time.
Work that touches disk, network, or process state is not.

## 4. stdout vs logging

- **stdout:** primary program output the user or a pipe will consume (the “product” of the
  CLI). Keep it clean for scripting.
- **stderr:** usage, progress, human diagnostics when not using a logger.
- **logging:** structured or level-filtered diagnostics for operators; configure in `main`
  (or an explicit setup helper), not at import time.

Do not mix log lines into stdout if the CLI’s contract is machine-readable output. Prefer
`logging` to `print` for diagnostics once the project already uses logging.

```python
from __future__ import annotations

import logging
import sys

_log = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        _log.error("missing operand")
        return 2
    # product on stdout
    print(args[0])
    return 0
```

## 5. Click / Typer and B008

Ruff **B008** flags function calls in argument defaults. That is right for mutable
factories. Click and Typer put `click.option` / `typer.Option` style markers in defaults
or decorators; when B008 fires on those call sites, fix **project config** once, not with
scattered `# noqa: B008`.

Config lives in the project (see `python-conventions.sample.md`):

```toml
[tool.ruff.lint.flake8-bugbear]
extend-immutable-calls = [
  "click.argument",
  "click.option",
  "typer.Argument",
  "typer.Option",
]
```

Only list the callables this repo actually uses. Prefer `Annotated` / decorator style the
project already follows so parameter defaults stay clean under basedpyright strict.

## 6. Testing CLIs (light)

- Call `main(argv=[...])` (or Click’s `CliRunner`) in unit tests; assert return codes and
  captured stdout/stderr.
- Do not subprocess the whole package for every flag unless you are testing the installed
  entry point.
- Keep fixtures free of import-time side effects from the CLI module.

Depth for fixtures and scope lives in `python-testing.md`. DONE is still the project gate
plus scoped tests on what you touched.

## 7. Do not invent frameworks

Stay inside argparse / Click / Typer and the project’s existing package:

- no new mini-framework, plugin host, or command bus on top of the CLI library
- no packaging or installer product introduced as part of a flag or subcommand edit
- no second logging or config stack beside what the project already runs

If the project lacks a pattern, add the smallest typed `main` that passes the gate. Defer
architecture and packaging to an explicit design task.
