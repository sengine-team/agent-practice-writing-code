"""Render the shared hook templates into each plugin.

Templates live in marketplace/shared/hooks/ and carry @TOKEN@ placeholders.
manifest.toml supplies each plugin's token values and output paths. Every
manifest-declared entry must render: an unknown plugin named in an entry's
outputs, an unsafe output path or plugin key, an undefined token left in a
template, or a manifest entry whose template file is missing all raise
rather than being skipped or warned about.

An entry may set `mode` to override the executable default, for a rendered
file that is read by an interpreter rather than run. The mode governs what
`just hooks` writes, and is applied explicitly rather than left to the umask.
It does not govern a checkout: git records the executable bit and nothing
else, so a fresh clone's other permission bits come from the cloner's umask
until `just hooks` runs.

See docs/architecture/shared-hook-layer.md.
"""

from __future__ import annotations

import argparse
import os
import re
import stat
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Sequence

_TOKEN = re.compile(r"@([A-Z_]+)@")
_SKIP_DIRS = frozenset(
    {"__pycache__", "node_modules", ".venv", "target", ".git", ".pytest_cache"}
)
_MALFORMED_TOKEN = re.compile(r"@[A-Za-z][A-Za-z_]*@")

# Hook scripts are invoked directly, so executable is the default.
DEFAULT_MODE = 0o755
# Nothing rendered here may carry setuid, setgid or sticky bits.
_MAX_MODE = 0o777
# Owner write, group read, other read. Owner write because `render` writes the
# file before it chmods it, so a mode without it renders once and then fails
# with PermissionError on every later `just hooks`. Group and other read
# because another uid shares this tree; see CLAUDE.md, "Writing files other
# uids must read".
_REQUIRED_BITS = 0o244

HEADER = (
    "# GENERATED FILE. Do not edit.\n"
    "# Rendered from marketplace/shared/hooks/{template}\n"
    "# Regenerate with: just hooks\n"
)


class UnknownToken(ValueError):
    """A template referenced a token, or an entry named a plugin, the manifest lacks."""


class MissingTemplate(FileNotFoundError):
    """A manifest entry names a template with no file under marketplace/shared/hooks/."""


def _as_str(value: object) -> str:
    assert isinstance(value, str)
    return value


def _as_dict(value: object) -> dict[str, object]:
    # isinstance can only confirm `dict`, never its erased type parameters;
    # the cast is the boundary that recovers them for the one call site that
    # already verified the runtime shape.
    assert isinstance(value, dict)
    return cast("dict[str, object]", value)


def _as_mode(value: object, template: str) -> int:
    """Validate a manifest `mode` as permission bits the generator can re-render.

    Rejects a bool (an int subclass TOML never intends here), a non-integer,
    anything negative or above 0o777, and any mode missing owner write, group
    read or other read. Dropping owner write is the subtle one: the file would
    render once and then break `just hooks` for good.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{template}: mode must be an integer, got {value!r}")
    if not 0 <= value <= _MAX_MODE:
        raise ValueError(
            f"{template}: mode must be permission bits within "
            f"0o0-{_MAX_MODE:#o}, got {value:#o}"
        )
    missing = _REQUIRED_BITS & ~value
    if missing:
        raise ValueError(
            f"{template}: mode must keep owner write and group and other read "
            f"({_REQUIRED_BITS:#o}); {value:#o} is missing {missing:#o}"
        )
    return value


def _as_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return cast("list[object]", value)


def _load_manifest(root: Path) -> dict[str, object]:
    with (root / "marketplace" / "shared" / "hooks" / "manifest.toml").open("rb") as fh:
        return tomllib.load(fh)


def _substitute(text: str, tokens: dict[str, str], template: str) -> str:
    def swap(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in tokens:
            raise UnknownToken(f"{template} references undefined token {name}")
        return tokens[name]

    substituted = _TOKEN.sub(swap, text)
    malformed = _MALFORMED_TOKEN.search(substituted)
    if malformed is not None:
        raise UnknownToken(
            f"{template} left a malformed placeholder unsubstituted: {malformed.group()}"
        )
    return substituted


def _insert_header(body: str, template: str) -> str:
    header = HEADER.format(template=template)
    if body.startswith("#!"):
        shebang, _, rest = body.partition("\n")
        return f"{shebang}\n{header}{rest}"
    return header + body


def _validate_outputs(
    template: str, plugins: dict[str, object], outputs: dict[str, object]
) -> None:
    """Raise before any file is touched if an entry's outputs are unsafe.

    Covers an unknown plugin, a plugin key containing a path separator, an
    absolute output path, and an output path with a `..` segment. Runs for
    every entry regardless of whether that entry's template file exists.
    """
    for plugin, rel_raw in outputs.items():
        if not isinstance(plugins.get(plugin), dict):
            raise UnknownToken(f"{template} names unknown plugin {plugin}")
        rel = _as_str(rel_raw)
        if "/" in plugin or "\\" in plugin:
            raise ValueError(
                f"{template}: plugin key must not contain a path separator: {plugin!r}"
            )
        if PurePosixPath(rel).is_absolute():
            raise ValueError(
                f"{template}: output path for {plugin} must be relative: {rel!r}"
            )
        if ".." in PurePosixPath(rel).parts:
            raise ValueError(
                f"{template}: output path for {plugin} must not contain '..': {rel!r}"
            )


@dataclass(frozen=True, slots=True)
class Rendered:
    """One rendered file: where it goes, what it holds and its permission bits."""

    path: Path
    text: str
    mode: int


def render_all(root: Path) -> list[Rendered]:
    """Render every template for every plugin in memory. Write nothing.

    Every plugin an entry's outputs names, and every output path, is
    validated before that entry's template is opened. A manifest entry
    naming a template with no file under marketplace/shared/hooks/ raises
    MissingTemplate; nothing is skipped. Each output is chmodded to the
    entry's `mode`, defaulting to DEFAULT_MODE.
    """
    manifest = _load_manifest(root)
    plugins = _as_dict(manifest["plugins"])
    shared = root / "marketplace" / "shared" / "hooks"
    rendered_files: list[Rendered] = []
    entries = _as_list(manifest["files"])
    for raw_entry in entries:
        entry = _as_dict(raw_entry)
        template = _as_str(entry["template"])
        outputs = _as_dict(entry["outputs"])
        mode = _as_mode(entry.get("mode", DEFAULT_MODE), template)

        _validate_outputs(template, plugins, outputs)

        template_path = shared / template
        if not template_path.is_file():
            raise MissingTemplate(
                f"manifest entry for template {template!r} "
                f"(outputs: {sorted(outputs)}) has no file at {template_path}"
            )
        body = template_path.read_text(encoding="utf-8")

        for plugin, rel_raw in outputs.items():
            rel = _as_str(rel_raw)
            plugin_tokens = _as_dict(plugins[plugin])
            tokens = {
                "FILE_PREDICATE": "",
                **{key: _as_str(value) for key, value in plugin_tokens.items()},
            }
            rendered = _insert_header(_substitute(body, tokens, template), template)
            target = root / "marketplace" / "plugins" / plugin / rel
            rendered_files.append(Rendered(target, rendered, mode))
    return rendered_files


def render(root: Path) -> list[Path]:
    """Render every template for every plugin. Return the paths written.

    Renders with `render_all`, so every validation and error there applies
    before any file is written. Each output is chmodded to the entry's `mode`,
    defaulting to DEFAULT_MODE.
    """
    written: list[Path] = []
    for item in render_all(root):
        _ = item.path.write_text(item.text, encoding="utf-8")
        item.path.chmod(item.mode)
        written.append(item.path)
    return written


def _is_generated(path: Path) -> bool:
    """True when the first line, or the line after a shebang, is the generated header."""
    marker = HEADER.splitlines()[0]
    try:
        with path.open("r", encoding="utf-8") as fh:
            first = fh.readline().rstrip("\n")
            if first.startswith("#!"):
                first = fh.readline().rstrip("\n")
    except (OSError, UnicodeDecodeError):
        return False
    return first == marker


def _orphans(root: Path, expected: set[Path]) -> list[str]:
    """Report generated files under marketplace/plugins/ that no manifest output names."""
    plugins = root / "marketplace" / "plugins"
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(plugins):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        for filename in sorted(filenames):
            path = Path(dirpath) / filename
            if path.resolve() not in expected and _is_generated(path):
                found.append(f"{path.relative_to(root)}: orphaned generated file")
    return found


def check(root: Path) -> list[str]:
    """Return one line per rendered file that is missing or differs from a fresh render.

    Compares content and the full permission bits, and flags generated files no
    manifest output names. Writes nothing.
    """
    problems: list[str] = []
    rendered = render_all(root)
    expected = {item.path.resolve() for item in rendered}
    problems.extend(_orphans(root, expected))
    for item in rendered:
        rel = item.path.relative_to(root)
        if not item.path.is_file():
            problems.append(f"{rel}: missing")
            continue
        reasons: list[str] = []
        if item.path.read_text(encoding="utf-8") != item.text:
            reasons.append("content differs")
        actual = stat.S_IMODE(item.path.stat().st_mode)
        if actual != item.mode:
            reasons.append(f"mode is {actual:#o}, expected {item.mode:#o}")
        if reasons:
            problems.append(f"{rel}: {', '.join(reasons)}")
    return problems


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render the shared hook templates into each plugin."
    )
    _ = parser.add_argument(
        "--check",
        action="store_true",
        help="Write nothing. Exit 1 listing rendered files that differ from a fresh render.",
    )
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    if cast("bool", args.check):
        problems = check(root)
        for problem in problems:
            print(problem)
        if problems:
            count = len(problems)
            print(
                f"{count} rendered file(s) differ from a fresh render. Run: just hooks",
                file=sys.stderr,
            )
            return 1
        return 0
    for path in render(root):
        print(path.relative_to(root))
    return 0


if __name__ == "__main__":
    sys.exit(main())
