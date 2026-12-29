"""Find stylelint and biome, and choose the stylelint config."""

from __future__ import annotations

import shutil
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent


def config_for(profile: str) -> Path:
    if profile == "epub-standard-ebooks":
        return SKILL_DIR / "stylelint.epub.mjs"
    if profile == "print-static":
        return SKILL_DIR / "stylelint.print.mjs"
    return SKILL_DIR / "stylelint.config.mjs"


def tool_path(name: str) -> str | None:
    """Return the skill's own copy of the tool, else the one on PATH."""
    candidate = SKILL_DIR / "node_modules" / ".bin" / name
    return str(candidate) if candidate.is_file() else shutil.which(name)


def tool_command(name: str) -> str:
    """Return the command to show for the tool, installed or not."""
    return tool_path(name) or f"npx --no-install {name}"
