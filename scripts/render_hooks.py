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
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

from render_check import drift_problems
from render_manifest import (
    DEFAULT_MODE,
    HEADER,
    MissingTemplate,
    Rendered,
    UnknownToken,
    as_dict,
    as_list,
    as_mode,
    as_str,
    load_manifest,
    validate_outputs,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

_TOKEN = re.compile(r"@([A-Z_]+)@")
_MALFORMED_TOKEN = re.compile(r"@[A-Za-z][A-Za-z_]*@")

__all__ = [
    "DEFAULT_MODE",
    "HEADER",
    "MissingTemplate",
    "Rendered",
    "UnknownToken",
    "check",
    "main",
    "render",
    "render_all",
]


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


def render_all(root: Path) -> list[Rendered]:
    """Render every template for every plugin in memory. Write nothing.

    Every plugin an entry's outputs names, and every output path, is
    validated before that entry's template is opened. A manifest entry
    naming a template with no file under marketplace/shared/hooks/ raises
    MissingTemplate; nothing is skipped. Each output is chmodded to the
    entry's `mode`, defaulting to DEFAULT_MODE.
    """
    manifest = load_manifest(root)
    plugins = as_dict(manifest["plugins"])
    shared = root / "marketplace" / "shared" / "hooks"
    rendered_files: list[Rendered] = []
    entries = as_list(manifest["files"])
    for raw_entry in entries:
        entry = as_dict(raw_entry)
        template = as_str(entry["template"])
        outputs = as_dict(entry["outputs"])
        mode = as_mode(entry.get("mode", DEFAULT_MODE), template)

        validate_outputs(template, plugins, outputs)

        template_path = shared / template
        if not template_path.is_file():
            raise MissingTemplate(
                f"manifest entry for template {template!r} "
                f"(outputs: {sorted(outputs)}) has no file at {template_path}"
            )
        body = template_path.read_text(encoding="utf-8")

        for plugin, rel_raw in outputs.items():
            rel = as_str(rel_raw)
            plugin_tokens = as_dict(plugins[plugin])
            tokens = {
                "FILE_PREDICATE": "",
                **{key: as_str(value) for key, value in plugin_tokens.items()},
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


def check(root: Path) -> list[str]:
    """Return one line per rendered file that is missing or differs from a fresh render."""
    return drift_problems(root, render_all(root))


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
