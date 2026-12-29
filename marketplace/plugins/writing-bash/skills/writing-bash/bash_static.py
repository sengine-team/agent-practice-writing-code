"""Static checks for Bash and Bats files; target bodies never run."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING

from bash_ast import check_bash_ast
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

    from shell_config import ShellConfig
    from shell_support import Classification

SHELLCHECK_OPTIONAL = "check-extra-masked-returns,deprecate-which"
_BATS_PROBE = '#!/usr/bin/env bats\n@test "static parser probe" {\n\ttrue\n}\n'
_HEADER = HeaderRules(
    label="Bash",
    shebang=re.compile(
        r"^#!\s*(?:/[^\s]*/bash(?:\s|$)|/[^\s]*/env\s+(?:-S\s+)?bash(?:\s|$))"
    ),
    required=frozenset({"e", "u", "pipefail"}),
)


def strict_policy(text: str, path: str, config: ShellConfig) -> PolicyResult:
    """Apply Bash executable defaults and exact-path project deviations."""
    return header_policy(
        text,
        path,
        _HEADER,
        libraries=config.bash_libraries,
        overrides=config.strict_overrides,
    )


def note_incomplete(message: str) -> int:
    print(message)
    return 2


@dataclass
class BashRun:
    """One pass over a project's files, which also remembers its Bats files."""

    root: Path
    config: ShellConfig
    bats: list[Path] = field(default_factory=list[Path])

    def check(self, files: Sequence[str]) -> int:
        """Inspect owned inputs using argument arrays; never run target bodies."""
        checks = {"bash": self._check_bash, "bats": self._check_bats}
        status = check_files(self.root, self.config, files, checks)
        if status is None:
            return note_incomplete("note: no applicable Bash or Bats inputs")
        return status

    @cached_property
    def _minimum(self) -> tuple[int, int, int] | None:
        minimum = self.config.bash_minimum_version or "5.2"
        if re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", minimum) is None:
            return None
        major, minor, patch = (*(int(part) for part in minimum.split(".")), 0)[:3]
        return major, minor, patch

    @cached_property
    def _bash_support(self) -> int:
        minimum = self.config.bash_minimum_version or "5.2"
        if self._minimum is None:
            return note_incomplete(
                f"note: unsupported Bash minimum_version: {minimum!r}"
            )
        status, output = command(["bash", "--version"], self.root, capture=True)
        if status:
            return status
        match = re.search(r"version\s+(\d+)\.(\d+)(?:\.(\d+))?", output)
        if match is None:
            return note_incomplete("note: cannot determine the selected Bash version")
        actual = tuple(int(part or "0") for part in match.groups())
        print(
            f"note: selected Bash {'.'.join(map(str, actual))} on PATH; required minimum {minimum}"
        )
        if actual < self._minimum:
            return note_incomplete("note: selected Bash is below the required minimum")
        return 0

    @cached_property
    def _bats_support(self) -> int:
        for argv in (["shfmt", "-ln", "bats"], ["shellcheck", "--shell=bats", "-"]):
            if command(argv, self.root, capture=True, data=_BATS_PROBE)[0]:
                return note_incomplete("note: Bats-aware static tooling is unavailable")
        return 0

    def _check_bash(self, found: Classification) -> int:
        if self._bash_support:
            return self._bash_support
        source = self._read(found)
        if source is None:
            return 2
        parsed, tree = source
        syntax, _ = command(["bash", "-n", "--", tree.path], self.root)
        policy = strict_policy(tree.text, found.path, self.config)
        ast_status = 0
        if parsed == 0:
            ast_status, policy = self._check_tree(found.path, tree.tree, policy)
        print(f"syntax: {policy.message}")
        style = self._check_syntax_and_style(found, source, syntax)
        return max(policy.status, ast_status, style)

    def _check_bats(self, found: Classification) -> int:
        source = self._read(found)
        if source is None:
            return 2
        self.bats.append(Path(source[1].path))
        if self._bats_support:
            return 2
        return self._check_syntax_and_style(found, source, source[0])

    def _read(self, found: Classification) -> tuple[int, ShellSource] | None:
        path = project_root(self.root) / found.path
        text = read_candidate(path, found.path)
        if text is None:
            return None
        parsed, tree = parse_shell(self.root, str(path), found.dialect, text)
        return parsed, ShellSource(str(path), found.dialect, text, tree)

    def _check_tree(
        self, name: str, tree: str, policy: PolicyResult
    ) -> tuple[int, PolicyResult]:
        try:
            raw_tree: object = json.loads(tree)
        except ValueError:
            return 0, PolicyResult(2, f"{name!r}: invalid shell parser output")
        if name in self.config.bash_libraries:
            status = library_tree_policy(raw_tree, function_names(raw_tree))
            return 0, PolicyResult(
                status, f"{name!r}: library caller-option check status {status}"
            )
        findings = check_bash_ast(raw_tree, self._minimum or (5, 2, 0))
        for finding in findings:
            print(f"ast: {name!r}: {finding}")
        return (1 if findings else 0), policy

    def _check_syntax_and_style(
        self, found: Classification, source: tuple[int, ShellSource], syntax: int
    ) -> int:
        print(f"syntax: {found.path!r}: status {syntax}")
        optional = (
            [f"--enable={SHELLCHECK_OPTIONAL}"] if found.dialect == "bash" else []
        )
        shellcheck = [f"--shell={found.dialect}", *optional]
        style = check_style(self.root, found.path, source, self.config, shellcheck)
        return max(syntax, source[0], style)
