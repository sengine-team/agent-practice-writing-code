"""Reading a C++ project for cpp_gate.py: overrides, .clang-tidy, source files, compile database."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_discovery as gd

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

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
GENERIC_BUILD: Final = "build/gate"
GENERIC_CONFIGURE: Final = (
    f"cmake -S . -B {GENERIC_BUILD} -G Ninja -DCMAKE_EXPORT_COMPILE_COMMANDS=ON "
    "-DCMAKE_CXX_COMPILER=clang++ -DCMAKE_COMPILE_WARNING_AS_ERROR=ON "
    "'-DCMAKE_CXX_FLAGS=-Wall -Wextra -Wpedantic'"
)
GENERIC_BUILD_STEP: Final = f"cmake --build {GENERIC_BUILD}"
GENERIC_TEST: Final = (
    f"ctest --test-dir {GENERIC_BUILD} --output-on-failure --no-tests=error"
)
FORCED_ERRORS: Final = "-warnings-as-errors='*'"
DEFAULTS_NOTE: Final = "no project gate found; using defaults"
CI_NOTE: Final = "the local gate may differ from CI"
SHIPPED_TIDY: Final = "strict-tidy.yaml"
SHIPPED_FORMAT: Final = "example.clang-format"
FORMAT_FILES: Final = (".clang-format", "_clang-format")
CORE_GROUPS: Final = ("bugprone", "clang-analyzer", "cert", "cppcoreguidelines")
OVERRIDE_KEYS: Final = (
    "exceptions",
    "std",
    "style_guide",
    "tidy_config",
    "format_config",
    "sanitizer_tier",
)
OVERRIDE_FIELDS: Final = frozenset({"key", "scope", "reason", "value"})
STYLE_GUIDES_WITHOUT_EXCEPTIONS: Final = frozenset({"google"})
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
BARE_NOLINT: Final = re.compile(r"\bNOLINT(?:NEXTLINE|BEGIN)?\b(?!\s*\()")
_CXX_DRIVER: Final = re.compile(r"(?:\+\+|^cl|clang-cl)(?:-[\d.]+)?(?:\.exe)?$")

Exceptions = Literal["allowed", "forbidden", "unknown"]


class GateError(Exception):
    """The gate cannot run as configured; exit 2 with this message."""


# --- reading the project ------------------------------------------------------------------------


@dataclass(frozen=True)
class Override:
    """One [[overrides]] entry the owner wrote in cpp-conventions.toml."""

    key: str
    scope: str
    reason: str
    value: str

    def matches(self, rel: str) -> bool:
        return _glob(self.scope).fullmatch(rel) is not None

    def note(self) -> str:
        shown = f"{self.key}={self.value}" if self.value else self.key
        return f"override: {shown} scope={self.scope} reason={self.reason}"


@dataclass(frozen=True)
class TidyConfig:
    """The parts of a .clang-tidy file the resolver reads. Inheritance is not resolved."""

    checks: tuple[str, ...] | None
    warnings_as_errors: str
    inherits: bool

    @property
    def enables_nothing(self) -> bool:
        return self.checks is not None and all(c.startswith("-") for c in self.checks)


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


_REGEX_SPECIAL: Final = re.compile(r"[\\.^$*+?{}\[\]|()]")


def regex_escape(text: str) -> str:
    """Escape only the characters a regex treats specially, so paths stay readable."""
    return _REGEX_SPECIAL.sub(r"\\\g<0>", text)


def _glob(scope: str) -> re.Pattern[str]:
    """A path glob where `**` crosses directories and `*` does not."""
    parts: list[str] = []
    index = 0
    while index < len(scope):
        if scope.startswith("**/", index):
            parts.append("(?:.*/)?")
            index += 3
        elif scope.startswith("**", index):
            parts.append(".*")
            index += 2
        elif scope[index] == "*":
            parts.append("[^/]*")
            index += 1
        elif scope[index] == "?":
            parts.append("[^/]")
            index += 1
        else:
            parts.append(regex_escape(scope[index]))
            index += 1
    return re.compile("".join(parts))


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in cast("list[object]", value) if isinstance(item, str)]


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast("dict[object, object]", value).items()}


def read_overrides(root: Path) -> list[Override]:
    """The [[overrides]] table. Any entry outside the allowed shape is an error."""
    path = gd.find_conventions(root, "cpp")
    if path is None:
        return []
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise GateError(f"{path.name}: cannot read: {error}") from error
    raw = data.get("overrides")
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise GateError(
            f"{path.name}: overrides must be an array of tables, [[overrides]]"
        )
    found: list[Override] = []
    for number, item in enumerate(cast("list[object]", raw), start=1):
        where = f"{path.name} [[overrides]] entry {number}"
        entry = _mapping(item)
        if not entry:
            raise GateError(f"{where} is not a table with key, scope and reason")
        unknown = sorted(set(entry) - OVERRIDE_FIELDS)
        if unknown:
            raise GateError(f"{where} has unknown fields: {', '.join(unknown)}")
        for name in ("key", "scope", "reason"):
            value = entry.get(name)
            if not isinstance(value, str) or not value.strip():
                raise GateError(f"{where} is missing {name}")
        key, value = str(entry["key"]), entry.get("value", "")
        if key not in OVERRIDE_KEYS:
            raise GateError(
                f"{where}: key {key!r} is not one of {', '.join(OVERRIDE_KEYS)}; "
                "rules that always apply cannot be overridden"
            )
        if not isinstance(value, str):
            raise GateError(f"{where}: value must be a string")
        if key == "exceptions":
            value = value or "forbidden"
            if value not in ("allowed", "forbidden"):
                raise GateError(f"{where}: exceptions must be allowed or forbidden")
        if key in ("tidy_config", "format_config"):
            if not value:
                raise GateError(f"{where}: {key} needs a value naming the file")
            if not (root / value).is_file():
                raise GateError(f"{where}: {key} names {value}, which does not exist")
        found.append(Override(key, str(entry["scope"]), str(entry["reason"]), value))
    return found


def style_guide(root: Path) -> str:
    path = gd.find_conventions(root, "cpp")
    if path is None:
        return ""
    try:
        with path.open("rb") as handle:
            value = tomllib.load(handle).get("style_guide", "")
    except (OSError, tomllib.TOMLDecodeError):
        return ""
    return value.lower() if isinstance(value, str) else ""


def _yaml_value(lines: Sequence[str], key: str) -> str | None:
    """A top-level scalar or list from a .clang-tidy file, flattened to one string."""
    for index, line in enumerate(lines):
        match = re.match(rf"^{key}\s*:\s*(.*)$", line)
        if match is None:
            continue
        text = match.group(1).split(" #")[0].strip()
        if text[:1] in ("'", '"'):
            quote, body = text[0], text[1:]
            rest = iter(lines[index + 1 :])
            while quote not in body:
                body += " " + next(rest, quote).strip()
            return body.split(quote)[0]
        if text and text not in (">", "|", ">-", "|-"):
            return text
        block: list[str] = []
        for following in lines[index + 1 :]:
            if following.strip() and not following[:1].isspace():
                break
            block.append(following.strip().removeprefix("- ").strip())
        return " ".join(part for part in block if part)
    return None


def read_tidy_config(path: Path) -> TidyConfig:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    checks = _yaml_value(lines, "Checks")
    errors = _yaml_value(lines, "WarningsAsErrors") or ""
    inherit = (_yaml_value(lines, "InheritParentConfig") or "").lower()
    parsed = None
    if checks is not None:
        parsed = tuple(
            part.strip() for part in re.split(r"[,\s]+", checks) if part.strip()
        )
    return TidyConfig(parsed, errors.strip(), inherit in ("true", "yes", "on"))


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
        for include in _INCLUDE.findall(text):
            parts = [part for part in Path(include).parts if part not in ("..", ".")]
            if parts and target.endswith("/" + "/".join(parts)):
                try:
                    return (
                        Path(os.path.realpath(path))
                        .relative_to(root.resolve())
                        .as_posix()
                    )
                except ValueError:
                    break
    return None


def read_database(path: Path) -> Database | None:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, list):
        return None
    entries: list[Entry] = []
    for item in cast("list[object]", raw):
        entry = _mapping(item)
        directory, name = entry.get("directory"), entry.get("file")
        if not isinstance(directory, str) or not isinstance(name, str):
            continue
        base = (
            Path(directory)
            if Path(directory).is_absolute()
            else path.parent / directory
        )
        args = _strings(entry.get("arguments"))
        command = entry.get("command")
        if not args and isinstance(command, str):
            try:
                args = shlex.split(command)
            except ValueError as error:
                raise GateError(
                    f"{path}: the command for {name} cannot be split ({error}); "
                    "regenerate compile_commands.json"
                ) from error
        entries.append(Entry(os.path.normpath(base / name), tuple(args)))
    return Database(path.parent, tuple(entries))


def database_dirs(root: Path) -> list[Path]:
    """Where a compile database may live, in the order the gate looks."""
    found = [root, root / GENERIC_BUILD, root / "build", root / "out"]
    found += sorted(root.glob("cmake-build-*"))
    configure = gd.read_presets(root)["configure"]
    for name, preset in configure.items():
        if preset.get("hidden") is True:
            continue
        raw = gd.preset_field(configure, name, "binaryDir")
        if isinstance(raw, str):
            expanded = raw.replace("${sourceDir}", str(root)).replace(
                "${presetName}", name
            )
            if "$" not in expanded:
                found.append(Path(expanded))
    found += sorted(root.glob("build/*")) + sorted(root.glob("out/*"))
    unique: list[Path] = []
    for path in found:
        if path not in unique:
            unique.append(path)
    return unique


def find_database(root: Path) -> Database | None:
    for directory in database_dirs(root):
        path = directory / "compile_commands.json"
        if path.is_file():
            database = read_database(path)
            if database is not None:
                return database
    return None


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


def preset_flags(root: Path) -> dict[str, list[str]]:
    """Every flag token each visible configure preset passes through its cache variables."""
    configure = gd.read_presets(root)["configure"]
    found: dict[str, list[str]] = {}
    for name, preset in configure.items():
        if preset.get("hidden") is True:
            continue
        tokens: list[str] = []
        for key, value in gd.cache_variables(configure, name).items():
            if key.endswith("FLAGS") or "FLAGS_" in key:
                tokens += value.split()
        found[name] = tokens
    return found
