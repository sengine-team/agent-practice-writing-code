"""The compile database for cpp_gate.py: reading it and what it says about flags.

Finding the database and the CMake presets is in cpp_database_search.py.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cpp_project import GateError, as_mapping, as_strings

# Options GCC accepts and clang rejects, which make clang-tidy fail on a GCC-written database.
# GCC-only warning flags are not listed: clang ignores an unknown -W option.
GCC_ONLY_PREFIXES: Final = (
    "-fconcepts-diagnostics-depth",
    "-fanalyzer",
    "-fmodules-ts",
    "-fdeps-",
    "-fipa-",
    "-fconstexpr-ops-limit",
    "-fext-numeric-literals",
)
STD_ALIASES: Final = {
    "0x": "11",
    "1y": "14",
    "1z": "17",
    "2a": "20",
    "2b": "23",
    "2c": "26",
}
_STD: Final = re.compile(r"^[-/]std[=:](?:c|gnu)\+\+(\w+)$")
_CXX_DRIVER: Final = re.compile(r"(?:\+\+|^cl|clang-cl)(?:-[\d.]+)?(?:\.exe)?$")


@dataclass(frozen=True)
class Entry:
    """One compile command: the absolute file path as run-clang-tidy spells it, and its flags."""

    file: str
    args: tuple[str, ...]


@dataclass(frozen=True)
class Database:
    directory: Path
    entries: tuple[Entry, ...]

    def lookup(self) -> dict[str, str]:
        """Map each entry's real path to the spelling run-clang-tidy matches on."""
        return {os.path.realpath(entry.file): entry.file for entry in self.entries}

    def gcc_only(self) -> list[str]:
        found: list[str] = []
        for entry in self.entries:
            for arg in entry.args:
                if arg.startswith(GCC_ONLY_PREFIXES) and arg not in found:
                    found.append(arg)
        return found


def compiled_as_cpp(entry: Entry) -> bool:
    """Whether a compile command builds its file as C++: the last `-x` wins, else the compiler."""
    language = ""
    args = entry.args
    for index, arg in enumerate(args):
        if arg == "-x" and index + 1 < len(args):
            language = args[index + 1]
        elif arg.startswith("-x") and len(arg) > 2:
            language = arg[2:]
    if language:
        return language.startswith("c++")
    return bool(args) and _CXX_DRIVER.search(Path(args[0]).name) is not None


def _split_command(path: Path, name: str, command: str) -> tuple[str, ...]:
    try:
        return tuple(shlex.split(command))
    except ValueError as error:
        raise GateError(
            f"{path}: the command for {name} cannot be split ({error}); "
            "regenerate compile_commands.json"
        ) from error


def _read_entry(path: Path, item: object) -> Entry | None:
    """One compile_commands.json item, or None when it lacks a directory or file."""
    entry = as_mapping(item)
    directory, name = entry.get("directory"), entry.get("file")
    if not isinstance(directory, str) or not isinstance(name, str):
        return None
    base = Path(directory) if Path(directory).is_absolute() else path.parent / directory
    args = tuple(as_strings(entry.get("arguments")))
    command = entry.get("command")
    if not args and isinstance(command, str):
        args = _split_command(path, name, command)
    return Entry(os.path.normpath(base / name), args)


def read_database(path: Path) -> Database | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, list):
        return None
    entries = (_read_entry(path, item) for item in cast("list[object]", raw))
    return Database(path.parent, tuple(e for e in entries if e is not None))


def declared_std(database: Database | None) -> str:
    if database is None:
        return "unset"
    found: set[str] = set()
    for entry in database.entries:
        for arg in entry.args:
            match = _STD.match(arg)
            if match is not None:
                found.add(STD_ALIASES.get(match.group(1), match.group(1)))
    if not found:
        return "unset"
    return found.pop() if len(found) == 1 else "mixed"
