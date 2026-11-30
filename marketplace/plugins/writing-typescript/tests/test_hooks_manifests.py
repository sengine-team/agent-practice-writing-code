from __future__ import annotations

import subprocess

from conftest import PLUGIN_DIR


def test_host_hook_manifests_are_advisory_and_use_typescript_scripts() -> None:
    paths = (
        PLUGIN_DIR / "hooks/hooks.json",
        PLUGIN_DIR / "hooks/codex/hooks.json",
        PLUGIN_DIR / "hooks/grok/writing-typescript-gate.json",
    )
    for path in paths:
        subprocess.run(
            ["python3", "-m", "json.tool", str(path)], check=True, capture_output=True
        )
        text = path.read_text(encoding="utf-8")
        assert "PostToolUse" in text
        assert "Stop" in text
        assert "writing-typescript" in text or "post_edit.sh" in text
    codex_text = paths[1].read_text(encoding="utf-8")
    assert "apply_patch" in codex_text
    assert "--fix" not in codex_text
