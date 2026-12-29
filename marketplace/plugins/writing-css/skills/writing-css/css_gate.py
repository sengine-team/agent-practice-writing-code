"""Resolve and run the writing-css stylelint and biome gate."""

from __future__ import annotations

import shlex
import subprocess
import sys
import tomllib
from pathlib import Path

# The launcher runs this file with python3 -I, which leaves its folder off the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from css_check import check_text
from css_profile import css_files, project_profile
from css_tools import config_for, tool_command, tool_path

STYLELINT_FLAGS = (
    "--report-needless-disables",
    "--report-invalid-scope-disables",
    "--report-descriptionless-disables",
)
UNREADABLE = (OSError, UnicodeError, tomllib.TOMLDecodeError)


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: css_gate.py <root> | --run <root> [file ...]", file=sys.stderr)
        return 2
    if argv[0] == "--run":
        return _run(argv[1:])
    return _print_gate(Path(argv[0]))


def _print_gate(root: Path) -> int:
    if not root.exists():
        print(f"error: path does not exist: {root}", file=sys.stderr)
        return 2
    try:
        profile = project_profile(root)
    except UNREADABLE as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    config = config_for(profile)
    targets = [str(path) for path in css_files(root)] or [str(root)]
    print(f"root: {root.resolve()}")
    print(f"profile: {profile}")
    print(
        "lint: "
        + " ".join(
            [
                shlex.quote(tool_command("stylelint")),
                "--config",
                shlex.quote(str(config)),
                *STYLELINT_FLAGS,
                *[shlex.quote(item) for item in targets],
            ]
        )
    )
    print(
        "format: "
        + " ".join(
            [
                shlex.quote(tool_command("biome")),
                "check",
                *[shlex.quote(item) for item in targets],
            ]
        )
    )
    print("test: none")
    return 0


def _run(argv: list[str]) -> int:
    prepared = _prepare_run(argv)
    if isinstance(prepared, int):
        return prepared
    files, profile, status = prepared
    return _run_tools(files, profile, status)


def _prepare_run(argv: list[str]) -> tuple[list[Path], str, int] | int:
    if not argv:
        print("usage: css_gate.py --run <root> [file ...]", file=sys.stderr)
        return 2
    root = Path(argv[0])
    if not root.exists():
        print(f"error: path does not exist: {root}", file=sys.stderr)
        return 2
    files = [Path(item) for item in argv[1:]] or css_files(root)
    if not files:
        print("error: no CSS files", file=sys.stderr)
        return 2
    try:
        profile = project_profile(root)
        status = _fallback(files, profile)
    except UNREADABLE as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if status == 2:
        return 2
    return files, profile, status


def _run_tools(files: list[Path], profile: str, status: int) -> int:
    stylelint = tool_path("stylelint")
    biome = tool_path("biome")
    if stylelint is None or biome is None:
        print("error: stylelint v18+ and biome are required for --run", file=sys.stderr)
        return 2 if status == 0 else status
    lint = subprocess.run(
        [
            stylelint,
            "--config",
            str(config_for(profile)),
            *STYLELINT_FLAGS,
            *[str(path) for path in files],
        ],
        check=False,
    )
    fmt = subprocess.run(
        [biome, "check", *[str(path) for path in files]],
        check=False,
    )
    return _map_tool_status(lint.returncode, fmt.returncode, status)


def _map_tool_status(lint_code: int, format_code: int, status: int) -> int:
    if lint_code not in {0, 2} or format_code not in {0, 1}:
        return 2
    if lint_code or format_code:
        return 1
    return status


def _fallback(files: list[Path], profile: str) -> int:
    failed = False
    for path in files:
        if not path.is_file():
            print(f"error: CSS file does not exist: {path}", file=sys.stderr)
            return 2
        text = path.read_text(encoding="utf-8")
        for finding in check_text(text, profile=profile):
            print(f"{path}:{finding.line}: {finding.code}: {finding.message}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
