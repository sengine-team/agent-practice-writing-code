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

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate_discovery as discovery
from bash_ast import _check_bash_ast
from shell_gate_common import PolicyResult, checked_root as _root, command as _command, format_file as _format, function_names as _function_names, header_policy, library_tree_policy as _library_tree_policy, parse_shell as _parse_shell, project_root as _project_root
from shell_support import ShellConfig, classify_file, discover_files, load_config

if TYPE_CHECKING:
    from collections.abc import Sequence

_ROLES = ("syntax", "format", "lint", "test")
_DEFAULT_OPTIONS = frozenset({"e", "u", "pipefail"})
_SHELLCHECK_OPTIONAL = "check-extra-masked-returns,deprecate-which"
_SHEBANG = re.compile(r"^#!\s*(?:/[^\s]*/bash(?:\s|$)|/[^\s]*/env\s+(?:-S\s+)?bash(?:\s|$))")


def strict_policy(text: str, path: str, config: ShellConfig) -> PolicyResult:
    """Apply Bash executable defaults and exact-path project deviations."""
    ov = next((e for e in config.strict_overrides if e.path == path), None)
    return header_policy(text, path, required=_DEFAULT_OPTIONS if ov is None else frozenset(ov.required_options), reason=None if ov is None else ov.reason, libraries=config.bash_libraries, shebang=_SHEBANG, label="Bash")


def _resolve(root: Path) -> discovery.Result:
    result = discovery.Result(notes=[])
    if not (discovery.run_explicit(root, "bash", False, result) or discovery.run_runners(root, "bash", result)):
        discovery.run_custom(root, "bash", result)
    return result


def _defaults() -> dict[str, str]:
    helper = shlex.quote(str(Path(__file__).resolve().with_name("resolve_gate.sh")))
    return {"syntax": f"{helper} --run .  # includes strict-header and AST policy", "format": "shfmt -d <owned Bash/Bats files>", "lint": f"shellcheck --shell=bash --enable={_SHELLCHECK_OPTIONAL} <Bash files>; shellcheck --shell=bats <Bats files>", "test": "bats <discovered Bats tests>"}


def _print_gate(result: discovery.Result) -> None:
    rendered = result if result.ask else discovery.Result(source=result.source if result.source != "none" else "defaults", commands={**_defaults(), **(result.commands or {})}, notes=result.notes, candidates=result.candidates)
    print(discovery.render(rendered, "bash", "plain"))
    if not result.ask and result.source == "none":
        print("note: no project gate found; using defaults")


def _bats_capability(root: Path) -> int:
    fixture = '#!/usr/bin/env bats\n@test "static parser probe" {\n\ttrue\n}\n'
    if any(_command(argv, root, capture=True, data=fixture)[0] for argv in (["shfmt", "-ln", "bats"], ["shellcheck", "--shell=bats", "-"])):
        print("note: Bats-aware static tooling is unavailable")
        return 2
    return 0


def _min_version(config: ShellConfig) -> tuple[int, int, int] | None:
    minimum = config.bash_minimum_version or "5.2"
    if re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", minimum) is None:
        return None
    parts = [int(v) for v in minimum.split(".")]
    return (parts[0], parts[1], parts[2] if len(parts) > 2 else 0)


def _note_fail(message: str) -> int:
    print(message)
    return 2


def _bash_version(root: Path, config: ShellConfig) -> int:
    minimum, required = config.bash_minimum_version or "5.2", _min_version(config)
    if required is None:
        return _note_fail(f"note: unsupported Bash minimum_version: {minimum!r}")
    status, output = _command(["bash", "--version"], root, capture=True)
    if status:
        return status
    match = re.search(r"version\s+(\d+)\.(\d+)(?:\.(\d+))?", output)
    if match is None:
        return _note_fail("note: cannot determine the selected Bash version")
    actual = tuple(int(v or "0") for v in match.groups())
    print(f"note: selected Bash {'.'.join(map(str, actual))} on PATH; required minimum {minimum}")
    return _note_fail("note: selected Bash is below the required minimum") if actual < required else 0


def _check_bash_tree(rel: str, tree: str, policy: PolicyResult, config: ShellConfig) -> tuple[int, PolicyResult]:
    try:
        raw_tree: object = json.loads(tree)
    except ValueError:
        return 0, PolicyResult(2, f"{rel!r}: invalid shell parser output")
    if rel in config.bash_libraries:
        lib = _library_tree_policy(raw_tree, _function_names(raw_tree))
        return 0, PolicyResult(lib, f"{rel!r}: library caller-option check status {lib}")
    findings = _check_bash_ast(raw_tree, _min_version(config) or (5, 2, 0))
    for finding in findings:
        print(f"ast: {rel!r}: {finding}")
    return (1 if findings else 0), policy


def _check_bash_body(root: Path, rel: str, text: str, parse: tuple[int, str], config: ShellConfig) -> tuple[int, int]:
    parsed, tree = parse
    syntax, _ = _command(["bash", "-n", "--", str(_project_root(root) / rel)], root)
    policy = strict_policy(text, rel, config)
    ast_status, policy = _check_bash_tree(rel, tree, policy, config) if parsed == 0 else (0, policy)
    print(f"syntax: {policy.message}")
    return syntax, max(policy.status, ast_status)


def run_static(root: Path, config: ShellConfig, files: Sequence[str]) -> tuple[int, list[Path]]:
    """Inspect owned inputs using argument arrays; never run target bodies."""
    project_root = _project_root(root)
    paths = [Path(p) if Path(p).is_absolute() else root / p for p in files] if files else discover_files(root)
    status, applicable, bats, bats_support, bash_support = 0, 0, [], None, None
    for path in paths:
        c = classify_file(root, path, config)
        if c.dialect not in {"bash", "bats"}:
            print(f"note: {c.path!r}: skipped {c.dialect}: {c.reason}")
            if c.dialect == "unknown" or (files and c.reason in {"path escapes root", "path does not exist", "candidate is unreadable"}):
                status = 2
            continue
        applicable += 1
        if c.dialect == "bash":
            bash_support = _bash_version(root, config) if bash_support is None else bash_support
            if bash_support:
                status = max(status, bash_support)
                continue
        absolute = str(project_root / c.path)
        try:
            text = Path(absolute).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            print(f"note: {c.path!r}: cannot read candidate: {error}")
            status = 2
            continue
        parsed, tree = _parse_shell(root, absolute, c.dialect, text)
        if c.dialect == "bats":
            bats.append(Path(absolute))
            bats_support = _bats_capability(root) if bats_support is None else bats_support
            if bats_support:
                status = 2
                continue
            syntax = parsed
        else:
            syntax, body_status = _check_bash_body(root, c.path, text, (parsed, tree), config)
            status = max(status, body_status)
        print(f"syntax: {c.path!r}: status {syntax}")
        fmt = _format(root, absolute, c.dialect, text, tree, config) if parsed == 0 else parsed
        sc = ["shellcheck", f"--shell={c.dialect}", *([f"--enable={_SHELLCHECK_OPTIONAL}"] if c.dialect == "bash" else []), "--", absolute]
        lint, _ = _command(sc, root)
        print(f"format: {c.path!r}: status {fmt}\nlint: {c.path!r}: status {lint}")
        status = max(status, syntax, parsed, fmt, lint)
    if not applicable:
        print("note: no applicable Bash or Bats inputs")
        status = 2
    return status, bats


def _full(root: Path, config: ShellConfig, result: discovery.Result) -> int:
    if result.ask:
        _print_gate(result)
        return 2
    status, bats = run_static(root, config, ())
    if status:
        return status
    commands = result.commands or {}
    for role in _ROLES:
        if command := commands.get(role):
            print(f"{role}: {command}", flush=True)
            if code := _command(["bash", "-c", command], root)[0]:
                return code
    if "test" in commands:
        return 0
    if not bats:
        return _note_fail("test: incomplete: no behavioral tests found")
    arguments = [str(p) for p in bats]
    counted, output = _command(["bats", "--count", *arguments], root, capture=True)
    if counted:
        return counted
    if not output.strip().isdigit() or int(output.strip()) == 0:
        return _note_fail("test: incomplete: no behavioral cases found")
    print(f"test: {shlex.join(['bats', *arguments])}", flush=True)
    return _command(["bats", *arguments], root)[0]


def _classify_cmd(root: Path, files: Sequence[str], config: ShellConfig) -> int:
    if len(files) != 1:
        raise ValueError("--classify requires exactly one file")
    c = classify_file(root, Path(files[0]), config)
    print(json.dumps({"path": c.path, "dialect": c.dialect, "reason": c.reason}))
    return 2 if c.dialect == "unknown" or c.reason == "path escapes root" else 0


def main(argv: Sequence[str] | None = None) -> int:
    """Resolve, classify, inspect, or explicitly execute a Bash project gate."""
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    for flag in ("--classify", "--run", "--full"):
        modes.add_argument(flag, action="store_true")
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
            return _classify_cmd(root, args.files, config)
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
