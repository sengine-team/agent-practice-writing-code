"""The CSS gate prints commands and runs stylelint plus biome when present."""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING

from conftest import MISSING_TOOL_PREFIX, PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

RESOLVER = PLUGIN_DIR / "skills/writing-css/resolve_gate.sh"


def test_resolver_prints_default_css_gate(tmp_path: Path) -> None:
    (tmp_path / "app.css").write_text("body { margin: 0; }\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(RESOLVER), str(tmp_path)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0
    assert "stylelint" in result.stdout
    assert "biome" in result.stdout
    assert "--report-needless-disables" in result.stdout
    assert "--report-invalid-scope-disables" in result.stdout


def test_sample_conventions_comment_keeps_profile(tmp_path: Path) -> None:
    (tmp_path / "app.css").write_text("body { margin: 0; }\n", encoding="utf-8")
    (tmp_path / "css-conventions.toml").write_text(
        'profile = "epub" # web, epub, or print\n', encoding="utf-8"
    )
    result = subprocess.run(
        ["bash", str(RESOLVER), str(tmp_path)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0
    assert "profile: epub-standard-ebooks" in result.stdout


def test_default_profile_is_web_app(tmp_path: Path) -> None:
    (tmp_path / "app.css").write_text("body { margin: 0; }\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(RESOLVER), str(tmp_path)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0
    assert "profile: web-app" in result.stdout
    assert "stylelint.config.mjs" in result.stdout


def test_auto_detects_standard_ebooks_from_epub_type(tmp_path: Path) -> None:
    css = tmp_path / "core.css"
    css.write_text(
        '@namespace epub "http://www.idpf.org/2007/ops";\n'
        'section[epub|type~="chapter"] > p + p { text-indent: 1em; }\n',
        encoding="utf-8",
    )
    result = subprocess.run(
        ["bash", str(RESOLVER), str(tmp_path)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0
    assert "profile: epub-standard-ebooks" in result.stdout
    assert "stylelint.epub.mjs" in result.stdout


def test_auto_detects_standard_ebooks_from_epub_path(tmp_path: Path) -> None:
    folder = tmp_path / "src" / "epub" / "css"
    folder.mkdir(parents=True)
    (folder / "core.css").write_text("p { text-indent: 1em; }\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(RESOLVER), str(folder)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0
    assert "profile: epub-standard-ebooks" in result.stdout


def test_standard_ebooks_selector_is_not_too_specific(tmp_path: Path) -> None:
    (tmp_path / "css-conventions.toml").write_text(
        'profile = "epub-standard-ebooks"\n', encoding="utf-8"
    )
    css = tmp_path / "core.css"
    css.write_text(
        '@namespace epub "http://www.idpf.org/2007/ops";\n'
        "\n"
        'section[epub|type~="chapter"] > p + p {\n'
        "  margin-top: 0;\n"
        "  text-indent: 1em;\n"
        "}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        ["bash", str(RESOLVER), "--run", str(tmp_path), str(css)],
        text=True,
        capture_output=True,
        check=False,
    )
    combined = result.stdout + result.stderr
    assert "Too high specificity" not in combined
    assert "selector-max-specificity" not in combined
    assert "selector-max-compound-selectors" not in combined
    assert "selector-max-combinators" not in combined


def test_web_app_flags_deep_contextual_selector(tmp_path: Path) -> None:
    (tmp_path / "css-conventions.toml").write_text(
        'profile = "web-app"\n', encoding="utf-8"
    )
    css = tmp_path / "app.css"
    css.write_text(
        ".page .chapter .lead + p {\n  margin-top: 0;\n}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        ["bash", str(RESOLVER), "--run", str(tmp_path), str(css)],
        text=True,
        capture_output=True,
        check=False,
    )
    combined = result.stdout + result.stderr
    assert result.returncode == 1
    assert (
        "Too high specificity" in combined
        or "selector-max-specificity" in combined
        or "selector-max-compound-selectors" in combined
        or "selector-max-combinators" in combined
    )


def test_run_finds_css_when_root_is_named_dist(tmp_path: Path) -> None:
    root = tmp_path / "dist"
    root.mkdir()
    css = root / "app.css"
    css.write_text(".x { colour: red; }\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(RESOLVER), "--run", str(root)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1
    combined = result.stdout + result.stderr
    assert "colour" in combined or "property-no-unknown" in combined


def test_run_mode_fails_on_unknown_property(tmp_path: Path) -> None:
    if shutil.which("stylelint") is None and shutil.which("npx") is None:
        import pytest

        pytest.skip(f"{MISSING_TOOL_PREFIX}stylelint")
    css = tmp_path / "bad.css"
    css.write_text(".x { colour: red; }\n", encoding="utf-8")
    result = subprocess.run(
        ["bash", str(RESOLVER), "--run", str(tmp_path), str(css)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 1
    combined = result.stdout + result.stderr
    assert "colour" in combined or "property-no-unknown" in combined
