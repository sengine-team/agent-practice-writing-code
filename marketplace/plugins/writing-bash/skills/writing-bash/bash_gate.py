"""Read-only Bash checks and an explicitly requested project gate.

The header reader intentionally accepts only literal top-level set commands in
an initial contiguous block. Unsupported option expressions are incomplete;
no shell code is evaluated to discover policy or commands.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path
from typing import TYPE_CHECKING

# Isolated Python launchers omit the script directory from sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate_discovery as discovery
from shell_gate_common import (
    PolicyResult,
    header_policy,
)
from shell_gate_common import (
    checked_root as _root,
)
from shell_gate_common import (
    command as _command,
)
from shell_gate_common import (
    format_file as _format,
)
from shell_gate_common import (
    function_names as _function_names,
)
from shell_gate_common import (
    library_tree_policy as _library_tree_policy,
)
from shell_gate_common import (
    parse_shell as _parse_shell,
)
from shell_gate_common import (
    project_root as _project_root,
)
from shell_support import ShellConfig, classify_file, discover_files, load_config

if TYPE_CHECKING:
    from collections.abc import Sequence

_ROLES = ("syntax", "format", "lint", "test")
_DEFAULT_OPTIONS = frozenset({"e", "u", "pipefail"})
_SHEBANG = re.compile(
    r"^#!\s*(?:/[^\s]*/bash(?:\s|$)|/[^\s]*/env\s+(?:-S\s+)?bash(?:\s|$))"
)


def strict_policy(text: str, path: str, config: ShellConfig) -> PolicyResult:
    """Apply Bash executable defaults and exact-path project deviations."""
    override = next(
        (entry for entry in config.strict_overrides if entry.path == path), None
    )
    return header_policy(
        text,
        path,
        required=_DEFAULT_OPTIONS
        if override is None
        else frozenset(override.required_options),
        reason=None if override is None else override.reason,
        libraries=config.bash_libraries,
        shebang=_SHEBANG,
        label="Bash",
    )


def _resolve(root: Path) -> discovery.Result:
    result = discovery.Result(notes=[])
    if discovery.run_explicit(root, "bash", False, result):
        return result
    if discovery.run_runners(root, "bash", result):
        return result
    discovery.run_custom(root, "bash", result)
    return result


def _defaults() -> dict[str, str]:
    helper = shlex.quote(str(Path(__file__).resolve().with_name("resolve_gate.sh")))
    return {
        "syntax": f"{helper} --run .  # includes strict-header policy",
        "format": "shfmt -d <owned Bash/Bats files>",
        "lint": "shellcheck --shell=bash <Bash files>; shellcheck --shell=bats <Bats files>",
        "test": "bats <discovered Bats tests>",
    }


def _print_gate(result: discovery.Result) -> None:
    if result.ask:
        print(discovery.render(result, "bash", "plain"))
        return
    commands = {**_defaults(), **(result.commands or {})}
    print(
        discovery.render(
            discovery.Result(
                source=result.source if result.source != "none" else "defaults",
                commands=commands,
                notes=result.notes,
                candidates=result.candidates,
            ),
            "bash",
            "plain",
        )
    )
    if result.source == "none":
        print("note: no project gate found; using defaults")


def _bats_capability(root: Path) -> int:
    # An in-memory valid fixture verifies actual parser support without running
    # Bats or relying on version strings or ShellCheck's help dialect list.
    fixture = '#!/usr/bin/env bats\n@test "static parser probe" {\n\ttrue\n}\n'
    for argv in (["shfmt", "-ln", "bats"], ["shellcheck", "--shell=bats", "-"]):
        status, _ = _command(argv, root, capture=True, data=fixture)
        if status:
            print("note: Bats-aware static tooling is unavailable")
            return 2
    return 0


def _bash_version(root: Path, config: ShellConfig) -> int:
    minimum = config.bash_minimum_version or "5.2"
    if re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", minimum) is None:
        print(f"note: unsupported Bash minimum_version: {minimum!r}")
        return 2
    status, output = _command(["bash", "--version"], root, capture=True)
    if status:
        return status
    match = re.search(r"version\s+(\d+)\.(\d+)(?:\.(\d+))?", output)
    if match is None:
        print("note: cannot determine the selected Bash version")
        return 2
    actual = tuple(int(value or "0") for value in match.groups())
    required = tuple(int(value) for value in minimum.split("."))
    required = (*required, *(0 for _ in range(3 - len(required))))
    print(
        f"note: selected Bash {'.'.join(str(value) for value in actual)} on PATH; required minimum {minimum}"
    )
    if actual < required:
        print("note: selected Bash is below the required minimum")
        return 2
    return 0


def run_static(
    root: Path, config: ShellConfig, files: Sequence[str]
) -> tuple[int, list[Path]]:
    """Inspect owned inputs using argument arrays; never run target bodies."""
    project_root = _project_root(root)
    paths = (
        [Path(path) if Path(path).is_absolute() else root / path for path in files]
        if files
        else discover_files(root)
    )
    status = 0
    applicable = 0
    bats: list[Path] = []
    bats_support: int | None = None
    bash_support: int | None = None
    for path in paths:
        classified = classify_file(root, path, config)
        if classified.dialect not in {"bash", "bats"}:
            print(
                f"note: {classified.path!r}: skipped {classified.dialect}: {classified.reason}"
            )
            if classified.dialect == "unknown" or (
                files
                and classified.reason
                in {
                    "path escapes root",
                    "path does not exist",
                    "candidate is unreadable",
                }
            ):
                status = 2
            continue
        applicable += 1
        if classified.dialect == "bash":
            if bash_support is None:
                bash_support = _bash_version(root, config)
            if bash_support:
                status = max(status, bash_support)
                continue
        # Absolute lexical paths protect option-like names while retaining
        # symlink spelling for EditorConfig and ShellCheck configuration.
        absolute = str(project_root / classified.path)
        try:
            text = Path(absolute).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            print(f"note: {classified.path!r}: cannot read candidate: {error}")
            status = 2
            continue
        parsed, tree = _parse_shell(root, absolute, classified.dialect, text)
        if classified.dialect == "bats":
            bats.append(Path(absolute))
            if bats_support is None:
                bats_support = _bats_capability(root)
            if bats_support:
                status = 2
                continue
            syntax = parsed
        else:
            syntax, _ = _command(["bash", "-n", "--", absolute], root)
            policy = strict_policy(text, classified.path, config)
            if classified.path in config.bash_libraries and parsed == 0:
                try:
                    raw_tree: object = json.loads(tree)
                except ValueError:
                    policy = PolicyResult(
                        2, f"{classified.path!r}: invalid shell parser output"
                    )
                else:
                    library_status = _library_tree_policy(
                        raw_tree, _function_names(raw_tree)
                    )
                    policy = PolicyResult(
                        library_status,
                        f"{classified.path!r}: library caller-option check status {library_status}",
                    )
            print(f"syntax: {policy.message}")
            status = max(status, policy.status)
        print(f"syntax: {classified.path!r}: status {syntax}")
        status = max(status, syntax, parsed)
        fmt = (
            _format(root, absolute, classified.dialect, text, tree, config)
            if parsed == 0
            else parsed
        )
        lint, _ = _command(
            ["shellcheck", f"--shell={classified.dialect}", "--", absolute], root
        )
        print(f"format: {classified.path!r}: status {fmt}")
        print(f"lint: {classified.path!r}: status {lint}")
        status = max(status, fmt, lint)
    if not applicable:
        print("note: no applicable Bash or Bats inputs")
        status = 2
    return status, bats


def _recipe(command: str, root: Path) -> int:
    # Recipes alone are trusted shell input, and only the explicit --full route
    # reaches this function. Never append input paths to shell source.
    status, _ = _command(["bash", "-c", command], root)
    return status


def _full(root: Path, config: ShellConfig, result: discovery.Result) -> int:
    if result.ask:
        _print_gate(result)
        return 2
    status, bats = run_static(root, config, ())
    if status:
        return status
    commands = result.commands or {}
    for role in _ROLES:
        command = commands.get(role)
        if command:
            print(f"{role}: {command}", flush=True)
            code = _recipe(command, root)
            if code:
                return code
    if "test" not in commands:
        if not bats:
            print("test: incomplete: no behavioral tests found")
            return 2
        arguments = [str(path) for path in bats]
        counted, output = _command(["bats", "--count", *arguments], root, capture=True)
        if counted:
            return counted
        if not output.strip().isdigit() or int(output.strip()) == 0:
            print("test: incomplete: no behavioral cases found")
            return 2
        print(f"test: {shlex.join(['bats', *arguments])}", flush=True)
        code, _ = _command(["bats", *arguments], root)
        return code
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Resolve, classify, inspect, or explicitly execute a Bash project gate."""
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--classify", action="store_true")
    modes.add_argument("--run", action="store_true")
    modes.add_argument("--full", action="store_true")
    parser.add_argument("root")
    parser.add_argument("files", nargs="*")
    arguments = list(sys.argv[1:] if argv is None else argv)
    if len(arguments) >= 2 and arguments[0] in {"--run", "--classify"}:
        arguments.insert(2, "--")
    args = parser.parse_args(arguments)
    try:
        root = _root(args.root)
        config = load_config(root)
        if args.classify:
            if len(args.files) != 1:
                raise ValueError("--classify requires exactly one file")
            classified = classify_file(root, Path(args.files[0]), config)
            print(
                json.dumps(
                    {
                        "path": classified.path,
                        "dialect": classified.dialect,
                        "reason": classified.reason,
                    }
                )
            )
            return (
                2
                if classified.dialect == "unknown"
                or classified.reason == "path escapes root"
                else 0
            )
        if args.run:
            return run_static(root, config, args.files)[0]
        if args.files:
            raise ValueError("files are accepted only with --run or --classify")
        result = _resolve(root)
        if args.full:
            return _full(root, config, result)
        _print_gate(result)
        return 2 if result.ask else 0
    except (ValueError, OSError, discovery.ExplicitError) as error:
        print(f"note: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
