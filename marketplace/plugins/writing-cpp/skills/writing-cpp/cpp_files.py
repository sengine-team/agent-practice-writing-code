"""Finding the C++ files of a project for cpp_gate.py: git listing, suffixes, includes."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Final

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cpp_database import compiled_as_cpp

if TYPE_CHECKING:
    from collections.abc import Iterable

    from cpp_database import Database

SOURCE_SUFFIXES: Final = frozenset(
    {".cpp", ".cc", ".cxx", ".c++", ".C", ".cppm", ".ixx"}
)
CXX_SIBLINGS: Final = frozenset({".cpp", ".cc", ".cxx"})
HEADER_SUFFIXES: Final = frozenset(
    {".hpp", ".hh", ".hxx", ".h++", ".ipp", ".tpp", ".inl"}
)
SKIP_DIRS: Final = frozenset(
    {
        ".git",
        "build",
        "out",
        "_deps",
        "third_party",
        "vendor",
        "external",
        "node_modules",
    }
)


def _skipped(rel: Path) -> bool:
    return any(
        part in SKIP_DIRS or part.startswith(("cmake-build-", "build-"))
        for part in rel.parts[:-1]
    )


def project_files(root: Path) -> list[str]:
    """Files git tracks or would track, else every file below the root, minus build trees."""
    try:
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            check=False,
        )
    except OSError:
        listed = None
    if listed is not None and listed.returncode == 0:
        names = [
            name
            for name in listed.stdout.decode("utf-8", "replace").split("\0")
            if name
        ]
    else:
        names = [
            path.relative_to(root).as_posix()
            for path in root.rglob("*")
            if path.is_file()
        ]
    return sorted(name for name in set(names) if not _skipped(Path(name)))


def has_cpp_sibling(root: Path, rel: str) -> bool:
    """A .cpp, .cc or .cxx file in the same directory as *rel*."""
    try:
        return any(
            path.suffix in CXX_SIBLINGS
            for path in (root / rel).parent.iterdir()
            if path.is_file()
        )
    except OSError:
        return False


def is_cpp_header(root: Path, database: Database | None, rel: str) -> bool:
    """Whether a `.h` file is C++: a C++ database entry for it, or a C++ source beside it."""
    if has_cpp_sibling(root, rel):
        return True
    if database is None:
        return False
    real = os.path.realpath(root / rel)
    return any(
        os.path.realpath(entry.file) == real and compiled_as_cpp(entry)
        for entry in database.entries
    )


def cpp_files(
    names: Iterable[str],
    root: Path | None = None,
    database: Database | None = None,
) -> tuple[list[str], list[str]]:
    """Split C++ files into translation units and headers.

    A `.h` file counts as C++ only when a C++ source sits in the same directory, or, given the
    project root, when the database compiles it as C++.
    """
    listed = list(names)
    source_dirs = {
        Path(name).parent for name in listed if Path(name).suffix in SOURCE_SUFFIXES
    }
    units: list[str] = []
    headers: list[str] = []
    for name in listed:
        suffix = Path(name).suffix
        if suffix in SOURCE_SUFFIXES:
            units.append(name)
        elif suffix in HEADER_SUFFIXES or (
            suffix == ".h"
            and (
                Path(name).parent in source_dirs
                or (root is not None and is_cpp_header(root, database, name))
            )
        ):
            headers.append(name)
    return units, headers


_INCLUDE: Final = re.compile(
    r'^[ \t]*#[ \t]*include[ \t]*["<]([^">]+)[">]', re.MULTILINE
)


def _includes_target(text: str, target: str) -> bool:
    """Whether some `#include` in *text* names a path that ends the header path *target*."""
    for include in _INCLUDE.findall(text):
        parts = [part for part in Path(include).parts if part not in ("..", ".")]
        if parts and target.endswith("/" + "/".join(parts)):
            return True
    return False


def including_unit(root: Path, database: Database, rel: str) -> str | None:
    """A translation unit in the database whose own text includes the header *rel*.

    This is a quick scan of `#include` lines, one level deep: the include path must end the
    header's path. Returns the unit relative to the root, or None.
    """
    target = Path(os.path.realpath(root / rel)).as_posix()
    for entry in sorted(database.entries, key=lambda item: item.file):
        path = Path(entry.file)
        if path.suffix not in SOURCE_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not _includes_target(text, target):
            continue
        try:
            return Path(os.path.realpath(path)).relative_to(root.resolve()).as_posix()
        except ValueError:
            continue
    return None
