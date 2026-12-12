"""HTML5 and XHTML5 corpus defects for the fast checker and gate."""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

CORPUS = PLUGIN_DIR / "tests/fixtures/corpus"
FAST = PLUGIN_DIR / "hooks/common/html_fast_check.py"
GATE = PLUGIN_DIR / "skills/writing-html/resolve_gate.sh"

HTML5_DEFECTS = {
    "missing-alt.html": "alt",
    "missing-lang.html": "lang",
    "xml-lang-only.html": "lang",
    "missing-title.html": "title",
    "duplicate-id.html": "duplicate-id",
    "onclick.html": "xss",
    "javascript-href.html": "xss",
    "javascript-srcset.html": "xss",
    "self-closing-div.html": "unclosed",
    "unclosed.html": "unclosed",
}
XHTML_DEFECTS = {
    "missing-alt.xhtml": "alt",
    "duplicate-id.xhtml": "duplicate-id",
    "onclick.xhtml": "xss",
    "javascript-href.xhtml": "xss",
    "not-well-formed.xhtml": "unclosed",
    "uppercase.xhtml": "case",
    "self-closing-script.xhtml": "case",
}


def _fast(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(FAST), str(path)],
        check=False,
        capture_output=True,
        text=True,
    )


def test_good_html5_and_xhtml_are_clean() -> None:
    assert _fast(CORPUS / "html5/good.html").returncode == 0
    assert _fast(CORPUS / "html5/omitted-p.html").returncode == 0
    assert _fast(CORPUS / "html5/omitted-optional.html").returncode == 0
    assert _fast(CORPUS / "html5/svg-self-close.html").returncode == 0
    assert _fast(CORPUS / "html5/omitted-head.html").returncode == 0
    assert _fast(CORPUS / "xhtml5/good.xhtml").returncode == 0
    assert _fast(CORPUS / "xhtml5/cdata.xhtml").returncode == 0
    assert _fast(CORPUS / "xhtml5/xml-lang-only.xhtml").returncode == 0


@pytest.mark.parametrize(("name", "code"), sorted(HTML5_DEFECTS.items()))
def test_html5_corpus_defects(name: str, code: str) -> None:
    result = _fast(CORPUS / "html5" / name)
    assert result.returncode == 1
    assert code in result.stdout


@pytest.mark.parametrize(("name", "code"), sorted(XHTML_DEFECTS.items()))
def test_xhtml_corpus_defects(name: str, code: str) -> None:
    result = _fast(CORPUS / "xhtml5" / name)
    assert result.returncode == 1
    assert code in result.stdout


def test_fast_check_stays_under_40ms() -> None:
    path = CORPUS / "html5/good.html"
    result = subprocess.run(
        [sys.executable, "-I", str(FAST), "--measure", str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    elapsed_ms = float(result.stderr.splitlines()[0])
    assert elapsed_ms < 40, elapsed_ms


def test_cli_reports_html5_and_xhtml_findings() -> None:
    bad = subprocess.run(
        [sys.executable, "-I", str(FAST), str(CORPUS / "html5/onclick.html")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 1
    assert "xss" in bad.stdout
    good = subprocess.run(
        [sys.executable, "-I", str(FAST), str(CORPUS / "xhtml5/good.xhtml")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert good.returncode == 0


def test_gate_flags_corpus_defects_and_accepts_good_files(tmp_path: Path) -> None:
    html = tmp_path / "page.html"
    html.write_text(
        (CORPUS / "html5/onclick.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    bad = subprocess.run(
        ["bash", str(GATE), "--run", str(tmp_path), str(html)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 1
    assert "xss" in bad.stdout
    html.write_text(
        (CORPUS / "html5/good.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    xhtml = tmp_path / "page.xhtml"
    xhtml.write_text(
        (CORPUS / "xhtml5/good.xhtml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    good = subprocess.run(
        ["bash", str(GATE), "--run", str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert good.returncode == 0, good.stdout + good.stderr


def test_gate_degrades_when_optional_tools_are_absent(tmp_path: Path) -> None:
    html = tmp_path / "page.html"
    html.write_text(
        (CORPUS / "html5/good.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    result = subprocess.run(
        ["bash", str(GATE), "--run", str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "not found; skipped" in result.stdout


def test_xhtml_gate_uses_xmllint(tmp_path: Path) -> None:
    path = tmp_path / "broken.xhtml"
    path.write_text(
        (CORPUS / "xhtml5/not-well-formed.xhtml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    result = subprocess.run(
        ["bash", str(GATE), "--run", str(tmp_path), str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "xmllint" in result.stdout or "unclosed" in result.stdout


def test_gate_rejects_missing_root(tmp_path: Path) -> None:
    result = subprocess.run(
        ["bash", str(GATE), "--run", str(tmp_path / "missing")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "not a directory" in result.stderr


def test_gate_rejects_missing_named_file(tmp_path: Path) -> None:
    result = subprocess.run(
        ["bash", str(GATE), "--run", str(tmp_path), str(tmp_path / "missing.html")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert "not an HTML file" in result.stderr


def test_gate_scans_project_under_dist(tmp_path: Path) -> None:
    root = tmp_path / "dist" / "site"
    root.mkdir(parents=True)
    (root / "page.html").write_text(
        (CORPUS / "html5/onclick.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    result = subprocess.run(
        ["bash", str(GATE), "--run", str(root)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "xss" in result.stdout


def test_fast_check_reports_invalid_utf8(tmp_path: Path) -> None:
    path = tmp_path / "bad.html"
    path.write_bytes(b"\xff\xfe<html>")
    result = _fast(path)
    assert result.returncode == 1
    assert "encoding" in result.stdout
