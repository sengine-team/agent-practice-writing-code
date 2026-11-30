"""Pytest setup for the standalone POSIX shell plugin tests."""

from __future__ import annotations

import sys
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_DIR / "skills" / "writing-posix-shell"))
