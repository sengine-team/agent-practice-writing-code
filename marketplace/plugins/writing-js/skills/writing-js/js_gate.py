"""Run the writing-js gate: oxlint, node --check, optional tsc --checkJs."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TypeGuard

from extract_html_scripts import extract_scripts

_SKILL_DIR = Path(__file__).resolve().parent
_OXLINT_CONFIG = _SKILL_DIR / "oxlintrc.json"
_JS_SUFFIXES = {".js", ".mjs", ".cjs"}
_OWNED_SUFFIXES = _JS_SUFFIXES | {".html"}


def _is_object_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def _is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _object_dict(value: object) -> dict[str, object] | None:
    if not _is_object_dict(value):
        return None
    return value


def _mise_oxlint_bins() -> list[Path]:
    root = Path.home() / ".local/share/mise/installs/npm-oxlint"
    if not root.is_dir():
        return []
    found: list[Path] = []
    for install in sorted(root.iterdir(), reverse=True):
        candidate = install / "node_modules" / ".bin" / "oxlint"
        if candidate.is_file():
            found.append(candidate)
    return found


def _oxlint_candidates() -> list[str]:
    candidates: list[str] = []
    override = os.environ.get("WRITING_JS_OXLINT")
    if override:
        candidates.append(override)
    found = shutil.which("oxlint")
    if found and "/mise/shims/" not in found:
        candidates.append(found)
    candidates.extend(str(path) for path in _mise_oxlint_bins())
    unique: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        path = Path(candidate)
        if not path.is_file() or not os.access(path, os.X_OK):
            continue
        resolved = str(path.resolve())
        if resolved in seen:
            continue
        seen.add(resolved)
        unique.append(str(path))
    return unique


def _run(
    command: list[str], *, cwd: Path | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        cwd=cwd,
        check=False,
    )


def _owned_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(
            part in {".git", "node_modules", "dist", "coverage"} for part in path.parts
        ):
            continue
        if path.suffix.lower() in _OWNED_SUFFIXES:
            files.append(path)
    return files


def _materialize(path: Path, work: Path) -> list[tuple[Path, Path, int]]:
    suffix = path.suffix.lower()
    if suffix in _JS_SUFFIXES:
        return [(path, path, 1)]
    if suffix != ".html":
        return []
    bodies: list[tuple[Path, Path, int]] = []
    html_dir = path.parent
    for index, script in enumerate(extract_scripts(path)):
        src = script.get("src")
        start_line = script.get("start_line")
        source = script.get("source")
        if not isinstance(start_line, int):
            continue
        if (
            isinstance(src, str)
            and src
            and "://" not in src
            and not src.startswith("//")
        ):
            local = (html_dir / src).resolve()
            if local.is_file() and local.suffix.lower() in _JS_SUFFIXES:
                bodies.append((local, path, 1))
            continue
        if not isinstance(source, str) or not source.strip():
            continue
        extracted = work / f"{path.stem}.script{index}.js"
        extracted.write_text(source, encoding="utf-8")
        bodies.append((extracted, path, start_line))
    return bodies


def _oxlint_file(lint_path: Path) -> tuple[int, list[dict[str, object]], str]:
    last_error = "oxlint could not be run"
    for oxlint in _oxlint_candidates():
        result = _run(
            [oxlint, "-c", str(_OXLINT_CONFIG), "-f", "json", "--", str(lint_path)]
        )
        if result.returncode not in {0, 1}:
            last_error = result.stderr or result.stdout or last_error
            continue
        diagnostics: list[dict[str, object]] = []
        try:
            payload: object = json.loads(result.stdout or "{}")
        except json.JSONDecodeError:
            last_error = result.stdout
            continue
        parsed = _object_dict(payload)
        raw = parsed.get("diagnostics") if parsed is not None else None
        if _is_object_list(raw):
            for item in raw:
                mapped = _object_dict(item)
                if mapped is not None and mapped.get("severity") == "error":
                    diagnostics.append(mapped)
        status = 1 if diagnostics or result.returncode == 1 else 0
        return status, diagnostics, result.stdout
    return 2, [], last_error


def _format_diagnostic(
    item: dict[str, object],
    *,
    origin: Path,
    start_line: int,
) -> str:
    code = str(item.get("code", "oxlint"))
    message = str(item.get("message", ""))
    line = 1
    labels = item.get("labels")
    if _is_object_list(labels) and labels:
        first = _object_dict(labels[0])
        if first is not None:
            span = _object_dict(first.get("span"))
            if span is not None and isinstance(span.get("line"), int):
                line_value = span["line"]
                if isinstance(line_value, int):
                    line = line_value
    mapped = start_line + line - 1 if start_line > 1 else line
    return f"{origin}:{mapped}: {code}: {message}"


def _node_check(path: Path) -> tuple[int, str]:
    node = shutil.which("node")
    if node is None:
        return 2, "node is not on PATH"
    result = _run([node, "--check", str(path)])
    if result.returncode == 0:
        return 0, ""
    return 1, (result.stderr or result.stdout).rstrip()


def _checkjs_enabled(root: Path) -> bool:
    for name in ("jsconfig.json", "tsconfig.json"):
        config = root / name
        if not config.is_file():
            continue
        try:
            parsed: object = json.loads(config.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        data = _object_dict(parsed)
        if data is None:
            continue
        options = _object_dict(data.get("compilerOptions"))
        if options is not None and options.get("checkJs") is True:
            return True
    return False


def _tsc_bin(root: Path) -> str | None:
    local = root / "node_modules" / ".bin" / "tsc"
    if local.is_file():
        return str(local)
    return shutil.which("tsc")


def _run_tsc(root: Path) -> tuple[int, str]:
    if not _checkjs_enabled(root):
        return 0, "note: checkJs is off; skipping tsc"
    tsc = _tsc_bin(root)
    if tsc is None:
        return 0, "note: tsc is not available; skipping optional JSDoc check"
    result = _run(
        [tsc, "--allowJs", "--checkJs", "--noEmit", "--pretty", "false"],
        cwd=root,
    )
    if result.returncode == 0:
        return 0, ""
    return 1, (result.stdout or result.stderr).rstrip()


def _require_oxlint() -> bool:
    if _oxlint_candidates():
        return True
    print("js_gate.py: oxlint could not be run; not a violation", file=sys.stderr)
    return False


def _lint_one(lint_path: Path, origin: Path, start_line: int) -> tuple[list[str], bool]:
    status, diagnostics, raw = _oxlint_file(lint_path)
    if status == 2:
        print(raw, file=sys.stderr)
        return [], True
    findings = [
        _format_diagnostic(item, origin=origin, start_line=start_line)
        for item in diagnostics
    ]
    return findings, False


def _node_one(lint_path: Path, origin: Path) -> tuple[list[str], bool]:
    node_status, node_out = _node_check(lint_path)
    if node_status == 2:
        print(node_out, file=sys.stderr)
        return [], True
    if node_status == 1:
        return [f"{origin}: node --check: {node_out}"], False
    return [], False


def _scan_paths(paths: list[Path], *, also_node_check: bool) -> tuple[list[str], bool]:
    findings: list[str] = []
    infra = False
    with tempfile.TemporaryDirectory(prefix="writing-js-") as tmp:
        work = Path(tmp)
        for path in paths:
            for lint_path, origin, start_line in _materialize(path, work):
                lint_findings, lint_infra = _lint_one(lint_path, origin, start_line)
                findings.extend(lint_findings)
                infra = infra or lint_infra
                if lint_infra or not also_node_check:
                    continue
                node_findings, node_infra = _node_one(lint_path, origin)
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
    if not _require_oxlint():
        return 2
    findings, infra = _scan_paths(paths, also_node_check=False)
    return _finish(findings, infra)


def check_paths(paths: list[Path], *, project_root: Path | None) -> int:
    if not _require_oxlint():
        return 2
    findings, infra = _scan_paths(paths, also_node_check=True)
    if project_root is not None:
        tsc_status, tsc_out = _run_tsc(project_root)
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


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(
            "usage: js_gate.py --lint-file <file> | --run-file <file> | --run <dir> | --lint <dir> | --typecheck <dir>",
            file=sys.stderr,
        )
        return 2
    mode = argv[1]
    if mode in {"--lint-file", "--run-file"}:
        path = _file_arg(argv, mode)
        if isinstance(path, int):
            return path
        if mode == "--lint-file":
            return lint_paths([path])
        return check_paths([path], project_root=None)
    if mode in {"--run", "--lint", "--typecheck"}:
        if len(argv) != 3:
            print(f"usage: js_gate.py {mode} <dir>", file=sys.stderr)
            return 2
        root = Path(argv[2]).resolve()
        if not root.is_dir():
            print(f"js_gate.py: no such directory: {root}", file=sys.stderr)
            return 2
        files = _owned_files(root)
        if mode == "--lint":
            return lint_paths(files)
        return check_paths(files, project_root=root)
    print(f"js_gate.py: unknown mode {mode}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
