# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_support.py.tmpl
# Regenerate with: just hooks
"""Static shell-file classification shared by the shell language plugins.

This helper reads candidate text and Git metadata but never executes, sources,
or otherwise evaluates a candidate file.
"""

from __future__ import annotations

import os
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

from shell_config import (
    ShellConfig,
    check_override_options,
    parse_config,
)
from shell_evidence import NO_EVIDENCE, static_evidence
from shell_values import table

_CONFIG_NAME = "shell-conventions.toml"


@dataclass(frozen=True)
class Classification:
    """The static classification of one root-relative shell candidate."""

    path: str
    dialect: str
    reason: str


def _relative_path(root: Path, path: Path) -> tuple[Path, str] | None:
    root_resolved = root.resolve()
    project_root = _project_root(root_resolved)
    candidate = path if path.is_absolute() else root_resolved / path
    lexical = Path(os.path.normpath(os.fspath(candidate)))
    display = os.fspath(path)
    try:
        relative = lexical.relative_to(project_root)
    except ValueError:
        return None
    return lexical, relative.as_posix() or display


def _git_root(root: Path) -> Path | None:
    result = subprocess.run(
        ["git", "-C", os.fspath(root), "rev-parse", "--show-toplevel"],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return Path(os.fsdecode(result.stdout).strip()).resolve()


def _project_root(root: Path) -> Path:
    return _git_root(root) or root.resolve()


def _validate_strict_overrides(root: Path, config: ShellConfig) -> None:
    project_root = _project_root(root)
    for override in config.strict_overrides:
        result = classify_file(project_root, project_root / override.path, config)
        if result.dialect not in {"bash", "posix"}:
            raise ValueError(
                f"strict override must target a resolved executable shell file: {override.path}"
            )
        check_override_options(override, result.dialect)


def load_config(root: Path) -> ShellConfig:
    """Load the nearest shell configuration up to the Git root, without merging."""
    root_resolved = root.resolve()
    if not root_resolved.is_dir():
        raise ValueError(f"shell root is not a directory: {root}")
    boundary = _git_root(root_resolved) or root_resolved
    current = root_resolved
    while True:
        candidate = current / _CONFIG_NAME
        if candidate.is_file():
            try:
                with candidate.open("rb") as handle:
                    data: object = tomllib.load(handle)
            except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
                raise ValueError(f"invalid {candidate}: {error}") from error
            config = parse_config(table(data, field=_CONFIG_NAME))
            _validate_strict_overrides(root_resolved, config)
            return config
        if current == boundary or current.parent == current:
            return ShellConfig()
        current = current.parent


def classify_file(root: Path, path: Path, config: ShellConfig) -> Classification:
    """Classify *path* from static evidence, without running the candidate."""
    located = _relative_path(root, path)
    if located is None:
        return Classification(path.as_posix(), "other", "path escapes root")
    candidate, relative_path = located
    evidence = _file_evidence(root, candidate, relative_path, config)
    return Classification(relative_path, *evidence)


def _file_evidence(
    root: Path, candidate: Path, relative_path: str, config: ShellConfig
) -> tuple[str, str]:
    if not candidate.exists():
        return "other", "path does not exist"
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(_project_root(root))
    except (OSError, ValueError):
        return "other", "path escapes root"
    configured = dict(config.files).get(relative_path)
    if configured is not None:
        dialect = "other" if configured == "ignore" else configured
        return dialect, "configured files entry"
    try:
        with resolved.open("rb") as handle:
            content = handle.read(65_536).decode("utf-8", errors="replace")
    except OSError:
        return "other", "candidate is unreadable"
    return _library_evidence(
        relative_path, static_evidence(relative_path, content), config
    )


def _library_evidence(
    relative_path: str, evidence: tuple[str, str], config: ShellConfig
) -> tuple[str, str]:
    """Let a library declaration decide only where the file itself is silent."""
    declared = [
        dialect
        for dialect, libraries in (
            ("bash", config.bash_libraries),
            ("posix", config.posix_libraries),
        )
        if relative_path in libraries
    ]
    if not declared:
        return evidence
    if len(declared) > 1:
        return "unknown", "conflicting library declarations"
    if evidence[1] in NO_EVIDENCE:
        return declared[0], f"configured {declared[0].title()} library"
    if evidence[0] in {"unknown", declared[0]}:
        return evidence
    return "unknown", "library declaration conflicts with static shell evidence"


def discover_files(root: Path) -> list[Path]:
    """Return tracked plus nonignored untracked files without walking the tree."""
    lookup_root = root.resolve()
    root_resolved = _project_root(lookup_root)
    git_root = _git_root(root_resolved)
    if git_root is None:
        return []
    result = subprocess.run(
        [
            "git",
            "-C",
            os.fspath(root_resolved),
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
        ],
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return []
    config = load_config(lookup_root)
    files: list[Path] = []
    for raw_path in result.stdout.split(b"\0"):
        if not raw_path:
            continue
        path = root_resolved / os.fsdecode(raw_path)
        try:
            path.resolve(strict=False).relative_to(root_resolved)
        except ValueError:
            continue
        classification = classify_file(root_resolved, path, config)
        if (
            classification.reason != "no static shell evidence"
            and classification.dialect != "other"
        ):
            files.append(path)
    return files
