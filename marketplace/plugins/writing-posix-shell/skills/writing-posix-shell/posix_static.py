"""Static checks for POSIX shell files; candidate bodies never run."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from posix_ast_rules import check_ast
from posix_targets import ShellTarget, resolve_shells, standard_capability
from shell_gate_cli import check_files, read_candidate
from shell_gate_common import (
    ShellSource,
    check_style,
    command,
    parse_shell,
    project_root,
)
from shell_headers import HeaderRules, PolicyResult, header_policy
from shell_library import library_tree_policy
from shell_values import function_names

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from shell_config import ShellConfig
    from shell_support import Classification

SHELLCHECK_OPTIONAL: tuple[str, ...] = (
    "check-extra-masked-returns",
    "deprecate-which",
    "avoid-nullary-conditions",
    "avoid-negated-conditions",
    "quote-safe-variables",
    "add-default-case",
    "check-unassigned-uppercase",
)
SHELLCHECK_ENABLE = "--enable=" + ",".join(SHELLCHECK_OPTIONAL)
_HEADER = HeaderRules(
    label="/bin/sh",
    shebang=re.compile(r"^#!\s*/bin/sh\s*$"),
    required=frozenset({"e", "u"}),
)


def strict_policy(text: str, path: str, config: ShellConfig) -> PolicyResult:
    """Apply portable executable defaults without changing caller options."""
    return header_policy(
        text,
        path,
        _HEADER,
        libraries=config.posix_libraries,
        overrides=config.strict_overrides,
    )


def run_static(root: Path, config: ShellConfig, files: Sequence[str]) -> int:
    """Check static policy and syntax without running candidate bodies."""
    targets = resolve_shells(config)
    capability = standard_capability(root, config, targets)
    if capability:
        return capability
    run = _PosixRun(root, project_root(root), config, targets)
    status = check_files(root, config, files, {"posix": run.check})
    if status is None:
        print("note: no applicable POSIX inputs")
        return 2
    return status


@dataclass(frozen=True)
class _PosixRun:
    root: Path
    project: Path
    config: ShellConfig
    targets: tuple[ShellTarget, ...]

    def check(self, found: Classification) -> int:
        path = self.project / found.path
        text = read_candidate(path, found.path)
        if text is None:
            return 2
        parsed, tree = parse_shell(self.root, str(path), "posix", text)
        policy = strict_policy(text, found.path, self.config)
        ast_status = parsed
        if parsed == 0:
            policy, ast_status = _check_parsed_tree(
                tree, found.path, found.path in self.config.posix_libraries, policy
            )
        print(f"syntax: {policy.message}")
        syntax = self._check_syntax(found.path, str(path))
        source = ShellSource(str(path), "posix", text, tree)
        shellcheck = ["--shell=sh", SHELLCHECK_ENABLE]
        style = check_style(
            self.root, found.path, (parsed, source), self.config, shellcheck
        )
        return max(parsed, policy.status, ast_status, syntax, style)

    def _check_syntax(self, name: str, path: str) -> int:
        """Parse the file with every target shell."""
        status = 0
        for target in self.targets:
            code, _ = command([*target.argv, "-n", path], self.root)
            print(f"syntax: {name!r}: {target.name} {list(target.argv)} status {code}")
            status = max(status, code)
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
