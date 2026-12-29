"""Run the writing-js gate: oxlint, node --check, optional tsc --checkJs."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from js_files import materialize, owned_files
from js_oxlint import lint_one, require_oxlint
from js_typecheck import node_one, run_tsc

USAGE = (
    "usage: js_gate.py --lint-file <file> | --run-file <file> | --run <dir> | "
    "--lint <dir> | --typecheck <dir>"
)
FILE_MODES = {"--lint-file", "--run-file"}
FOLDER_MODES = {"--run", "--lint", "--typecheck"}


def _scan_paths(paths: list[Path], *, also_node_check: bool) -> tuple[list[str], bool]:
    findings: list[str] = []
    infra = False
    with tempfile.TemporaryDirectory(prefix="writing-js-") as tmp:
        work = Path(tmp)
        for path in paths:
            for lint_path, origin, start_line in materialize(path, work):
                lint_findings, lint_infra = lint_one(lint_path, origin, start_line)
                findings.extend(lint_findings)
                infra = infra or lint_infra
                if lint_infra or not also_node_check:
                    continue
                node_findings, node_infra = node_one(lint_path, origin)
                findings.extend(node_findings)
                infra = infra or node_infra
    return findings, infra


def _finish(findings: list[str], infra: bool) -> int:
    for line in findings:
        print(line)
    if infra and not findings:
        return 2
    if findings:
        return 1
    return 0


def lint_paths(paths: list[Path]) -> int:
    if not require_oxlint():
        return 2
    findings, infra = _scan_paths(paths, also_node_check=False)
    return _finish(findings, infra)


def check_paths(paths: list[Path], *, project_root: Path | None) -> int:
    if not require_oxlint():
        return 2
    findings, infra = _scan_paths(paths, also_node_check=True)
    if project_root is not None:
        tsc_status, tsc_out = run_tsc(project_root)
        if tsc_out:
            print(tsc_out)
        if tsc_status == 1:
            findings.append(tsc_out or "tsc --checkJs failed")
    return _finish(findings, infra)


def _file_arg(argv: list[str], flag: str) -> Path | int:
    if len(argv) != 3:
        print(f"usage: js_gate.py {flag} <file>", file=sys.stderr)
        return 2
    if argv[2].startswith("-"):
        print("js_gate.py: refusing path that begins with '-'", file=sys.stderr)
        return 2
    path = Path(argv[2])
    if not path.is_file():
        print(f"js_gate.py: no such file: {path}", file=sys.stderr)
        return 2
    return path.resolve()


def _folder_arg(argv: list[str], flag: str) -> Path | int:
    if len(argv) != 3:
        print(f"usage: js_gate.py {flag} <dir>", file=sys.stderr)
        return 2
    root = Path(argv[2]).resolve()
    if not root.is_dir():
        print(f"js_gate.py: no such directory: {root}", file=sys.stderr)
        return 2
    return root


def _check_file(argv: list[str], mode: str) -> int:
    path = _file_arg(argv, mode)
    if isinstance(path, int):
        return path
    return (
        lint_paths([path])
        if mode == "--lint-file"
        else check_paths([path], project_root=None)
    )


def _check_folder(argv: list[str], mode: str) -> int:
    root = _folder_arg(argv, mode)
    if isinstance(root, int):
        return root
    files = owned_files(root)
    return (
        lint_paths(files) if mode == "--lint" else check_paths(files, project_root=root)
    )


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) > 1 else None
    if mode in FILE_MODES:
        return _check_file(argv, mode)
    if mode in FOLDER_MODES:
        return _check_folder(argv, mode)
    print(
        USAGE if mode is None else f"js_gate.py: unknown mode {mode}", file=sys.stderr
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
