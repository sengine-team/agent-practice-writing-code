from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = PLUGIN_ROOT / "skills/writing-typescript"
FIXTURE_ROOT = Path(__file__).parent / "fixtures/packages"


def _flatten_keys(value: dict[str, Any], prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for key, child in value.items():
        dotted = f"{prefix}.{key}" if prefix else key
        if isinstance(child, dict):
            keys.update(_flatten_keys(child, dotted))
        else:
            keys.add(dotted)
    return keys


def test_machine_readable_sample_uses_the_approved_schema() -> None:
    sample_path = SKILL_ROOT / "typescript-conventions.sample.toml"
    sample_text = sample_path.read_text(encoding="utf-8")
    sample = tomllib.loads(sample_text)

    assert _flatten_keys(sample) == {
        "package_role",
        "runtime.kind",
        "ui.framework",
        "ui.design_system",
        "ui.router",
        "ui.router_mode",
        "state.server",
        "state.workflow",
        "state.client_legacy",
        "validation.runtime",
        "test.runner",
        "test.ui",
        "gate.makefile",
    }
    assert sample == {
        "package_role": "app",
        "runtime": {"kind": "vite"},
        "ui": {
            "framework": "react",
            "design_system": "@example/ui",
            "router": "react-router",
            "router_mode": "framework",
        },
        "state": {
            "server": "tanstack-query",
            "workflow": "xstate",
            "client_legacy": "zustand",
        },
        "validation": {"runtime": "zod"},
        "test": {"runner": "vitest", "ui": "testing-library"},
        "gate": {"makefile": "Makefile"},
    }
    assert "ui-lib | app | feature-lib | node-tool" in sample_text
    assert "declarative | data | framework" in sample_text
    for script_key in ("lint_script", "typecheck_script", "test_script"):
        assert f"# {script_key} =" in sample_text


def test_makefile_and_prose_rules_are_explicit() -> None:
    toml_text = (SKILL_ROOT / "typescript-conventions.sample.toml").read_text(
        encoding="utf-8"
    )
    prose = (SKILL_ROOT / "ts-conventions.sample.md").read_text(encoding="utf-8")

    for target in ("lint", "typecheck", "test"):
        assert target in toml_text
    assert "format" in toml_text
    assert "simultaneous" in toml_text
    assert "incomplete" in toml_text
    assert "Prose never becomes a command" in prose
    assert "nearest in-package conventions win" in prose


def test_package_root_cases_are_declared_for_the_gate_resolver() -> None:
    matrix = json.loads((FIXTURE_ROOT / "matrix.json").read_text(encoding="utf-8"))

    assert matrix == [
        {
            "touched_path": "repo/package.json",
            "expected_package_root": "repo",
            "expected_conventions_paths": [],
            "runnable": True,
        },
        {
            "touched_path": "repo/apps/web/package.json",
            "expected_package_root": "repo/apps/web",
            "expected_conventions_paths": ["repo/apps/web/.ts-conventions.md"],
            "runnable": True,
        },
        {
            "touched_path": "repo/apps/web/src/view.tsx",
            "expected_package_root": "repo/apps/web",
            "expected_conventions_paths": [
                "repo/apps/web/src/typescript-conventions.toml",
                "repo/apps/web/.ts-conventions.md",
            ],
            "runnable": True,
        },
        {
            "touched_path": "repo/apps/web/src/typescript-conventions.toml",
            "expected_package_root": "repo/apps/web",
            "expected_conventions_paths": [
                "repo/apps/web/src/typescript-conventions.toml",
                "repo/apps/web/.ts-conventions.md",
            ],
            "runnable": True,
        },
        {
            "touched_path": "repo/apps/web/.ts-conventions.md",
            "expected_package_root": "repo/apps/web",
            "expected_conventions_paths": ["repo/apps/web/.ts-conventions.md"],
            "runnable": True,
        },
        {
            "touched_path": "repo/orphan/typescript-conventions.toml",
            "expected_package_root": "repo/orphan",
            "expected_conventions_paths": [
                "repo/orphan/typescript-conventions.toml",
                "repo/orphan/.ts-conventions.md",
            ],
            "runnable": True,
        },
        {
            "touched_path": "repo/prose-only/.ts-conventions.md",
            "expected_package_root": None,
            "expected_conventions_paths": ["repo/prose-only/.ts-conventions.md"],
            "runnable": False,
        },
    ]

    for case in matrix:
        assert (FIXTURE_ROOT / case["touched_path"]).is_file()
        for conventions_path in case["expected_conventions_paths"]:
            assert (FIXTURE_ROOT / conventions_path).is_file()
