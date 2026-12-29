"""Validate the writing-bash plugin's host and packaging contracts."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PLUGIN_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PLUGIN_DIR.parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))


@pytest.mark.parametrize("host", ["claude", "codex"])
def test_host_manifest_declares_the_bash_skill(host: str) -> None:
    manifest = json.loads(
        (PLUGIN_DIR / f".{host}-plugin" / "plugin.json").read_text(encoding="utf-8")
    )

    assert manifest["name"] == "writing-bash"
    assert manifest["version"] == "0.1.0"
    assert manifest["skills"] == "./skills/"
    assert "mcpServers" not in manifest
    if host == "codex":
        assert manifest["interface"]["displayName"] == "Writing Bash"
        assert manifest["interface"]["category"] == "Developer Tools"


def test_payload_and_registry_include_writing_bash() -> None:
    contract = json.loads(
        (PLUGIN_DIR / "installed-payload.json").read_text(encoding="utf-8")
    )
    registry = (REPO_ROOT / "components.toml").read_text(encoding="utf-8")

    assert contract["installedPayloadFor"] == ["repo-setup"]
    assert 'name = "writing-bash"' in registry
    assert "marketplace/plugins/writing-bash/tests/run.bash" in registry


def test_review_policy_has_the_standard_reviewer_limit() -> None:
    policy = json.loads((PLUGIN_DIR / "review-policy.json").read_text(encoding="utf-8"))

    assert policy["consumer"] == "writing-bash"
    assert policy["reviewer_count"]["default"] == 1
    assert policy["reviewer_count"]["max"] == 2


def test_rendered_helper_has_no_sibling_plugin_import() -> None:
    helper = PLUGIN_DIR / "skills" / "writing-bash" / "shell_support.py"
    text = helper.read_text(encoding="utf-8")

    assert helper.is_file()
    assert "writing-posix-shell" not in text


@pytest.mark.parametrize("host", ["claude", "codex"])
def test_independently_staged_payload_contains_the_rendered_helper(
    tmp_path: Path, host: str
) -> None:
    import build_marketplace

    target = tmp_path / f"{host}-local"
    build_marketplace.build_marketplace(
        host=host,
        target=target,
        source_root=REPO_ROOT,
        release=build_marketplace.Release(
            "local",
            repo_url="https://github.com/example/example-repo",
            repo_ref="v0.1.0",
            cachebuster="test",
        ),
    )

    staged = target / "plugins" / "writing-bash"
    assert (staged / "skills" / "writing-bash" / "shell_support.py").is_file()
    for helper in ("file_predicate.py", "bash_hooks.py", "bash_touch_ledger.py"):
        assert (staged / "hooks/common" / helper).is_file()
    assert (staged / "hooks/codex/hooks.json").is_file()
    assert (staged / "hooks/codex/managed_block.toml").is_file()
    assert (staged / "review-policy.json").read_bytes() == (
        PLUGIN_DIR / "review-policy.json"
    ).read_bytes()
