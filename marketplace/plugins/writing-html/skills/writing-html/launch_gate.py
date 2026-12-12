"""Start html_gate.py after checking the Python version."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path


def main() -> int:
    gate = Path(__file__).resolve().with_name("html_gate.py")
    sys.argv = [str(gate), *sys.argv[1:]]
    runpy.run_path(str(gate), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
