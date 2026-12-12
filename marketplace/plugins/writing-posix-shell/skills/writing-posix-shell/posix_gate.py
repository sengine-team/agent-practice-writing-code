"""Read-only POSIX checks and an explicit behavioral interpreter matrix.

Only --full executes project recipes or behavioral tests. Runtime capability
probes use trusted constants, never candidate source or configuration recipes.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gate_discovery as discovery
from posix_ast_rules import check_ast
from shell_gate_common import (
    PolicyResult,
    checked_root,
    command,
    format_file,
    function_names,
    header_policy,
    library_tree_policy,
    parse_shell,
    project_root,
)
from shell_support import ShellConfig, classify_file, discover_files, load_config

if TYPE_CHECKING:
    from collections.abc import Sequence

_ROLES = ("syntax", "format", "lint", "test")
_SHEBANG = re.compile(r"^#!\s*/bin/sh\s*$")
SHELLCHECK_OPTIONAL: tuple[str, ...] = (
    "check-extra-masked-returns",
    "deprecate-which",
    "avoid-nullary-conditions",
    "avoid-negated-conditions",
    "quote-safe-variables",
    "add-default-case",
    "check-unassigned-uppercase",
)
_SHELLCHECK_ENABLE = "--enable=" + ",".join(SHELLCHECK_OPTIONAL)
_TARGETS = {
    "dash": ("dash",),
    "busybox-ash": ("busybox", "ash"),
    "bash-posix": ("bash", "--posix"),
}
# POSIX.1-2024 added both pipefail and dollar-single-quotes. A process that
# merely accepts set -o pipefail has not established pipeline status behavior.
_CAPABILITY_2024 = "set -o pipefail || exit 1\nfalse | true\n[ \"$?\" -ne 0 ] || exit 1\n[ $'a\\nb' = \"$(printf 'a\\nb')\" ]\n"
_TOOLING_2024 = "#!/bin/sh\nset -eu\nset -o pipefail\nprintf '%s\\n' $'a\\nb'\n"


@dataclass(frozen=True)
class ShellTarget:
    """A named interpreter with its argument vector kept intact."""

    name: str
    argv: tuple[str, ...]


def resolve_shells(config: ShellConfig) -> tuple[ShellTarget, ...]:
    """Resolve supported names and require two independent implementations."""
    names = config.posix_shells or ("dash", "busybox-ash")
    unknown = set(names).difference(_TARGETS)
    if unknown:
        raise ValueError(f"unknown POSIX targets: {sorted(unknown)}")
    if len(names) != len(set(names)):
        raise ValueError("duplicate POSIX targets")
    if not {"dash", "busybox-ash"}.issubset(names):
        raise ValueError(
            "required POSIX matrix includes dash and busybox-ash; bash-posix is supplementary"
        )
    unknown_recipes = {name for name, _ in config.posix_tests}.difference(names)
    if unknown_recipes:
        raise ValueError(
            f"posix.tests targets are not configured: {sorted(unknown_recipes)}"
        )
    if config.posix_standard not in {None, "2017", "2024"}:
        raise ValueError(f"unsupported POSIX standard: {config.posix_standard!r}")
    return tuple(ShellTarget(name, _TARGETS[name]) for name in names)


def strict_policy(text: str, path: str, config: ShellConfig) -> PolicyResult:
    """Apply portable executable defaults without changing caller options."""
    override = next(
        (entry for entry in config.strict_overrides if entry.path == path), None
    )
    return header_policy(
        text,
        path,
        required=frozenset({"e", "u"})
        if override is None
        else frozenset(override.required_options),
        reason=None if override is None else override.reason,
        libraries=config.posix_libraries,
        shebang=_SHEBANG,
        label="/bin/sh",
    )


def _resolve(root: Path) -> discovery.Result:
    result = discovery.Result(notes=[])
    if discovery.run_explicit(root, "posix", False, result):
        return result
    if discovery.run_runners(root, "posix", result):
        return result
    discovery.run_custom(root, "posix", result)
    return result


def _print_gate(result: discovery.Result) -> None:
    if result.ask:
        print(discovery.render(result, "posix", "plain"))
        return
    helper = shlex.quote(str(Path(__file__).resolve().with_name("resolve_gate.sh")))
    defaults = {
        "syntax": f"{helper} --run .  # includes strict-header policy and target -n checks",
        "format": "shfmt -d <owned POSIX files>",
        "lint": f"shellcheck --shell=sh {_SHELLCHECK_ENABLE} <owned POSIX files>",
        "test": "shellspec --shell <explicit target adapter> --fail-no-examples  # each required target",
    }
    print(
        discovery.render(
            discovery.Result(
                source=result.source if result.source != "none" else "defaults",
                commands={**defaults, **(result.commands or {})},
                notes=result.notes,
                candidates=result.candidates,
            ),
            "posix",
            "plain",
        )
    )
    if result.source == "none":
        print("note: no project gate found; using defaults")


def _standard_capability(
    root: Path, config: ShellConfig, targets: tuple[ShellTarget, ...]
) -> int:
    if config.posix_standard != "2024":
        return 0
    status = 0
    for target in targets:
        code, _ = command([*target.argv, "-c", _CAPABILITY_2024], root, capture=True)
        if code:
            print(
                f"note: POSIX.1-2024 capability unsupported for {target.name}: {list(target.argv)}"
            )
            status = 2
    for argv in (
        ["shfmt", "-ln", "posix"],
        ["shellcheck", "--norc", "--shell=sh", "-"],
    ):
        code, _ = command(argv, root, capture=True, data=_TOOLING_2024)
        if code:
            print(
                f"note: POSIX.1-2024 tooling unsupported: {argv[0]}; required checks incomplete"
            )
            status = 2
    return status


def _check_parsed_tree(
    tree: str,
    rel_path: str,
    is_library: bool,
    policy: PolicyResult,
) -> tuple[PolicyResult, int]:
    try:
        raw_tree: object = json.loads(tree)
    except ValueError:
        if is_library:
            policy = PolicyResult(2, f"{rel_path!r}: invalid shell parser output")
        print(f"ast: {rel_path!r}: invalid shell parser output")
        return policy, 2
    if is_library:
        code = library_tree_policy(raw_tree, function_names(raw_tree))
        policy = PolicyResult(
            code, f"{rel_path!r}: library caller-option check status {code}"
        )
    findings = check_ast(raw_tree)
    for finding in findings:
        print(f"ast: {rel_path}:{finding.line}: {finding.code}: {finding.message}")
    ast_status = 1 if findings else 0
    print(f"ast: {rel_path!r}: status {ast_status}")
    return policy, ast_status


def run_static(root: Path, config: ShellConfig, files: Sequence[str]) -> int:
    """Check static policy and syntax without running candidate bodies."""
    targets = resolve_shells(config)
    capability = _standard_capability(root, config, targets)
    if capability:
        return capability
    base = project_root(root)
    paths = (
        [Path(path) if Path(path).is_absolute() else root / path for path in files]
        if files
        else discover_files(root)
    )
    status = 0
    applicable = 0
    for path in paths:
        classified = classify_file(root, path, config)
        if classified.dialect != "posix":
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
        absolute = str(base / classified.path)
        try:
            text = Path(absolute).read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            print(f"note: {classified.path!r}: cannot read candidate: {error}")
            status = 2
            continue
        parsed, tree = parse_shell(root, absolute, "posix", text)
        policy = strict_policy(text, classified.path, config)
        ast_status = parsed
        if parsed == 0:
            policy, ast_status = _check_parsed_tree(
                tree,
                classified.path,
                classified.path in config.posix_libraries,
                policy,
            )
        print(f"syntax: {policy.message}")
        status = max(status, parsed, policy.status, ast_status)
        for target in targets:
            code, _ = command([*target.argv, "-n", absolute], root)
            print(
                f"syntax: {classified.path!r}: {target.name} {list(target.argv)} status {code}"
            )
            status = max(status, code)
        fmt = (
            format_file(root, absolute, "posix", text, tree, config)
            if parsed == 0
            else parsed
        )
        lint, _ = command(
            ["shellcheck", "--shell=sh", _SHELLCHECK_ENABLE, "--", absolute], root
        )
        print(f"format: {classified.path!r}: status {fmt}")
        print(f"lint: {classified.path!r}: status {lint}")
        status = max(status, fmt, lint)
    if not applicable:
        print("note: no applicable POSIX inputs")
        status = 2
    return status


def _recipe(recipe: str, root: Path) -> int:
    return command(["/bin/sh", "-c", recipe], root)[0]


def _matrix_result(target: ShellTarget, recipe: str | None, status: int) -> None:
    print(
        "matrix: "
        + json.dumps(
            {
                "target": target.name,
                "argv": target.argv,
                "recipe": recipe,
                "status": status,
            }
        ),
        flush=True,
    )


def _runtime_version(root: Path, target: ShellTarget) -> None:
    # dash does not expose its release through a shell variable or --version.
    # Report that limit, without guessing a release from its name or features.
    if target.name == "dash":
        print(
            f"note: target dash argv={list(target.argv)}; runtime does not expose a version; record deployed package/build version separately"
        )
        return
    argv = ["busybox"] if target.name == "busybox-ash" else ["bash", "--version"]
    _, output = command(argv, root, capture=True)
    print(
        f"note: target {target.name} argv={list(target.argv)}; version: {output.splitlines()[0] if output.splitlines() else 'unavailable'}"
    )


def _shellspec(root: Path, target: ShellTarget) -> tuple[int, str]:
    if shutil.which("shellspec") is None:
        print("note: missing required command shellspec")
        return 2, "shellspec --shell <target adapter> --fail-no-examples"
    # ShellSpec's selector is a single executable path. A temporary adapter
    # preserves busybox/ash and bash/--posix as separate argv elements, including
    # executable paths containing whitespace. It is created only in --full.
    with tempfile.TemporaryDirectory(prefix="posix-shellspec-") as directory:
        scratch = Path(directory)
        scratch.chmod(0o755)
        (scratch / ".nobackup").touch()
        adapter = scratch / "shell"
        executable = shutil.which(target.argv[0])
        if executable is None:
            return 2, "shellspec --shell <missing target> --fail-no-examples"
        adapter.write_text(
            "#!/bin/sh\nexec " + shlex.join([executable, *target.argv[1:]]) + ' "$@"\n',
            encoding="utf-8",
        )
        adapter.chmod(0o755)
        argv = ["shellspec", "--shell", str(adapter), "--fail-no-examples"]
        recipe = shlex.join(argv)
        print(f"test: {target.name}: {recipe}", flush=True)
        counted, output = command([*argv, "--count"], root, capture=True)
        counts = output.strip().split()
        if (
            counted
            or len(counts) != 2
            or not all(value.isdigit() for value in counts)
            or int(counts[1]) == 0
        ):
            print(
                f"test: incomplete: no countable behavioral examples for {target.name}"
            )
            return 2, recipe
        code, _ = command(argv, root)
        return code, recipe


def _full(root: Path, config: ShellConfig, resolved: discovery.Result) -> int:
    if resolved.ask:
        _print_gate(resolved)
        return 2
    status = run_static(root, config, ())
    if status:
        return status
    commands = resolved.commands or {}
    for role in _ROLES:
        recipe = commands.get(role)
        if recipe:
            print(f"{role}: {recipe}", flush=True)
            status = max(status, _recipe(recipe, root))
    recipes = dict(config.posix_tests)
    # An opaque test command cannot be adapted by repeating it. Partial explicit
    # recipes likewise cannot fall back to guessed selection for other targets.
    default = not recipes and "test" not in commands
    for target in resolve_shells(config):
        _runtime_version(root, target)
        recipe = recipes.get(target.name)
        if recipe is not None:
            print(f"test: {target.name}: {recipe}", flush=True)
            code = _recipe(recipe, root)
        elif default:
            code, recipe = _shellspec(root, target)
        else:
            print(
                f"test: incomplete: no interpreter-selecting recipe for {target.name}"
            )
            code = 2
        _matrix_result(target, recipe, code)
        status = max(status, code)
    return status


def main(argv: Sequence[str] | None = None) -> int:
    """Resolve, classify, inspect, or explicitly execute POSIX checks."""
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
        root = checked_root(args.root)
        config = load_config(root)
        resolve_shells(config)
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
            return run_static(root, config, args.files)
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
