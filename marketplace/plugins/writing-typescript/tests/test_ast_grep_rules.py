from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

AST_GREP_ROOT = (
    Path(__file__).resolve().parents[1] / "skills/writing-typescript/ast-grep"
)
EXPECTED_PACKS = (
    "typescript",
    "react",
    "zustand",
    "xstate",
    "tanstack-query",
    "rtl",
    "zod",
    "ssr",
)
ALLOWED_LANGUAGES = {"typescript", "tsx"}
ALLOWED_SEVERITIES = {"error", "warning", "hint"}


def _split_docs(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    return [doc.strip() for doc in re.split(r"(?m)^---\s*$", text) if doc.strip()]


def _field(doc: str, name: str) -> str | None:
    match = re.search(rf"(?m)^{re.escape(name)}:\s*(.+)$", doc)
    return match.group(1).strip() if match else None


def test_sgconfig_declares_rules_and_tests() -> None:
    config = (AST_GREP_ROOT / "sgconfig.yml").read_text(encoding="utf-8")
    assert "ruleDirs:" in config
    assert "- rules" in config
    assert "testConfigs:" in config
    assert "testDir: cases" in config


def test_ast_grep_rule_pack_covers_all_eight_domains_with_paired_tests() -> None:
    rule_ids: list[str] = []
    for pack in EXPECTED_PACKS:
        rule_file = AST_GREP_ROOT / "rules" / f"{pack}.yml"
        test_file = AST_GREP_ROOT / "cases" / f"{pack}.yml"
        assert rule_file.is_file(), f"missing rule pack: {rule_file}"
        assert test_file.is_file(), f"missing test pack: {test_file}"

        rules = _split_docs(rule_file)
        tests = _split_docs(test_file)
        assert len(rules) >= 2, f"{pack} needs at least two rules"
        pack_rule_ids: list[str] = []
        for doc in rules:
            rule_id = _field(doc, "id")
            language = _field(doc, "language")
            severity = _field(doc, "severity")
            message = _field(doc, "message")
            assert rule_id, f"missing id in {rule_file}"
            assert language in ALLOWED_LANGUAGES, f"bad language in {rule_id}"
            assert severity in ALLOWED_SEVERITIES, f"bad severity in {rule_id}"
            assert message, f"missing message in {rule_id}"
            assert re.search(r"(?m)^rule:\s*$", doc), f"missing rule block in {rule_id}"
            pack_rule_ids.append(rule_id)

        pack_test_ids: list[str] = []
        for doc in tests:
            test_id = _field(doc, "id")
            assert test_id, f"missing id in {test_file}"
            assert re.search(r"(?m)^valid:\s*$", doc), f"missing valid cases in {test_id}"
            assert re.search(r"(?m)^invalid:\s*$", doc), (
                f"missing invalid cases in {test_id}"
            )
            pack_test_ids.append(test_id)

        assert pack_test_ids == pack_rule_ids
        rule_ids.extend(pack_rule_ids)

    assert len(rule_ids) == len(set(rule_ids)), "duplicate ast-grep rule IDs"
    assert len(rule_ids) >= 20


def test_ast_grep_cli_passes_pack_when_installed() -> None:
    binary = shutil.which("ast-grep") or shutil.which("sg")
    if binary is None:
        pytest.skip("missing tool: ast-grep not on PATH; mise.toml pins it")
    result = subprocess.run(
        [binary, "test", "--skip-snapshot-tests", "--config", str(AST_GREP_ROOT / "sgconfig.yml")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
