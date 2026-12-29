"""The PostToolUse hook body: find the edited file and word the advice."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Final

from html_markup import check_markup
from html_namespaces import xml_document
from html_profile import detect_profile
from html_rules import EPUB_PROFILE, Finding
from html_settings import ProfileError
from json_objects import object_dict

if TYPE_CHECKING:
    from collections.abc import Sequence

OWNED_SUFFIXES: Final = frozenset({".html", ".htm", ".xhtml"})
PATH_KEYS: Final = ("file_path", "filePath", "path", "targetFile", "target_file")
PATCH_KEYS: Final = ("patch", "input", "command", "diff", "content")


def _event_path(payload: object) -> Path | None:
    event = object_dict(payload)
    if event is None:
        return None
    tool_input = object_dict(event.get("tool_input", event.get("toolInput")))
    if tool_input is None:
        return None
    raw = _first_str(tool_input, PATH_KEYS)
    if raw is not None:
        return Path(raw)
    patch = _first_str(tool_input, PATCH_KEYS)
    return None if patch is None else _patch_path(patch)


def _first_str(mapping: dict[str, object], keys: Sequence[str]) -> str | None:
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _patch_path(patch: str) -> Path | None:
    for line in patch.splitlines():
        if line.startswith(("*** Update File:", "*** Add File:")):
            candidate = line.split(":", 1)[1].strip()
            if candidate:
                return Path(candidate)
    return None


def _emit_advisory(path: Path, findings: list[Finding], extra: str) -> None:
    lines = [f"writing-html advisory for {path}:"]
    lines.extend(finding.render() for finding in findings)
    if extra:
        lines.append(extra)
    lines.append("Hooks are advisory and never establish DONE.")
    message = "\n".join(lines)
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": message,
            }
        },
        sys.stdout,
    )
    sys.stdout.write("\n")


def _read_and_check(path: Path) -> tuple[list[Finding], bool]:
    """Return the findings, and whether the file must also parse as XML."""
    must_parse = path.suffix.lower() == ".xhtml"
    try:
        text = path.read_text(encoding="utf-8")
        profile = detect_profile(path, text)
    except UnicodeDecodeError:
        return [Finding(1, "encoding", "file is not valid UTF-8")], must_parse
    except (OSError, ProfileError) as exc:
        return [Finding(1, "profile", str(exc))], must_parse
    findings = check_markup(text, profile=profile)
    epub_xml = profile == EPUB_PROFILE and xml_document(path, text)
    return findings, must_parse or epub_xml


def run_hook() -> int:
    try:
        payload: object = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    path = _event_path(payload)
    if path is None or path.suffix.lower() not in OWNED_SUFFIXES or not path.is_file():
        return 0
    findings, must_parse = _read_and_check(path)
    extra = _xmllint(path) if must_parse else ""
    if findings or extra:
        _emit_advisory(path, findings, extra)
    return 0


def _xmllint(path: Path) -> str:
    binary = shutil.which("xmllint")
    if binary is None:
        return "xmllint is missing; XHTML well-formedness was not checked"
    result = subprocess.run(
        [binary, "--noout", "--nonet", str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        return ""
    detail = (result.stderr or result.stdout).strip()
    return f"xmllint: {detail}" if detail else "xmllint: XHTML is not well-formed"
