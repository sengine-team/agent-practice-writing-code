from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tomllib
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR

# The five plain metacharacter fragments plus one complete command
# substitution payload. Every fragment is checked structurally (shlex.split)
# and, since shlex is only a Python approximation of shell word splitting,
# by actually running the installed command through bash -c.
_SHELL_METACHARACTER_FRAGMENTS = [
    'has "double" quotes and a space',
    "has 'single' quotes",
    "has a $DOLLAR token",
    "has a $(touch INJECTED) substitution",
    "has a `touch INJECTED` backtick",
    "has a \\ backslash",
]

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_GIT_TEMPLATE: Path | None = None


@pytest.fixture(scope="module", autouse=True)
def _git_template_fixture(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    global _GIT_TEMPLATE
    template = tmp_path_factory.mktemp("git-template")
    subprocess.run(["git", "init", "-q", "--template="], cwd=template, check=True)
    _GIT_TEMPLATE = template / ".git"
    try:
        yield
    finally:
        _GIT_TEMPLATE = None


def _init_git(repo: Path) -> None:
    if _GIT_TEMPLATE is not None:
        shutil.copytree(_GIT_TEMPLATE, repo / ".git")
    else:
        subprocess.run(["git", "init", "-q", "--template="], cwd=repo, check=True)


@pytest.fixture(scope="module")
def grok_metachar_installed(
    tmp_path_factory: pytest.TempPathFactory,
) -> dict[str, tuple[Path, dict[str, str]]]:
    base = tmp_path_factory.mktemp("grok-metachar")
    installer = PLUGIN_DIR / "hooks/grok/install_grok_hooks.sh"
    installed: dict[str, tuple[Path, dict[str, str]]] = {}
    for index, fragment in enumerate(_SHELL_METACHARACTER_FRAGMENTS):
        case_dir = base / f"case-{index}"
        plugin_root = case_dir / fragment
        plugin_root.mkdir(parents=True)
        hooks_dir = case_dir / "grokhome" / "hooks"
        hooks_dir.mkdir(parents=True)
        result = subprocess.run(
            [
                "bash",
                str(installer),
                "--plugin-root",
                str(plugin_root),
                "--hooks-dir",
                str(hooks_dir),
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        written = json.loads(
            (hooks_dir / "writing-typescript-gate.json").read_text(encoding="utf-8")
        )
        installed[fragment] = (
            plugin_root,
            {
                section: written["hooks"][section][0]["hooks"][0]["command"]
                for section in ("PostToolUse", "Stop")
            },
        )
    return installed


@pytest.fixture(scope="module")
def codex_metachar_installed(
    tmp_path_factory: pytest.TempPathFactory,
) -> dict[str, tuple[Path, dict[str, str]]]:
    base = tmp_path_factory.mktemp("codex-metachar")
    codex = PLUGIN_DIR / "hooks/codex/install_codex_hooks.sh"
    installed: dict[str, tuple[Path, dict[str, str]]] = {}
    for index, fragment in enumerate(_SHELL_METACHARACTER_FRAGMENTS):
        case_dir = base / f"case-{index}"
        plugin_root = case_dir / fragment
        plugin_root.mkdir(parents=True)
        config = case_dir / "config.toml"
        result = subprocess.run(
            [
                "bash",
                str(codex),
                "--plugin-root",
                str(plugin_root),
                "--config",
                str(config),
                "--rollback",
            ],
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        data = tomllib.loads(config.read_text(encoding="utf-8"))
        installed[fragment] = (
            plugin_root,
            {
                hook_name: data["hooks"][hook_name][0]["hooks"][0]["command"]
                for hook_name in ("PostToolUse", "Stop")
            },
        )
    return installed


def _fake_post(tmp_path: Path) -> tuple[Path, Path]:
    capture = tmp_path / "captured.json"
    script = tmp_path / "post.sh"
    script.write_text(
        f'#!/bin/sh\ncat > {capture}\nprintf \'%s\\n\' \'{{"hookSpecificOutput":{{"additionalContext":"TS_ADVISORY"}}}}\'\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script, capture


def test_codex_adapter_extracts_typescript_patch_and_translates_output(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    source = repo / "src/file.ts"
    source.write_text("export {};\n", encoding="utf-8")
    post, capture = _fake_post(tmp_path)
    event = {
        "session_id": "session",
        "tool_input": {"patch": "*** Update File: src/file.ts\n@@\n"},
    }
    result = subprocess.run(
        ["bash", str(PLUGIN_DIR / "hooks/common/codex_post_edit.sh")],
        input=json.dumps(event),
        cwd=repo,
        env=os.environ | {"WRITING_TYPESCRIPT_POST_BODY": str(post)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert result.stdout.strip() == '{"systemMessage": "TS_ADVISORY"}'
    captured = capture.read_text(encoding="utf-8")
    assert f'"file_path": "{source}"' in captured


def test_codex_deleted_file_records_nested_package_anchor(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    package = repo / "packages/child"
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude/writing-typescript-gate.local").touch()
    (repo / "package.json").write_text("{}\n", encoding="utf-8")
    (repo / "Makefile").write_text(
        "typecheck:\n\t@echo ROOT_ERROR\n\t@exit 1\n", encoding="utf-8"
    )
    package.mkdir(parents=True)
    (package / "package.json").write_text("{}\n", encoding="utf-8")
    (package / "Makefile").write_text(
        "typecheck:\n\t@echo CHILD_ERROR\n\t@exit 1\n", encoding="utf-8"
    )
    _init_git(repo)
    resolver_log = tmp_path / "resolver.log"
    resolver = tmp_path / "resolver.sh"
    resolver.write_text(
        "#!/bin/sh\n"
        f"printf '%s' \"$1\" > {resolver_log}\n"
        f'case "$1" in {package}|{package}/*) root={package} ;; *) root={repo} ;; esac\n'
        "printf 'root: %s\\nmanager: make\\nlint: make -C . lint\\ntypecheck: make -C . typecheck\\ntest: make -C . test\\n' \"$root\"\n",
        encoding="utf-8",
    )
    resolver.chmod(0o755)
    deleted = package / "removed.ts"
    event = {
        "session_id": "session",
        "tool_input": {"patch": f"*** Delete File: {deleted}\n"},
    }
    env = os.environ | {
        "WRITING_TYPESCRIPT_GATE_RESOLVER": str(resolver),
        "WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(tmp_path / "state"),
    }
    recorded = subprocess.run(
        ["bash", str(PLUGIN_DIR / "hooks/common/codex_post_edit.sh")],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
    )
    stopped = subprocess.run(
        ["bash", str(PLUGIN_DIR / "hooks/common/coarse_typecheck.sh")],
        input=json.dumps(event),
        cwd=repo,
        env=env | {"WRITING_TYPESCRIPT_HOOK_HOST": "codex"},
        capture_output=True,
        text=True,
    )
    assert recorded.returncode == 0
    assert stopped.returncode == 0
    assert "CHILD_ERROR" in stopped.stdout
    assert "ROOT_ERROR" not in stopped.stdout
    assert resolver_log.read_text(encoding="utf-8") == str(package)


def test_codex_deleted_file_outside_project_does_not_record(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_git(repo)
    outside = tmp_path / "outside/removed.ts"
    outside.parent.mkdir()
    event = {
        "session_id": "session",
        "tool_input": {"patch": f"*** Delete File: {outside}\n"},
    }
    state = tmp_path / "state"
    env = os.environ | {"WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(state)}
    subprocess.run(
        ["bash", str(PLUGIN_DIR / "hooks/common/codex_post_edit.sh")],
        input=json.dumps(event),
        cwd=repo,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    consumed = subprocess.run(
        [
            "python3",
            str(PLUGIN_DIR / "hooks/common/ts_touch_ledger.py"),
            "consume",
            str(repo),
        ],
        input=json.dumps(event),
        env=env | {"WRITING_TYPESCRIPT_HOOK_HOST": "codex"},
        capture_output=True,
        text=True,
    )
    assert consumed.returncode != 0


def test_codex_deletion_inside_nested_git_repo_does_not_record(tmp_path: Path) -> None:
    outer = tmp_path / "outer"
    nested = outer / "nested"
    nested.mkdir(parents=True)
    _init_git(outer)
    _init_git(nested)
    deleted = nested / "removed.ts"
    event = {
        "session_id": "session",
        "tool_input": {"patch": f"*** Delete File: {deleted}\n"},
    }
    state = tmp_path / "state"
    env = os.environ | {"WRITING_TYPESCRIPT_TOUCH_STATE_DIR": str(state)}
    subprocess.run(
        ["bash", str(PLUGIN_DIR / "hooks/common/codex_post_edit.sh")],
        input=json.dumps(event),
        cwd=outer,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    for repo in (outer, nested):
        consumed = subprocess.run(
            [
                "python3",
                str(PLUGIN_DIR / "hooks/common/ts_touch_ledger.py"),
                "consume",
                str(repo),
            ],
            input=json.dumps(event),
            env=env | {"WRITING_TYPESCRIPT_HOOK_HOST": "codex"},
            capture_output=True,
            text=True,
        )
        assert consumed.returncode != 0


def test_grok_adapter_accepts_camelcase_typescript_path(tmp_path: Path) -> None:
    source = tmp_path / "component.tsx"
    source.write_text("export {};\n", encoding="utf-8")
    post, capture = _fake_post(tmp_path)
    event = {"sessionId": "session", "toolInput": {"filePath": str(source)}}
    result = subprocess.run(
        ["bash", str(PLUGIN_DIR / "hooks/common/grok_post_edit.sh")],
        input=json.dumps(event),
        cwd=tmp_path,
        env=os.environ | {"WRITING_TYPESCRIPT_POST_BODY": str(post)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "TS_ADVISORY" in result.stdout
    captured = capture.read_text(encoding="utf-8")
    assert f'"file_path": "{source}"' in captured
    assert '"sessionId": "session"' in captured


def test_stop_adapters_translate_or_preserve_advisory_output(tmp_path: Path) -> None:
    coarse = tmp_path / "coarse.sh"
    coarse.write_text(
        "#!/bin/sh\n"
        "cat >/dev/null\n"
        'printf \'%s\\n\' \'{"hookSpecificOutput":{"additionalContext":"TYPE_ERROR"}}\'\n',
        encoding="utf-8",
    )
    coarse.chmod(0o755)
    event = json.dumps({"session_id": "session", "sessionId": "session"})
    env = os.environ | {"WRITING_TYPESCRIPT_COARSE_BODY": str(coarse)}
    codex = subprocess.run(
        ["bash", str(PLUGIN_DIR / "hooks/common/codex_coarse_typecheck.sh")],
        input=event,
        env=env,
        capture_output=True,
        text=True,
    )
    grok = subprocess.run(
        ["bash", str(PLUGIN_DIR / "hooks/common/grok_coarse_typecheck.sh")],
        input=event,
        env=env,
        capture_output=True,
        text=True,
    )
    assert codex.stdout.strip() == '{"systemMessage": "TYPE_ERROR"}'
    assert "TYPE_ERROR" in grok.stdout


def test_adapters_fail_open_when_child_hook_fails(tmp_path: Path) -> None:
    source = tmp_path / "file.ts"
    source.write_text("export {};\n", encoding="utf-8")
    failing = tmp_path / "failing.sh"
    failing.write_text("#!/bin/sh\nexit 9\n", encoding="utf-8")
    failing.chmod(0o755)
    cases = (
        ("codex_post_edit.sh", "WRITING_TYPESCRIPT_POST_BODY"),
        ("grok_post_edit.sh", "WRITING_TYPESCRIPT_POST_BODY"),
        ("codex_coarse_typecheck.sh", "WRITING_TYPESCRIPT_COARSE_BODY"),
        ("grok_coarse_typecheck.sh", "WRITING_TYPESCRIPT_COARSE_BODY"),
    )
    for script, variable in cases:
        result = subprocess.run(
            ["bash", str(PLUGIN_DIR / "hooks/common" / script)],
            input=json.dumps(
                {
                    "session_id": "session",
                    "sessionId": "session",
                    "tool_input": {"file_path": str(source)},
                    "toolInput": {"filePath": str(source)},
                }
            ),
            env=os.environ | {variable: str(failing)},
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0
        assert result.stdout == ""


def test_grok_installer_adds_and_removes_only_its_hook(tmp_path: Path) -> None:
    hooks_dir = tmp_path / "hooks"
    unrelated = hooks_dir / "unrelated.json"
    hooks_dir.mkdir()
    unrelated.write_text("{}\n", encoding="utf-8")
    installer = PLUGIN_DIR / "hooks/grok/install_grok_hooks.sh"
    installed = subprocess.run(
        [
            "bash",
            str(installer),
            "--plugin-root",
            str(PLUGIN_DIR),
            "--hooks-dir",
            str(hooks_dir),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    target = hooks_dir / "writing-typescript-gate.json"
    assert "installed" in installed.stdout
    assert str(PLUGIN_DIR) in target.read_text(encoding="utf-8")
    subprocess.run(
        ["bash", str(installer), "--hooks-dir", str(hooks_dir), "--uninstall"],
        check=True,
        capture_output=True,
    )
    assert not target.exists()
    assert unrelated.exists()


def test_codex_installer_rollback_and_removal_preserve_unrelated_config(
    tmp_path: Path,
) -> None:
    """--rollback installs the legacy config block; normal mode and
    --uninstall remove it, matching writing-python and writing-rust."""
    config = tmp_path / "config.toml"
    config.write_text('model = "keep"\n', encoding="utf-8")
    installer = PLUGIN_DIR / "hooks/codex/install_codex_hooks.sh"
    subprocess.run(
        [
            "bash",
            str(installer),
            "--plugin-root",
            str(PLUGIN_DIR),
            "--config",
            str(config),
            "--rollback",
        ],
        check=True,
        capture_output=True,
    )
    assert "writing-typescript gate begin" in config.read_text(encoding="utf-8")
    subprocess.run(
        ["bash", str(installer), "--config", str(config), "--uninstall"],
        check=True,
        capture_output=True,
    )
    assert config.read_text(encoding="utf-8").strip() == 'model = "keep"'


def test_codex_installer_default_mode_removes_only_rollback_installs(
    tmp_path: Path,
) -> None:
    """Plain invocation is a config-block-removing no-op when none is
    present, and only --rollback installs it -- the inverse of the old
    (defective) behavior where plain invocation installed the config route
    alongside the always-live plugin-native manifest route."""
    config = tmp_path / "config.toml"
    installer = PLUGIN_DIR / "hooks/codex/install_codex_hooks.sh"

    absent = subprocess.run(
        ["bash", str(installer), "--config", str(config)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert not config.exists()
    assert "no legacy writing-typescript" in absent.stdout

    rollback = subprocess.run(
        [
            "bash",
            str(installer),
            "--plugin-root",
            str(PLUGIN_DIR),
            "--config",
            str(config),
            "--rollback",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "restored legacy" in rollback.stdout
    assert "writing-typescript gate begin" in config.read_text(encoding="utf-8")

    removed = subprocess.run(
        ["bash", str(installer), "--config", str(config)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "migrated legacy" in removed.stdout
    assert "writing-typescript gate begin" not in config.read_text(encoding="utf-8")


@pytest.mark.parametrize("fragment", _SHELL_METACHARACTER_FRAGMENTS)
def test_grok_installer_command_is_shell_safe_for_metacharacter_roots(
    grok_metachar_installed: dict[str, tuple[Path, dict[str, str]]],
    fragment: str,
) -> None:
    """The installed command must survive any plugin root a filesystem
    permits: shlex-splitting it must yield exactly ["bash", <script path>],
    for both the PostToolUse and Stop entries.
    """
    plugin_root, commands = grok_metachar_installed[fragment]
    for section, script in (
        ("PostToolUse", "grok_post_edit.sh"),
        ("Stop", "grok_coarse_typecheck.sh"),
    ):
        assert shlex.split(commands[section]) == [
            "bash",
            f"{plugin_root}/hooks/common/{script}",
        ]


@pytest.mark.parametrize("fragment", _SHELL_METACHARACTER_FRAGMENTS)
def test_grok_installer_command_does_not_execute_shell_metacharacters_in_plugin_root(
    tmp_path: Path,
    grok_metachar_installed: dict[str, tuple[Path, dict[str, str]]],
    fragment: str,
) -> None:
    """A plugin root is attacker-influenced (e.g. a user's home directory
    name). It must never be able to run a shell command via the installed
    gate's PostToolUse or Stop entries. shlex.split (the sibling test above)
    is only a Python approximation of shell word splitting; running the
    installed command through bash -c is what actually proves safety.
    """
    marker = tmp_path / "INJECTED"
    _, commands = grok_metachar_installed[fragment]
    for section, command in commands.items():
        subprocess.run(
            ["bash", "-c", command], capture_output=True, text=True, cwd=tmp_path
        )
        assert not marker.exists(), f"{section} command executed injected shell code"


def test_grok_installer_leaves_non_command_fields_unquoted(tmp_path: Path) -> None:
    """Only a string reached under a "command" key is shell-quoted.

    A future gate template that adds __PLUGIN_ROOT__ to some other field
    (a "cwd", a "description") must keep getting the raw path, not a
    shlex-quoted one -- quoting a field nothing shell-parses would corrupt
    it instead of protecting it. This pins that half of the contract; the
    tests above pin the "command" half.
    """
    fixture_root = tmp_path / "fixture-plugin"
    grok_dir = fixture_root / "hooks" / "grok"
    grok_dir.mkdir(parents=True)
    installer = PLUGIN_DIR / "hooks/grok/install_grok_hooks.sh"
    shutil.copy(installer, grok_dir / "install_grok_hooks.sh")
    (grok_dir / "writing-typescript-gate.json").write_text(
        json.dumps(
            {
                "command": "bash __PLUGIN_ROOT__/hooks/common/grok_post_edit.sh",
                "nested": ["__PLUGIN_ROOT__", {"root": "__PLUGIN_ROOT__"}],
            }
        ),
        encoding="utf-8",
    )
    plugin_root = tmp_path / 'plugin "quoted" root'
    plugin_root.mkdir()
    hooks_dir = tmp_path / "grokhome" / "hooks"
    hooks_dir.mkdir(parents=True)
    target = hooks_dir / "writing-typescript-gate.json"

    result = subprocess.run(
        [
            "bash",
            str(grok_dir / "install_grok_hooks.sh"),
            "--plugin-root",
            str(plugin_root),
            "--hooks-dir",
            str(hooks_dir),
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    written = json.loads(target.read_text(encoding="utf-8"))
    assert written["command"] == (
        f"bash {shlex.quote(str(plugin_root))}/hooks/common/grok_post_edit.sh"
    )
    assert written["nested"] == [str(plugin_root), {"root": str(plugin_root)}]


def test_installers_escape_unusual_plugin_root(tmp_path: Path) -> None:
    unusual_root = tmp_path / 'plugin "quoted"\nline-🧪'
    unusual_root.mkdir()
    hooks_dir = tmp_path / "hooks"
    grok = PLUGIN_DIR / "hooks/grok/install_grok_hooks.sh"
    subprocess.run(
        [
            "bash",
            str(grok),
            "--plugin-root",
            str(unusual_root),
            "--hooks-dir",
            str(hooks_dir),
        ],
        check=True,
        capture_output=True,
    )
    grok_target = hooks_dir / "writing-typescript-gate.json"
    grok_text = grok_target.read_text(encoding="utf-8")
    json.loads(grok_text)
    escaped_root = json.dumps(str(unusual_root))[1:-1]
    assert escaped_root in grok_text

    config = tmp_path / "config.toml"
    codex = PLUGIN_DIR / "hooks/codex/install_codex_hooks.sh"
    subprocess.run(
        [
            "bash",
            str(codex),
            "--plugin-root",
            str(unusual_root),
            "--config",
            str(config),
            "--rollback",
        ],
        check=True,
        capture_output=True,
    )
    tomllib.loads(config.read_text(encoding="utf-8"))


@pytest.mark.parametrize("fragment", _SHELL_METACHARACTER_FRAGMENTS)
def test_codex_installer_command_is_shell_safe_for_metacharacter_roots(
    codex_metachar_installed: dict[str, tuple[Path, dict[str, str]]],
    fragment: str,
) -> None:
    """The legacy config block's command must survive any plugin root a
    filesystem permits: shlex-splitting it must yield exactly
    ["bash", <script path>], for both the PostToolUse and Stop entries.
    """
    plugin_root, commands = codex_metachar_installed[fragment]
    for hook_name, script in (
        ("PostToolUse", "codex_post_edit.sh"),
        ("Stop", "codex_coarse_typecheck.sh"),
    ):
        assert shlex.split(commands[hook_name]) == [
            "bash",
            f"{plugin_root}/hooks/common/{script}",
        ]


@pytest.mark.parametrize("fragment", _SHELL_METACHARACTER_FRAGMENTS)
def test_codex_installer_command_does_not_execute_shell_metacharacters_in_plugin_root(
    tmp_path: Path,
    codex_metachar_installed: dict[str, tuple[Path, dict[str, str]]],
    fragment: str,
) -> None:
    """A plugin root is attacker-influenced. The legacy config block's
    command must never be able to run a shell command via the installed
    PostToolUse or Stop entries. shlex.split (the sibling test above) is
    only a Python approximation of shell word splitting; running the
    installed command through bash -c is what actually proves safety.
    """
    marker = tmp_path / "INJECTED"
    _, commands = codex_metachar_installed[fragment]
    for hook_name, command in commands.items():
        subprocess.run(
            ["bash", "-c", command], capture_output=True, text=True, cwd=tmp_path
        )
        assert not marker.exists(), f"{hook_name} command executed injected shell code"
