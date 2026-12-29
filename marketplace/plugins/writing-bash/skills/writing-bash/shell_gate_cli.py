# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_gate_cli.py.tmpl
# Regenerate with: just hooks
"""The command line and file loop that the shell gates share."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import gate_discovery as discovery
from shell_gate_common import checked_root
from shell_support import classify_file, discover_files, load_config

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from shell_config import ShellConfig
    from shell_support import Classification

_UNUSABLE = frozenset(
    {"path escapes root", "path does not exist", "candidate is unreadable"}
)


@dataclass(frozen=True)
class ShellGate:
    """What one shell language adds to the shared command line."""

    language: str
    defaults: Callable[[], dict[str, str]]
    run_static: Callable[[Path, ShellConfig, Sequence[str]], int]
    run_full: Callable[[Path, ShellConfig, dict[str, str]], int]
    check_config: Callable[[ShellConfig], object] | None = None


def check_files(
    root: Path,
    config: ShellConfig,
    files: Sequence[str],
    checks: dict[str, Callable[[Classification], int]],
) -> int | None:
    """Check each file whose dialect has a check; None means there was no such file."""
    paths = [root / path for path in files] if files else discover_files(root)
    statuses: list[int] = []
    owned = 0
    for path in paths:
        classified = classify_file(root, path, config)
        check = checks.get(classified.dialect)
        owned += check is not None
        statuses.append(
            check(classified) if check else _skip(classified, explicit=bool(files))
        )
    return max(statuses) if owned else None


def _skip(classified: Classification, *, explicit: bool) -> int:
    print(
        f"note: {classified.path!r}: skipped {classified.dialect}: {classified.reason}"
    )
    unusable = explicit and classified.reason in _UNUSABLE
    return 2 if classified.dialect == "unknown" or unusable else 0


def read_candidate(path: Path, name: str) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        print(f"note: {name!r}: cannot read candidate: {error}")
        return None


def resolve(root: Path, language: str) -> discovery.Result:
    """Find the project's own gate: explicit settings, then runners, then scripts."""
    result = discovery.Result(notes=[])
    if not (
        discovery.run_explicit(root, language, False, result)
        or discovery.run_runners(root, language, result)
    ):
        discovery.run_custom(root, language, result)
    return result


def print_gate(result: discovery.Result, gate: ShellGate) -> None:
    if result.ask:
        print(discovery.render(result, gate.language, "plain"))
        return
    unresolved = result.source == "none"
    shown = discovery.Result(
        source="defaults" if unresolved else result.source,
        commands={**gate.defaults(), **(result.commands or {})},
        notes=result.notes,
        candidates=result.candidates,
    )
    print(discovery.render(shown, gate.language, "plain"))
    if unresolved:
        print("note: no project gate found; using defaults")


def main(argv: Sequence[str] | None, gate: ShellGate) -> int:
    """Resolve, classify, inspect, or explicitly execute a project gate."""
    args = _parse(list(sys.argv[1:] if argv is None else argv))
    try:
        root = checked_root(args.root)
        config = load_config(root)
        if gate.check_config:
            gate.check_config(config)
        if args.classify:
            return _classify(root, args.files, config)
        if args.run:
            return gate.run_static(root, config, args.files)
        if args.files:
            raise ValueError("files are accepted only with --run or --classify")
        result = resolve(root, gate.language)
        if args.full and not result.ask:
            return gate.run_full(root, config, result.commands or {})
        print_gate(result, gate)
        return 2 if result.ask else 0
    except (ValueError, OSError, discovery.ExplicitError) as error:
        print(f"note: {error}", file=sys.stderr)
        return 2


class _Arguments(argparse.Namespace):
    classify: bool
    run: bool
    full: bool
    root: str
    files: list[str]


def _parse(arguments: list[str]) -> _Arguments:
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    for flag in ("--classify", "--run", "--full"):
        modes.add_argument(flag, action="store_true")
    parser.add_argument("root")
    parser.add_argument("files", nargs="*")
    if len(arguments) >= 2 and arguments[0] in {"--run", "--classify"}:
        arguments.insert(2, "--")
    return parser.parse_args(arguments, namespace=_Arguments())


def _classify(root: Path, files: Sequence[str], config: ShellConfig) -> int:
    if len(files) != 1:
        raise ValueError("--classify requires exactly one file")
    found = classify_file(root, Path(files[0]), config)
    print(
        json.dumps(
            {"path": found.path, "dialect": found.dialect, "reason": found.reason}
        )
    )
    unusable = found.dialect == "unknown" or found.reason == "path escapes root"
    return 2 if unusable else 0
