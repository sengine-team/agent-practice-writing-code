"""HTML <script> extraction for single-file games."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import TYPE_CHECKING

from conftest import SKILL_DIR, TESTS_DIR, is_object_list, object_dict

if TYPE_CHECKING:
    from pathlib import Path

_EXTRACT = SKILL_DIR / "extract_html_scripts.py"
_GAME = TESTS_DIR / "fixtures" / "html" / "game.html"
_GOOD = TESTS_DIR / "fixtures" / "html" / "good.html"


def _extract(path: Path) -> dict[str, object]:
    result = subprocess.run(
        [sys.executable, str(_EXTRACT), str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    data: object = json.loads(result.stdout)
    return object_dict(data)


def test_extracts_inline_script_with_html_line() -> None:
    data = _extract(_GAME)
    scripts = data["scripts"]
    assert is_object_list(scripts)
    assert len(scripts) == 1
    script = object_dict(scripts[0])
    assert script["start_line"] == 9
    source = script["source"]
    assert isinstance(source, str)
    assert "innerHTML" in source


def test_good_html_script_has_no_xss_sink() -> None:
    data = _extract(_GOOD)
    scripts = data["scripts"]
    assert is_object_list(scripts)
    source = object_dict(scripts[0])["source"]
    assert isinstance(source, str)
    assert "innerHTML" not in source
    assert "textContent" in source
