from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = PLUGIN_ROOT / "skills/writing-typescript"
FIXTURE_ROOT = Path(__file__).parent / "fixtures/baseline"
PACKAGE_JSON = FIXTURE_ROOT / "package.json"
PACKAGE_LOCK = FIXTURE_ROOT / "package-lock.json"

TYPESCRIPT_VERSION = "6.0.3"
ESLINT_VERSION = "10.16.0"
TYPESCRIPT_ESLINT_VERSION = "8.74.0"


def _parse_jsonc(text: str) -> object:
    """Remove JSONC comments without changing comment markers inside strings."""
    output: list[str] = []
    index = 0
    in_string = False
    escaped = False
    while index < len(text):
        char = text[index]
        next_char = text[index + 1] if index + 1 < len(text) else ""
        if in_string:
            output.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            index += 1
        elif char == '"':
            in_string = True
            output.append(char)
            index += 1
        elif char == "/" and next_char == "/":
            index += 2
            while index < len(text) and text[index] not in "\r\n":
                index += 1
        elif char == "/" and next_char == "*":
            end = text.find("*/", index + 2)
            if end == -1:
                raise ValueError("unterminated JSONC block comment")
            index = end + 2
        else:
            output.append(char)
            index += 1
    return json.loads("".join(output))


def test_strict_tsconfig_is_adopt_only_and_enables_safety_checks() -> None:
    config_path = SKILL_ROOT / "strict-tsconfig.json"
    config = _parse_jsonc(config_path.read_text(encoding="utf-8"))

    assert isinstance(config, dict)
    compiler_options = config["compilerOptions"]
    assert compiler_options == {
        "strict": True,
        "noUncheckedIndexedAccess": True,
        "exactOptionalPropertyTypes": True,
        "noImplicitOverride": True,
        "noImplicitReturns": True,
        "noFallthroughCasesInSwitch": True,
        "noPropertyAccessFromIndexSignature": True,
        "noUncheckedSideEffectImports": True,
        "forceConsistentCasingInFileNames": True,
        "isolatedModules": True,
        "verbatimModuleSyntax": True,
    }
    assert {"module", "moduleResolution", "target", "paths"}.isdisjoint(
        compiler_options
    )


def test_eslint_baseline_uses_typed_flat_configs_and_explicit_safety_rules() -> None:
    config_text = (SKILL_ROOT / "eslint.baseline.mjs").read_text(encoding="utf-8")

    assert "typescript-eslint" in config_text
    assert "strictTypeChecked" in config_text
    assert "stylisticTypeChecked" in config_text
    assert "projectService: true" in config_text
    assert 'const typescriptFiles = ["**/*.{ts,tsx,mts,cts}"]' in config_text
    assert "files: typescriptFiles" in config_text
    assert '"@typescript-eslint/no-floating-promises": [' in config_text
    assert "ignoreVoid: false" in config_text
    assert (
        '"@typescript-eslint/method-signature-style": ["error", "property"]'
        in config_text
    )
    for rule in (
        "@typescript-eslint/explicit-module-boundary-types",
        "@typescript-eslint/no-misused-promises",
        "@typescript-eslint/no-unsafe-argument",
        "@typescript-eslint/no-unsafe-type-assertion",
        "@typescript-eslint/no-unnecessary-type-assertion",
        "@typescript-eslint/switch-exhaustiveness-check",
        "require-atomic-updates",
    ):
        assert f'"{rule}": "error"' in config_text
    for optional_plugin in (
        "eslint-plugin-react-hooks",
        "eslint-plugin-jsx-a11y",
        "@vitest/eslint-plugin",
    ):
        assert optional_plugin in config_text


def test_fixture_tool_versions_are_exact_and_mutually_compatible() -> None:
    assert TYPESCRIPT_VERSION == "6.0.3"
    assert ESLINT_VERSION == "10.16.0"
    assert TYPESCRIPT_ESLINT_VERSION == "8.74.0"

    package = json.loads(PACKAGE_JSON.read_text(encoding="utf-8"))
    lock = json.loads(PACKAGE_LOCK.read_text(encoding="utf-8"))
    expected = {
        "eslint": ESLINT_VERSION,
        "typescript": TYPESCRIPT_VERSION,
        "typescript-eslint": TYPESCRIPT_ESLINT_VERSION,
    }
    assert package["devDependencies"] == expected
    assert lock["packages"][""]["devDependencies"] == expected


def _npm_exec(npm: str, tool: str, *arguments: str) -> list[str]:
    return [npm, "exec", "--no", "--", tool, *arguments]


def test_tool_commands_use_npm_exec_without_platform_specific_bin_paths() -> None:
    command = _npm_exec("npm", "eslint", "--version")

    assert command == ["npm", "exec", "--no", "--", "eslint", "--version"]
    assert all("node_modules/.bin" not in part for part in command)


def _run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "NO_UPDATE_NOTIFIER": "1"},
    )


@pytest.fixture(scope="module")
def baseline_project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    npm = shutil.which("npm")
    node = shutil.which("node")
    if npm is None or node is None:
        pytest.skip(
            "missing tool: npm and node (run `mise install`; mise.toml pins node)"
        )

    project = tmp_path_factory.mktemp("typescript-baseline")
    source_lock_digest = hashlib.sha256(PACKAGE_LOCK.read_bytes()).digest()
    for filename in ("strict-tsconfig.json", "eslint.baseline.mjs"):
        shutil.copy2(SKILL_ROOT / filename, project / filename)
    for filename in (
        "good.ts",
        "bad.ts",
        "plain.js",
        "package.json",
        "package-lock.json",
    ):
        shutil.copy2(FIXTURE_ROOT / filename, project / filename)
    install = _run([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"], project)
    if install.returncode != 0:
        pytest.fail(
            f"exact baseline tool install failed:\n{install.stdout}\n{install.stderr}"
        )
    assert hashlib.sha256(PACKAGE_LOCK.read_bytes()).digest() == source_lock_digest
    return project


def _write_consumer_tsconfig(project: Path, filename: str) -> None:
    (project / "tsconfig.json").write_text(
        textwrap.dedent(
            f"""\
            {{
              "extends": "./strict-tsconfig.json",
              "compilerOptions": {{
                "module": "NodeNext",
                "moduleResolution": "NodeNext",
                "target": "ES2022",
                "noEmit": true
              }},
              "include": ["{filename}"]
            }}
            """
        ),
        encoding="utf-8",
    )


def test_good_fixture_passes_pinned_typescript_and_eslint(
    baseline_project: Path,
) -> None:
    _write_consumer_tsconfig(baseline_project, "good.ts")
    tsc = _run(_npm_exec("npm", "tsc", "--project", "tsconfig.json"), baseline_project)
    eslint = _run(
        _npm_exec("npm", "eslint", "--config", "eslint.baseline.mjs", "good.ts"),
        baseline_project,
    )

    assert tsc.returncode == 0, tsc.stdout + tsc.stderr
    assert eslint.returncode == 0, eslint.stdout + eslint.stderr


def test_broad_eslint_run_leaves_javascript_untyped(baseline_project: Path) -> None:
    _write_consumer_tsconfig(baseline_project, "good.ts")
    eslint = _run(
        _npm_exec(
            "npm",
            "eslint",
            "--no-warn-ignored",
            "--config",
            "eslint.baseline.mjs",
            "good.ts",
            "plain.js",
        ),
        baseline_project,
    )

    assert eslint.returncode == 0, eslint.stdout + eslint.stderr
    assert "parserOptions.projectService" not in eslint.stdout + eslint.stderr


def test_bad_fixture_fails_pinned_typescript_and_eslint(baseline_project: Path) -> None:
    _write_consumer_tsconfig(baseline_project, "bad.ts")
    tsc = _run(_npm_exec("npm", "tsc", "--project", "tsconfig.json"), baseline_project)
    eslint = _run(
        _npm_exec("npm", "eslint", "--config", "eslint.baseline.mjs", "bad.ts"),
        baseline_project,
    )

    assert tsc.returncode != 0
    assert "possibly 'undefined'" in tsc.stdout
    assert eslint.returncode != 0
    for rule in (
        "no-floating-promises",
        "switch-exhaustiveness-check",
        "no-unsafe-type-assertion",
        "explicit-module-boundary-types",
        "method-signature-style",
        "require-atomic-updates",
    ):
        assert rule in eslint.stdout
