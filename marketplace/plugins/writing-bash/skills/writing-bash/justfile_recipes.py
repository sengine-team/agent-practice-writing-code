# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/justfile_recipes.py.tmpl
# Regenerate with: just hooks
"""List the recipes a justfile defines that `just <recipe>` can run with no arguments.

usage: justfile_recipes.py <justfile>

stdout, two lines:
    engine: just|parser
    usable: <space-separated recipe names, sorted; may be empty>

Exit 0 on success. Exit 2, with a reason on stderr, when `just` is installed but
rejects the file. Exit 3 when the file cannot be read.

`just` is the authority. When it is on PATH this asks it for `--dump
--dump-format json`, which parses the file without running any recipe, backtick
or assignment. When `just` is not installed no recipe could run anyway, so a
small line-based parser answers instead. It exists to name what the justfile
defines in a diagnostic, not to decide what runs.

A recipe is usable when it is not private and every parameter has a default or
is variadic with `*`. A required parameter, or a `+` variadic, makes a bare
`just <recipe>` fail.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

_TIMEOUT_SECONDS = 15
_STRING = re.compile(
    r"'''.*?'''|\"\"\".*?\"\"\"|```.*?```|'[^']*'|\"(?:\\.|[^\"\\])*\"|`[^`]*`",
    re.DOTALL,
)
_TRIPLE_OPEN = re.compile(r"'''|\"\"\"|```")
_ATTRIBUTE_GROUP = re.compile(r"^\s*\[[^\]]*\]\s*")
_HEADER = re.compile(r"^@?(?P<name>[A-Za-z_][A-Za-z0-9_-]*)(?P<rest>[^:]*?):(?!=)")
_PARAMETER = re.compile(
    r"(?P<kind>[*+]?)\$?(?P<name>[A-Za-z_][A-Za-z0-9_-]*)"
    r"\s*(?P<default>=\s*(?:\([^)]*\)|\S+))?"
)


def _usable_from_json(text: str) -> set[str]:
    """Names of recipes in `just --dump --dump-format json` that run bare."""
    data = json.loads(text)
    recipes = data.get("recipes", {})
    usable: set[str] = set()
    for name, recipe in recipes.items():
        if recipe.get("private") or name.startswith("_"):
            continue
        required = any(
            parameter.get("kind") == "plus"
            or (
                parameter.get("kind") == "singular" and parameter.get("default") is None
            )
            for parameter in recipe.get("parameters", [])
        )
        if not required:
            usable.add(name)
    return usable


def _blank_strings(line: str) -> str:
    return _STRING.sub("''", line)


def _usable_from_text(text: str) -> set[str]:
    """Best-effort recipe names from justfile source, for use without `just`."""
    usable: set[str] = set()
    lines = text.splitlines()
    open_triple = ""
    private_next = False
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if open_triple:
            if open_triple in line:
                open_triple = ""
            continue
        if not line or line[0] in " \t#":
            continue
        while line.rstrip().endswith("\\") and index < len(lines):
            line = line.rstrip()[:-1] + " " + lines[index].strip()
            index += 1
        code = _blank_strings(line)
        # An unterminated triple quote starts a multi-line string.
        opener = _TRIPLE_OPEN.search(line)
        if opener is not None and line.count(opener.group()) % 2 == 1:
            open_triple = opener.group()
            continue
        private_here = private_next
        stripped = code
        while True:
            group = _ATTRIBUTE_GROUP.match(stripped)
            if group is None:
                break
            if re.search(r"\bprivate\b", group.group()):
                private_here = True
            stripped = stripped[group.end() :]
        if not stripped.strip():
            # An attribute line on its own applies to the recipe that follows.
            private_next = private_here
            continue
        private_next = False
        header = _HEADER.match(stripped.lstrip())
        if header is None:
            continue
        name = header.group("name")
        if private_here or name.startswith("_"):
            continue
        required = False
        for parameter in _PARAMETER.finditer(header.group("rest")):
            kind = parameter.group("kind")
            if kind == "+" or (kind == "" and parameter.group("default") is None):
                required = True
        if not required:
            usable.add(name)
    return usable


class JustRejected(Exception):
    """`just` is installed but could not read the justfile."""


def usable_recipes(
    path: Path, source: str, *, allow_execution: bool = True
) -> tuple[str, set[str]]:
    """Return (engine, usable recipe names); raise JustRejected when `just` fails."""
    just = shutil.which("just")
    if just is None or not allow_execution:
        return "parser", _usable_from_text(source)
    try:
        done = subprocess.run(
            [just, "--justfile", str(path), "--dump", "--dump-format", "json"],
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_SECONDS,
            check=False,
        )
        if done.returncode != 0:
            reason = (done.stderr.strip().splitlines() or ["just failed"])[0]
            raise JustRejected(f"just rejected {path.name}: {reason}")
        return "just", _usable_from_json(done.stdout)
    except (
        OSError,
        subprocess.TimeoutExpired,
        ValueError,
        AttributeError,
    ) as error:
        raise JustRejected(f"just could not read {path.name}: {error}") from error


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: justfile_recipes.py <justfile>", file=sys.stderr)
        return 3
    path = Path(argv[1])
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        print(f"cannot read {path}: {error}", file=sys.stderr)
        return 3
    try:
        engine, usable = usable_recipes(path, source)
    except JustRejected as error:
        print(str(error), file=sys.stderr)
        return 2
    print(f"engine: {engine}")
    print(f"usable: {' '.join(sorted(usable))}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
