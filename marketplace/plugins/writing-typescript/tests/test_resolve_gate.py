from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
RESOLVER = PLUGIN_ROOT / "skills/writing-typescript/resolve_gate.sh"
GATE_FIXTURES = Path(__file__).parent / "fixtures/gates"


def _write(path: Path, text: str, *, executable: bool = False) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if executable:
        path.chmod(0o755)
    return path


def _resolve(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(RESOLVER), str(path)], check=False, capture_output=True, text=True
    )


def _run(
    root: Path, *files: Path, trusted: bool = True, extra: tuple[str, ...] = ()
) -> subprocess.CompletedProcess[str]:
    command = [str(RESOLVER), "--run", str(root)]
    if trusted:
        command.append("--trusted-repo")
    for path in files:
        command.extend(("--file", str(path)))
    command.extend(extra)
    return subprocess.run(command, check=False, capture_output=True, text=True)


def _gate_package(
    tmp_path: Path, *, eslint: str = "exit 0", tsc: str = "exit 0"
) -> tuple[Path, Path, Path]:
    root = tmp_path / "package"
    source = _write(root / "src/input.ts", "const value: number = 1\n")
    _write(root / "package.json", "{}\n")
    config = _write(root / "tsconfig.json", "{}\n")
    log = root / "calls.log"
    for name, body in (("eslint", eslint), ("tsc", tsc)):
        _write(
            root / f"node_modules/.bin/{name}",
            f"#!/bin/sh\nprintf '%s\\n' \"{name}:$*\" >> {log!s}\n{body}\n",
            executable=True,
        )
    return root, source, config


def _digest(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*")
        if p.is_file() and p.name != "calls.log"
    }


def test_run_mode_clean_executes_only_local_tools_and_preserves_fixtures(
    tmp_path: Path,
) -> None:
    root, source, config = _gate_package(tmp_path)
    before = _digest(root)
    result = _run(root, source)
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert (root / "calls.log").read_text().splitlines() == [
        f"eslint:--no-error-on-unmatched-pattern {source.resolve()}",
        f"tsc:--noEmit --pretty false -p {config.resolve()} --incremental true --tsBuildInfoFile "
        + next(
            line.rsplit(" ", 1)[1]
            for line in (root / "calls.log").read_text().splitlines()
            if line.startswith("tsc:")
        ),
    ]
    assert _digest(root) == before


def test_run_mode_lint_diagnostic_stops_before_typecheck(tmp_path: Path) -> None:
    root, source, _ = _gate_package(
        tmp_path, eslint='printf "%s\\n  1:1  error  bad  demo/rule\\n" "$2"; exit 1'
    )
    result = _run(root, source)
    assert result.returncode == 1
    assert (root / "calls.log").read_text().splitlines() == [
        f"eslint:--no-error-on-unmatched-pattern {source.resolve()}"
    ]


def test_run_mode_lint_diagnostic_wording_does_not_change_exit_one(
    tmp_path: Path,
) -> None:
    root, source, _ = _gate_package(
        tmp_path,
        eslint='printf "%s\\n  1:1  error  cannot find configured name  demo/rule\\n" "$2"; exit 1',
    )

    assert _run(root, source).returncode == 1


def test_run_mode_typescript_diagnostic_is_one(tmp_path: Path) -> None:
    root, source, _ = _gate_package(
        tmp_path,
        tsc='printf "%s(1,1): error TS2322: bad\\n" "$PWD/src/input.ts"; exit 2',
    )
    assert _run(root, source).returncode == 1


def test_run_mode_tsconfig_diagnostic_is_infrastructure(tmp_path: Path) -> None:
    root, source, config = _gate_package(
        tmp_path,
        tsc=f'printf "%s(1,1): error TS5023: Unknown compiler option\\n" "{tmp_path / "package/tsconfig.json"}"; exit 2',
    )

    result = _run(root, source)

    assert config.exists()
    assert result.returncode == 2


def test_run_mode_project_source_diagnostic_is_one(tmp_path: Path) -> None:
    root, selected, _ = _gate_package(
        tmp_path,
        tsc='printf "%s(2,3): error TS2322: bad\\n" "$PWD/src/included.ts"; exit 2',
    )
    _write(root / "src/included.ts", "const included: number = 'bad'\n")

    result = _run(root, selected)

    assert result.returncode == 1


def test_run_mode_referenced_source_diagnostic_outside_package_is_one(
    tmp_path: Path,
) -> None:
    referenced = _write(
        tmp_path / "shared/referenced.ts", "export const bad: number = 'bad'\n"
    )
    root, selected, _ = _gate_package(
        tmp_path,
        tsc=f'printf "%s(2,3): error TS2322: bad\\n" "{referenced}"; exit 2',
    )

    result = _run(root, selected)

    assert result.returncode == 1


def test_run_mode_typescript_source_diagnostic_allows_summary(tmp_path: Path) -> None:
    root, source, _ = _gate_package(
        tmp_path,
        tsc='printf "%s(1,1): error TS2322: bad\\nFound 1 error.\\n" "$PWD/src/input.ts"; exit 2',
    )

    assert _run(root, source).returncode == 1


def test_run_mode_mixed_source_and_config_diagnostics_are_infrastructure(
    tmp_path: Path,
) -> None:
    root, source, config = _gate_package(
        tmp_path,
        tsc='printf "%s(1,1): error TS5023: bad option\\n%s(2,3): error TS2322: bad source\\n" "$5" "$PWD/src/input.ts"; exit 2',
    )

    result = _run(root, source)

    assert config.exists()
    assert result.returncode == 2


def test_run_mode_mixed_source_and_global_error_are_infrastructure(
    tmp_path: Path,
) -> None:
    root, source, _ = _gate_package(
        tmp_path,
        tsc='printf "error TS5083: Cannot read file missing.json\\n%s(2,3): error TS2322: bad source\\n" "$PWD/src/input.ts"; exit 2',
    )

    result = _run(root, source)

    assert result.returncode == 2


def test_run_mode_redirects_incremental_build_info_outside_repo(tmp_path: Path) -> None:
    root, source, _ = _gate_package(
        tmp_path,
        tsc='while [ "$#" -gt 0 ]; do if [ "$1" = --tsBuildInfoFile ]; then shift; printf build > "$1"; found=true; fi; shift; done; ${found:-false}',
    )
    _write(root / "tsconfig.json", '{"compilerOptions":{"composite":true}}\n')
    before = _digest(root)

    result = _run(root, source)

    assert result.returncode == 0, result.stderr
    tsc_call = next(
        line
        for line in (root / "calls.log").read_text().splitlines()
        if line.startswith("tsc:")
    )
    assert tsc_call.startswith(
        "tsc:--noEmit --pretty false -p "
        f"{(root / 'tsconfig.json').resolve()} --incremental true --tsBuildInfoFile "
    )
    assert _digest(root) == before
    assert not (root / "tsconfig.tsbuildinfo").exists()


def test_run_mode_pairs_incremental_flags_for_ordinary_project(tmp_path: Path) -> None:
    root, source, _ = _gate_package(
        tmp_path,
        tsc='case "$*" in *"--incremental true --tsBuildInfoFile "*) exit 0;; *) printf "error TS5069: Option tsBuildInfoFile cannot be specified without incremental\\n"; exit 2;; esac',
    )
    before = _digest(root)

    result = _run(root, source)

    assert result.returncode == 0, result.stderr
    tsc_call = next(
        line
        for line in (root / "calls.log").read_text().splitlines()
        if line.startswith("tsc:")
    )
    assert tsc_call.startswith(
        "tsc:--noEmit --pretty false -p "
        f"{(root / 'tsconfig.json').resolve()} --incremental true --tsBuildInfoFile "
    )
    assert _digest(root) == before
    assert not (root / "tsconfig.tsbuildinfo").exists()


def test_run_mode_requires_explicit_trust_and_files(tmp_path: Path) -> None:
    root, source, _ = _gate_package(tmp_path)
    untrusted = _run(root, source, trusted=False)
    assert untrusted.returncode == 2
    assert "ESLint config executes trusted repository code" in untrusted.stderr
    assert _run(root).returncode == 2


def test_run_mode_rejects_paths_extensions_roots_and_configs(tmp_path: Path) -> None:
    root, source, _ = _gate_package(tmp_path)
    directory = root / "src"
    unsupported = _write(root / "src/input.js", "x\n")
    _, outside, _ = _gate_package(tmp_path / "other")
    symlink = root / "src/escape.ts"
    symlink.symlink_to(outside)
    nested = root / "nested"
    second = _write(nested / "other.ts", "x\n")
    _write(nested / "tsconfig.json", "{}\n")
    for files in (
        (directory,),
        (unsupported,),
        (symlink,),
        (source, outside),
        (source, second),
    ):
        assert _run(root, *files).returncode == 2


def test_run_mode_accepts_all_supported_extensions(tmp_path: Path) -> None:
    root, source, _ = _gate_package(tmp_path)
    files = [source] + [
        _write(root / f"src/input{suffix}", "x\n")
        for suffix in (".tsx", ".mts", ".cts")
    ]
    assert _run(root, *files).returncode == 0


def test_run_mode_classifies_named_infrastructure_failures(tmp_path: Path) -> None:
    cases = (
        ('printf "Failed to load plugin demo\\n" >&2; exit 2', "exit 0"),
        ('printf "Configuration file is invalid\\n" >&2; exit 2', "exit 0"),
        ("kill -TERM $$", "exit 0"),
        ("exit 0", 'printf "nonsense\\n"; exit 2'),
        ("exit 0", 'printf "error TS5083: Cannot read file tsconfig.json\\n"; exit 2'),
        ("exit 0", "kill -TERM $$"),
    )
    for index, (eslint, tsc) in enumerate(cases):
        root, source, _ = _gate_package(tmp_path / str(index), eslint=eslint, tsc=tsc)
        assert _run(root, source).returncode == 2


def test_run_mode_rejects_missing_tools_config_and_extra_flags(tmp_path: Path) -> None:
    root, source, config = _gate_package(tmp_path)
    for missing in (
        root / "node_modules/.bin/eslint",
        root / "node_modules/.bin/tsc",
        config,
    ):
        saved = missing.read_bytes()
        missing.unlink()
        assert _run(root, source).returncode == 2
        missing.parent.mkdir(parents=True, exist_ok=True)
        missing.write_bytes(saved)
        if missing.name in {"eslint", "tsc"}:
            missing.chmod(0o755)
    assert _run(root, source, extra=("--fix",)).returncode == 2
    _write(
        root / "node_modules/.bin/eslint",
        "#!/definitely/missing/interpreter\n",
        executable=True,
    )
    assert _run(root, source).returncode == 2
    assert (
        subprocess.run(
            [
                str(RESOLVER),
                "--run",
                str(root),
                "--trusted-repo",
                "--script",
                "lint",
                "--file",
                str(source),
            ],
            check=False,
        ).returncode
        == 2
    )


def _package(root: Path, body: str) -> Path:
    _write(root / "package.json", body)
    return _write(root / "src/input.ts", "fixture\n")


def test_nearest_pnpm_package() -> None:
    package_root = GATE_FIXTURES / "pnpm-monorepo/apps/web"
    before = {
        path: path.read_bytes() for path in GATE_FIXTURES.rglob("*") if path.is_file()
    }
    result = subprocess.run(
        [str(RESOLVER), str(package_root / "src/view.ts")],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        f"root: {package_root.resolve()}",
        "manager: pnpm",
        "format: pnpm run format:check",
        "lint: pnpm run lint",
        "typecheck: pnpm run type-check",
        "test: pnpm run test",
    ]
    assert {
        path: path.read_bytes() for path in GATE_FIXTURES.rglob("*") if path.is_file()
    } == before


def test_relative_path_beginning_with_dash_is_accepted(tmp_path: Path) -> None:
    package_root = tmp_path / "-project"
    _package(
        package_root,
        '{"packageManager":"npm@10","scripts":{"lint":"x","typecheck":"x","test":"x"}}',
    )

    result = subprocess.run(
        [str(RESOLVER), "-project/src/input.ts"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(f"root: {package_root.resolve()}\n")


def test_package_manager_field_wins_over_ambiguous_lockfiles(tmp_path: Path) -> None:
    target = _package(
        tmp_path,
        '{"packageManager":"bun@1.2.0","scripts":{"lint":"x","typecheck":"x","test":"x"}}',
    )
    _write(tmp_path / "package-lock.json", "{}")
    _write(tmp_path / "yarn.lock", "")

    result = _resolve(target)

    assert result.returncode == 0
    assert "manager: bun\n" in result.stdout
    assert "lint: bun run lint\n" in result.stdout


def test_lockfiles_detect_each_supported_manager(tmp_path: Path) -> None:
    lockfiles = {
        "pnpm-lock.yaml": "pnpm",
        "package-lock.json": "npm",
        "yarn.lock": "yarn",
        "bun.lock": "bun",
    }
    for index, (lockfile, manager) in enumerate(lockfiles.items()):
        root = tmp_path / str(index)
        target = _package(
            root,
            '{"scripts":{"lint":"x","typecheck":"x","test":"x"}}',
        )
        _write(root / lockfile, "")
        result = _resolve(target)
        assert result.returncode == 0, result.stderr
        assert f"manager: {manager}\n" in result.stdout


def test_nested_workspace_uses_ancestor_manager_and_local_scripts(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path / "package.json",
        '{"packageManager":"pnpm@9","scripts":{"lint":"workspace-only"}}',
    )
    package_root = tmp_path / "apps/web"
    target = _package(
        package_root,
        '{"scripts":{"local-lint":"x","local-types":"x","local-test":"x"}}',
    )
    _write(
        package_root / "src/typescript-conventions.toml",
        '[gate]\nlint_script="local-lint"\ntypecheck_script="local-types"\ntest_script="local-test"\n',
    )

    result = _resolve(target)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"root: {package_root.resolve()}",
        "manager: pnpm",
        "lint: pnpm run local-lint",
        "typecheck: pnpm run local-types",
        "test: pnpm run local-test",
    ]


def test_nested_workspace_uses_ancestor_lockfile(tmp_path: Path) -> None:
    _write(tmp_path / "pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    package_root = tmp_path / "packages/tool"
    target = _package(
        package_root,
        '{"scripts":{"lint":"x","typecheck":"x","test":"x"}}',
    )

    result = _resolve(target)

    assert result.returncode == 0, result.stderr
    assert f"root: {package_root.resolve()}\n" in result.stdout
    assert "manager: pnpm\n" in result.stdout


def test_nearest_lockfile_wins_over_ancestor_package_manager(tmp_path: Path) -> None:
    _write(tmp_path / "package.json", '{"packageManager":"yarn@4"}')
    package_root = tmp_path / "packages/independent"
    target = _package(
        package_root,
        '{"scripts":{"lint":"x","typecheck":"x","test":"x"}}',
    )
    _write(package_root / "package-lock.json", "{}")

    result = _resolve(target)

    assert result.returncode == 0, result.stderr
    assert "manager: npm\n" in result.stdout
    assert "lint: npm run lint\n" in result.stdout


def test_ambiguous_lockfiles_have_one_error_line(tmp_path: Path) -> None:
    target = _package(tmp_path, '{"scripts":{"lint":"x","typecheck":"x","test":"x"}}')
    _write(tmp_path / "package-lock.json", "{}")
    _write(tmp_path / "pnpm-lock.yaml", "")

    result = _resolve(target)

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.startswith("error:")
    assert len(result.stderr.splitlines()) == 1


def test_malformed_package_json_has_one_error_line(tmp_path: Path) -> None:
    target = _package(tmp_path, "{")

    result = _resolve(target)

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.startswith("error:")
    assert len(result.stderr.splitlines()) == 1
    assert "Traceback" not in result.stderr


def test_nearest_standalone_toml_is_root(tmp_path: Path) -> None:
    root = tmp_path / "standalone"
    target = _write(root / "src/input.ts", "fixture\n")
    _write(
        root / "typescript-conventions.toml",
        '[gate]\nmakefile="Makefile"\n',
    )
    _write(root / "Makefile", "lint:\n\ntypecheck:\n\ntest:\n\n")

    result = _resolve(target)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"root: {root.resolve()}",
        "manager: make",
        "lint: make -C . lint",
        "typecheck: make -C . typecheck",
        "test: make -C . test",
    ]


def test_markdown_alone_is_not_runnable(tmp_path: Path) -> None:
    target = _write(tmp_path / "docs/.ts-conventions.md", "prose\n")

    result = _resolve(target)

    assert result.returncode == 2
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1


def test_same_package_toml_script_gate_overrides_fallbacks(tmp_path: Path) -> None:
    target = _package(
        tmp_path,
        '{"packageManager":"yarn@4","scripts":{"chosen-lint":"x","chosen-types":"x","chosen-test":"x","lint":"wrong","typecheck":"wrong","test":"wrong"}}',
    )
    _write(
        tmp_path / "src/typescript-conventions.toml",
        '[gate]\nlint_script="chosen-lint"\ntypecheck_script="chosen-types"\ntest_script="chosen-test"\n',
    )

    result = _resolve(target)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[2:] == [
        "lint: yarn run chosen-lint",
        "typecheck: yarn run chosen-types",
        "test: yarn run chosen-test",
    ]


def test_invalid_gate_toml_has_one_error_line(tmp_path: Path) -> None:
    invalid_documents = (
        '[gate]\nlint_script=["lint"]\ntypecheck_script="types"\ntest_script="test"\n',
        'gate="not-a-table"\n',
        '[gate\nlint_script="lint"\n',
    )
    for index, document in enumerate(invalid_documents):
        root = tmp_path / str(index)
        target = _package(
            root,
            '{"packageManager":"npm@10","scripts":{"lint":"x","types":"x","test":"x"}}',
        )
        _write(root / "typescript-conventions.toml", document)

        result = _resolve(target)

        assert result.returncode == 2
        assert result.stdout == ""
        assert result.stderr.startswith("error:")
        assert len(result.stderr.splitlines()) == 1
        assert "Traceback" not in result.stderr


def test_unsafe_toml_script_identifiers_are_rejected(tmp_path: Path) -> None:
    unsafe_names = ("lint;touch-pwned", "$(touch-pwned)", "lint name")
    for index, unsafe_name in enumerate(unsafe_names):
        root = tmp_path / str(index)
        target = _package(
            root,
            '{"packageManager":"npm@10","scripts":{"types":"x","test":"x","lint;touch-pwned":"x","$(touch-pwned)":"x","lint name":"x"}}',
        )
        _write(
            root / "typescript-conventions.toml",
            f'[gate]\nlint_script="{unsafe_name}"\ntypecheck_script="types"\ntest_script="test"\n',
        )

        result = _resolve(target)

        assert result.returncode == 2
        assert result.stdout == ""
        assert result.stderr.startswith("error:")
        assert len(result.stderr.splitlines()) == 1


def test_makefile_gate_prints_conventional_targets(tmp_path: Path) -> None:
    target = _package(tmp_path, '{"scripts":{}}')
    _write(tmp_path / "typescript-conventions.toml", '[gate]\nmakefile="Makefile"\n')
    _write(
        tmp_path / "Makefile",
        "format:\n\tfalse\nlint:\n\tfalse\ntypecheck:\n\tfalse\ntest:\n\tfalse\n",
    )

    result = _resolve(target)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[2:] == [
        "format: make -C . format",
        "lint: make -C . lint",
        "typecheck: make -C . typecheck",
        "test: make -C . test",
    ]


def test_incomplete_or_mixed_makefile_gate_is_rejected(tmp_path: Path) -> None:
    for index, toml in enumerate(
        (
            '[gate]\nmakefile="Makefile"\n',
            '[gate]\nmakefile="Makefile"\nlint_script="lint"\n',
            '[gate]\nmakefile="../Makefile"\n',
        )
    ):
        root = tmp_path / str(index)
        target = _package(root, '{"packageManager":"npm@10","scripts":{}}')
        _write(root / "typescript-conventions.toml", toml)
        _write(root / "Makefile", "lint:\n\ntypecheck:\n\n")
        result = _resolve(target)
        assert result.returncode == 2
        assert result.stdout == ""
        assert len(result.stderr.splitlines()) == 1


def test_script_fallback_order_and_local_binary_fallbacks(tmp_path: Path) -> None:
    target = _package(
        tmp_path,
        '{"packageManager":"npm@10","scripts":{"format":"x","format:check":"x","fmt":"x"}}',
    )
    for binary in ("eslint", "tsc", "jest"):
        _write(
            tmp_path / f"node_modules/.bin/{binary}",
            "#!/bin/sh\nexit 99\n",
            executable=True,
        )

    result = _resolve(target)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[2:] == [
        "format: npm run format",
        "lint: ./node_modules/.bin/eslint .",
        "typecheck: ./node_modules/.bin/tsc --noEmit",
        "test: ./node_modules/.bin/jest",
        "note: no project gate found; using defaults",
    ]


def test_vitest_is_preferred_and_nonexecutable_binaries_are_ignored(
    tmp_path: Path,
) -> None:
    target = _package(
        tmp_path,
        '{"packageManager":"pnpm@9","scripts":{"lint":"x","typecheck":"x"}}',
    )
    _write(
        tmp_path / "node_modules/.bin/vitest", "#!/bin/sh\nexit 99\n", executable=True
    )
    _write(tmp_path / "node_modules/.bin/jest", "#!/bin/sh\nexit 99\n", executable=True)

    result = _resolve(target)

    assert result.returncode == 0, result.stderr
    assert "test: ./node_modules/.bin/vitest run\n" in result.stdout


def test_nonexecutable_local_binary_does_not_complete_gate(tmp_path: Path) -> None:
    target = _package(
        tmp_path,
        '{"packageManager":"npm@10","scripts":{"typecheck":"x","test":"x"}}',
    )
    _write(tmp_path / "node_modules/.bin/eslint", "#!/bin/sh\nexit 99\n")

    result = _resolve(target)

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == "error: required lint, typecheck, or test gate is missing\n"


def test_missing_required_gate_is_one_error_and_nothing_executes_or_mutates(
    tmp_path: Path,
) -> None:
    marker = tmp_path / "executed"
    target = _package(
        tmp_path,
        f'{{"packageManager":"npm@10","scripts":{{"lint":"touch {marker}","typecheck":"x"}}}}',
    )
    before = target.parent.parent.joinpath("package.json").read_bytes()

    result = _resolve(target)

    assert result.returncode == 2
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 1
    assert not marker.exists()
    assert target.parent.parent.joinpath("package.json").read_bytes() == before


def test_non_string_package_scripts_are_rejected(tmp_path: Path) -> None:
    package_documents = (
        '{"packageManager":"npm@10","scripts":{"lint":7,"typecheck":"x","test":"x"}}',
        '{"packageManager":"npm@10","scripts":{"chosen-lint":7,"chosen-types":"x","chosen-test":"x"}}',
    )
    for index, document in enumerate(package_documents):
        root = tmp_path / str(index)
        target = _package(root, document)
        if index == 1:
            _write(
                root / "typescript-conventions.toml",
                '[gate]\nlint_script="chosen-lint"\ntypecheck_script="chosen-types"\ntest_script="chosen-test"\n',
            )

        result = _resolve(target)

        assert result.returncode == 2
        assert result.stdout == ""
        assert result.stderr.startswith("error:")
        assert len(result.stderr.splitlines()) == 1
