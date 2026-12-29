"""Ask the fast checker which profile applies, and run it."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

FAST_CHECK = (
    Path(__file__).resolve().parents[2] / "hooks" / "common" / "html_fast_check.py"
)

# Each file's profile, and whether it is an XML document.
Detected = dict[Path, tuple[str, bool]]


def _fast_check(profile: str | None, *args: str) -> subprocess.CompletedProcess[str]:
    chosen = ["--profile", profile] if profile else []
    command = [sys.executable, "-I", str(FAST_CHECK), *chosen, *args]
    return subprocess.run(command, check=False, capture_output=True, text=True)


def root_profile(root: Path, profile: str | None) -> tuple[str, int]:
    result = _fast_check(profile, "--print-root-profile", str(root))
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        return "", 2
    return result.stdout.strip(), 0


def _file_profile(path: Path, profile: str | None) -> tuple[tuple[str, bool], int]:
    result = _fast_check(profile, "--print-profile", str(path))
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        return ("", False), 2
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if len(lines) != 2:
        sys.stderr.write("html_gate.py: profile probe returned incomplete output\n")
        return ("", False), 2
    return (lines[0], lines[1] == "xml"), 0


def detect_files(files: Sequence[Path], profile: str | None) -> tuple[Detected, int]:
    detected: Detected = {}
    for path in files:
        info, status = _file_profile(path, profile)
        if status != 0:
            return {}, status
        detected[path] = info
    return detected, 0


def shared_profile(detected: Detected) -> str:
    names = {name for name, _xml in detected.values()}
    return next(iter(names)) if len(names) == 1 else "mixed"


def run_fast_check(path: Path, profile: str | None) -> int:
    """Print the fast checker's findings for one file; return 1 when there are any."""
    result = _fast_check(profile, str(path))
    if result.stdout:
        sys.stdout.write(result.stdout)
    if result.stderr:
        sys.stderr.write(result.stderr)
    return 0 if result.returncode == 0 else 1
