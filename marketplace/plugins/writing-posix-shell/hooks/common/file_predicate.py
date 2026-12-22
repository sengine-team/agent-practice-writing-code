# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/shell_file_predicate.py.tmpl
# Regenerate with: just hooks
"""Route owned POSIX shell files using this installed plugin's classifier."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[2] / "skills/writing-posix-shell"),
)
from shell_support import Classification, classify_file, load_config


def config_root(root: Path, path: Path) -> Path:
    """Select nearest config inside a Git repo; retain a non-Git cwd boundary."""
    return path.parent if (root / ".git").exists() else root


def classify(root: Path, path: Path) -> Classification:
    """Keep lexical spelling for config rules and validate resolved containment."""
    return classify_file(root, path, load_config(config_root(root, path)))


def owns_dialect(dialect: str) -> bool:
    """Keep shell policy distinct in each independently rendered consumer."""
    owned = {"posix"}
    return dialect in owned


def accepts_file(root: Path, path: Path) -> bool:
    """Predicate contract used by the optional shared-ledger route."""
    return path.is_file() and owns_dialect(classify(root, path).dialect)
