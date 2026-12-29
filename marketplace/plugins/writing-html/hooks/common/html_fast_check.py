"""Zero-dependency HTML5/XHTML fast checker for the PostToolUse hook."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

# Hosts start this file with python3 -I, which leaves its folder off the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from html_hook import run_hook
from html_markup import check_markup
from html_namespaces import xml_document
from html_profile import (
    detect_profile,
    detect_root_profile,
)
from html_rules import Finding
from html_settings import ProfileError

if TYPE_CHECKING:
    from collections.abc import Sequence


def check_path(path: Path, *, profile: str | None = None) -> list[Finding]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return [Finding(1, "encoding", "file is not valid UTF-8")]
    except OSError as exc:
        return [Finding(1, "read", str(exc))]
    return check_markup(text, profile=detect_profile(path, text, profile))


def _check_file(path: Path, *, measure: bool, profile: str | None) -> int:
    if not path.is_file():
        sys.stderr.write(f"html_fast_check.py: missing file {path}\n")
        return 2
    started = time.perf_counter()
    findings = check_path(path, profile=profile)
    elapsed_ms = (time.perf_counter() - started) * 1000
    for finding in findings:
        sys.stdout.write(f"{path}:{finding.render()}\n")
    if measure:
        sys.stderr.write(f"{elapsed_ms:.3f}\n")
    if elapsed_ms > 40:
        sys.stderr.write(f"html_fast_check.py: {elapsed_ms:.1f}ms exceeds 40ms\n")
    return 1 if findings else 0


def split_profile(args: Sequence[str]) -> tuple[str | None, list[str]]:
    items = list(args)
    if "--profile" not in items:
        return None, items
    index = items.index("--profile")
    if index + 1 >= len(items):
        raise ProfileError("missing --profile value")
    value = items[index + 1]
    return value, items[:index] + items[index + 2 :]


def _print_file_profile(path: Path, profile: str | None) -> int:
    if not path.is_file():
        sys.stderr.write(f"html_fast_check.py: missing file {path}\n")
        return 2
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = ""
    except OSError as exc:
        sys.stderr.write(f"html_fast_check.py: {exc}\n")
        return 2
    chosen = detect_profile(path, text, profile)
    sys.stdout.write(f"{chosen}\n")
    sys.stdout.write("xml\n" if xml_document(path, text) else "html\n")
    return 0


def _print_root_profile(root: Path, profile: str | None) -> int:
    if not root.is_dir():
        sys.stderr.write(f"html_fast_check.py: missing directory {root}\n")
        return 2
    sys.stdout.write(f"{detect_root_profile(root, profile)}\n")
    return 0


def _dispatch(args: Sequence[str], profile: str | None) -> int:
    match args:
        case ["--post-hook"]:
            return run_hook()
        case ["--measure", name]:
            return _check_file(Path(name), measure=True, profile=profile)
        case ["--print-profile", name]:
            return _print_file_profile(Path(name), profile)
        case ["--print-root-profile", name]:
            return _print_root_profile(Path(name), profile)
        case [name]:
            return _check_file(Path(name), measure=False, profile=profile)
        case _:
            sys.stderr.write(
                "usage: html_fast_check.py [--profile NAME] FILE | --measure FILE | --post-hook\n"
            )
            return 2


def main(argv: Sequence[str]) -> int:
    try:
        profile, args = split_profile(argv[1:])
        return _dispatch(args, profile)
    except ProfileError as exc:
        sys.stderr.write(f"html_fast_check.py: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
