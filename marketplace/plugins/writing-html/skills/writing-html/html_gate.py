"""HTML5/XHTML gate: html-validate, xmllint, ast-grep, and lychee."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

# The launcher runs this file with python3 -I, which leaves its folder off the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from html_files import collect
from html_profiles import (
    detect_files,
    root_profile,
    run_fast_check,
    shared_profile,
)
from html_tools import (
    HTML_VALIDATE_LINE,
    OTHER_LINES,
    ast_grep,
    html_validate,
    lychee,
    tool_line,
    xmllint,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from html_profiles import Detected

EPUB = "epub-xhtml5-se"
SKIPPED_FOR_EPUB = "note: html-validate skipped for epub-xhtml5-se\n"


def main(argv: Sequence[str]) -> int:
    args = list(argv[1:])
    if not args or args[0] in {"-h", "--help"}:
        sys.stdout.write(
            "usage: html_gate.py [--run|--full] [--profile NAME] ROOT [FILE ...]\n"
            "Prints the gate with no flags. --run checks markup. --full is the same backstop.\n"
        )
        return 0 if args else 2
    profile, args, error = _split_profile(args)
    if error:
        sys.stderr.write(f"html_gate.py: {error}\n")
        return 2
    mode = "print"
    if args and args[0] in {"--run", "--full"}:
        mode = "run" if args[0] == "--run" else "full"
        args = args[1:]
    if not args:
        sys.stderr.write("html_gate.py: project root is required\n")
        return 2
    root = Path(args[0]).resolve()
    files = [Path(item) for item in args[1:]]
    if mode == "print":
        return _print_gate(root, profile)
    return run_checks(root, files, profile)


def _split_profile(args: Sequence[str]) -> tuple[str | None, list[str], str]:
    items = list(args)
    if "--profile" not in items:
        return None, items, ""
    index = items.index("--profile")
    if index + 1 >= len(items):
        return None, items, "missing --profile value"
    value = items[index + 1]
    return value, items[:index] + items[index + 2 :], ""


def _print_gate(root: Path, profile: str | None) -> int:
    files = (collect(root, []) if root.is_dir() else None) or []
    chosen, html_files, status = _print_profiles(root, files, profile)
    if status != 0:
        return status
    sys.stdout.write(f"root: {root}\n")
    sys.stdout.write(f"profile: {chosen}\n")
    sys.stdout.write("fast: python3 html_fast_check.py <file>\n")
    if html_files or chosen not in {EPUB, "mixed"}:
        sys.stdout.write(tool_line(*HTML_VALIDATE_LINE))
    else:
        sys.stdout.write(SKIPPED_FOR_EPUB)
    for name, command in OTHER_LINES:
        sys.stdout.write(tool_line(name, command))
    return 0


def _print_profiles(
    root: Path, files: Sequence[Path], profile: str | None
) -> tuple[str, list[Path], int]:
    if not files:
        chosen, status = root_profile(root, profile)
        return chosen, [], status
    detected, status = detect_files(files, profile)
    if status != 0:
        return "", [], status
    chosen = shared_profile(detected)
    return chosen, _html_validate_files(files, detected), 0


def run_checks(root: Path, selected: Sequence[Path], profile: str | None) -> int:
    if not root.is_dir():
        sys.stderr.write(f"html_gate.py: project root is not a directory: {root}\n")
        return 2
    files = collect(root, selected)
    if files is None:
        return 2
    if not files:
        sys.stdout.write("note: no HTML or XHTML files found\n")
        return 0
    detected, status = detect_files(files, profile)
    return status or _check_files(files, detected, profile)


def _check_files(files: Sequence[Path], detected: Detected, profile: str | None) -> int:
    sys.stdout.write(f"profile: {shared_profile(detected)}\n")
    findings, incomplete = _run_markup_tools(files, detected, profile)
    if findings:
        return 1
    if incomplete:
        sys.stdout.write("incomplete: required tool missing\n")
        return 2
    sys.stdout.write("html gate: requested checks passed\n")
    return 0


def _html_validate_files(files: Sequence[Path], detected: Detected) -> list[Path]:
    return [
        path
        for path in files
        if path.suffix.lower() in {".html", ".htm"} and detected[path][0] != EPUB
    ]


def _xml_files(files: Sequence[Path], detected: Detected) -> list[Path]:
    return [
        path
        for path in files
        if path.suffix.lower() == ".xhtml"
        or (detected[path][0] == EPUB and detected[path][1])
    ]


def _run_markup_tools(
    files: Sequence[Path], detected: Detected, profile: str | None
) -> tuple[int, bool]:
    """Return how many checks found something, and whether xmllint was missing."""
    findings = sum(run_fast_check(path, profile) for path in files)
    html_files = _html_validate_files(files, detected)
    if html_files:
        findings += html_validate(html_files)
    elif any(name == EPUB for name, _xml in detected.values()):
        sys.stdout.write(SKIPPED_FOR_EPUB)
    xml_status = xmllint(_xml_files(files, detected))
    missing = xml_status == 2
    findings += 0 if missing else xml_status
    findings += ast_grep(files)
    findings += lychee(files)
    return findings, missing


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
