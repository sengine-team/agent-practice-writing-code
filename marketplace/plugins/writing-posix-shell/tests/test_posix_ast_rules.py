"""Tests for the 7 ShellCheck optional checks and 8 deterministic POSIX AST rules."""

from __future__ import annotations

import json
import re
import subprocess
import time
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR
from posix_ast_rules import check_ast
from posix_static import SHELLCHECK_OPTIONAL
from test_corpus import CORPUS, controlled_environment
from test_resolve_gate import invoke, project, real_env

if TYPE_CHECKING:
    from pathlib import Path


def _parse_ast(source: str) -> object:
    proc = subprocess.run(
        ["shfmt", "-ln", "posix", "--to-json"],
        input=source,
        env=controlled_environment(),
        text=True,
        capture_output=True,
        check=True,
        timeout=10,
    )
    return json.loads(proc.stdout)


def _codes(source: str) -> list[str]:
    return [finding.code for finding in check_ast(_parse_ast(source))]


@pytest.mark.parametrize(
    ("code", "body"),
    [
        ("SC2312", 'printf "%s\\n" "$(false)"\n'),
        ("SC2230", "which sh >/dev/null\n"),
        ("SC2244", 'var=a\nif [ "$var" ]; then :; fi\n'),
        ("SC2236", 'var=a\nif [ ! -z "$var" ]; then :; fi\n'),
        ("SC2248", 'var=1\nprintf "%s\\n" $var\n'),
        ("SC2249", 'var=a\ncase "$var" in a) : ;; esac\n'),
        ("SC2154", 'printf "%s\\n" "$UNASSIGNED_UPPER"\n'),
    ],
)
def test_shellcheck_optional_checks_active_in_gate(tmp_path: Path, code: str, body: str) -> None:
    assert len(SHELLCHECK_OPTIONAL) == 7
    root = project(tmp_path)
    (root / "ok.sh").write_text("#!/bin/sh\nset -eu\n" + body)
    result = invoke(root, "--run", "ok.sh", env=real_env())
    assert result.returncode == 1
    assert code in result.stdout + result.stderr


@pytest.mark.parametrize(
    ("expected", "snippet"),
    [
        ("PSH001", "sed -i 's/a/b/' file\n"),
        ("PSH001", "sed -i.bak 's/a/b/' file\n"),
        ("PSH001", "command sed -i'' 's/a/b/' file\n"),
        ("PSH001", "readlink -f ./target\n"),
        ("PSH001", "stat -c %s ./target\n"),
        ("PSH001", "date -d yesterday\n"),
        ("PSH001", "grep -P 'foo' ./file\n"),
        ("PSH001", "find . -print0\n"),
        ("PSH001", "find . -maxdepth 1 -type f\n"),
        ("PSH001", "xargs -0 rm\n"),
        ("PSH001", "IFS= read -r -d '' item\n"),
        ("PSH001", "cp --preserve=all a b\n"),
        ("PSH002", 'for f in ./*.txt; do printf "%s\\n" "$f"; done\n'),
        ("PSH002", 'for f in "$dir"/*.log; do cat "$f"; done\n'),
        ("PSH003", "work() { cd /tmp; printf ok; }\n"),
        ("PSH003", "work() { (cd /tmp; printf ok); }\n"),
        ("PSH004", 'cleanup() { rm -f ./x; exit "$?"; }\ntrap cleanup 0\n'),
        ("PSH004", "cleanup() { rm -f ./x; }\ntrap cleanup EXIT\n"),
        ("PSH004", 'cleanup() { status=$?; rm -f ./x; exit "$?"; }\ntrap cleanup 0\n'),
        ("PSH004", "trap 'rm -f ./x; exit $?' 0\n"),
        ("PSH005", 'eval "echo hi"\n'),
        ("PSH005", "cmd || true\n"),
        ("PSH005", "cmd || :\n"),
        ("PSH006", "read -r line\n"),
        ("PSH007", ". common.sh\n"),
        ("PSH007", '. "common.sh"\n'),
        ("PSH008", 'if ! grep foo bar; then status=$?; exit "$status"; fi\n'),
        ("PSH008", 'if true; then :; elif ! false; then exit "$?"; fi\n'),
        ("PSH008", '! false && status=$?\n'),
    ],
)
def test_ast_rules_catch_posix_gaps(expected: str, snippet: str) -> None:
    assert expected in _codes("#!/bin/sh\nset -eu\n" + snippet)


@pytest.mark.parametrize(
    "snippet",
    [
        "sed -e '-i' -n '1p' ./file\n",
        "grep -E -e '-P' ./file\n",
        "find . -type f -exec sh -c 'printf \"%s\\n\" \"$1\"' _ {} +\n",
        '/usr/bin/readlink "/proc/$$/exe"\n',
        "cp -- --weird ./dst\n",
        "command -v grep >/dev/null\n",
        'for f in ./*.txt; do [ -e "$f" ] || [ -L "$f" ] || continue; printf "%s\\n" "$f"; done\n',
        'for f in ./*.txt; do if [ -f "$f" ]; then printf "%s\\n" "$f"; fi; done\n',
        'for f; do printf "%s\\n" "$f"; done\n',
        'for f in "*.txt"; do printf "%s\\n" "$f"; done\n',
        'work() { cd /tmp || return "$?"; if cd /var; then :; fi; }\n',
        "cd /tmp\n",
        'cleanup() { status=$?; trap - 0; rm -f ./x; exit "$status"; }\ntrap cleanup 0\n',
        "trap 'rm -f ./stage' 0\ntrap - 0\n",
        "IFS= read -r line\nIFS=: read -r k v\n",
        '. ./common.sh\n. /etc/profile\n. "${0%/*}/lib.sh"\n. "$lib"\n',
        "if ! command -v foo >/dev/null; then exit 1; fi\n",
        'if grep foo bar; then :; else status=$?; exit "$status"; fi\n',
    ],
)
def test_ast_rules_zero_false_positives_on_valid_posix(snippet: str) -> None:
    assert _codes("#!/bin/sh\nset -eu\n" + snippet) == []


def test_ast_rules_and_gate_on_corpus_and_doc_example(tmp_path: Path) -> None:
    doc_example = re.findall(
        r"```sh\n(.*?)```",
        (PLUGIN_DIR / "skills/writing-posix-shell/posix-errors.md").read_text(),
        re.DOTALL,
    )[0]
    assert _codes(doc_example) == []
    for script in sorted(CORPUS.glob("*/corrected.sh")):
        assert _codes(script.read_text()) == [], script
    for name, expected in (
        ("unmatched-glob", "PSH002"),
        ("failed-cd", "PSH003"),
        ("cleanup-status", "PSH004"),
        ("cleanup-failure", "PSH004"),
        ("command-construction", "PSH005"),
    ):
        assert expected in _codes((CORPUS / name / "faulty.sh").read_text()), name
    root = project(tmp_path)
    (root / "bad.sh").write_text("#!/bin/sh\nset -eu\nread -r line\n")
    res = invoke(root, "--run", "bad.sh", env=real_env())
    assert res.returncode == 1
    assert "PSH006" in res.stdout


def test_ast_rule_pack_under_3ms_per_file() -> None:
    doc_example = re.findall(
        r"```sh\n(.*?)```",
        (PLUGIN_DIR / "skills/writing-posix-shell/posix-errors.md").read_text(),
        re.DOTALL,
    )[0]
    tree = _parse_ast(doc_example)
    runs = 50
    start = time.perf_counter()
    for _ in range(runs):
        assert check_ast(tree) == []
    elapsed_ms = (time.perf_counter() - start) * 1000.0 / runs
    assert elapsed_ms < 3.0, f"check_ast took {elapsed_ms:.3f}ms/file"
