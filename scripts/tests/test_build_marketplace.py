"""Build guards: unsafe targets, repo refs and URLs, stable versions, safe swap."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

import pytest

import build_marketplace as bm
from marketplace_build import agy as marketplace_agy
from marketplace_build.files import IGNORED_NAMES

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
        target=target,
        source_root=source,
        release=bm.Release(mode, repo_url, repo_ref),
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
    for name in IGNORED_NAMES:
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
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out", "src"]


def test_failed_first_build_leaves_nothing(source: Path, tmp_path: Path) -> None:
    (
        source / "marketplace" / "plugins" / "demo" / ".claude-plugin" / "plugin.json"
    ).write_text("{")
    target = tmp_path / "out"
    with pytest.raises(ValueError):
        _build(source, target)
    assert not target.exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["src"]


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
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out", "src"]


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


def _umask() -> int:
    current = os.umask(0)
    _ = os.umask(current)
    return current


def test_built_tree_has_umask_permissions(source: Path, tmp_path: Path) -> None:
    target = tmp_path / "out"
    _build(source, target)
    expected = 0o777 & ~_umask()
    assert stat.S_IMODE(target.stat().st_mode) == expected


def test_manifest_only_change_changes_version(source: Path, tmp_path: Path) -> None:
    _build(source, tmp_path / "one")
    _build(source, tmp_path / "same")
    manifest = (
        source / "marketplace" / "plugins" / "demo" / ".claude-plugin" / "plugin.json"
    )
    data = json.loads(manifest.read_text())
    data["description"] = "different"
    manifest.write_text(json.dumps(data))
    _build(source, tmp_path / "two")
    assert _version(tmp_path / "one") == _version(tmp_path / "same")
    assert _version(tmp_path / "one") != _version(tmp_path / "two")


def test_codex_manifest_only_change_changes_version(
    source: Path, tmp_path: Path
) -> None:
    (source / "release").mkdir()
    (source / "release" / "agent-hashes.json").write_text(
        json.dumps({"schema": 1, "agents": {}})
    )
    _build(source, tmp_path / "one", host="codex")
    manifest = (
        source / "marketplace" / "plugins" / "demo" / ".codex-plugin" / "plugin.json"
    )
    data = json.loads(manifest.read_text())
    data["hooks"] = "./hooks/other.json"
    manifest.write_text(json.dumps(data))
    _build(source, tmp_path / "two", host="codex")

    def codex_version(target: Path) -> str:
        path = target / "plugins" / "demo" / ".codex-plugin" / "plugin.json"
        return str(json.loads(path.read_text())["version"])

    assert codex_version(tmp_path / "one") != codex_version(tmp_path / "two")


def test_stale_staging_and_old_dirs_are_swept(source: Path, tmp_path: Path) -> None:
    target = tmp_path / "out"
    stale = [
        tmp_path / ".out.staging-abc",
        tmp_path / ".out.old-xyz",
    ]
    keep = [
        tmp_path / ".other.staging-abc",
        tmp_path / ".out.keep",
        tmp_path / "out.old-1",
    ]
    for path in (*stale, *keep):
        path.mkdir()
        (path / "f").write_text("x")
    _build(source, target)
    assert not any(path.exists() for path in stale)
    assert all(path.exists() for path in keep)


def test_wholly_ignored_directory_is_not_copied_empty(
    source: Path, tmp_path: Path
) -> None:
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    (source / ".gitignore").write_text("*.egg-info/\n")
    skills = source / "marketplace" / "plugins" / "demo" / "skills" / "demo"
    (skills / "x.egg-info").mkdir()
    (skills / "x.egg-info" / "PKG-INFO").write_text("ignored")
    _build(source, tmp_path / "out")
    staged = tmp_path / "out" / "plugins" / "demo" / "skills" / "demo"
    assert not (staged / "x.egg-info").exists()


def test_agy_build_adapts_agents_and_hooks(source: Path, tmp_path: Path) -> None:
    plugin = source / "marketplace" / "plugins" / "demo"
    agents = plugin / "agents"
    agents.mkdir()
    (agents / "implementer.md").write_text(
        "---\nname: implementer\ntools: Read, Edit, Write\nmodel: sonnet\n---\nwork\n"
    )
    (agents / "reviewer.md").write_text(
        "---\nname: reviewer\ntools: Read, Grep\nmodel: sonnet\n---\nreview\n"
    )
    (agents / "implementer.toml").write_text("name = 'implementer'\n")
    hooks = plugin / "hooks" / "common"
    hooks.mkdir(parents=True)
    (hooks / "post_edit.sh").write_text("#!/usr/bin/env bash\n")
    _build(source, tmp_path / "out", host="agy")
    staged = tmp_path / "out" / "plugins" / "demo"
    manifest = json.loads((staged / ".antigravity-plugin" / "plugin.json").read_text())
    assert manifest["name"] == "demo"
    assert manifest["logo"] == "assets/logo.svg"
    assert (staged / "assets" / "logo.svg").is_file()
    assert not (staged / "hooks" / "hooks.json").exists()
    hooks_json = json.loads((staged / "hooks.json").read_text())
    handler = hooks_json["demo"]["PostToolUse"][0]
    assert handler["matcher"] == "write_file|edit_file"
    assert handler["hooks"][0]["command"] == (
        'DEMO_HOOK_HOST=agy bash "./hooks/common/post_edit.sh"'
    )
    assert not (staged / "agents" / "implementer.toml").exists()
    implementer = (staged / "agents" / "implementer.md").read_text()
    reviewer = (staged / "agents" / "reviewer.md").read_text()
    assert "tools: [Read, Edit, Write]" in implementer
    assert "tools: [Read, Grep]" in reviewer
    assert "model: inherit" in implementer
    assert "model: inherit" in reviewer


def test_agy_build_preserves_long_skills_as_reference(
    source: Path, tmp_path: Path
) -> None:
    skill = source / "marketplace" / "plugins" / "demo" / "skills" / "demo" / "SKILL.md"
    text = "# Demo\n\n" + ("content\n\n" * 4_000)
    skill.write_text(text, encoding="utf-8", newline="\n")
    _build(source, tmp_path / "out", host="agy")
    staged = tmp_path / "out" / "plugins" / "demo" / "skills" / "demo"
    assert len((staged / "SKILL.md").read_bytes()) < 24_000
    assert (staged / "antigravity-skill-reference.md").read_text() == skill.read_text()


def test_agy_build_uses_a_noncolliding_reference_name(
    source: Path, tmp_path: Path
) -> None:
    skill_dir = source / "marketplace" / "plugins" / "demo" / "skills" / "demo"
    skill = skill_dir / "SKILL.md"
    original = "# Demo\n\n" + ("é\n\n" * 12_000)
    skill.write_text(original, encoding="utf-8", newline="\n")
    kept = skill_dir / "antigravity-skill-reference.md"
    kept.write_text("keep", encoding="utf-8", newline="\n")
    _build(source, tmp_path / "out", host="agy")
    staged = tmp_path / "out" / "plugins" / "demo" / "skills" / "demo"
    assert len((staged / "SKILL.md").read_bytes()) < 24_000
    assert (staged / "antigravity-skill-reference.md").read_text() == "keep"
    copied = staged / "antigravity-skill-reference-2.md"
    assert copied.read_text(encoding="utf-8") == original


def test_agy_generated_metadata_changes_the_version(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _build(source, tmp_path / "one", host="agy")
    monkeypatch.setattr(marketplace_agy, "_agy_logo", lambda: "<svg>changed</svg>\n")
    _build(source, tmp_path / "two", host="agy")

    def version(target: Path) -> str:
        manifest = target / "plugins" / "demo" / ".antigravity-plugin" / "plugin.json"
        return str(json.loads(manifest.read_text())["version"])

    assert version(tmp_path / "one") != version(tmp_path / "two")
