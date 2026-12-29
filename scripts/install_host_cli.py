"""Run host CLI commands, and check what they report as installed."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import TYPE_CHECKING

from install_records import installed_names, marketplace_plugins

if TYPE_CHECKING:
    from collections.abc import Sequence


def run_command(command: Sequence[str]) -> str:
    completed = subprocess.run(command, check=False, text=True, capture_output=True)
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    if completed.returncode != 0:
        joined = " ".join(command)
        raise RuntimeError(f"command failed ({completed.returncode}): {joined}")
    return completed.stdout


def run_json(command: Sequence[str]) -> object:
    output = run_command(command)
    try:
        return json.loads(output)
    except json.JSONDecodeError as error:
        joined = " ".join(command)
        raise RuntimeError(f"{joined} returned invalid JSON") from error


def verify_installed(command: Sequence[str], plugins: Sequence[str]) -> None:
    listing = run_json(command)
    installed = (
        marketplace_plugins(listing, enabled_only=True, user_scope_only=True)
        if command[0] in {"claude", "codex"}
        else installed_names(listing)
    )
    missing = set(plugins).difference(installed)
    if missing:
        rendered = ", ".join(sorted(missing))
        raise RuntimeError(f"host did not report installed plugins: {rendered}")
