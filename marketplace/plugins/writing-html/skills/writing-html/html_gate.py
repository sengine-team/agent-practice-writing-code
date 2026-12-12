"""HTML5/XHTML gate: html-validate, xmllint, ast-grep, and lychee."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
FAST_CHECK = PLUGIN_ROOT / "hooks" / "common" / "html_fast_check.py"
OWNED = frozenset({".html", ".htm", ".xhtml"})
SKIP_DIRS = frozenset({".git", ".hg", ".svn", "node_modules", ".venv", "dist"})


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
    files = _collect(root, []) if root.is_dir() else []
    chosen, html_files, status = _print_profiles(root, files or [], profile)
    if status != 0:
        return status
    sys.stdout.write(f"root: {root}\n")
    sys.stdout.write(f"profile: {chosen}\n")
    sys.stdout.write("fast: python3 html_fast_check.py <file>\n")
    if html_files:
        sys.stdout.write(_tool_line("html-validate", "html-validate <html files>"))
    elif chosen in {"epub-xhtml5-se", "mixed"}:
        sys.stdout.write("note: html-validate skipped for epub-xhtml5-se\n")
    else:
        sys.stdout.write(_tool_line("html-validate", "html-validate <html files>"))
    sys.stdout.write(_tool_line("xmllint", "xmllint --noout --nonet <xml files>"))
    sys.stdout.write(_tool_line("ast-grep", "ast-grep scan --inline-rules <files>"))
    sys.stdout.write(
        _tool_line("lychee", "lychee --offline --include-fragments <files>")
    )
    return 0


def _print_profiles(
    root: Path, files: Sequence[Path], profile: str | None
) -> tuple[str, list[Path], int]:
    if not files:
        chosen, status = _root_profile(root, profile)
        return chosen, [], status
    detected, status = _detect_files(files, profile)
    if status != 0:
        return "", [], status
    chosen = _shared_profile({path: item[0] for path, item in detected.items()})
    return chosen, _html_validate_files(files, detected), 0


def _usable(name: str) -> bool:
    binary = shutil.which(name)
    if binary is None:
        return False
    result = subprocess.run(
        [binary, "--version"], check=False, capture_output=True, text=True
    )
    return result.returncode == 0


def _tool_line(name: str, command: str) -> str:
    if not _usable(name):
        return f"note: {name} not found; skipped\n"
    return f"{command}\n"


def run_checks(root: Path, selected: Sequence[Path], profile: str | None) -> int:
    if not root.is_dir():
        sys.stderr.write(f"html_gate.py: project root is not a directory: {root}\n")
        return 2
    files = _collect(root, selected)
    if files is None:
        return 2
    if not files:
        sys.stdout.write("note: no HTML or XHTML files found\n")
        return 0
    detected, status = _detect_files(files, profile)
    if status != 0:
        return status
    chosen = _shared_profile({path: item[0] for path, item in detected.items()})
    sys.stdout.write(f"profile: {chosen}\n")
    findings, incomplete = _run_markup_tools(files, detected, profile)
    if findings:
        return 1
    if incomplete:
        sys.stdout.write("incomplete: required tool missing\n")
        return 2
    sys.stdout.write("html gate: requested checks passed\n")
    return 0


def _detect_files(
    files: Sequence[Path], profile: str | None
) -> tuple[dict[Path, tuple[str, bool]], int]:
    detected: dict[Path, tuple[str, bool]] = {}
    for path in files:
        info, status = _file_profile(path, profile)
        if status != 0:
            return {}, status
        detected[path] = info
    return detected, 0


def _html_validate_files(
    files: Sequence[Path], detected: dict[Path, tuple[str, bool]]
) -> list[Path]:
    return [
        path
        for path in files
        if path.suffix.lower() in {".html", ".htm"}
        and detected[path][0] != "epub-xhtml5-se"
    ]


def _xml_files(
    files: Sequence[Path], detected: dict[Path, tuple[str, bool]]
) -> list[Path]:
    return [
        path
        for path in files
        if path.suffix.lower() == ".xhtml"
        or (detected[path][0] == "epub-xhtml5-se" and detected[path][1])
    ]


def _run_markup_tools(
    files: Sequence[Path],
    detected: dict[Path, tuple[str, bool]],
    profile: str | None,
) -> tuple[int, int]:
    findings = 0
    incomplete = 0
    for path in files:
        findings += _fast(path, profile)
    html_files = _html_validate_files(files, detected)
    if html_files:
        findings += _optional("html-validate", ["html-validate", *_paths(html_files)])
    elif any(item[0] == "epub-xhtml5-se" for item in detected.values()):
        sys.stdout.write("note: html-validate skipped for epub-xhtml5-se\n")
    xml_status = _xmllint(_xml_files(files, detected))
    if xml_status == 2:
        incomplete = 1
    else:
        findings += xml_status
    findings += _ast_grep(files)
    findings += _optional(
        "lychee",
        ["lychee", "--offline", "--include-fragments", "--no-progress", *_paths(files)],
    )
    return findings, incomplete


def _root_profile(root: Path, profile: str | None) -> tuple[str, int]:
    command = [sys.executable, "-I", str(FAST_CHECK)]
    if profile:
        command.extend(["--profile", profile])
    command.extend(["--print-root-profile", str(root)])
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        return "", 2
    return result.stdout.strip(), 0


def _file_profile(path: Path, profile: str | None) -> tuple[tuple[str, bool], int]:
    command = [sys.executable, "-I", str(FAST_CHECK)]
    if profile:
        command.extend(["--profile", profile])
    command.extend(["--print-profile", str(path)])
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        return ("", False), 2
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if len(lines) != 2:
        sys.stderr.write("html_gate.py: profile probe returned incomplete output\n")
        return ("", False), 2
    return (lines[0], lines[1] == "xml"), 0


def _shared_profile(profiles: dict[Path, str]) -> str:
    names = set(profiles.values())
    if len(names) == 1:
        return next(iter(names))
    return "mixed"


def _collect(root: Path, selected: Sequence[Path]) -> list[Path] | None:
    if selected:
        files: list[Path] = []
        rejected = False
        for item in selected:
            path = item if item.is_absolute() else (root / item)
            if not path.is_file() or path.suffix.lower() not in OWNED:
                sys.stderr.write(f"html_gate.py: not an HTML file: {path}\n")
                rejected = True
                continue
            files.append(path.resolve())
        if rejected:
            return None
        return files
    found: list[Path] = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if any(part in SKIP_DIRS for part in relative.parts):
            continue
        if path.is_file() and path.suffix.lower() in OWNED:
            found.append(path)
    return sorted(found)


def _paths(files: Sequence[Path]) -> list[str]:
    return [str(path) for path in files]


def _fast(path: Path, profile: str | None) -> int:
    command = [sys.executable, "-I", str(FAST_CHECK)]
    if profile:
        command.extend(["--profile", profile])
    command.append(str(path))
    result = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.stdout:
        sys.stdout.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    if result.returncode not in {0, 1}:
        return 1
    return 1 if result.returncode == 1 else 0


def _optional(name: str, command: Sequence[str]) -> int:
    if len(command) < 2 and name != "html-validate":
        return 0
    if name == "html-validate" and len(command) == 1:
        return 0
    if not _usable(name):
        sys.stdout.write(f"note: {name} not found; skipped\n")
        return 0
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    output = (result.stdout or "") + (result.stderr or "")
    if output:
        sys.stdout.write(output if output.endswith("\n") else output + "\n")
    if result.returncode == 0:
        return 0
    sys.stdout.write(f"{name}: exit {result.returncode}\n")
    return 1


def _xmllint(files: Sequence[Path]) -> int:
    if not files:
        return 0
    binary = shutil.which("xmllint")
    if binary is None or not _usable("xmllint"):
        sys.stdout.write("note: xmllint not found; XHTML well-formedness incomplete\n")
        return 2
    failed = 0
    for path in files:
        result = subprocess.run(
            [binary, "--noout", "--nonet", str(path)],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            sys.stdout.write(f"{path}: xmllint: {detail}\n")
            failed = 1
    return failed


def _ast_grep(files: Sequence[Path]) -> int:
    binary = shutil.which("ast-grep")
    if binary is None or not _usable("ast-grep"):
        sys.stdout.write("note: ast-grep not found; skipped\n")
        return 0
    if not files:
        return 0
    result = subprocess.run(
        [
            binary,
            "scan",
            "--inline-rules",
            "id: html-js-url\nlanguage: html\nrule:\n  pattern: javascript:$X\n",
            *_paths(files),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    output = (result.stdout or "") + (result.stderr or "")
    if output:
        sys.stdout.write(output if output.endswith("\n") else output + "\n")
    if result.returncode in {0, 1}:
        return 1 if result.returncode == 1 and result.stdout.strip() else 0
    sys.stdout.write(f"note: ast-grep exited {result.returncode}; skipped\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
