"""The C++ half of resolve_gate.sh: project rules, the tidy plan, and the --run and --full modes.

usage: cpp_gate.py cpp-file --root <dir> --skill-dir <dir> -- file
       cpp_gate.py print --root <dir> --skill-dir <dir> [--discovery-status N] < discovery
       cpp_gate.py full  --root <dir> --skill-dir <dir> [--discovery-status N] < discovery
       cpp_gate.py run   --root <dir> --skill-dir <dir> [-- file...]

gate_discovery.py walks the shared ladder and its output arrives on stdin. This module adds what
only C++ needs: which .clang-tidy governs each file, the shipped baseline for files with none,
the owner's [[overrides]] table, the declared standard and exception policy, and the notes that
say when a project's own rule makes the gate weak. It never edits a project file.

Exit codes: 0 clean, 1 a check failed, 2 the check could not run (a missing tool, no compile
database, an invalid [[overrides]] table).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_discovery as gd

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
_BARE_NOLINT: Final = re.compile(r"\bNOLINT(?:NEXTLINE|BEGIN)?\b(?!\s*\()")
_VERSION_TIMEOUT: Final = 20.0
# The tools the gate lines run, with the flag that proves each one can start. A mise shim can
# sit on PATH and still fail, so being on PATH is not enough. run-clang-tidy has no --version.
PROBED_TOOLS: Final = {
    "clang-format": "--version",
    "clang-tidy": "--version",
    "run-clang-tidy": "--help",
    "cmake": "--version",
    "ctest": "--version",
    "ninja": "--version",
    "clang++": "--version",
}
_CXX_DRIVER: Final = re.compile(r"(?:\+\+|^cl|clang-cl)(?:-[\d.]+)?(?:\.exe)?$")
_REGEX_SPECIAL: Final = re.compile(r"[\\.^$*+?{}\[\]|()]")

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


# --- what governs each file ---------------------------------------------------------------------


@dataclass(frozen=True)
class TidyGroup:
    """Files tidied with one command. kind says where the rules come from."""

    kind: Literal["project", "override", "shipped"]
    config: str
    files: tuple[str, ...]
    forced: bool


@dataclass
class Report:
    """Everything the resolver decided about a project, before any command runs."""

    root: Path
    skill_dir: Path
    overrides: list[Override]
    database: Database | None
    units: list[str]
    headers: list[str]
    groups: list[TidyGroup] = field(default_factory=list)
    format_file: str = ""
    notes: list[str] = field(default_factory=list)
    # Named headers no translation unit in the database includes: a check that cannot be made.
    unchecked: list[str] = field(default_factory=list)
    # Named `.h` files that are not C++: nothing for this gate to check.
    not_cpp: list[str] = field(default_factory=list)

    @property
    def shipped_tidy(self) -> Path:
        return self.skill_dir / SHIPPED_TIDY

    def is_shipped_copy(self, rel: str, shipped: str) -> bool:
        return _same_bytes(self.root / rel, self.skill_dir / shipped)


def _same_bytes(left: Path, right: Path) -> bool:
    try:
        return (
            hashlib.sha256(left.read_bytes()).digest()
            == hashlib.sha256(right.read_bytes()).digest()
        )
    except OSError:
        return False


def nearest_tidy(root: Path, rel: str) -> str | None:
    """The .clang-tidy clang-tidy would read for *rel*, looking no higher than the root."""
    directory = (root / rel).parent
    while True:
        candidate = directory / ".clang-tidy"
        if candidate.is_file():
            return candidate.relative_to(root).as_posix()
        if directory == root or root not in directory.parents:
            return None
        directory = directory.parent


def tidy_groups(
    root: Path, units: Sequence[str], overrides: Sequence[Override]
) -> list[TidyGroup]:
    """Group translation units by the rules that govern them: override, nearest config, shipped."""
    project: dict[str, list[str]] = {}
    overridden: dict[str, list[str]] = {}
    shipped: list[str] = []
    tidy_overrides = [entry for entry in overrides if entry.key == "tidy_config"]
    for rel in sorted(units):
        override = next((entry for entry in tidy_overrides if entry.matches(rel)), None)
        if override is not None:
            overridden.setdefault(override.value, []).append(rel)
            continue
        config = nearest_tidy(root, rel)
        if config is None:
            shipped.append(rel)
        else:
            project.setdefault(config, []).append(rel)
    groups = [
        TidyGroup("project", config, tuple(files), forced=False)
        for config, files in sorted(project.items())
    ]
    groups += [
        TidyGroup("override", config, tuple(files), forced=False)
        for config, files in overridden.items()
    ]
    if shipped:
        groups.append(TidyGroup("shipped", SHIPPED_TIDY, tuple(shipped), forced=True))
    return groups


def _weak_notes(rel: str, config: TidyConfig) -> list[str]:
    notes: list[str] = []
    if config.inherits:
        notes.append(
            f"{rel} sets InheritParentConfig, so clang-tidy merges it with its parent "
            "configs itself; the resolver lists the file it found and does not resolve it"
        )
    if config.enables_nothing and not config.inherits:
        notes.append(f"weak-gate: {rel} enables no checks, so its files are not tidied")
    checks = config.checks or ()
    notes.extend(
        f"weak-gate: {rel} disables the core group {group}-*"
        for group in CORE_GROUPS
        if f"-{group}-*" in checks or f"-{group}*" in checks
    )
    if not config.warnings_as_errors and not config.inherits:
        notes.append(f"weak-gate: warnings are not errors in {rel}")
    return notes


def _project_pattern_notes(root: Path, files: Sequence[str]) -> list[str]:
    """Existing patterns that break an always-applies rule: reported once, never rewritten."""
    notes: list[str] = []
    bare: list[str] = []
    for rel in files:
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        bare += [
            f"{rel}:{number}"
            for number, line in enumerate(text.splitlines(), start=1)
            if _BARE_NOLINT.search(line)
        ]
    if bare:
        more = f" and {len(bare) - 1} more" if len(bare) > 1 else ""
        notes.append(
            f"project pattern: bare NOLINT at {bare[0]}{more}; it is left alone, and new code "
            "names the check and gives a reason"
        )
    build_files = [
        p
        for p in project_files(root)
        if Path(p).name == "CMakeLists.txt" or p.endswith(".cmake")
    ]
    build_files += [name for name in gd.PRESET_FILES if (root / name).is_file()]
    flagged: list[str] = []
    for rel in build_files:
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            continue  # tracked by git but deleted from the work tree: nothing to flag
        except OSError as error:
            raise GateError(f"{rel}: cannot read: {error}") from error
        flagged += [
            f"{rel}:{number}"
            for number, line in enumerate(text.splitlines(), start=1)
            if "-Wno-" in line
        ]
    if flagged:
        more = f" and {len(flagged) - 1} more" if len(flagged) > 1 else ""
        notes.append(
            f"project pattern: -Wno- flag at {flagged[0]}{more}; it is left alone, and new "
            "code adds no -Wno- flag to pass the gate"
        )
    return notes


def _route_headers(report: Report, named: Sequence[str]) -> None:
    """Decide how each named header is checked.

    A header the database compiles itself is tidied as a unit. Any other C++ header is tidied
    through a translation unit that includes it, which is added to the units. A header nothing
    includes cannot be checked and is listed in `unchecked`. A named `.h` that is not C++ is
    listed in `not_cpp`.
    """
    named_set = set(report.headers) | set(report.units)
    report.not_cpp = [
        name for name in named if Path(name).suffix == ".h" and name not in named_set
    ]
    database = report.database
    if database is None:
        return
    spelled = database.lookup()
    for rel in report.headers:
        if os.path.realpath(report.root / rel) in spelled:
            report.units.append(rel)
            continue
        unit = including_unit(report.root, database, rel)
        if unit is None:
            report.unchecked.append(
                f"{rel} is not in {database.directory}/compile_commands.json and no "
                "translation unit in it includes it, so tidy cannot check it"
            )
        else:
            if unit not in report.units:
                report.units.append(unit)
            report.notes.append(f"{rel} is tidied through {unit}, which includes it")


def build_report(
    root: Path, skill_dir: Path, files: Sequence[str] | None = None
) -> Report:
    overrides = read_overrides(root)
    all_files = project_files(root)
    database = find_database(root)
    units, headers = cpp_files(
        files if files is not None else all_files, root, database
    )
    report = Report(root, skill_dir, overrides, database, units, headers)
    if files is not None:
        _route_headers(report, files)
    report.groups = tidy_groups(root, report.units, overrides)
    report.format_file = next(
        (name for name in FORMAT_FILES if (root / name).is_file()), ""
    )
    notes = report.notes
    for group in report.groups:
        if group.kind == "shipped":
            continue
        if group.kind == "project" and report.is_shipped_copy(
            group.config, SHIPPED_TIDY
        ):
            notes.append(
                f"{group.config} is a byte-identical copy of the shipped {SHIPPED_TIDY}, so it "
                "is reported as shipped, not as a project choice"
            )
            continue
        notes += _weak_notes(group.config, read_tidy_config(root / group.config))
    for name, tokens in preset_flags(root).items():
        for token in tokens:
            if token == "-w" or token.startswith("-Wno-"):
                notes.append(f"weak-gate: preset {name} sets {token}")
    if not report.format_file:
        notes.append(
            "no .clang-format, so the format step is skipped; the gate never reflows code "
            "with LLVM defaults"
        )
    elif report.is_shipped_copy(report.format_file, SHIPPED_FORMAT):
        notes.append(
            f"{report.format_file} is a byte-identical copy of the shipped {SHIPPED_FORMAT}, "
            "so it is reported as shipped, not as a project choice"
        )
    if report.database is not None:
        gcc = report.database.gcc_only()
        if gcc:
            notes.append(_gcc_note(report.database, gcc))
    notes += [entry.note() for entry in overrides]
    all_units, all_headers = cpp_files(all_files)
    notes += _project_pattern_notes(root, [*all_units, *all_headers])
    return report


def _gcc_note(database: Database, flags: Sequence[str]) -> str:
    return (
        f"compile_commands.json in {database.directory} holds GCC-only options clang-tidy "
        f"cannot read ({', '.join(flags)}); tidy needs a database configured with clang++"
    )


def exception_policy(report: Report) -> Exceptions:
    forbidden = any(
        "-fno-exceptions" in tokens for tokens in preset_flags(report.root).values()
    )
    if report.database is not None:
        forbidden = forbidden or any(
            "-fno-exceptions" in entry.args for entry in report.database.entries
        )
    values = {entry.value for entry in report.overrides if entry.key == "exceptions"}
    if forbidden or "forbidden" in values:
        return "forbidden"
    if style_guide(report.root) in STYLE_GUIDES_WITHOUT_EXCEPTIONS:
        return "forbidden"
    return "allowed" if "allowed" in values else "unknown"


def config_line(report: Report, source: str) -> str:
    labels: list[str] = []
    shipped = False
    for group in report.groups:
        if group.kind == "shipped" or (
            group.kind == "project"
            and report.is_shipped_copy(group.config, SHIPPED_TIDY)
        ):
            shipped = True
        elif group.config not in labels:
            labels.append(group.config)
    labels += ["shipped"] if shipped else []
    tidy = ",".join(labels) or "none"
    if not report.format_file:
        fmt = "none"
    elif report.is_shipped_copy(report.format_file, SHIPPED_FORMAT):
        fmt = "shipped"
    else:
        fmt = report.format_file
    return (
        f"config: gate={source} tidy={tidy} format={fmt} std={declared_std(report.database)} "
        f"exceptions={exception_policy(report)} overrides={len(report.overrides)}"
    )


# --- the commands -----------------------------------------------------------------------------


def regex_escape(text: str) -> str:
    """Escape only the characters a regex treats specially, so paths stay readable."""
    return _REGEX_SPECIAL.sub(r"\\\g<0>", text)


def file_regex(prefix: str, paths: Sequence[str]) -> str:
    """run-clang-tidy matches a regex on absolute paths; anchor it so it names exactly *paths*."""
    alternatives = "|".join(regex_escape(path) for path in sorted(paths))
    return f"^{regex_escape(prefix)}/({alternatives})$"


def tidy_argv(report: Report, group: TidyGroup, build: str, regex: str) -> list[str]:
    argv = ["run-clang-tidy", "-p", build, "-quiet"]
    if group.kind == "shipped":
        argv.append(f"-config-file={report.shipped_tidy}")
    elif group.kind == "override":
        argv.append(f"-config-file={group.config}")
    if group.forced:
        argv.append("-warnings-as-errors=*")
    return [*argv, regex]


def _runnable(report: Report, group: TidyGroup) -> bool:
    if group.kind != "project" or report.is_shipped_copy(group.config, SHIPPED_TIDY):
        return True
    config = read_tidy_config(report.root / group.config)
    return config.inherits or not config.enables_nothing


def tidy_steps(report: Report, build: str) -> list[str]:
    prefix = report.root.resolve().as_posix()
    steps: list[str] = []
    for group in report.groups:
        if not _runnable(report, group):
            continue
        argv = tidy_argv(report, group, build, file_regex(prefix, group.files))
        text = " ".join(shlex.quote(arg) for arg in argv)
        steps.append(text.replace("'-warnings-as-errors=*'", FORCED_ERRORS))
    return steps


def format_groups(report: Report, files: Sequence[str]) -> list[tuple[str, list[str]]]:
    """Files by clang-format style: the project file, or a format_config override."""
    style_overrides = [
        entry for entry in report.overrides if entry.key == "format_config"
    ]
    groups: dict[str, list[str]] = {}
    for rel in sorted(files):
        entry = next((o for o in style_overrides if o.matches(rel)), None)
        groups.setdefault("" if entry is None else entry.value, []).append(rel)
    return sorted(groups.items())


def format_argv(style: str, files: Sequence[str]) -> list[str]:
    flag = [f"--style=file:{style}"] if style else []
    return ["clang-format", "--dry-run", "-Werror", *flag, *files]


def format_command(report: Report) -> str | None:
    if not report.format_file:
        return None
    files = [*report.units, *report.headers]
    if not files:
        return None
    return " && ".join(
        " ".join(shlex.quote(arg) for arg in format_argv(style, group))
        for style, group in format_groups(report, files)
    )


# --- print mode ---------------------------------------------------------------------------------


@dataclass
class Resolved:
    source: str
    commands: dict[str, str]
    notes: list[str]
    candidates: list[str]
    ask: str
    generic: bool


def _parse_discovery(
    text: str,
) -> tuple[str, dict[str, str], list[str], list[str], str]:
    source, ask = "none", ""
    commands: dict[str, str] = {}
    notes: list[str] = []
    candidates: list[str] = []
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        value = value.strip()
        if not sep:
            continue
        if key == "source":
            source = value
        elif key in ("format", "lint", "test"):
            commands[key] = value
        elif key == "note":
            notes.append(value)
        elif key == "candidate":
            candidates.append(value)
        elif key == "ask":
            ask = value
    return source, commands, notes, candidates, ask


def _ci_files(root: Path) -> list[str]:
    workflows = root / ".github" / "workflows"
    found = sorted(workflows.glob("*.y*ml")) if workflows.is_dir() else []
    found += [root / rel for rel in gd.CI_FILES if (root / rel).is_file()]
    return [path.relative_to(root).as_posix() for path in found]


def resolve(report: Report, discovery: str, status: int) -> Resolved:
    source, commands, notes, candidates, ask = _parse_discovery(
        discovery if status == 0 else ""
    )
    if status != 0:
        notes.append(
            "gate discovery could not run (python3 3.11+ and gate_discovery.py are needed)"
        )
    root = report.root
    preset_names = gd.gate_preset_names(root, "cpp") if source == "explicit" else None
    generic = False
    if source == "cmake-preset" or preset_names is not None:
        plan = gd.preset_plan(root, preset_names or ("gate", "gate", "gate"))
        if isinstance(plan, str):
            raise GateError(plan)
        commands["lint"] = plan.lint(tidy_steps(report, plan.binary_dir))
        fmt = format_command(report)
        if fmt is not None:
            _ = commands.setdefault("format", fmt)
    elif source == "none" and not ask:
        generic = True
        source = "cmake"
        fmt = format_command(report)
        if fmt is not None:
            commands["format"] = fmt
        commands["lint"] = " && ".join(
            [GENERIC_CONFIGURE, GENERIC_BUILD_STEP, *tidy_steps(report, GENERIC_BUILD)]
        )
        commands["test"] = GENERIC_TEST
        if not (root / "CMakeLists.txt").is_file():
            notes.append(
                "no CMakeLists.txt at the root; these defaults assume a CMake project"
            )
    ci = _ci_files(root)
    candidates += [
        f"ci: {rel}"
        for rel in ci
        if not any(f"ci: {rel}:" in entry for entry in candidates)
    ]
    notes += report.notes
    if ci:
        notes.append(CI_NOTE)
    if generic:
        notes.append(DEFAULTS_NOTE)
    return Resolved(source, commands, notes, candidates, ask, generic)


def render(report: Report, resolved: Resolved) -> str:
    out = [f"source: {resolved.source}"]
    out += [
        f"{role}: {resolved.commands[role]}"
        for role in ("format", "lint", "test")
        if role in resolved.commands
    ]
    out.append(config_line(report, resolved.source))
    seen: set[str] = set()
    for note in resolved.notes:
        if note not in seen:
            seen.add(note)
            out.append(f"note: {note}")
    out += [f"candidate: {entry}" for entry in resolved.candidates]
    if resolved.ask:
        out.append(f"ask: {resolved.ask}")
    return "\n".join(out)


# --- --run and --full ---------------------------------------------------------------------------


def tool_problem(tool: str, flag: str = "--version") -> str | None:
    """Why *tool* cannot run, or None. A tool on PATH that fails `--version` cannot run."""
    if shutil.which(tool) is None:
        return f"{tool} is not on PATH"
    try:
        done = subprocess.run(
            [tool, flag], capture_output=True, check=False, timeout=_VERSION_TIMEOUT
        )
    except (OSError, subprocess.SubprocessError) as error:
        return f"{tool} {flag} could not start: {error}"
    return None if done.returncode == 0 else f"{tool} {flag} exited {done.returncode}"


def _relative(root: Path, name: str) -> str:
    path = Path(name)
    absolute = path if path.is_absolute() else Path.cwd() / path
    if not absolute.exists() and not path.is_absolute():
        absolute = root / path
    try:
        return absolute.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as error:
        raise GateError(f"{name} is outside {root}") from error


def _say(*lines: str) -> None:
    for line in lines:
        print(line, flush=True)


def run_checks(root: Path, skill_dir: Path, names: Sequence[str]) -> int:
    """Format and tidy only: never configure, build or run tests."""
    files = [_relative(root, name) for name in names] if names else None
    report = build_report(root, skill_dir, files)
    if report.not_cpp:
        _say(
            *(
                f"note: {rel} is a .h file with no C++ database entry and no .cpp, .cc or "
                ".cxx beside it, so it is not checked as C++"
                for rel in report.not_cpp
            )
        )
        if not report.units and not report.headers:
            return 0
    problems = [
        p
        for p in (tool_problem("clang-tidy"), tool_problem("run-clang-tidy", "--help"))
        if p
    ]
    if report.format_file:
        problems += [p for p in (tool_problem("clang-format"),) if p]
    if problems:
        raise GateError("; ".join(problems))
    _say(config_line(report, "run"), *(f"note: {note}" for note in report.notes))
    status = 0
    targets = list(dict.fromkeys([*report.units, *report.headers]))
    if report.format_file and targets:
        for style, group in format_groups(report, targets):
            done = subprocess.run(format_argv(style, group), cwd=root, check=False)
            status = 1 if done.returncode != 0 else status
    tidy_status, could_not = _tidy(report, named=bool(names))
    reasons = list(report.unchecked)
    if could_not is not None and (report.units or not report.unchecked):
        reasons.append(could_not)
    if reasons:
        return _give_up(max(status, tidy_status), "; ".join(reasons))
    return max(status, tidy_status)


def _give_up(status: int, reason: str) -> int:
    print(f"resolve_gate.sh: {reason}", file=sys.stderr)
    _say(f"note: {reason}")
    return 1 if status == 1 else 2


def _tidy(report: Report, *, named: bool) -> tuple[int, str | None]:
    """Run each tidy group: 1 when any group failed, and why tidy could not run at all.

    A named file missing from the database is a check that could not be made. In the sweep
    with no files named, a file the build does not compile is skipped with a note.
    """
    database = report.database
    if database is None:
        return (
            0,
            "no compile_commands.json, so tidy cannot run; configure the project first",
        )
    gcc = database.gcc_only()
    if gcc:
        return 0, _gcc_note(database, gcc)
    if not report.units:
        return 0, "no C++ translation unit to tidy among the files given"
    status = 0
    spelled = database.lookup()
    if named:
        missing = [
            rel
            for group in report.groups
            if _runnable(report, group)
            for rel in group.files
            if os.path.realpath(report.root / rel) not in spelled
        ]
        if missing:
            return 0, (
                f"{', '.join(missing)} not in {database.directory}/compile_commands.json, "
                "so tidy cannot check the named files; build them first"
            )
    prefix = report.root.resolve().as_posix()
    ran = False
    for group in report.groups:
        if not _runnable(report, group):
            continue
        paths: list[str] = []
        for rel in group.files:
            found = spelled.get(os.path.realpath(report.root / rel))
            if found is None:
                _say(
                    f"note: {rel} is not in {database.directory}/compile_commands.json; skipped"
                )
            else:
                paths.append(found)
        if not paths:
            continue
        if all(path.startswith(prefix + "/") for path in paths):
            regex = file_regex(prefix, [path[len(prefix) + 1 :] for path in paths])
        else:
            regex = "^(" + "|".join(regex_escape(path) for path in sorted(paths)) + ")$"
        argv = tidy_argv(report, group, str(database.directory), regex)
        done = subprocess.run(
            argv, cwd=report.root, capture_output=True, text=True, check=False
        )
        sys.stdout.write(done.stdout)
        sys.stderr.write(done.stderr)
        ran = True
        status = 1 if done.returncode != 0 else status
        config = report.root / group.config
        if group.kind == "project" and not read_tidy_config(config).warnings_as_errors:
            count = len(re.findall(r": warning: ", done.stdout + done.stderr))
            plural = "" if count == 1 else "s"
            _say(f"note: weak-gate: {count} warning{plural} under {group.config}")
    if not ran:
        return status, "no file to tidy is in compile_commands.json"
    return status, None


def full_gate(report: Report, resolved: Resolved) -> int:
    """Run the resolved format, lint and test lines, in that order, stopping at the first failure."""
    if "lint" not in resolved.commands or "test" not in resolved.commands:
        raise GateError("no gate commands were resolved; see the print-mode ask: line")
    _say(render(report, resolved))
    steps = [
        (role, resolved.commands[role])
        for role in ("format", "lint", "test")
        if role in resolved.commands
    ]
    needed: list[str] = []
    for role, line in steps:
        for segment in line.split("&&"):
            try:
                words = shlex.split(segment)
            except ValueError as error:
                raise GateError(
                    f"the {role} line cannot be split ({error}): {line}"
                ) from error
            if words:
                needed.append(words[0])
    if resolved.generic:
        needed += ["ninja", "clang++", "clang-tidy"]
    problems = [
        problem
        for tool in sorted(set(needed))
        if (problem := _tool_problem(report.root, tool)) is not None
    ]
    if problems:
        raise GateError(f"cannot run the gate: {'; '.join(problems)}")
    for role, line in steps:
        done = subprocess.run(["bash", "-c", line], cwd=report.root, check=False)
        if done.returncode in (126, 127):
            raise GateError(f"the {role} step could not start: {line}")
        if done.returncode != 0:
            print(
                f"resolve_gate.sh: the {role} step failed (exit {done.returncode}): {line}",
                file=sys.stderr,
            )
            return 1
    return 0


def _tool_problem(root: Path, tool: str) -> str | None:
    """Why *tool* cannot run. A known C++ tool must also pass its probe, as in --run."""
    if "/" in tool:
        return None if os.access(root / tool, os.X_OK) else f"{tool} not found"
    flag = PROBED_TOOLS.get(tool)
    if flag is not None:
        return tool_problem(tool, flag)
    return None if shutil.which(tool) is not None else f"{tool} not found"


def cpp_file(root: Path, name: str) -> int:
    """Exit 0 and say why when *name* counts as C++, exit 1 when it does not."""
    rel = _relative(root, name)
    suffix = Path(rel).suffix
    if suffix in SOURCE_SUFFIXES or suffix in HEADER_SUFFIXES:
        _say("cpp: yes")
        return 0
    if suffix == ".h" and is_cpp_header(root, find_database(root), rel):
        _say("cpp: yes")
        return 0
    _say("cpp: no")
    return 1


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="cpp_gate.py")
    _ = parser.add_argument("mode", choices=["print", "run", "full", "cpp-file"])
    _ = parser.add_argument("--root", required=True)
    _ = parser.add_argument("--skill-dir", required=True)
    _ = parser.add_argument("--discovery-status", type=int, default=0)
    _ = parser.add_argument("files", nargs="*")
    args = parser.parse_args(argv)
    mode = str(args.mode)
    root = Path(str(args.root)).resolve()
    skill_dir = Path(str(args.skill_dir))
    files = [str(name) for name in args.files]
    try:
        if mode == "run":
            return run_checks(root, skill_dir, files)
        if mode == "cpp-file":
            if len(files) != 1:
                raise GateError("cpp-file mode takes exactly one file")
            return cpp_file(root, files[0])
        if files:
            raise GateError(f"{mode} mode takes no file arguments")
        report = build_report(root, skill_dir)
        resolved = resolve(report, sys.stdin.read(), int(args.discovery_status))
        if mode == "full":
            return full_gate(report, resolved)
        print(render(report, resolved))
        return 0
    except (GateError, gd.ExplicitError) as error:
        print(f"resolve_gate.sh: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
