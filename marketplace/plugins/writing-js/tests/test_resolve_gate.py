"""Print-mode and --run contract for the writing-js gate."""

from __future__ import annotations

from typing import TYPE_CHECKING

from conftest import run_gate

if TYPE_CHECKING:
    from pathlib import Path


def test_print_mode_names_oxlint_and_node_check(tmp_path: Path) -> None:
    (tmp_path / "app.js").write_text("console.log(1);\n", encoding="utf-8")
    result = run_gate(str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "lint:" in result.stdout
    assert "oxlint" in result.stdout
    assert "typecheck:" in result.stdout
    assert "node --check" in result.stdout


def test_print_mode_adds_tsc_when_jsconfig_checkjs(tmp_path: Path) -> None:
    (tmp_path / "app.js").write_text(
        "/** @type {number} */\nconst n = 1;\n", encoding="utf-8"
    )
    (tmp_path / "jsconfig.json").write_text(
        '{"compilerOptions":{"checkJs":true,"allowJs":true}}\n',
        encoding="utf-8",
    )
    result = run_gate(str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert "tsc" in result.stdout
    assert "--checkJs" in result.stdout or "checkJs" in result.stdout


def test_run_mode_fails_on_corpus_defect(tmp_path: Path) -> None:
    (tmp_path / "bad.js").write_text("const x = missingName;\n", encoding="utf-8")
    result = run_gate("--run", str(tmp_path))
    assert result.returncode == 1, result.stdout + result.stderr
