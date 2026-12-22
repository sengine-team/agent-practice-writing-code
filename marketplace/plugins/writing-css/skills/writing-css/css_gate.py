"""Resolve and run the writing-css stylelint and biome gate."""

from __future__ import annotations

import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SKILL_DIR))

from css_check import check_text  # noqa: E402

STYLELINT_FLAGS = (
    "--report-needless-disables",
    "--report-invalid-scope-disables",
    "--report-descriptionless-disables",
)
_SKIP_DIRS = frozenset({"node_modules", ".git", "dist", "vendor", "coverage"})
_PROFILE_ALIASES = {
    "web": "web-app",
    "web-app": "web-app",
    "epub": "epub-standard-ebooks",
    "epub-standard-ebooks": "epub-standard-ebooks",
    "print": "print-static",
    "print-static": "print-static",
    "print/static": "print-static",
}
_EPUB_MARKERS = ("epub|type", "@namespace epub")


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
        profile = _profile(root)
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    config = _config_for(profile)
    targets = [str(path) for path in _css_files(root)] or [str(root)]
    print(f"root: {root.resolve()}")
    print(f"profile: {profile}")
    print(
        "lint: "
        + " ".join(
            [
                shlex.quote(_stylelint_bin()),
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
                shlex.quote(_biome_bin()),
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
    files = [Path(item) for item in argv[1:]] or _css_files(root)
    if not files:
        print("error: no CSS files", file=sys.stderr)
        return 2
    try:
        profile = _profile(root)
        status = _fallback(files, profile)
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if status == 2:
        return 2
    return files, profile, status


def _run_tools(files: list[Path], profile: str, status: int) -> int:
    stylelint = _stylelint_cmd()
    biome = _biome_cmd()
    if stylelint is None or biome is None:
        print("error: stylelint v18+ and biome are required for --run", file=sys.stderr)
        return 2 if status == 0 else status
    lint = subprocess.run(
        [
            *stylelint,
            "--config",
            str(_config_for(profile)),
            *STYLELINT_FLAGS,
            *[str(path) for path in files],
        ],
        check=False,
    )
    fmt = subprocess.run(
        [*biome, "check", *[str(path) for path in files]],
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


def _css_files(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    found: list[Path] = []
    for path in root.rglob("*.css"):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if _SKIP_DIRS.isdisjoint(relative.parts):
            found.append(path)
    return sorted(found)


def _canonical_profile(value: str) -> str | None:
    return _PROFILE_ALIASES.get(value.strip().lower())


def _profile(root: Path) -> str:
    start = root if root.is_dir() else root.parent
    for folder in (start, *start.parents):
        conventions = folder / "css-conventions.toml"
        if conventions.is_file():
            data = tomllib.loads(conventions.read_text(encoding="utf-8"))
            value = data.get("profile")
            if isinstance(value, str):
                canonical = _canonical_profile(value)
                if canonical is not None:
                    return canonical
        if (folder / ".git").exists():
            detected = _detect_profile(root, folder)
            if detected is not None:
                return detected
            return "web-app"
    detected = _detect_profile(root, start)
    return detected if detected is not None else "web-app"


def _detect_profile(root: Path, folder: Path) -> str | None:
    resolved = Path(root).resolve()
    parts = {part.lower() for part in resolved.parts}
    try:
        relative = resolved.relative_to(folder.resolve())
    except ValueError:
        relative = resolved
    parts.update(part.lower() for part in relative.parts)
    if parts & {"epub", "standard-ebooks", "standardebooks"}:
        return "epub-standard-ebooks"
    if parts & {"print", "print-static"}:
        return "print-static"
    for path in _css_files(root):
        text = path.read_text(encoding="utf-8")
        if any(marker in text for marker in _EPUB_MARKERS):
            return "epub-standard-ebooks"
    return None


def _config_for(profile: str) -> Path:
    if profile == "epub-standard-ebooks":
        return SKILL_DIR / "stylelint.epub.mjs"
    if profile == "print-static":
        return SKILL_DIR / "stylelint.print.mjs"
    return SKILL_DIR / "stylelint.config.mjs"


def _stylelint_bin() -> str:
    local = _local_bin("stylelint")
    if local is not None:
        return str(local)
    found = shutil.which("stylelint")
    return found if found else "npx --no-install stylelint"


def _biome_bin() -> str:
    local = _local_bin("biome")
    if local is not None:
        return str(local)
    found = shutil.which("biome")
    return found if found else "npx --no-install biome"


def _local_bin(name: str) -> Path | None:
    candidate = SKILL_DIR / "node_modules" / ".bin" / name
    return candidate if candidate.is_file() else None


def _stylelint_cmd() -> list[str] | None:
    local = _local_bin("stylelint")
    if local is not None:
        return [str(local)]
    found = shutil.which("stylelint")
    if found:
        return [found]
    return None


def _biome_cmd() -> list[str] | None:
    local = _local_bin("biome")
    if local is not None:
        return [str(local)]
    found = shutil.which("biome")
    if found:
        return [found]
    return None


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
