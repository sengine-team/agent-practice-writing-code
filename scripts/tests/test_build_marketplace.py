"""Build guards: unsafe targets, repo refs and URLs, stable versions, safe swap."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import build_marketplace as bm
import pytest

SHA = "a" * 40


def _make_source(root: Path) -> Path:
    plugin = root / "marketplace" / "plugins" / "demo"
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / ".codex-plugin").mkdir(parents=True)
    manifest = {"name": "demo", "version": "1.2.3", "description": "d"}
    for host in (".claude-plugin", ".codex-plugin"):
        (plugin / host / "plugin.json").write_text(json.dumps(manifest))
    skill = plugin / "skills" / "demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("hello\n")
    (root / "components.toml").write_text(
        '[[plugin]]\nname = "demo"\ntest = ["true"]\n'
    )
    return root


@pytest.fixture
def source(tmp_path: Path) -> Path:
    return _make_source(tmp_path / "src")


def _build(
    source: Path,
    target: Path,
    *,
    mode: str = "local",
    host: str = "claude",
    repo_url: str = "",
    repo_ref: str = "v0.1.0",
) -> None:
    bm.build_marketplace(
        host=host,
        mode=mode,
        target=target,
        source_root=source,
        repo_url=repo_url,
        repo_ref=repo_ref,
        cachebuster=None,
    )


def _version(target: Path) -> str:
    path = target / "plugins" / "demo" / ".claude-plugin" / "plugin.json"
    return str(json.loads(path.read_text())["version"])


def test_builds_and_writes_marker(source: Path, tmp_path: Path) -> None:
    target = tmp_path / "out"
    _build(source, target)
    assert (target / bm.BUILD_MARKER).is_file()
    assert (target / "plugins" / "demo" / "skills" / "demo" / "SKILL.md").is_file()
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_version_ignores_cache_dirs(source: Path, tmp_path: Path) -> None:
    _build(source, tmp_path / "one")
    skills = source / "marketplace" / "plugins" / "demo" / "skills" / "demo"
    for name in bm.IGNORED_NAMES:
        if "*" not in name:
            (skills / name).mkdir()
            (skills / name / "junk").write_text("x")
    (skills / "mod.pyc").write_bytes(b"\0")
    _build(source, tmp_path / "two")
    assert _version(tmp_path / "one") == _version(tmp_path / "two")
    staged = tmp_path / "two" / "plugins" / "demo" / "skills" / "demo"
    assert sorted(p.name for p in staged.iterdir()) == ["SKILL.md"]


def test_version_changes_with_content(source: Path, tmp_path: Path) -> None:
    _build(source, tmp_path / "one")
    skill = source / "marketplace" / "plugins" / "demo" / "skills" / "demo" / "SKILL.md"
    skill.write_text("changed\n")
    _build(source, tmp_path / "two")
    assert _version(tmp_path / "one") != _version(tmp_path / "two")


def test_git_ignored_files_are_not_copied(source: Path, tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    (source / ".gitignore").write_text("scratch.txt\n")
    skills = source / "marketplace" / "plugins" / "demo" / "skills" / "demo"
    (skills / "scratch.txt").write_text("ignored")
    _build(source, tmp_path / "out")
    staged = tmp_path / "out" / "plugins" / "demo" / "skills" / "demo"
    assert not (staged / "scratch.txt").exists()
    assert (staged / "SKILL.md").is_file()


@pytest.mark.parametrize("which", ["root", "home", "dist", "source"])
def test_unsafe_targets_are_refused(
    source: Path, monkeypatch: pytest.MonkeyPatch, which: str
) -> None:
    home = source.parent / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    targets = {
        "root": Path("/"),
        "home": home,
        "dist": source / "dist",
        "source": source,
    }
    with pytest.raises(ValueError, match="unsafe target"):
        _build(source, targets[which])
    assert source.is_dir()


def test_unmarked_target_outside_dist_is_refused(source: Path, tmp_path: Path) -> None:
    target = tmp_path / "precious"
    target.mkdir()
    (target / "keep.txt").write_text("mine")
    with pytest.raises(ValueError, match="unmarked target"):
        _build(source, target)
    assert (target / "keep.txt").read_text() == "mine"


def test_marked_target_outside_dist_is_replaced(source: Path, tmp_path: Path) -> None:
    target = tmp_path / "out"
    _build(source, target)
    (target / "stale.txt").write_text("old")
    _build(source, target)
    assert not (target / "stale.txt").exists()
    assert (target / bm.BUILD_MARKER).is_file()


def test_unmarked_target_inside_dist_is_replaced(source: Path) -> None:
    target = source / "dist" / "claude-local"
    target.mkdir(parents=True)
    (target / "stale.txt").write_text("old")
    _build(source, target)
    assert not (target / "stale.txt").exists()
    assert (target / bm.BUILD_MARKER).is_file()


def test_failed_build_leaves_previous_target_intact(
    source: Path, tmp_path: Path
) -> None:
    target = tmp_path / "out"
    _build(source, target)
    before = _version(target)
    plugin = source / "marketplace" / "plugins" / "demo"
    (plugin / "skills" / "demo" / "SKILL.md").write_text("changed\n")
    (plugin / ".claude-plugin" / "plugin.json").write_text("{not json")
    with pytest.raises(ValueError):
        _build(source, target)
    assert _version(target) == before
    assert (target / bm.BUILD_MARKER).is_file()
    assert [p.name for p in tmp_path.iterdir()] == ["out", "src"]


def test_failed_first_build_leaves_nothing(source: Path, tmp_path: Path) -> None:
    (
        source / "marketplace" / "plugins" / "demo" / ".claude-plugin" / "plugin.json"
    ).write_text("{")
    target = tmp_path / "out"
    with pytest.raises(ValueError):
        _build(source, target)
    assert not target.exists()
    assert [p.name for p in tmp_path.iterdir()] == ["src"]


def test_failed_swap_restores_previous_target(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "out"
    _build(source, target)
    before = _version(target)
    original = Path.rename

    def flaky(self: Path, dest: Path | str) -> Path:
        if self.name.startswith(".out.staging-"):
            raise OSError("boom")
        return original(self, dest)

    monkeypatch.setattr(Path, "rename", flaky)
    with pytest.raises(OSError, match="boom"):
        _build(source, target)
    monkeypatch.undo()
    assert _version(target) == before
    assert [p.name for p in tmp_path.iterdir()] == ["out", "src"]


@pytest.mark.parametrize(
    "ref", ["refs/heads/main", "main", "v1.2", "abc123", SHA[:-1], SHA + "a"]
)
def test_bad_repo_refs_are_rejected(source: Path, tmp_path: Path, ref: str) -> None:
    with pytest.raises(ValueError, match="repo-pinned ref"):
        _build(source, tmp_path / "out", mode="repo", repo_ref=ref)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("ref", ["v1.2.3", "1.2.3-rc.1", SHA.upper().replace("A", "a")])
def test_good_repo_refs_build(source: Path, tmp_path: Path, ref: str) -> None:
    _build(source, tmp_path / "out", mode="repo", repo_ref=ref)
    assert (tmp_path / "out" / bm.BUILD_MARKER).is_file()


@pytest.mark.parametrize(
    "url",
    [
        "https://user:pw@example.com/o/r.git",
        "git+https://token@example.com/o/r.git",
        "https://example.com/o/r.git?x=1",
        "https://example.com/o/r.git#frag",
        "bob@example.com:o/r.git",
    ],
)
def test_bad_repo_urls_are_rejected(source: Path, tmp_path: Path, url: str) -> None:
    with pytest.raises(ValueError, match="repo URL"):
        _build(source, tmp_path / "out", mode="repo", repo_url=url)
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "url", ["", "https://example.com/o/r.git", "git@example.com:o/r.git"]
)
def test_good_repo_urls_build(source: Path, tmp_path: Path, url: str) -> None:
    _build(source, tmp_path / "out", mode="repo", repo_url=url)
    assert (tmp_path / "out" / bm.BUILD_MARKER).is_file()


def test_codex_build_requires_registry_entry_for_agents(
    source: Path, tmp_path: Path
) -> None:
    agents = source / "marketplace" / "plugins" / "demo" / "agents"
    agents.mkdir()
    (agents / "a.toml").write_text("x = 1\n")
    (source / "release").mkdir()
    (source / "release" / "agent-hashes.json").write_text(
        json.dumps({"schema": 1, "agents": {}})
    )
    with pytest.raises(ValueError, match="registry missing entry"):
        _build(source, tmp_path / "out", host="codex")
