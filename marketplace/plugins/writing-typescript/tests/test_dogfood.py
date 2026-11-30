from __future__ import annotations

import copy
import hashlib
import json
from typing import TYPE_CHECKING

import pytest
from conftest import TESTS_DIR

if TYPE_CHECKING:
    from pathlib import Path

FIXTURES = TESTS_DIR / "fixtures/dogfood"
RESULTS = TESTS_DIR / "dogfood-results.json"
CONTRACTS = {
    "node-tool": {
        "command": ["corepack", "pnpm", "run", "typecheck"],
        "diagnostics": ["TS2349"],
        "exit_code": 2,
        "layer": "typecheck",
        "references": ["typescript-modules.md"],
        "skills": ["writing-typescript"],
    },
    "vite-app": {
        "command": ["corepack", "pnpm", "run", "test"],
        "diagnostics": ["VITE_PUBLIC_ENV_RUNTIME_PROOF"],
        "exit_code": 1,
        "layer": "runtime-proof",
        "references": ["vite.md"],
        "skills": ["writing-typescript"],
    },
    "react-router-framework": {
        "command": [
            "corepack",
            "pnpm",
            "run",
            "test",
            "--",
            "router-mode.test.ts",
        ],
        "diagnostics": ["ROUTER_MODE_FRAMEWORK_REQUIRED"],
        "exit_code": 1,
        "layer": "focused-test",
        "references": ["react-router.md"],
        "skills": ["writing-typescript", "writing-react"],
    },
    "react-query-xstate": {
        "command": [
            "corepack",
            "pnpm",
            "run",
            "test",
            "--",
            "state-ownership.test.ts",
        ],
        "diagnostics": ["STATE_OWNER_QUERY_CACHE_ONLY"],
        "exit_code": 1,
        "layer": "state-ownership-behavior",
        "references": [
            "state-ownership.md",
            "tanstack-query-v5.md",
            "xstate-v5.md",
        ],
        "skills": ["writing-typescript", "writing-app-state"],
    },
}


def _tree_digest(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _expected_payload() -> dict[str, object]:
    records: list[dict[str, object]] = []
    for fixture_id, contract in CONTRACTS.items():
        root = FIXTURES / fixture_id
        patch = root / "defects/defect.patch"
        records.append(
            {
                "clean_exit_codes": {
                    "install": 0,
                    "lint": 0,
                    "test": 0,
                    "typecheck": 0,
                },
                "defect": {
                    "command": contract["command"],
                    "diagnostic_identifiers": contract["diagnostics"],
                    "exit_code": contract["exit_code"],
                    "expected_layer": contract["layer"],
                    "patch": "defects/defect.patch",
                    "patch_digest": _file_digest(patch),
                },
                "fixture_digest": _tree_digest(root),
                "id": fixture_id,
                "install_command": [
                    "corepack",
                    "pnpm",
                    "install",
                    "--offline",
                    "--frozen-lockfile",
                    "--ignore-scripts",
                ],
                "references": contract["references"],
                "resolved_gate": {
                    "lint": "pnpm run lint",
                    "test": "pnpm run test",
                    "typecheck": "pnpm run typecheck",
                },
                "skills": contract["skills"],
            }
        )
    return {
        "fixtures": records,
        "runner": "tests/run_dogfood.py",
        "schema_version": 1,
    }


def _assert_exact_payload(payload: object) -> None:
    assert payload == _expected_payload()


def test_dogfood_fixtures_are_pinned_minimal_pnpm_projects() -> None:
    assert {path.name for path in FIXTURES.iterdir() if path.is_dir()} == set(CONTRACTS)
    for fixture in CONTRACTS:
        root = FIXTURES / fixture
        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
        assert package["packageManager"] == "pnpm@11.9.0"
        assert (root / "pnpm-lock.yaml").is_file()
        assert (root / "defects/defect.patch").is_file()
        for group in ("dependencies", "devDependencies"):
            for version in package.get(group, {}).values():
                assert not any(
                    marker in version for marker in ("^", "~", "*", ">", "<")
                )


def test_committed_dogfood_results_bind_commands_and_fixture_bytes() -> None:
    results = json.loads(RESULTS.read_text(encoding="utf-8"))
    _assert_exact_payload(results)


@pytest.mark.parametrize(
    "field_group",
    [
        "commands",
        "patch_identity",
        "patch_digest",
        "diagnostics",
        "skills",
        "references",
        "clean_exit_codes",
        "defect_exit_code",
        "fixture_digest",
        "envelope",
    ],
)
def test_dogfood_result_validation_rejects_tampered_evidence(
    field_group: str,
) -> None:
    payload = copy.deepcopy(_expected_payload())
    fixtures = payload["fixtures"]
    assert isinstance(fixtures, list)
    record = fixtures[0]
    assert isinstance(record, dict)
    defect = record["defect"]
    assert isinstance(defect, dict)

    match field_group:
        case "commands":
            defect["command"] = ["pnpm", "run", "test"]
        case "patch_identity":
            defect["patch"] = "defects/other.patch"
        case "patch_digest":
            defect["patch_digest"] = "0" * 64
        case "diagnostics":
            defect["diagnostic_identifiers"] = ["TS0000"]
        case "skills":
            record["skills"] = []
        case "references":
            record["references"] = []
        case "clean_exit_codes":
            record["clean_exit_codes"] = {"install": 0}
        case "defect_exit_code":
            defect["exit_code"] = 0
        case "fixture_digest":
            record["fixture_digest"] = "0" * 64
        case "envelope":
            payload["schema_version"] = 2

    with pytest.raises(AssertionError):
        _assert_exact_payload(payload)


def test_dogfood_results_are_sorted_and_free_of_temporary_paths() -> None:
    raw = RESULTS.read_text(encoding="utf-8")
    assert "/tmp/" not in raw
    assert raw == json.dumps(json.loads(raw), indent=2, sort_keys=True) + "\n"
