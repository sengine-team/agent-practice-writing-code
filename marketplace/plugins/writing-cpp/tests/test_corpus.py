"""The shipped tidy baseline catches the recorded set of defects in the corpus.

The corpus programs are only parsed by clang-tidy, never executed.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
from hashlib import sha256
from typing import TYPE_CHECKING, Final, cast

import pytest
from conftest import FIXTURES_DIR, STRICT_TIDY, requires_tools

if TYPE_CHECKING:
    from pathlib import Path

CORPUS: Final = FIXTURES_DIR / "corpus"
_DIAGNOSTIC_TAG: Final = re.compile(r"\[([A-Za-z0-9_.,\-]+)\]$")
_TIDY_TIMEOUT: Final = 300.0
_EXPECTED_COUNT: Final = 29


def _relevance_catches(results: dict[str, list[str]]) -> set[str]:
    spec = importlib.util.spec_from_file_location("relevance", CORPUS / "relevance.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast("set[str]", module.tidy_catches(results))


def _tidy_version() -> str | None:
    try:
        done = subprocess.run(
            ["clang-tidy", "--version"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30.0,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"LLVM version (\S+)", done.stdout)
    return match.group(1) if done.returncode == 0 and match else None


def _checks_for(source: Path) -> list[str]:
    done = subprocess.run(
        [
            "clang-tidy",
            f"--config-file={STRICT_TIDY}",
            "--quiet",
            str(source),
            "--",
            "-std=c++23",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIDY_TIMEOUT,
    )
    tags: list[str] = []
    for line in done.stdout.splitlines():
        if ": warning:" not in line and ": error:" not in line:
            continue
        match = _DIAGNOSTIC_TAG.search(line)
        if match is not None:
            tags.append(match.group(1))
    return tags


def test_static_results_shards_preserve_recorded_mapping() -> None:
    first: dict[str, object] = json.loads(
        (CORPUS / "static_results_d01_d24.json").read_text("utf-8")
    )
    second: dict[str, object] = json.loads(
        (CORPUS / "static_results_d25_d48.json").read_text("utf-8")
    )

    assert {key.split("_", 1)[0] for key in first} == {
        f"d{i:02d}" for i in range(1, 25)
    }
    assert {key.split("_", 1)[0] for key in second} == {
        f"d{i:02d}" for i in range(25, 49)
    }
    merged = json.dumps(first | second, sort_keys=True).encode("utf-8")
    # Digest of the original mapping in the same canonical JSON format.
    assert sha256(merged).hexdigest() == (
        "5b2e8aa258eb8cdf60e8d7dd0951e7df0006535d16ebef9c8934d60820c7ec66"
    )


def test_recorded_catches_match_the_research_count() -> None:
    expected = json.loads((CORPUS / "expected-catches.json").read_text("utf-8"))
    recorded = json.loads((CORPUS / "tidy_base_corpus.json").read_text("utf-8"))

    assert expected["clang_tidy"] == "22.1.8"
    assert len(expected["catches"]) == _EXPECTED_COUNT
    assert _relevance_catches({k: list(v) for k, v in recorded.items()}) == set(
        expected["catches"]
    )


@requires_tools("clang-tidy")
def test_baseline_catches_recorded_set() -> None:
    expected = json.loads((CORPUS / "expected-catches.json").read_text("utf-8"))
    version = _tidy_version()
    if version is None:
        pytest.skip("missing tool: clang-tidy does not run (install LLVM clang tools)")
    if version != expected["clang_tidy"]:
        pytest.skip(
            f"installed clang-tidy is {version}; the catches were recorded with "
            f"{expected['clang_tidy']}"
        )

    results = {
        source.stem: _checks_for(source)
        for source in sorted(CORPUS.glob("d[0-9]*.cpp"))
    }

    assert len(results) == 48
    assert _relevance_catches(results) == set(expected["catches"])
