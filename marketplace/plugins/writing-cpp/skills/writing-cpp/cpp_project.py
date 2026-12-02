"""Reading a C++ project's rules for cpp_gate.py: constants, [[overrides]] and .clang-tidy.

The compile database is in cpp_database.py and file discovery is in cpp_files.py.
"""

from __future__ import annotations

import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_discovery as gd

if TYPE_CHECKING:
    from collections.abc import Sequence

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
BARE_NOLINT: Final = re.compile(r"\bNOLINT(?:NEXTLINE|BEGIN)?\b(?!\s*\()")

Exceptions = Literal["allowed", "forbidden", "unknown"]


class GateError(Exception):
    """The gate cannot run as configured; exit 2 with this message."""


# --- reading the project ------------------------------------------------------------------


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


def as_strings(value: object) -> list[str]:
    """The string items of a list, or an empty list for any other value."""
    if not isinstance(value, list):
        return []
    return [item for item in cast("list[object]", value) if isinstance(item, str)]


def as_mapping(value: object) -> dict[str, object]:
    """A dict with string keys, or an empty dict for any other value."""
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast("dict[object, object]", value).items()}


def _override_items(path: Path) -> list[object]:
    """The raw [[overrides]] array from the conventions file, or an empty list."""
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
    return cast("list[object]", raw)


def _checked_value(root: Path, where: str, key: str, value: object) -> str:
    """The override's value, after the checks that depend on its key."""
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
    return value


def _override_entry(root: Path, where: str, item: object) -> Override:
    """One [[overrides]] table, validated."""
    entry = as_mapping(item)
    if not entry:
        raise GateError(f"{where} is not a table with key, scope and reason")
    unknown = sorted(set(entry) - OVERRIDE_FIELDS)
    if unknown:
        raise GateError(f"{where} has unknown fields: {', '.join(unknown)}")
    for name in ("key", "scope", "reason"):
        text = entry.get(name)
        if not isinstance(text, str) or not text.strip():
            raise GateError(f"{where} is missing {name}")
    key = str(entry["key"])
    value = _checked_value(root, where, key, entry.get("value", ""))
    return Override(key, str(entry["scope"]), str(entry["reason"]), value)


def read_overrides(root: Path) -> list[Override]:
    """The [[overrides]] table. Any entry outside the allowed shape is an error."""
    path = gd.find_conventions(root, "cpp")
    if path is None:
        return []
    return [
        _override_entry(root, f"{path.name} [[overrides]] entry {number}", item)
        for number, item in enumerate(_override_items(path), start=1)
    ]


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


def _quoted_scalar(text: str, later: Sequence[str]) -> str:
    """A quoted value that may continue on the lines after the key."""
    quote, body = text[0], text[1:]
    rest = iter(later)
    while quote not in body:
        body += " " + next(rest, quote).strip()
    return body.split(quote)[0]


def _block_list(later: Sequence[str]) -> str:
    """The indented lines under a key, flattened to one string."""
    block: list[str] = []
    for following in later:
        if following.strip() and not following[:1].isspace():
            break
        block.append(following.strip().removeprefix("- ").strip())
    return " ".join(part for part in block if part)


def _yaml_value(lines: Sequence[str], key: str) -> str | None:
    """A top-level scalar or list from a .clang-tidy file, flattened to one string."""
    pattern = re.compile(rf"^{key}\s*:\s*(.*)$")
    for index, line in enumerate(lines):
        match = pattern.match(line)
        if match is None:
            continue
        text = match.group(1).split(" #")[0].strip()
        later = lines[index + 1 :]
        if text[:1] in ("'", '"'):
            return _quoted_scalar(text, later)
        if text and text not in (">", "|", ">-", "|-"):
            return text
        return _block_list(later)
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
