from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from collections.abc import Sequence

TESTS_DIR = Path(__file__).resolve().parent
PLUGIN_DIR = TESTS_DIR.parent
FIXTURES_DIR = TESTS_DIR / "fixtures/dogfood"
RESOLVER = PLUGIN_DIR / "skills/writing-typescript/resolve_gate.sh"
INSTALL_COMMAND = [
    "corepack",
    "pnpm",
    "install",
    "--offline",
    "--frozen-lockfile",
    "--ignore-scripts",
]
GATE_COMMANDS = {
    "lint": ["corepack", "pnpm", "run", "lint"],
    "typecheck": ["corepack", "pnpm", "run", "typecheck"],
    "test": ["corepack", "pnpm", "run", "test"],
}
EXPECTED_GATE = {
    "lint": "pnpm run lint",
    "typecheck": "pnpm run typecheck",
    "test": "pnpm run test",
}


class FixtureContract(TypedDict):
    expected_layer: str
    defect_command: list[str]
    diagnostics: list[str]
    skills: list[str]
    references: list[str]


CONTRACTS: dict[str, FixtureContract] = {
    "node-tool": {
        "expected_layer": "typecheck",
        "defect_command": GATE_COMMANDS["typecheck"],
        "diagnostics": ["TS2349"],
        "skills": ["writing-typescript"],
        "references": ["typescript-modules.md"],
    },
    "vite-app": {
        "expected_layer": "runtime-proof",
        "defect_command": GATE_COMMANDS["test"],
        "diagnostics": ["VITE_PUBLIC_ENV_RUNTIME_PROOF"],
        "skills": ["writing-typescript"],
        "references": ["vite.md"],
    },
    "react-router-framework": {
        "expected_layer": "focused-test",
        "defect_command": [
            "corepack",
            "pnpm",
            "run",
            "test",
            "--",
            "router-mode.test.ts",
        ],
        "diagnostics": ["ROUTER_MODE_FRAMEWORK_REQUIRED"],
        "skills": ["writing-typescript", "writing-react"],
        "references": ["react-router.md"],
    },
    "react-query-xstate": {
        "expected_layer": "state-ownership-behavior",
        "defect_command": [
            "corepack",
            "pnpm",
            "run",
            "test",
            "--",
            "state-ownership.test.ts",
        ],
        "diagnostics": ["STATE_OWNER_QUERY_CACHE_ONLY"],
        "skills": ["writing-typescript", "writing-app-state"],
        "references": ["state-ownership.md", "tanstack-query-v5.md", "xstate-v5.md"],
    },
}


def tree_digest(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(
    command: Sequence[str], cwd: Path, pnpm_store: Path
) -> subprocess.CompletedProcess[str]:
    environment = {
        "PATH": os.environ["PATH"],
        "CI": "1",
        "COREPACK_ENABLE_DOWNLOAD_PROMPT": "0",
        "NO_UPDATE_NOTIFIER": "1",
        "pnpm_config_store_dir": str(pnpm_store),
    }
    if cache_home := os.environ.get("XDG_CACHE_HOME"):
        environment["XDG_CACHE_HOME"] = cache_home
    return subprocess.run(
        command,
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )


def require_success(result: subprocess.CompletedProcess[str], label: str) -> None:
    if result.returncode != 0:
        raise RuntimeError(f"{label} failed:\n{result.stdout}\n{result.stderr}")


def resolve_gate(root: Path, pnpm_store: Path) -> dict[str, str]:
    result = run([str(RESOLVER), str(root / "src")], root, pnpm_store)
    require_success(result, "gate resolution")
    resolved: dict[str, str] = {}
    for line in result.stdout.splitlines():
        key, separator, value = line.partition(": ")
        if separator and key in EXPECTED_GATE:
            resolved[key] = value
    if resolved != EXPECTED_GATE:
        raise RuntimeError(f"unexpected resolved gate: {resolved}")
    return resolved


def run_fixture(fixture_id: str, source: Path, pnpm_store: Path) -> dict[str, object]:
    contract = CONTRACTS[fixture_id]
    patch_path = source / "defects/defect.patch"
    with tempfile.TemporaryDirectory(prefix=f"writing-typescript-{fixture_id}-") as raw:
        root = Path(raw) / fixture_id
        shutil.copytree(source, root)

        install = run(INSTALL_COMMAND, root, pnpm_store)
        require_success(install, f"{fixture_id} offline install")
        resolved = resolve_gate(root, pnpm_store)

        clean_exit_codes = {"install": install.returncode}
        for layer, command in GATE_COMMANDS.items():
            result = run(command, root, pnpm_store)
            require_success(result, f"{fixture_id} clean {layer}")
            clean_exit_codes[layer] = result.returncode

        patch = run(
            ["git", "apply", "--whitespace=nowarn", "defects/defect.patch"],
            root,
            pnpm_store,
        )
        require_success(patch, f"{fixture_id} defect patch")
        defect = run(contract["defect_command"], root, pnpm_store)
        if defect.returncode == 0:
            raise RuntimeError(
                f"{fixture_id} defect did not fail {contract['expected_layer']}"
            )
        combined = defect.stdout + defect.stderr
        missing = [item for item in contract["diagnostics"] if item not in combined]
        if missing:
            raise RuntimeError(f"{fixture_id} defect missed diagnostics: {missing}")

    return {
        "clean_exit_codes": clean_exit_codes,
        "defect": {
            "command": contract["defect_command"],
            "diagnostic_identifiers": contract["diagnostics"],
            "exit_code": defect.returncode,
            "expected_layer": contract["expected_layer"],
            "patch": "defects/defect.patch",
            "patch_digest": file_digest(patch_path),
        },
        "fixture_digest": tree_digest(source),
        "id": fixture_id,
        "install_command": INSTALL_COMMAND,
        "references": contract["references"],
        "resolved_gate": resolved,
        "skills": contract["skills"],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    arguments = parser.parse_args()
    store_result = subprocess.run(
        ["corepack", "pnpm", "store", "path"],
        cwd=TESTS_DIR,
        check=False,
        capture_output=True,
        text=True,
    )
    require_success(store_result, "pnpm store discovery")
    pnpm_store = Path(store_result.stdout.strip())
    records = [
        run_fixture(fixture_id, FIXTURES_DIR / fixture_id, pnpm_store)
        for fixture_id in CONTRACTS
    ]
    payload = {
        "fixtures": records,
        "runner": "tests/run_dogfood.py",
        "schema_version": 1,
    }
    arguments.results.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
