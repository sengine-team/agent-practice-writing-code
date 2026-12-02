from __future__ import annotations

import hashlib
import os
import shutil
import stat
from pathlib import Path

import doc_examples
import pytest
import refresh_toolchain_locks
from doc_examples import (
    CommandResult,
    DocumentExampleError,
    DocumentExampleInfrastructureError,
    DocumentExampleOfflineCacheMissError,
    GeneratedModule,
    canonical_toolchain_bytes,
    expected_diagnostics,
    generate_modules,
    package_json_bytes,
    run_document,
    toolchain_hash,
    validate_expected_diagnostic,
    validate_toolchain,
)
from doc_markers import Toolchain, parse_document
from refresh_toolchain_locks import refresh_document

FIXTURES = Path(__file__).parent / "fixtures" / "doc_examples"
TOOLCHAINS = Path(__file__).parent / "toolchains"


def _toolchain(*, dependency_version: str = "16.3.0") -> Toolchain:
    return Toolchain(
        node="24.19.0",
        typescript="6.0.3",
        eslint="10.8.1",
        typescript_eslint="8.67.0",
        test_runner="vitest@3.2.4",
        dependencies={"@testing-library/react": dependency_version},
    )


def test_canonical_toolchain_hash_uses_sorted_compact_json() -> None:
    toolchain = _toolchain()

    expected = (
        b'{"dependencies":{"@testing-library/react":"16.3.0"},"eslint":"10.8.1",'
        b'"node":"24.19.0","test_runner":"vitest@3.2.4",'
        b'"typescript":"6.0.3","typescript_eslint":"8.67.0"}'
    )
    assert canonical_toolchain_bytes(toolchain) == expected
    assert toolchain_hash(toolchain) == hashlib.sha256(expected).hexdigest()


def test_metadata_change_changes_the_toolchain_hash() -> None:
    assert toolchain_hash(_toolchain()) != toolchain_hash(
        _toolchain(dependency_version="16.4.0")
    )


def test_validate_toolchain_reuses_matching_lock_and_rejects_drift(
    tmp_path: Path,
) -> None:
    toolchain = _toolchain()
    toolchain_dir = tmp_path / toolchain_hash(toolchain)
    toolchain_dir.mkdir()
    (toolchain_dir / "toolchain.json").write_bytes(canonical_toolchain_bytes(toolchain))
    (toolchain_dir / "package.json").write_bytes(package_json_bytes(toolchain))
    (toolchain_dir / "pnpm-lock.yaml").write_bytes(
        (TOOLCHAINS / toolchain_hash(toolchain) / "pnpm-lock.yaml").read_bytes()
    )

    assert validate_toolchain(tmp_path, toolchain) == toolchain_dir
    (toolchain_dir / "package.json").write_text("{}\n")
    with pytest.raises(DocumentExampleError, match=r"package\.json drift"):
        validate_toolchain(tmp_path, toolchain)


def test_validate_toolchain_rejects_lockfile_importer_drift(tmp_path: Path) -> None:
    toolchain = _toolchain()
    toolchain_dir = tmp_path / toolchain_hash(toolchain)
    toolchain_dir.mkdir()
    (toolchain_dir / "toolchain.json").write_bytes(canonical_toolchain_bytes(toolchain))
    (toolchain_dir / "package.json").write_bytes(package_json_bytes(toolchain))
    lockfile = (TOOLCHAINS / toolchain_hash(toolchain) / "pnpm-lock.yaml").read_bytes()
    (toolchain_dir / "pnpm-lock.yaml").write_bytes(
        lockfile.replace(b"specifier: 16.3.0", b"specifier: 16.4.0", 1)
    )

    with pytest.raises(DocumentExampleError, match=r"pnpm-lock\.yaml drift"):
        validate_toolchain(tmp_path, toolchain)


def test_lock_validation_uses_root_importer_not_unrelated_lock_text(
    tmp_path: Path,
) -> None:
    toolchain = _toolchain()
    toolchain_dir = tmp_path / toolchain_hash(toolchain)
    toolchain_dir.mkdir()
    (toolchain_dir / "toolchain.json").write_bytes(canonical_toolchain_bytes(toolchain))
    (toolchain_dir / "package.json").write_bytes(package_json_bytes(toolchain))
    lockfile = (TOOLCHAINS / toolchain_hash(toolchain) / "pnpm-lock.yaml").read_text(
        encoding="utf-8"
    )
    mismatched = lockfile.replace("specifier: 16.3.0", "specifier: 16.4.0", 1)
    (toolchain_dir / "pnpm-lock.yaml").write_text(
        mismatched
        + """
packages:
  unrelated:
      '@testing-library/react':
        specifier: 16.3.0
""",
        encoding="utf-8",
    )

    with pytest.raises(DocumentExampleError, match=r"pnpm-lock\.yaml drift"):
        validate_toolchain(tmp_path, toolchain)


def test_lock_validation_rejects_extra_root_importer_dependency(tmp_path: Path) -> None:
    toolchain = _toolchain()
    toolchain_dir = tmp_path / toolchain_hash(toolchain)
    toolchain_dir.mkdir()
    (toolchain_dir / "toolchain.json").write_bytes(canonical_toolchain_bytes(toolchain))
    (toolchain_dir / "package.json").write_bytes(package_json_bytes(toolchain))
    lockfile = (TOOLCHAINS / toolchain_hash(toolchain) / "pnpm-lock.yaml").read_text(
        encoding="utf-8"
    )
    (toolchain_dir / "pnpm-lock.yaml").write_text(
        lockfile.replace(
            "      eslint:\n",
            "      extra-package:\n        specifier: 1.0.0\n        version: 1.0.0\n      eslint:\n",
            1,
        ),
        encoding="utf-8",
    )

    with pytest.raises(DocumentExampleError, match=r"pnpm-lock\.yaml drift"):
        validate_toolchain(tmp_path, toolchain)


@pytest.mark.parametrize(
    "mutated",
    [
        lambda text: text.replace(
            "        version: 10.8.1", "        version: 10.8.2", 1
        ),
        lambda text: text[: text.index("\nsnapshots:\n") + len("\nsnapshots:\n")],
    ],
)
def test_lock_validation_requires_root_resolutions_and_snapshot_graph(
    tmp_path: Path, mutated: object
) -> None:
    toolchain = _toolchain()
    directory = tmp_path / toolchain_hash(toolchain)
    directory.mkdir()
    (directory / "toolchain.json").write_bytes(canonical_toolchain_bytes(toolchain))
    (directory / "package.json").write_bytes(package_json_bytes(toolchain))
    original = (TOOLCHAINS / toolchain_hash(toolchain) / "pnpm-lock.yaml").read_text(
        encoding="utf-8"
    )
    assert callable(mutated)
    (directory / "pnpm-lock.yaml").write_text(mutated(original), encoding="utf-8")

    with pytest.raises(DocumentExampleError, match=r"pnpm-lock\.yaml drift"):
        validate_toolchain(tmp_path, toolchain)


@pytest.mark.parametrize("kind", ["package", "snapshot", "disconnected"])
def test_lock_validation_rejects_duplicate_and_unreachable_entries(
    tmp_path: Path, kind: str
) -> None:
    toolchain = _toolchain()
    directory = tmp_path / toolchain_hash(toolchain)
    directory.mkdir()
    (directory / "toolchain.json").write_bytes(canonical_toolchain_bytes(toolchain))
    (directory / "package.json").write_bytes(package_json_bytes(toolchain))
    lockfile = (TOOLCHAINS / toolchain_hash(toolchain) / "pnpm-lock.yaml").read_text(
        encoding="utf-8"
    )
    if kind == "package":
        mutated = lockfile.replace(
            "  eslint@10.8.1:\n", "  eslint@10.8.1:\n  eslint@10.8.1:\n", 1
        )
    elif kind == "snapshot":
        packages_end = lockfile.index("\nsnapshots:\n")
        prefix = lockfile[:packages_end]
        snapshots = lockfile[packages_end:]
        mutated = prefix + snapshots.replace(
            "  eslint@10.8.1:\n", "  eslint@10.8.1:\n  eslint@10.8.1:\n", 1
        )
    else:
        mutated = lockfile.replace(
            "\nsnapshots:\n",
            "\n  unreachable@1.0.0:\n    resolution: {integrity: sha512-unreachable}\n\nsnapshots:\n",
            1,
        ).replace(
            "\n  word-wrap@1.2.5: {}\n",
            "\n  word-wrap@1.2.5: {}\n\n  unreachable@1.0.0: {}\n",
            1,
        )
    (directory / "pnpm-lock.yaml").write_text(mutated, encoding="utf-8")

    with pytest.raises(DocumentExampleError, match=r"pnpm-lock\.yaml drift"):
        validate_toolchain(tmp_path, toolchain)


def test_validate_toolchain_rejects_missing_or_unsupported_hash(tmp_path: Path) -> None:
    with pytest.raises(DocumentExampleError, match="unsupported toolchain"):
        validate_toolchain(tmp_path, _toolchain())


def test_pnpm_store_dir_prefers_the_configured_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WRITING_TYPESCRIPT_PNPM_STORE", str(tmp_path / "store"))
    assert doc_examples.pnpm_store_dir() == tmp_path / "store"


def test_pnpm_store_dir_defaults_under_the_temp_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("WRITING_TYPESCRIPT_PNPM_STORE", raising=False)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setattr(doc_examples.tempfile, "tempdir", None)
    assert doc_examples.pnpm_store_dir() == tmp_path / "writing-typescript-pnpm-store"


@pytest.mark.parametrize(
    ("stdout", "stderr", "skips"),
    [
        ("", "ERR_PNPM_NO_OFFLINE_META Failed to resolve in offline mode", True),
        ("", "ERR_PNPM_NO_OFFLINE_TARBALL package missing from the store", True),
        ("", "ERR_PNPM_LOCKFILE_BREAKING_CHANGE", False),
        ("", "EACCES: permission denied", False),
        ("", "lifecycle script failed", False),
        ("syntax error", "", False),
    ],
)
def test_offline_install_only_skips_verified_cache_misses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stdout: str,
    stderr: str,
    *,
    skips: bool,
) -> None:
    def failed(command: tuple[str, ...], cwd: Path) -> CommandResult:
        return CommandResult(
            command=command, returncode=1, stdout=stdout, stderr=stderr
        )

    monkeypatch.setattr(doc_examples, "_run", failed)
    error = DocumentExampleInfrastructureError if skips else DocumentExampleError
    with pytest.raises(error):
        doc_examples._install_offline(tmp_path, ("pnpm",))


@pytest.mark.parametrize(
    "replacement",
    [
        ("resolution: {integrity:", "resolution: {"),
        ("integrity: sha512-", "integrity: "),
        ("      vitest:\n", "      vitest-malformed\n"),
    ],
)
def test_lock_validation_rejects_missing_or_malformed_resolution(
    tmp_path: Path, replacement: tuple[str, str]
) -> None:
    toolchain = _toolchain()
    directory = tmp_path / toolchain_hash(toolchain)
    directory.mkdir()
    (directory / "toolchain.json").write_bytes(canonical_toolchain_bytes(toolchain))
    (directory / "package.json").write_bytes(package_json_bytes(toolchain))
    lockfile = (TOOLCHAINS / toolchain_hash(toolchain) / "pnpm-lock.yaml").read_text(
        encoding="utf-8"
    )
    (directory / "pnpm-lock.yaml").write_text(
        lockfile.replace(*replacement, 1), encoding="utf-8"
    )

    with pytest.raises(DocumentExampleError, match=r"pnpm-lock\.yaml drift"):
        validate_toolchain(tmp_path, toolchain)


def test_generated_modules_reject_undeclared_imports(tmp_path: Path) -> None:
    document = tmp_path / "examples.md"
    document.write_text(
        """---
example_toolchain:
  node: "24.19.0"
  typescript: "6.0.3"
  eslint: "10.8.1"
  typescript_eslint: "8.67.0"
  test_runner: "vitest@3.2.4"
  dependencies:
example_proofs:
---

```ts
// example: good
import leftPad from "left-pad";
export { leftPad };
```
""",
        encoding="utf-8",
    )

    with pytest.raises(DocumentExampleError, match="undeclared import 'left-pad'"):
        generate_modules(parse_document(document), tmp_path / "generated")


@pytest.mark.parametrize(
    ("source", "nonliteral"),
    [
        ('const packageName = "left-pad"; import(packageName);', True),
        ('const packageName = "left-pad"; require(packageName);', True),
        ('import("left-pad");', False),
        ('require("left-pad");', False),
        ('export { value } from "left-pad";', False),
    ],
)
def test_import_validation_covers_dynamic_require_and_export_forms(
    source: str, *, nonliteral: bool
) -> None:
    if nonliteral:
        with pytest.raises(DocumentExampleError, match="literal"):
            doc_examples._import_specifiers(source)
    else:
        assert doc_examples._import_specifiers(source) == ("left-pad",)


def test_import_scanner_ignores_comments_and_strings() -> None:
    source = """
// import("left-pad")
const text = 'require("left-pad")';
/* export { value } from "left-pad"; */
import { readFile } from "node:fs/promises";
"""
    assert doc_examples._import_specifiers(source) == ("node:fs/promises",)


def test_generated_modules_allow_builtins_and_relative_generated_modules(
    tmp_path: Path,
) -> None:
    document = tmp_path / "examples.md"
    document.write_text(
        """---
example_toolchain:
  node: "24.19.0"
  typescript: "6.0.3"
  eslint: "10.8.1"
  typescript_eslint: "8.67.0"
  test_runner: "vitest@3.2.4"
  dependencies:
example_proofs:
---

```ts
// example: good
export const answer = 42;
```

```ts
// example: good
import { readFile } from "node:fs/promises";
import { answer } from "./example-1.js";
export { answer, readFile };
```
""",
        encoding="utf-8",
    )

    generated = generate_modules(parse_document(document), tmp_path / "generated")
    assert [module.path.name for module in generated] == [
        "example-1.ts",
        "example-2.ts",
    ]
    assert "// example:" not in generated[0].path.read_text(encoding="utf-8")


def test_sample_fixture_contains_good_bad_and_illustrative_examples() -> None:
    examples = parse_document(FIXTURES / "sample.md")
    assert [example.kind for example in examples] == [
        "good",
        "bad-gate",
        "bad-behavior",
        "illustrative",
    ]


def test_committed_sample_toolchain_has_matching_hash_and_lock() -> None:
    example = parse_document(FIXTURES / "sample.md")[0]
    toolchain = validate_toolchain(TOOLCHAINS, example.toolchain)

    assert toolchain.name == toolchain_hash(example.toolchain)
    assert (toolchain / "pnpm-lock.yaml").read_bytes()


def test_bad_gate_requires_one_exact_diagnostic() -> None:
    validate_expected_diagnostic(
        "eslint:@typescript-eslint/no-floating-promises",
        {"eslint:@typescript-eslint/no-floating-promises"},
    )
    with pytest.raises(DocumentExampleError, match="missing expected diagnostic"):
        validate_expected_diagnostic("tsc:TS2322", set())
    with pytest.raises(DocumentExampleError, match="unexpected diagnostics"):
        validate_expected_diagnostic("tsc:TS2322", {"tsc:TS2322", "tsc:TS18048"})


def test_inverted_diagnostic_is_rejected() -> None:
    with pytest.raises(DocumentExampleError, match="missing expected diagnostic"):
        validate_expected_diagnostic(
            "eslint:@typescript-eslint/no-floating-promises",
            {"eslint:@typescript-eslint/no-misused-promises"},
        )


def test_unused_behavior_proof_is_rejected(tmp_path: Path) -> None:
    document = tmp_path / "unused-proof.md"
    document.write_text(
        """---
example_toolchain:
  node: "24.19.0"
  typescript: "6.0.3"
  eslint: "10.8.1"
  typescript_eslint: "8.67.0"
  test_runner: "vitest@3.2.4"
  dependencies:
example_proofs:
  unused:
    file: "proof.ts"
    test: "proves nothing"
---

```ts
// example: good
export {};
```
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="unused proof"):
        parse_document(document)


def test_expected_diagnostics_identifies_eslint_and_tsc_output() -> None:
    eslint = CommandResult(
        command=("pnpm", "exec", "eslint"),
        returncode=1,
        stdout='[{"ruleId":"@typescript-eslint/no-floating-promises"}]',
        stderr="",
    )
    compiler = CommandResult(
        command=("pnpm", "exec", "tsc"),
        returncode=1,
        stdout="example.ts(1,1): error TS2322: incorrect type\n",
        stderr="",
    )

    assert expected_diagnostics(eslint, "eslint") == {
        "eslint:@typescript-eslint/no-floating-promises"
    }
    assert expected_diagnostics(compiler, "tsc") == {"tsc:TS2322"}


def test_tsc_diagnostics_are_attributed_to_the_generated_target_module() -> None:
    compiler = CommandResult(
        command=("pnpm", "exec", "tsc"),
        returncode=1,
        stdout=(
            "generated/example-1.ts(1,1): error TS2322: imported failure\n"
            "generated/example-2.ts(1,1): error TS18048: target failure\n"
        ),
        stderr="",
    )

    assert doc_examples.tsc_diagnostics_for(
        compiler, Path("generated/example-2.ts")
    ) == {"tsc:TS18048"}


def test_eslint_diagnostics_are_attributed_to_the_generated_target_module() -> None:
    eslint = CommandResult(
        command=("pnpm", "exec", "eslint"),
        returncode=1,
        stdout=(
            '[{"filePath":"generated/example-1.ts","messages":[{"ruleId":"wrong"}]},'
            '{"filePath":"generated/example-2.ts","messages":[{"ruleId":"expected"}]}]'
        ),
        stderr="",
    )

    assert doc_examples.eslint_diagnostics_for(
        eslint, Path("generated/example-2.ts")
    ) == {"eslint:expected"}


@pytest.mark.parametrize("tool", ["tsc", "eslint"])
def test_bad_gate_rejects_unrelated_tool_diagnostics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    module = GeneratedModule(
        parse_document(FIXTURES / "sample.md")[1],
        project / "generated" / "example-2.ts",
    )

    def config(path: Path, generated: GeneratedModule) -> Path:
        return path / "tsconfig-example-2.json"

    def run(command: tuple[str, ...], cwd: Path) -> CommandResult:
        if "tsc" in command:
            output = (
                "generated/example-1.ts(1,1): error TS2322: unrelated\n"
                if tool == "tsc"
                else ""
            )
            return CommandResult(
                command=command, returncode=int(bool(output)), stdout=output, stderr=""
            )
        output = (
            '[{"filePath":"generated/example-2.ts","messages":[{"ruleId":"@typescript-eslint/no-floating-promises"}]},'
            '{"filePath":"generated/example-1.ts","messages":[{"ruleId":"extra"}]}]'
            if tool == "eslint"
            else '[{"filePath":"generated/example-2.ts","messages":[{"ruleId":"@typescript-eslint/no-floating-promises"}]}]'
        )
        return CommandResult(command=command, returncode=1, stdout=output, stderr="")

    monkeypatch.setattr(doc_examples, "_write_module_tsconfig", config)
    monkeypatch.setattr(doc_examples, "_run", run)
    with pytest.raises(DocumentExampleError, match="unrelated gate diagnostics"):
        doc_examples._run_gates(project, (module,), ("pnpm",))


def test_behavior_proof_uses_exact_runner_file_and_test_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    example = parse_document(FIXTURES / "sample.md")[2]
    project = tmp_path / "project"
    proof = project / "proofs" / "incorrect-answer.test.ts"
    proof.parent.mkdir(parents=True)
    shutil.copy2(FIXTURES / "proofs" / "incorrect-answer.test.ts", proof)
    module = GeneratedModule(example, project / "generated" / "example-3.ts")
    commands: list[tuple[str, ...]] = []

    def failed_proof(command: tuple[str, ...], cwd: Path) -> CommandResult:
        commands.append(command)
        assert cwd == project
        (project / "vitest-example-3.json").write_text(
            """{
  "testResults": [
    {"assertionResults": [{"title": "rejects the documented answer", "status": "failed"}]}
  ]
}
""",
            encoding="utf-8",
        )
        return CommandResult(command=command, returncode=1, stdout="failed", stderr="")

    monkeypatch.setattr(doc_examples, "_run", failed_proof)
    doc_examples._run_behavior_proofs(project, (module,), ("pnpm",))

    assert commands == [
        (
            "pnpm",
            "exec",
            "vitest",
            "run",
            "proofs/incorrect-answer.test.ts",
            "--testNamePattern",
            "^rejects\\ the\\ documented\\ answer$",
            "--reporter=json",
            "--outputFile",
            "vitest-example-3.json",
        )
    ]


def test_behavior_proof_accepts_current_vitest_failure_metadata(
    tmp_path: Path,
) -> None:
    report = tmp_path / "vitest.json"
    report.write_text(
        """{
  "testResults": [{
    "assertionResults": [{
      "status": "failed",
      "title": "copied data follows cache",
      "failureMessages": ["expected { name: 'Old' } to equal { name: 'New' }"],
      "meta": {}
    }]
  }]
}
""",
        encoding="utf-8",
    )

    assert doc_examples._vitest_report_has_failed_test(
        report, "copied data follows cache"
    )


def test_behavior_proof_rejects_matching_unrelated_metadata(tmp_path: Path) -> None:
    report = tmp_path / "vitest.json"
    report.write_text(
        """{
  "testResults": [{
    "assertionResults": [{"title": "real test", "status": "passed"}],
    "metadata": {"title": "copied data follows cache", "status": "failed"}
  }]
}
""",
        encoding="utf-8",
    )

    assert not doc_examples._vitest_report_has_failed_test(
        report, "copied data follows cache"
    )


def test_behavior_proof_that_passes_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    example = parse_document(FIXTURES / "sample.md")[2]
    module = GeneratedModule(example, tmp_path / "generated" / "example-3.ts")

    def passing_proof(command: tuple[str, ...], cwd: Path) -> CommandResult:
        return CommandResult(command=command, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(doc_examples, "_run", passing_proof)
    with pytest.raises(DocumentExampleError, match="passed unexpectedly"):
        doc_examples._run_behavior_proofs(tmp_path, (module,), ("pnpm",))


def test_behavior_runner_crash_without_a_failed_named_test_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    example = parse_document(FIXTURES / "sample.md")[2]
    module = GeneratedModule(example, tmp_path / "generated" / "example-3.ts")

    def crashed_proof(command: tuple[str, ...], cwd: Path) -> CommandResult:
        return CommandResult(command=command, returncode=1, stdout="crashed", stderr="")

    monkeypatch.setattr(doc_examples, "_run", crashed_proof)
    with pytest.raises(DocumentExampleError, match="did not report"):
        doc_examples._run_behavior_proofs(tmp_path, (module,), ("pnpm",))


def test_generated_behavior_proof_must_import_its_module(tmp_path: Path) -> None:
    example = parse_document(FIXTURES / "sample.md")[2]
    generated = tmp_path / "generated" / "example-3.ts"
    generated.parent.mkdir()
    generated.write_text("export const answer = 41;\n", encoding="utf-8")
    proof = tmp_path / "proof.ts"
    proof.write_text(
        'import { test } from "vitest";\ntest("rejects the documented answer", () => {});\n',
        encoding="utf-8",
    )

    with pytest.raises(DocumentExampleError, match="does not import example-id"):
        doc_examples._validate_proof_source(
            proof,
            GeneratedModule(example, generated),
            "rejects the documented answer",
            (GeneratedModule(example, generated),),
        )


@pytest.mark.parametrize("path", ["../generated/example-3.ts", "/tmp/proof.ts"])
def test_proof_paths_cannot_escape_or_overwrite_generated_modules(path: str) -> None:
    with pytest.raises(DocumentExampleError, match="safe relative path"):
        doc_examples._proof_source(FIXTURES / "sample.md", path)


def test_illustrative_blocks_are_never_generated_or_executed(tmp_path: Path) -> None:
    examples = parse_document(FIXTURES / "sample.md")
    generated = generate_modules(examples, tmp_path / "generated")

    assert [module.path.name for module in generated] == [
        "example-1.ts",
        "example-2.ts",
        "example-3.ts",
    ]


def test_document_execution_does_not_mutate_source_tree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = FIXTURES / "sample.md"
    proof = FIXTURES / "proofs" / "incorrect-answer.test.ts"
    before = (document.read_bytes(), proof.read_bytes())

    def installed(project: Path, command: tuple[str, ...]) -> None:
        assert project.is_dir()
        assert command == ("corepack", "pnpm")

    def gated(
        project: Path, generated: tuple[GeneratedModule, ...], command: tuple[str, ...]
    ) -> None:
        assert project.is_dir()
        assert len(generated) == 3
        assert command == ("corepack", "pnpm")

    monkeypatch.setattr(doc_examples, "_install_offline", installed)
    monkeypatch.setattr(doc_examples, "_run_gates", gated)
    monkeypatch.setattr(doc_examples, "_run_behavior_proofs", gated)

    generated = run_document(document, TOOLCHAINS, pnpm_command=("corepack", "pnpm"))
    assert len(generated) == 3
    assert (document.read_bytes(), proof.read_bytes()) == before


def test_real_execution_skips_only_when_offline_pnpm_cache_is_unavailable() -> None:
    try:
        generated = run_document(
            FIXTURES / "sample.md",
            TOOLCHAINS,
            # pnpm 11 and later fail an install that ignores esbuild's build
            # script; the reference tests allow builds the same way.
            pnpm_command=(
                "env",
                "PNPM_CONFIG_DANGEROUSLY_ALLOW_ALL_BUILDS=true",
                "corepack",
                "pnpm",
            ),
        )
    except DocumentExampleOfflineCacheMissError as error:
        pytest.skip(str(error))
    assert len(generated) == 3


def test_refresh_rejects_malformed_document_without_touching_toolchains(
    tmp_path: Path,
) -> None:
    document = tmp_path / "malformed.md"
    document.write_text("not frontmatter\n", encoding="utf-8")
    unrelated = tmp_path / "toolchains" / "unrelated"
    unrelated.mkdir(parents=True)
    marker = unrelated / "keep"
    marker.write_text("keep\n", encoding="utf-8")

    with pytest.raises(ValueError, match="missing YAML frontmatter"):
        refresh_document(document, tmp_path / "toolchains", pnpm_command=("pnpm",))

    assert marker.read_text(encoding="utf-8") == "keep\n"


def test_refresh_replaces_only_the_document_toolchain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    toolchains = tmp_path / "toolchains"
    unrelated = toolchains / "unrelated"
    unrelated.mkdir(parents=True)
    marker = unrelated / "keep"
    marker.write_text("keep\n", encoding="utf-8")
    toolchain = parse_document(FIXTURES / "sample.md")[0].toolchain
    old_target = toolchains / toolchain_hash(toolchain)
    old_version = toolchains / ".versions" / "old"
    old_version.mkdir(parents=True)
    (old_version / "stale").write_text("replace me\n", encoding="utf-8")
    old_target.symlink_to(Path(".versions") / "old", target_is_directory=True)

    def write_lock(directory: Path, command: tuple[str, ...]) -> None:
        assert command == ("corepack", "pnpm")
        (directory / "pnpm-lock.yaml").write_bytes(
            (
                TOOLCHAINS
                / "c01ca96d65e2bbf8a526834afb72f64e36e2e4269380fa92256796b98d1a311f"
                / "pnpm-lock.yaml"
            ).read_bytes()
        )

    monkeypatch.setattr(refresh_toolchain_locks, "_refresh_lock", write_lock)
    target = refresh_document(
        FIXTURES / "sample.md", toolchains, pnpm_command=("corepack", "pnpm")
    )

    assert marker.read_text(encoding="utf-8") == "keep\n"
    assert target == toolchains / toolchain_hash(toolchain)
    assert target.is_symlink()
    assert not (target / "stale").exists()
    assert (old_version / "stale").exists()
    validate_toolchain(toolchains, toolchain)


def test_refresh_publishes_a_toolchain_directory_that_honors_the_umask(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    toolchains = tmp_path / "toolchains"
    toolchain = parse_document(FIXTURES / "sample.md")[0].toolchain

    def write_lock(directory: Path, command: tuple[str, ...]) -> None:
        (directory / "pnpm-lock.yaml").write_bytes(
            (TOOLCHAINS / toolchain_hash(toolchain) / "pnpm-lock.yaml").read_bytes()
        )

    monkeypatch.setattr(refresh_toolchain_locks, "_refresh_lock", write_lock)
    previous_umask = os.umask(0o002)
    try:
        target = refresh_document(
            FIXTURES / "sample.md", toolchains, pnpm_command=("corepack", "pnpm")
        )
    finally:
        os.umask(previous_umask)

    mode = stat.S_IMODE(target.resolve().stat().st_mode)
    assert mode & 0o055 == 0o055, (
        f"published toolchain is {mode:#o}, not group-readable"
    )
    assert not mode & 0o002, f"published toolchain is {mode:#o}, wider than the umask"


def test_refresh_rejects_invalid_staged_lock_without_replacing_pointer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    toolchain = parse_document(FIXTURES / "sample.md")[0].toolchain
    toolchains = tmp_path / "toolchains"
    previous = toolchains / ".versions" / "previous"
    previous.mkdir(parents=True)
    source = TOOLCHAINS / toolchain_hash(toolchain)
    for name in ("toolchain.json", "package.json", "pnpm-lock.yaml"):
        shutil.copy2(source / name, previous / name)
    pointer = toolchains / toolchain_hash(toolchain)
    pointer.symlink_to(Path(".versions") / "previous", target_is_directory=True)

    def malformed_lock(directory: Path, command: tuple[str, ...]) -> None:
        (directory / "pnpm-lock.yaml").write_text("broken\n", encoding="utf-8")

    monkeypatch.setattr(refresh_toolchain_locks, "_refresh_lock", malformed_lock)
    with pytest.raises(DocumentExampleError, match=r"pnpm-lock\.yaml drift"):
        refresh_document(
            FIXTURES / "sample.md", toolchains, pnpm_command=("corepack", "pnpm")
        )
    assert pointer.readlink() == Path(".versions") / "previous"
    validate_toolchain(toolchains, toolchain)


def test_unsupported_hash_fails_before_offline_install(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    called = False

    def installed(project: Path, command: tuple[str, ...]) -> None:
        nonlocal called
        called = True

    monkeypatch.setattr(doc_examples, "_install_offline", installed)
    with pytest.raises(DocumentExampleError, match="unsupported toolchain"):
        run_document(
            FIXTURES / "sample.md",
            tmp_path / "toolchains",
            pnpm_command=("corepack", "pnpm"),
        )
    assert not called
