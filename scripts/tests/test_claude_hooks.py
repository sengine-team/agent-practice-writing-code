"""Claude hooks/hooks.json validation, against small staged-plugin fixtures."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from marketplace_validation.claude_hooks import validate_claude_hooks

if TYPE_CHECKING:
    from pathlib import Path


def _plugin(
    root: Path, command: str, *, script: str | None = "post_edit.sh", mode: int = 0o755
) -> Path:
    hooks = root / "hooks"
    (hooks / "common").mkdir(parents=True)
    if script is not None:
        path = hooks / "common" / script
        path.write_text("#!/bin/sh\n", encoding="utf-8")
        path.chmod(mode)
    payload = {
        "hooks": {"Stop": [{"hooks": [{"type": "command", "command": command}]}]}
    }
    (hooks / "hooks.json").write_text(json.dumps(payload), encoding="utf-8")
    return root


def _errors(root: Path) -> list[str]:
    errors: list[str] = []
    validate_claude_hooks(root, errors)
    return errors


def test_interpreter_command_with_existing_script_passes(tmp_path: Path) -> None:
    root = _plugin(
        tmp_path, 'HOST=claude bash "${CLAUDE_PLUGIN_ROOT}/hooks/common/post_edit.sh"'
    )
    assert _errors(root) == []


def test_missing_script_is_reported(tmp_path: Path) -> None:
    root = _plugin(
        tmp_path, 'bash "${CLAUDE_PLUGIN_ROOT}/hooks/common/nope.sh"', script=None
    )
    errors = _errors(root)
    assert len(errors) == 1
    assert "does not exist" in errors[0]


def test_path_escaping_the_plugin_is_reported(tmp_path: Path) -> None:
    root = _plugin(tmp_path / "plugin", 'bash "${CLAUDE_PLUGIN_ROOT}/../outside.sh"')
    assert any("inside the plugin" in error for error in _errors(root))


def test_direct_script_must_be_executable(tmp_path: Path) -> None:
    root = _plugin(
        tmp_path, '"${CLAUDE_PLUGIN_ROOT}/hooks/common/post_edit.sh"', mode=0o644
    )
    assert any("not executable" in error for error in _errors(root))


def test_direct_executable_script_passes(tmp_path: Path) -> None:
    root = _plugin(tmp_path, '"${CLAUDE_PLUGIN_ROOT}/hooks/common/post_edit.sh"')
    assert _errors(root) == []


def test_interpreter_script_need_not_be_executable(tmp_path: Path) -> None:
    root = _plugin(
        tmp_path, 'bash "${CLAUDE_PLUGIN_ROOT}/hooks/common/post_edit.sh"', mode=0o644
    )
    assert _errors(root) == []


def test_invalid_json_is_reported(tmp_path: Path) -> None:
    (tmp_path / "hooks").mkdir()
    (tmp_path / "hooks" / "hooks.json").write_text("{", encoding="utf-8")
    assert any("invalid JSON" in error for error in _errors(tmp_path))


def test_malformed_structure_is_reported(tmp_path: Path) -> None:
    (tmp_path / "hooks").mkdir()
    payload = {"hooks": {"Stop": [{"hooks": [{"type": "command"}]}], "Bad": []}}
    (tmp_path / "hooks" / "hooks.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    errors = _errors(tmp_path)
    assert any("must carry a command" in error for error in errors)
    assert any("hooks.Bad must be a non-empty list" in error for error in errors)


def test_plugin_without_hooks_json_is_skipped(tmp_path: Path) -> None:
    assert _errors(tmp_path) == []
