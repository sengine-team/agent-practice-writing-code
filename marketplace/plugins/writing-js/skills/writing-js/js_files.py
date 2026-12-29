"""Find the JavaScript in a project, including the scripts inside its HTML."""

from __future__ import annotations

from pathlib import Path

from extract_html_scripts import extract_scripts

_JS_SUFFIXES = {".js", ".mjs", ".cjs"}
_OWNED_SUFFIXES = _JS_SUFFIXES | {".html"}
_SKIPPED_FOLDERS = {".git", "node_modules", "dist", "coverage"}

# A file to lint, the file it came from, and the line there where it starts.
Source = tuple[Path, Path, int]


def owned_files(root: Path) -> list[Path]:
    return [
        path
        for path in sorted(root.rglob("*"))
        if path.is_file()
        and _SKIPPED_FOLDERS.isdisjoint(path.parts)
        and path.suffix.lower() in _OWNED_SUFFIXES
    ]


def materialize(path: Path, work: Path) -> list[Source]:
    """Return the sources in a file, writing each inline script to the work folder."""
    suffix = path.suffix.lower()
    if suffix in _JS_SUFFIXES:
        return [(path, path, 1)]
    if suffix != ".html":
        return []
    return [
        source
        for index, script in enumerate(extract_scripts(path))
        if (source := _script_source(path, work, index, script)) is not None
    ]


def _script_source(
    path: Path, work: Path, index: int, script: dict[str, object]
) -> Source | None:
    start_line, src, source = (
        script.get(key) for key in ("start_line", "src", "source")
    )
    if not isinstance(start_line, int):
        return None
    if isinstance(src, str) and _is_local(src):
        local = (path.parent / src).resolve()
        is_script = local.is_file() and local.suffix.lower() in _JS_SUFFIXES
        return (local, path, 1) if is_script else None
    if not isinstance(source, str) or not source.strip():
        return None
    extracted = work / f"{path.stem}.script{index}.js"
    extracted.write_text(source, encoding="utf-8")
    return extracted, path, start_line


def _is_local(src: str) -> bool:
    return bool(src) and "://" not in src and not src.startswith("//")
