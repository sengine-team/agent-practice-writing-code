# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_evidence.py.tmpl
# Regenerate with: just hooks
"""Evidence of a gate the resolver cannot name: scripts, CI steps and documented commands.

Imported by gate_discovery.py from the same folder; it reads files and runs nothing.
"""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING

from gate_profiles import (
    CI_FILES,
    DOC_FILES,
    MAX_CI,
    MAX_DOC,
    SCRIPT_DIRS,
    SCRIPT_ROLE,
    SHELL_SCRIPT_ROLE,
    command_words,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

_ROLE_NAMES = {
    "syntax-check": "syntax",
    "check-syntax": "syntax",
    "format-check": "format",
    "check-format": "format",
    "shfmt-check": "format",
    "fmt-check": "format",
    "types": "typecheck",
    "type-check": "typecheck",
    "tests": "test",
    "fmt": "format",
    "check": "gate",
    "ci": "gate",
}
_CI_COMMAND_KEY = re.compile(r"^(?:-\s+)*(?:(?:run|script|command|commands|cmd):\s*)?")
_RELEVANT_HEADING = re.compile(
    r"test|lint|check|develop|contribut|build", re.IGNORECASE
)


def _is_script(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def script_candidates(root: Path, lang: str = "") -> dict[str, list[str]]:
    roles: dict[str, list[str]] = {}
    for directory in SCRIPT_DIRS:
        base = root / directory
        if not base.is_dir():
            continue
        for item in sorted(base.iterdir()):
            pattern = SHELL_SCRIPT_ROLE if lang in {"bash", "posix"} else SCRIPT_ROLE
            match = pattern.match(item.stem.lower()) if _is_script(item) else None
            if match is None:
                continue
            stem = match.group(1).replace("_", "-")
            role = _ROLE_NAMES.get(stem, stem)
            roles.setdefault(role, []).append(f"./{directory}/{item.name}")
    return roles


def ci_candidates(root: Path, lang: str) -> list[str]:
    words = command_words(lang)
    entries = (
        f"ci: {path.relative_to(root).as_posix()}: {text}"
        for path in _ci_paths(root)
        for text in _ci_commands(path)
        if words.search(text)
    )
    return _first_unique(entries, MAX_CI)


def _ci_paths(root: Path) -> list[Path]:
    workflows = root / ".github/workflows"
    files = sorted(workflows.glob("*.y*ml")) if workflows.is_dir() else []
    return files + [root / rel for rel in CI_FILES if (root / rel).is_file()]


def _ci_commands(path: Path) -> Iterator[str]:
    """Yield what each line of a CI file would run, without its key or quotes."""
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        text = raw.strip()
        if text.startswith(("#", "uses:", "name:", "- name:", "- uses:")):
            continue
        text = _CI_COMMAND_KEY.sub("", text).strip().strip("|>-").strip().strip("\"'")
        if text and not re.match(r"^[\w.-]+:(\s|$)", text):
            yield text


def doc_candidates(root: Path, lang: str) -> list[str]:
    words = command_words(lang)
    entries = (
        f"doc: {rel} under '{heading}': {text}"
        for rel in DOC_FILES
        if (root / rel).is_file()
        for heading, text in _doc_commands(root / rel)
        if text and words.search(text)
    )
    return _first_unique(entries, MAX_DOC)


def _doc_commands(path: Path) -> Iterator[tuple[str, str]]:
    """Yield the code under each heading about testing or building."""
    heading, fence = "", False
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if raw.startswith("```"):
            fence = not fence
        elif raw.startswith("#") and not fence:
            heading = raw.lstrip("# ").strip()
        elif _RELEVANT_HEADING.search(heading):
            whole_line = fence or raw.startswith("    ")
            texts = [raw.strip()] if whole_line else re.findall(r"`([^`]+)`", raw)
            for text in texts:
                yield heading, text.removeprefix("$ ").strip()


def _first_unique(entries: Iterable[str], limit: int) -> list[str]:
    """Return the first distinct entries, reading no further than the limit needs."""
    found: list[str] = []
    for entry in entries:
        if entry not in found:
            found.append(entry)
        if len(found) >= limit:
            break
    return found
