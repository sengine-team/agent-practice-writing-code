"""Validate strict-lints.toml, clippy.toml baseline, and the ast-grep rule pack."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from typing import TYPE_CHECKING, Final

import pytest
from conftest import (
    FIXTURES_DIR,
    PLUGIN_DIR,
    SKILL_DIR,
    STRICT_LINTS,
    requires_cargo,
    run_cargo,
)

if TYPE_CHECKING:
    from pathlib import Path

_CLIPPY: Final = "clippy"
_CLIPPY_TOML: Final = SKILL_DIR / "clippy.toml"
_SGCONFIG: Final = SKILL_DIR / "ast-grep" / "sgconfig.yml"
_CORPUS_LIB: Final = FIXTURES_DIR / "corpus" / "src" / "lib.rs"
_MEASUREMENT_RECORD: Final = (
    PLUGIN_DIR.parents[2] / "docs" / "measurements" / "2026-08-21-clippy-levels.md"
)
_REASON_COMMENT_RE: Final = re.compile(r"^#\s*reason:\s*\S")
_REQUIRED_RESTRICTION_LINTS: Final = (
    "undocumented_unsafe_blocks",
    "unwrap_used",
    "indexing_slicing",
    "let_underscore_must_use",
    "allow_attributes",
    "allow_attributes_without_reason",
)


def _lints() -> dict[str, object]:
    with STRICT_LINTS.open("rb") as handle:
        parsed = tomllib.load(handle)
    return parsed["lints"][_CLIPPY]


def _clippy_config() -> dict[str, object]:
    with _CLIPPY_TOML.open("rb") as handle:
        return tomllib.load(handle)


def _allow_entry_lint_names() -> list[str]:
    names: list[str] = []
    for line in STRICT_LINTS.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or '"allow"' not in stripped:
            continue
        key = stripped.split("=", 1)[0].strip()
        names.append(f"clippy::{key.replace('-', '_')}")
    return names


def _ast_grep_cmd() -> list[str] | None:
    if exe := shutil.which("ast-grep"):
        return [exe]
    if sg := shutil.which("sg"):
        ver = subprocess.run(
            [sg, "--version"], capture_output=True, text=True, check=False
        )
        if ver.returncode == 0 and "ast-grep" in ver.stdout.lower():
            return [sg]
    if uvx := shutil.which("uvx"):
        return [uvx, "--from", "ast-grep-cli==0.51.3", "ast-grep"]
    return None


def test_pedantic_is_warn_at_negative_priority() -> None:
    assert _lints()["pedantic"] == {"level": "warn", "priority": -1}


def test_no_nursery_or_cargo_group() -> None:
    table = _lints()
    assert "nursery" not in table
    assert "cargo" not in table


def test_restriction_lints_enabled_at_warn() -> None:
    table = _lints()
    for lint in _REQUIRED_RESTRICTION_LINTS:
        assert table.get(lint) == {"level": "warn", "priority": 0}, lint


def test_every_allow_entry_carries_a_reason() -> None:
    lines = STRICT_LINTS.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or '"allow"' not in stripped:
            continue
        assert index > 0, f"allow entry has no line above it: {line.strip()}"
        previous = lines[index - 1]
        assert _REASON_COMMENT_RE.match(previous.strip()), (
            f"allow entry missing '# reason: ...' directly above it: {line.strip()!r}"
        )


def test_every_allow_entry_traces_to_the_measurement_record() -> None:
    names = _allow_entry_lint_names()
    assert names, "expected at least one measured allow entry"
    record = _MEASUREMENT_RECORD.read_text(encoding="utf-8")
    for lint in names:
        assert lint in record, f"allow entry {lint} has no measurement behind it"


def _table_paths(cfg: dict[str, object], key: str) -> set[str]:
    entries = cfg.get(key)
    assert isinstance(entries, list), f"{key} must be a list"
    paths: set[str] = set()
    for entry in entries:
        assert isinstance(entry, dict)
        path = entry.get("path")
        assert isinstance(path, str)
        paths.add(path)
    return paths


def test_clippy_toml_baseline_shape() -> None:
    cfg = _clippy_config()
    assert cfg.get("allow-unwrap-in-tests") is True
    assert cfg.get("allow-indexing-slicing-in-tests") is True
    assert {"tracing::span::Entered", "tracing::span::EnteredSpan"} <= _table_paths(
        cfg, "await-holding-invalid-types"
    )
    assert {
        "tokio::sync::mpsc::unbounded_channel",
        "reqwest::get",
        "reqwest::Client::new",
        "std::process::exit",
    } <= _table_paths(cfg, "disallowed-methods")


def _setup_probe_workspace(tmp_path: Path, lib_source: str) -> Path:
    tracing_stub = tmp_path / "tracing"
    (tracing_stub / "src").mkdir(parents=True)
    (tracing_stub / "Cargo.toml").write_text(
        '[package]\nname = "tracing"\nversion = "0.1.0"\nedition = "2024"\n',
        encoding="utf-8",
    )
    (tracing_stub / "src" / "lib.rs").write_text(
        "pub mod span {\n    pub struct Entered;\n"
        "    impl Drop for Entered { fn drop(&mut self) {} }\n}\n",
        encoding="utf-8",
    )
    probe = tmp_path / "probe"
    (probe / "src").mkdir(parents=True)
    (probe / "Cargo.toml").write_text(
        '[package]\nname = "probe"\nversion = "0.1.0"\nedition = "2024"\n\n'
        '[dependencies]\ntracing = { path = "../tracing" }\n\n'
        + STRICT_LINTS.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (probe / "clippy.toml").write_text(
        _CLIPPY_TOML.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (probe / "src" / "lib.rs").write_text(lib_source, encoding="utf-8")
    return probe / "Cargo.toml"


@requires_cargo
def test_baseline_catches_all_configured_violations(tmp_path: Path) -> None:
    manifest = _setup_probe_workspace(
        tmp_path,
        "pub fn bad_unwrap(v: Option<i32>) -> i32 { v.unwrap() }\n"
        "pub fn bad_index(v: &[i32]) -> i32 { v[0] }\n"
        'pub fn bad_discard(p: &str) { let _ = std::fs::write(p, b"x"); }\n'
        "#[allow(clippy::cast_possible_truncation)]\n"
        "pub fn bad_allow(x: u64) -> u32 { x as u32 }\n"
        "pub async fn bad_span_guard() {\n"
        "    let _g = tracing::span::Entered;\n"
        "    std::future::ready(()).await;\n"
        "}\n"
        "pub fn bad_exit() -> ! { std::process::exit(1) }\n",
    )
    res = run_cargo(
        "clippy",
        "--manifest-path",
        str(manifest),
        "--all-targets",
        "--message-format=json",
        "--",
        "-D",
        "warnings",
    )
    assert res.returncode != 0
    codes = {
        json.loads(line)["message"]["code"]["code"]
        for line in res.stdout.splitlines()
        if line.startswith("{")
        and json.loads(line).get("reason") == "compiler-message"
        and json.loads(line)["message"].get("code")
    }
    expected = {
        "clippy::unwrap_used",
        "clippy::indexing_slicing",
        "clippy::let_underscore_must_use",
        "clippy::allow_attributes",
        "clippy::allow_attributes_without_reason",
        "clippy::await_holding_invalid_type",
        "clippy::disallowed_methods",
    }
    assert expected <= codes, f"missing lints: {expected - codes}; got {codes}"


@requires_cargo
def test_baseline_allows_expect_with_reason_and_test_exemptions(tmp_path: Path) -> None:
    manifest = _setup_probe_workspace(
        tmp_path,
        '#[expect(clippy::cast_possible_truncation, reason = "bounded to u32 by caller")]\n'
        "pub fn ok_cast(x: u64) -> u32 { x as u32 }\n"
        "#[cfg(test)]\nmod tests {\n    #[test]\n    fn ok_in_tests() {\n"
        "        let v = [1, 2];\n        assert_eq!(v[0], *v.first().unwrap());\n    }\n}\n",
    )
    res = run_cargo(
        "clippy",
        "--manifest-path",
        str(manifest),
        "--all-targets",
        "--",
        "-D",
        "warnings",
    )
    assert res.returncode == 0, res.stderr


def test_ast_grep_rule_pack_tests_pass() -> None:
    cmd = _ast_grep_cmd()
    if cmd is None:
        pytest.skip("missing tool: ast-grep / uvx not on PATH")
    res = subprocess.run(
        [*cmd, "test", "-c", str(_SGCONFIG), "--skip-snapshot-tests"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_ast_grep_catches_corpus_collect_then_iterate() -> None:
    cmd = _ast_grep_cmd()
    if cmd is None:
        pytest.skip("missing tool: ast-grep / uvx not on PATH")
    res = subprocess.run(
        [*cmd, "scan", "-c", str(_SGCONFIG), "--json=stream", str(_CORPUS_LIB)],
        capture_output=True,
        text=True,
        check=False,
    )
    rule_ids = {
        json.loads(line)["ruleId"]
        for line in res.stdout.splitlines()
        if line.strip().startswith("{")
    }
    assert "rust-collect-then-iterate" in rule_ids
