"""The hash registry merges history instead of replacing it, and `--check` agrees."""

from __future__ import annotations

import hashlib
import json
import subprocess
from typing import TYPE_CHECKING

import pytest

import build_agent_hash_registry as reg

if TYPE_CHECKING:
    from pathlib import Path

AGENT = "marketplace/plugins/demo/agents/a.toml"
OLD = "1" * 64


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
    )


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / AGENT).parent.mkdir(parents=True)
    _git(tmp_path, "init", "-q", "repo")
    (root / AGENT).write_text("v1\n", encoding="utf-8", newline="\n")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "one")
    (root / AGENT).write_text("v2\n", encoding="utf-8", newline="\n")
    _git(root, "commit", "-qam", "two")
    return root


def _committed(root: Path) -> reg.AgentHashRegistry:
    return reg.load_registry(root / reg.REGISTRY_RELPATH)


def test_write_creates_registry_with_history(repo: Path) -> None:
    assert reg.main(["--write"], source_root=repo) == 0
    assert _committed(repo)["agents"][AGENT] == sorted([_sha("v1\n"), _sha("v2\n")])


def test_write_keeps_historical_digests(repo: Path) -> None:
    path = repo / reg.REGISTRY_RELPATH
    path.parent.mkdir()
    seed: reg.AgentHashRegistry = {
        "schema": 1,
        "agents": {AGENT: [OLD], "marketplace/plugins/gone/agents/x.toml": [OLD]},
    }
    path.write_text(reg.registry_to_json(seed))
    reg.main(["--write"], source_root=repo)
    got = _committed(repo)["agents"]
    assert OLD in got[AGENT]
    assert _sha("v2\n") in got[AGENT]
    assert got["marketplace/plugins/gone/agents/x.toml"] == [OLD]


def test_check_passes_with_extra_historical_digest(repo: Path) -> None:
    reg.main(["--write"], source_root=repo)
    merged = _committed(repo)
    merged["agents"][AGENT] = sorted([*merged["agents"][AGENT], OLD])
    (repo / reg.REGISTRY_RELPATH).write_text(reg.registry_to_json(merged))
    assert reg.main(["--check"], source_root=repo) == 0


def test_check_fails_when_digest_missing(repo: Path) -> None:
    reg.main(["--write"], source_root=repo)
    path = repo / reg.REGISTRY_RELPATH
    data = json.loads(path.read_text())
    data["agents"][AGENT] = [_sha("v1\n")]
    path.write_text(reg.registry_to_json(data))
    with pytest.raises(SystemExit) as info:
        reg.main(["--check"], source_root=repo)
    message = str(info.value)
    assert "--write" in message
    assert "rm " not in message
    assert "historical" in message


def test_check_fails_when_registry_missing(repo: Path) -> None:
    with pytest.raises(SystemExit, match="missing"):
        reg.main(["--check"], source_root=repo)


def test_check_fails_when_agent_absent(repo: Path) -> None:
    path = repo / reg.REGISTRY_RELPATH
    path.parent.mkdir()
    path.write_text(reg.registry_to_json({"schema": 1, "agents": {}}))
    with pytest.raises(SystemExit):
        reg.main(["--check"], source_root=repo)


def test_merge_registries_is_a_union() -> None:
    a: reg.AgentHashRegistry = {"schema": 1, "agents": {"p": ["b" * 64]}}
    b: reg.AgentHashRegistry = {"schema": 1, "agents": {"p": ["a" * 64], "q": [OLD]}}
    merged = reg.merge_registries(a, b)
    assert merged["agents"] == {"p": ["a" * 64, "b" * 64], "q": [OLD]}
    assert reg.merge_registries(None, b)["agents"] == b["agents"]


def test_git_failure_is_fatal(tmp_path: Path) -> None:
    (tmp_path / AGENT).parent.mkdir(parents=True)
    (tmp_path / AGENT).write_text("x\n", encoding="utf-8", newline="\n")
    with pytest.raises(RuntimeError, match="git log failed"):
        reg.main(["--write"], source_root=tmp_path)
    assert not (tmp_path / reg.REGISTRY_RELPATH).exists()


def test_committed_registry_passes_on_this_repo() -> None:
    assert reg.main(["--check"]) == 0
