"""Validate POSIX shell packaging without an installed Bash sibling."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PLUGIN_DIR.parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))


@pytest.mark.parametrize("host", ["claude", "codex"])
def test_host_manifest_declares_the_posix_shell_skill(host: str) -> None:
    manifest = json.loads(
        (PLUGIN_DIR / f".{host}-plugin/plugin.json").read_text(encoding="utf-8")
    )

    assert manifest["name"] == "writing-posix-shell"
    assert manifest["version"] == "0.1.0"
    assert manifest["skills"] == "./skills/"
    assert "mcpServers" not in manifest
    if "hooks" in manifest:
        assert (PLUGIN_DIR / manifest["hooks"]).is_file()
    if host == "codex":
        assert manifest["interface"]["displayName"] == "Writing POSIX Shell"
        assert manifest["interface"]["category"] == "Developer Tools"


def test_payload_and_registry_include_writing_posix_shell() -> None:
    contract = json.loads(
        (PLUGIN_DIR / "installed-payload.json").read_text(encoding="utf-8")
    )
    registry = (REPO_ROOT / "components.toml").read_text(encoding="utf-8")

    assert contract["installedPayloadFor"] == ["repo-setup"]
    assert 'name = "writing-posix-shell"' in registry
    assert "marketplace/plugins/writing-posix-shell/tests/run.bash" in registry


def test_review_policy_is_owned_by_posix_and_bounds_reviewers() -> None:
    policy = json.loads((PLUGIN_DIR / "review-policy.json").read_text(encoding="utf-8"))

    assert policy["consumer"] == "writing-posix-shell"
    assert policy["reviewer_count"]["default"] == 1
    assert policy["reviewer_count"]["max"] == 2


def test_rendered_support_is_identical_to_shared_source() -> None:
    from render_manifest import HEADER

    template = REPO_ROOT / "marketplace/shared/hooks/shell_support.py.tmpl"
    helper = PLUGIN_DIR / "skills/writing-posix-shell/shell_support.py"

    assert helper.read_text(encoding="utf-8") == HEADER.format(
        template=template.name
    ) + template.read_text(encoding="utf-8")
    assert helper.stat().st_mode & 0o777 == 0o644


@pytest.mark.parametrize("host", ["claude", "codex"])
@pytest.mark.parametrize("mode", ["local", "repo"])
def test_standalone_build_and_runtime_without_bash_source(
    tmp_path: Path, host: str, mode: str
) -> None:
    import build_marketplace

    (tmp_path / ".nobackup").touch()
    source = tmp_path / "source"
    plugin_source = source / "marketplace/plugins/writing-posix-shell"
    shutil.copytree(PLUGIN_DIR, plugin_source)
    (source / "components.toml").write_text(
        '[[plugin]]\nname = "writing-posix-shell"\n'
        'test = ["bash", "marketplace/plugins/writing-posix-shell/tests/run.bash"]\n',
        encoding="utf-8",
    )
    (source / "release").mkdir()
    shutil.copy2(
        REPO_ROOT / "release/agent-hashes.json", source / "release/agent-hashes.json"
    )
    assert not (source / "marketplace/plugins/writing-bash").exists()
    target = tmp_path / "staged"
    build_marketplace.build_marketplace(
        host=host,
        target=target,
        source_root=source,
        release=build_marketplace.Release(
            mode,
            repo_url="https://github.com/example/example-repo",
            repo_ref="v0.1.0",
            cachebuster="test",
        ),
    )
    staged = target / "plugins/writing-posix-shell"
    assert sorted(path.name for path in (target / "plugins").iterdir()) == [
        "writing-posix-shell"
    ]
    assert (staged / "review-policy.json").read_bytes() == (
        PLUGIN_DIR / "review-policy.json"
    ).read_bytes()
    shutil.rmtree(source)
    project = tmp_path / "project"
    project.mkdir()
    (project / "script").write_text("#!/bin/sh\ntouch executed\n", encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
            "from shell_support import ShellConfig, classify_file, load_config; "
            "root = Path(sys.argv[2]); config = load_config(root); "
            "assert isinstance(config, ShellConfig); "
            "print(classify_file(root, root / 'script', config).dialect)",
            str(staged / "skills/writing-posix-shell"),
            str(project),
        ],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == "posix\n"
    assert not (project / "executed").exists()

    resolved = subprocess.run(
        [
            "/bin/bash",
            str(staged / "skills/writing-posix-shell/resolve_gate.sh"),
            "--classify",
            str(project),
            "script",
        ],
        cwd=project,
        capture_output=True,
        text=True,
        check=False,
    )
    assert resolved.returncode == 0, resolved.stdout + resolved.stderr
    assert json.loads(resolved.stdout)["dialect"] == "posix"
    assert not (project / "executed").exists()
