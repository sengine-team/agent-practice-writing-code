"""Read the two-column override table out of the architecture doc."""

from __future__ import annotations

from typing import Final

from conftest import PLUGIN_DIR

SPEC_PATH: Final = (
    PLUGIN_DIR.parent.parent.parent / "docs" / "architecture" / "writing-cpp-plugin.md"
)
OVERRIDE_HEADING: Final = "## Project rules win, except for author discipline"
SPEC_ABSENT_REASON: Final = (
    "the architecture doc is not beside this plugin tree (copied out of the repo)"
)


def spec_table_cells() -> list[str]:
    """Return every non-empty cell of the override table, header row included."""
    text = SPEC_PATH.read_text(encoding="utf-8")
    section = text.split(OVERRIDE_HEADING, 1)[1].split("\n### ", 1)[0]
    cells: list[str] = []
    for line in section.splitlines():
        if not line.startswith("|") or set(line) <= {"|", "-", " "}:
            continue
        cells += [cell.strip() for cell in line.strip().strip("|").split("|")]
    return [cell for cell in cells if cell]
