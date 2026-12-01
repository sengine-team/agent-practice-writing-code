from __future__ import annotations

import sys
from pathlib import Path

from marketplace_validation.marketplace import validate

ROOT = Path(__file__).resolve().parents[1]

__all__ = ["main", "validate"]


def main() -> int:
    """CLI entry point; defaults dist_root to <repo>/dist/."""
    dist_root = ROOT / "dist"
    errors = validate(dist_root)
    if errors:
        for error in errors:
            print(f"marketplace validation failed: {error}", file=sys.stderr)
        return 1
    print("Staged marketplace validation passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
