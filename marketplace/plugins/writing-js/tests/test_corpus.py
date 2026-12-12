"""Corpus of real vanilla JavaScript defects the gate must catch."""

from __future__ import annotations

import pytest
from conftest import TESTS_DIR, run_gate

_CORPUS = TESTS_DIR / "fixtures" / "corpus"
_HTML = TESTS_DIR / "fixtures" / "html"

_DEFECTS = (
    ("undef.js", "no-undef"),
    ("eqeqeq.js", "eqeqeq"),
    ("promise.js", "catch-or-return"),
    ("proto.js", "no-proto"),
    ("prototype_builtins.js", "no-prototype-builtins"),
    ("xss.js", "no-restricted-properties"),
)


def test_clean_javascript_passes_run_file() -> None:
    result = run_gate("--run-file", str(_CORPUS / "good.js"))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(("name", "rule"), _DEFECTS)
def test_corpus_defect_fails_run_file(name: str, rule: str) -> None:
    result = run_gate("--run-file", str(_CORPUS / name))
    assert result.returncode == 1, result.stdout + result.stderr
    combined = result.stdout + result.stderr
    assert rule in combined


def test_html_game_xss_fails_run_file() -> None:
    result = run_gate("--run-file", str(_HTML / "game.html"))
    assert result.returncode == 1, result.stdout + result.stderr
    combined = result.stdout + result.stderr
    assert "innerHTML" in combined or "no-restricted-properties" in combined


def test_clean_html_game_passes_run_file() -> None:
    result = run_gate("--run-file", str(_HTML / "good.html"))
    assert result.returncode == 0, result.stdout + result.stderr


def test_syntax_error_fails_node_check(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    broken = tmp_path_factory.mktemp("syntax") / "broken.js"
    broken.write_text("function (\n", encoding="utf-8")
    result = run_gate("--run-file", str(broken))
    assert result.returncode == 1, result.stdout + result.stderr
