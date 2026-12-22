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
    "unclosed-br.xhtml": "void-close",
    "script.xhtml": "script",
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
    assert _fast(CORPUS / "xhtml5/se-chapter.xhtml").returncode == 0
    assert _fast(CORPUS / "html5/web-app.html").returncode == 0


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


def test_web_html5_allows_unclosed_voids_and_components() -> None:
    result = _fast(CORPUS / "html5/web-app.html")
    assert result.returncode == 0, result.stdout + result.stderr
    forced = subprocess.run(
        [
            sys.executable,
            "-I",
            str(FAST),
            "--profile",
            "epub-xhtml5-se",
            str(CORPUS / "html5/web-app.html"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert forced.returncode == 1
    assert "void-close" in forced.stdout
    assert "component" in forced.stdout
    assert "script" in forced.stdout
    assert "utility-class" in forced.stdout


def test_static_docs_profile_rejects_utility_classes_and_allows_html5_voids() -> None:
    clean = subprocess.run(
        [
            sys.executable,
            "-I",
            str(FAST),
            "--profile",
            "static-docs",
            str(CORPUS / "html5/static-docs.html"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert clean.returncode == 0, clean.stdout + clean.stderr
    dirty = subprocess.run(
        [
            sys.executable,
            "-I",
            str(FAST),
            "--profile",
            "static-docs",
            str(CORPUS / "html5/utility-classes.html"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert dirty.returncode == 1
    assert "utility-class" in dirty.stdout
    web = _fast(CORPUS / "html5/utility-classes.html")
    assert web.returncode == 0, web.stdout + web.stderr


def test_epub_namespace_selects_epub_profile(tmp_path: Path) -> None:
    result = _fast(CORPUS / "html5/epub-namespace.html")
    assert result.returncode == 0, result.stdout + result.stderr
    comment = tmp_path / "notes.html"
    comment.write_text(
        (
            '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
            '  <meta charset="utf-8">\n  <title>Comment only</title>\n'
            "</head>\n<body>\n  <!-- epub:type and xmlns:epub stay prose -->\n"
            "  <p>Body<br>text.</p>\n</body>\n</html>\n"
        ),
        encoding="utf-8",
    )
    prose = _fast(comment)
    assert prose.returncode == 0, prose.stdout + prose.stderr
    linked = tmp_path / "ops-link.html"
    linked.write_text(
        (
            '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
            '  <meta charset="utf-8">\n  <title>OPS link</title>\n'
            "</head>\n<body>\n"
            '  <a href="http://www.idpf.org/2007/ops">OPS</a>\n'
            "  <p>Body<br>text.</p>\n"
            '  <!-- xmlns="http://www.w3.org/1999/xhtml" -->\n'
            "</body>\n</html>\n"
        ),
        encoding="utf-8",
    )
    href = _fast(linked)
    assert href.returncode == 0, href.stdout + href.stderr
    gate = subprocess.run(
        ["bash", str(GATE), "--run", str(tmp_path), str(linked)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert gate.returncode == 0, gate.stdout + gate.stderr
    assert "profile: web-html5" in gate.stdout
    broken = subprocess.run(
        [
            sys.executable,
            "-I",
            str(FAST),
            str(CORPUS / "html5/web-app.html"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert broken.returncode == 0
    forced_web = subprocess.run(
        [
            sys.executable,
            "-I",
            str(FAST),
            "--profile",
            "web-html5",
            str(CORPUS / "xhtml5/unclosed-br.xhtml"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert forced_web.returncode == 0, forced_web.stdout + forced_web.stderr


def test_se_css_and_conventions_select_profile(tmp_path: Path) -> None:
    book = tmp_path / "src" / "epub" / "text"
    css = tmp_path / "src" / "epub" / "css"
    book.mkdir(parents=True)
    css.mkdir(parents=True)
    (css / "se.css").write_text("body { margin: 0; }\n", encoding="utf-8")
    page = book / "chapter.html"
    page.write_text(
        (CORPUS / "html5/web-app.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    detected = _fast(page)
    assert detected.returncode == 1
    assert "void-close" in detected.stdout
    (tmp_path / "html-conventions.toml").write_text(
        '[html]\nprofile = "web-html5"\n', encoding="utf-8"
    )
    configured = _fast(page)
    assert configured.returncode == 0, configured.stdout + configured.stderr


def test_gate_prints_detected_profile(tmp_path: Path) -> None:
    page = tmp_path / "chapter.xhtml"
    page.write_text(
        (CORPUS / "xhtml5/se-chapter.xhtml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    printed = subprocess.run(
        ["bash", str(GATE), str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert printed.returncode == 0, printed.stdout + printed.stderr
    assert "profile: epub-xhtml5-se" in printed.stdout
    assert "html-validate skipped for epub-xhtml5-se" in printed.stdout
    ran = subprocess.run(
        ["bash", str(GATE), "--run", str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert "profile: epub-xhtml5-se" in ran.stdout


def test_fast_check_reports_invalid_utf8(tmp_path: Path) -> None:
    path = tmp_path / "bad.html"
    path.write_bytes(b"\xff\xfe<html>")
    result = _fast(path)
    assert result.returncode == 1
    assert "encoding" in result.stdout
    gate = subprocess.run(
        ["bash", str(GATE), "--run", str(tmp_path), str(path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert gate.returncode == 1
    assert "encoding" in gate.stdout


def test_gate_accepts_profile_before_run(tmp_path: Path) -> None:
    html = tmp_path / "page.html"
    html.write_text(
        (CORPUS / "html5/good.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    result = subprocess.run(
        ["bash", str(GATE), "--profile", "web-html5", "--run", str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "profile: web-html5" in result.stdout
