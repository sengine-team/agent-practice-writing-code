"""Tests for the advisory PostToolUse post_edit.sh hook body."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import TYPE_CHECKING

from conftest import FIXTURES_DIR, PLUGIN_DIR, requires_cargo

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_POST = PLUGIN_DIR / "hooks" / "common" / "post_edit.sh"
_CLEAN = FIXTURES_DIR / "clean_crate"
_BADFMT = FIXTURES_DIR / "badfmt_crate"
_PEDANTIC = FIXTURES_DIR / "pedantic_only_crate"
_MOD_REACHABLE = FIXTURES_DIR / "mod_reachable_crate"


def _post_edit(
    stdin_obj: Mapping[str, object],
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    e = os.environ.copy()
    e["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN_DIR)
    if env:
        e.update(env)
    return subprocess.run(
        ["bash", str(_POST)],
        input=json.dumps(stdin_obj),
        capture_output=True,
        text=True,
        env=e,
    )


def _make_repo(tmp_path: Path, fixture: Path, *, opt_in: bool) -> Path:
    """Copy a fixture crate into a fresh git repo under tmp_path."""
    repo = tmp_path / "repo"
    shutil.copytree(
        fixture, repo, ignore=shutil.ignore_patterns("target", "Cargo.lock")
    )
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "init"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    if opt_in:
        marker = repo / ".claude" / "writing-rust-gate.local"
        marker.parent.mkdir(parents=True)
        marker.write_text("")
        # intentionally untracked -- do not git-add
    return repo


def test_no_opt_in_silent(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, _BADFMT, opt_in=False)
    target = repo / "src" / "lib.rs"
    r = _post_edit({"tool_input": {"file_path": str(target)}})
    assert r.returncode == 0
    assert r.stdout.strip() == ""


def test_no_opt_in_does_not_mutate_formatting(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, _BADFMT, opt_in=False)
    target = repo / "src" / "lib.rs"
    before = target.read_text(encoding="utf-8")
    r = _post_edit({"tool_input": {"file_path": str(target)}})
    assert r.returncode == 0
    assert target.read_text(encoding="utf-8") == before
    assert "additionalContext" not in r.stdout


def test_non_rust_path_silent(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, _CLEAN, opt_in=True)
    md = repo / "notes.md"
    md.write_text("hello\n", encoding="utf-8")
    before = md.read_text(encoding="utf-8")
    r = _post_edit({"tool_input": {"file_path": str(md)}})
    assert r.returncode == 0
    assert r.stdout.strip() == ""
    assert md.read_text(encoding="utf-8") == before


def test_rust_file_outside_cargo_project_silent(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    marker = repo / ".claude" / "writing-rust-gate.local"
    marker.parent.mkdir(parents=True)
    marker.write_text("")  # untracked opt-in
    loose = repo / "loose.rs"
    loose.write_text("pub fn f( ) -> u32{1}\n", encoding="utf-8")
    before = loose.read_text(encoding="utf-8")
    r = _post_edit({"tool_input": {"file_path": str(loose)}})
    assert r.returncode == 0
    assert r.stdout.strip() == ""
    assert loose.read_text(encoding="utf-8") == before


@requires_cargo
def test_opt_in_bad_format_is_reformatted_and_reported(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, _BADFMT, opt_in=True)
    target = repo / "src" / "lib.rs"
    before = target.read_text(encoding="utf-8")
    r = _post_edit({"tool_input": {"file_path": str(target)}})
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    after = target.read_text(encoding="utf-8")
    assert after != before, "expected the format autofix to mutate the file on disk"
    assert "additionalContext" in r.stdout
    payload = json.loads(r.stdout)
    ctx = payload["hookSpecificOutput"]["additionalContext"]
    assert payload["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
    assert "Applied format autofix" in ctx
    assert "re-read" in ctx.lower()
    assert "writing-rust gate" in ctx


@requires_cargo
def test_opt_in_reformats_only_the_touched_file(tmp_path: Path) -> None:
    """The autofix must be the only thing that writes -- and only to one file."""
    repo = _make_repo(tmp_path, _BADFMT, opt_in=True)
    target = repo / "src" / "lib.rs"
    other = repo / "Cargo.toml"
    other_before = other.read_text(encoding="utf-8")
    _post_edit({"tool_input": {"file_path": str(target)}})
    assert other.read_text(encoding="utf-8") == other_before


@requires_cargo
def test_opt_in_reformats_only_the_touched_file_not_a_mod_sibling(
    tmp_path: Path,
) -> None:
    """A `mod`-reachable sibling must not be reformatted by the single-file autofix.

    `mod_reachable_crate` has two badly formatted files: `src/lib.rs` (the crate root,
    declaring `mod sibling;`) and `src/sibling.rs` (reachable from it). Both start
    misformatted, so a sibling that is still misformatted afterward is a meaningful
    assertion, not a vacuous one -- unlike checking `Cargo.toml`, which no formatter
    invocation ever touches either way.

    `cargo fmt -- <file>` was measured (see the post_edit.sh comment) to still discover
    and reformat the crate's root file even when only the sibling path is named. This
    test pins that regression: editing the sibling must leave the root's formatting
    untouched.
    """
    repo = _make_repo(tmp_path, _MOD_REACHABLE, opt_in=True)
    touched = repo / "src" / "sibling.rs"
    sibling = repo / "src" / "lib.rs"
    touched_before = touched.read_text(encoding="utf-8")
    sibling_before = sibling.read_text(encoding="utf-8")
    r = _post_edit({"tool_input": {"file_path": str(touched)}})
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert touched.read_text(encoding="utf-8") != touched_before, (
        "expected the touched file itself to be reformatted"
    )
    assert sibling.read_text(encoding="utf-8") == sibling_before, (
        "a mod-reachable sibling must not be reformatted by a single-file autofix"
    )


@requires_cargo
def test_opt_in_clean_crate_is_silent(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, _CLEAN, opt_in=True)
    target = repo / "src" / "lib.rs"
    before = target.read_text(encoding="utf-8")
    r = _post_edit({"tool_input": {"file_path": str(target)}})
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    assert target.read_text(encoding="utf-8") == before
    assert r.stdout.strip() == ""


@requires_cargo
def test_opt_in_clippy_finding_is_not_modified(tmp_path: Path) -> None:
    repo = _make_repo(tmp_path, _PEDANTIC, opt_in=True)
    target = repo / "src" / "lib.rs"
    before = target.read_text(encoding="utf-8")
    r = _post_edit({"tool_input": {"file_path": str(target)}})
    assert r.returncode == 0, f"stderr={r.stderr!r} stdout={r.stdout!r}"
    after = target.read_text(encoding="utf-8")
    assert after == before, "clippy findings must never be auto-fixed"
    assert "additionalContext" in r.stdout
    payload = json.loads(r.stdout)
    ctx = payload["hookSpecificOutput"]["additionalContext"]
    assert "Remaining diagnostics" in ctx
    assert "clippy" in ctx.lower()
    assert "Applied format autofix" not in ctx


def test_post_edit_avoids_bash4_array_builtins() -> None:
    script = _POST.read_text(encoding="utf-8")

    assert "mapfile" not in script
    assert "readarray" not in script
