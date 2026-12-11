"""End-to-end checks for the public installer contract."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from build_agent_hash_registry import load_registry, write_registry

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "install.sh"
PLUGINS = (
    "writing-bash",
    "writing-cpp",
    "writing-posix-shell",
    "writing-python",
    "writing-rust",
    "writing-typescript",
)


def _write_host(path: Path, host: str, log: Path, installed: tuple[str, ...]) -> None:
    if host == "claude":
        records: object = [
            {
                "id": f"{plugin}@agent-practice-writing-code-local",
                "scope": "user",
                "enabled": True,
            }
            for plugin in installed
        ]
    elif host == "codex":
        records = {
            "installed": [
                {
                    "pluginId": f"{plugin}@agent-practice-writing-code-local",
                    "name": plugin,
                    "enabled": True,
                }
                for plugin in installed
            ]
        }
    else:
        records = [{"name": plugin} for plugin in installed]
    plugin_json = json.dumps(records)
    grok_state = log.with_name("grok-installed")
    grok_install = (
        f'elif [ "$1 $2" = "plugin install" ]; then\n  touch {str(grok_state)!r}\n'
        if host == "grok"
        else ""
    )
    grok_list = (
        f'  if [ -f {str(grok_state)!r} ]; then printf "%s" {plugin_json!r}; else printf "%s" "[]"; fi\n'
        if host == "grok"
        else f'  printf "%s" {plugin_json!r}\n'
    )
    path.write_text(
        "#!/bin/sh\n"
        f"printf '%s %s\\n' {host!r} \"$*\" >> {str(log)!r}\n"
        'if [ "$1 $2 $3 $4" = "plugin marketplace list --json" ]; then\n'
        '  printf "%s" "[]"\n'
        'elif [ "$1 $2 $3" = "plugin list --json" ]; then\n'
        f"{grok_list}"
        f"{grok_install}"
        "fi\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


def _write_agent_ops(path: Path, log: Path) -> None:
    path.write_text(
        f"#!/bin/sh\nprintf 'agent-ops %s\\n' \"$*\" >> {str(log)!r}\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


def _write_grok_with_duplicates(path: Path, log: Path) -> None:
    state = log.with_name("grok-state")
    path.write_text(
        "#!/bin/sh\n"
        f"state={str(state)!r}\n"
        f"printf 'grok %s\\n' \"$*\" >> {str(log)!r}\n"
        '[ -f "$state" ] || printf "%s" duplicates > "$state"\n'
        'if [ "$1 $2 $3" = "plugin list --json" ]; then\n'
        '  case "$(cat "$state")" in\n'
        '    duplicates) printf "%s" \'[{"name":"writing-python","repo_key":"first"},{"name":"writing-python","repo_key":"second"},{"name":"unrelated","repo_key":"third"}]\' ;;\n'
        '    one) printf "%s" \'[{"name":"writing-python","repo_key":"second"},{"name":"unrelated","repo_key":"third"}]\' ;;\n'
        '    installed) printf "%s" \'[{"name":"writing-python","repo_key":"latest"},{"name":"unrelated","repo_key":"third"}]\' ;;\n'
        '    *) printf "%s" \'[{"name":"unrelated","repo_key":"third"}]\' ;;\n'
        "  esac\n"
        'elif [ "$1 $2" = "plugin uninstall" ]; then\n'
        '  case "$(cat "$state")" in\n'
        '    duplicates) printf "%s" one > "$state" ;;\n'
        '    one) printf "%s" clean > "$state" ;;\n'
        '    installed) printf "%s" clean > "$state" ;;\n'
        "  esac\n"
        'elif [ "$1 $2" = "plugin install" ]; then\n'
        '  printf "%s" installed > "$state"\n'
        "fi\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


def _write_claude_with_obsolete_marketplace(path: Path, log: Path) -> None:
    path.write_text(
        "#!/bin/sh\n"
        f"printf 'claude %s\\n' \"$*\" >> {str(log)!r}\n"
        'if [ "$1 $2 $3 $4" = "plugin marketplace list --json" ]; then\n'
        '  printf "%s" \'[{"name":"agent-practice-writing-code-local","path":"/obsolete/checkout"}]\'\n'
        'elif [ "$1 $2 $3" = "plugin list --json" ]; then\n'
        '  printf "%s" \'[{"id":"writing-python@agent-practice-writing-code-local","scope":"user","enabled":true},{"id":"writing-rust@agent-practice-writing-code-local","scope":"user","enabled":true}]\'\n'
        "fi\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


def _link_system_tools(bin_dir: Path) -> None:
    for tool in (
        "basename",
        "bash",
        "cat",
        "chmod",
        "cmp",
        "cp",
        "dirname",
        "git",
        "mkdir",
        "mv",
        "rm",
        "sed",
        "sh",
        "touch",
    ):
        source = shutil.which(tool, path="/usr/bin:/bin")
        assert source is not None
        (bin_dir / tool).symlink_to(source)
    (bin_dir / "python3").symlink_to(Path(sys.executable).resolve())


def _environment(
    tmp_path: Path, hosts: tuple[str, ...], installed: tuple[str, ...] = ()
) -> tuple[dict[str, str], Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    for host in hosts:
        _write_host(bin_dir / host, host, log, installed)
    _write_agent_ops(bin_dir / "agent-ops", log)
    _link_system_tools(bin_dir)
    return (
        {
            "HOME": str(tmp_path / "home"),
            "XDG_DATA_HOME": str(tmp_path / "data"),
            "PATH": str(bin_dir),
        },
        log,
    )


def _run(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(INSTALL), *args],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_invalid_host_and_language_lists_fail_with_usage_status(tmp_path: Path) -> None:
    environment, _ = _environment(tmp_path, ())

    host_result = _run(environment, "--host", "claude,nope")
    lang_result = _run(environment, "--lang", "python,none")

    assert host_result.returncode == 2
    assert lang_result.returncode == 2
    assert not (tmp_path / "data").exists()


def test_qml_fails_before_host_or_staging_mutation(tmp_path: Path) -> None:
    environment, log = _environment(tmp_path, ("claude",))

    result = _run(environment, "--host", "claude", "--lang", "qml")

    assert result.returncode == 1
    assert "does not ship a writing-qml plugin" in result.stderr
    assert not (tmp_path / "data").exists()
    assert not log.exists()


def test_explicit_missing_host_fails_before_staging(tmp_path: Path) -> None:
    environment, _ = _environment(tmp_path, ("claude",))

    result = _run(environment, "--host", "all")

    assert result.returncode == 1
    assert "Required host CLI missing: codex" in result.stderr
    assert not (tmp_path / "data").exists()


def test_dry_run_does_not_create_staging_or_call_a_host(tmp_path: Path) -> None:
    environment, log = _environment(tmp_path, ("claude",))

    result = _run(environment, "--host", "claude", "--lang", "python", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "claude plugin install writing-python" in result.stdout
    assert not (tmp_path / "data").exists()
    assert not log.exists()


def test_none_builds_artifacts_without_host_registration(tmp_path: Path) -> None:
    environment, log = _environment(tmp_path, ())

    result = _run(environment, "--host", "none")

    assert result.returncode == 0, result.stderr
    stage = tmp_path / "data/agent-practices/agent-practice-writing-code"
    for host in ("claude", "codex", "agy"):
        assert (stage / f"{host}-local").is_symlink()
    assert not log.exists()


def test_selected_language_builds_and_registers_each_host(tmp_path: Path) -> None:
    environment, log = _environment(
        tmp_path,
        ("claude", "codex", "grok", "agy"),
        ("writing-python",),
    )

    result = _run(
        environment,
        "--host",
        "claude,codex,grok,agy",
        "--lang",
        "python",
    )

    assert result.returncode == 0, result.stderr
    stage = tmp_path / "data/agent-practices/agent-practice-writing-code"
    for host in ("claude", "codex", "agy"):
        link = stage / f"{host}-local"
        assert link.is_symlink()
        assert (link / ".agent-practice-writing-code-marketplace-build").is_file()
    calls = log.read_text(encoding="utf-8")
    for host in ("claude", "codex", "grok", "agy"):
        assert f"{host} plugin" in calls
    assert "writing-python" in calls
    assert "writing-posix-shell@agent-practice-writing-code-local" not in calls
    assert "writing-rust@agent-practice-writing-code-local" not in calls


def test_posix_shell_is_selectable(tmp_path: Path) -> None:
    environment, log = _environment(tmp_path, ("claude",), ("writing-posix-shell",))

    result = _run(environment, "--host", "claude", "--lang", "posix-shell")

    assert result.returncode == 0, result.stderr
    assert "writing-posix-shell@agent-practice-writing-code-local" in log.read_text(
        encoding="utf-8"
    )


def test_grok_removes_duplicate_repo_keys_before_each_reinstall(tmp_path: Path) -> None:
    environment, log = _environment(tmp_path, ("grok",))
    _write_grok_with_duplicates(tmp_path / "bin/grok", log)

    first = _run(environment, "--host", "grok", "--lang", "python")
    second = _run(environment, "--host", "grok", "--lang", "python")

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    calls = log.read_text(encoding="utf-8")
    assert calls.count("grok plugin uninstall first --confirm") == 1
    assert calls.count("grok plugin uninstall second --confirm") == 1
    assert calls.count("grok plugin uninstall latest --confirm") == 1
    assert calls.count("grok plugin install") == 2
    assert "uninstall third" not in calls


def test_obsolete_marketplace_path_is_replaced_and_existing_plugins_remain(
    tmp_path: Path,
) -> None:
    environment, log = _environment(tmp_path, ("claude",))
    _write_claude_with_obsolete_marketplace(tmp_path / "bin/claude", log)

    result = _run(environment, "--host", "claude", "--lang", "python")

    assert result.returncode == 0, result.stderr
    calls = log.read_text(encoding="utf-8")
    assert "claude plugin marketplace remove agent-practice-writing-code-local" in calls
    assert "claude plugin marketplace add" in calls
    assert "writing-python@agent-practice-writing-code-local" in calls
    assert "writing-rust@agent-practice-writing-code-local" in calls


def test_uninstall_removes_managed_grok_hook_and_is_idempotent(tmp_path: Path) -> None:
    environment, _ = _environment(tmp_path, ("grok",))
    hook = tmp_path / "home/.grok/hooks/writing-python-gate.json"
    hook.parent.mkdir(parents=True)
    hook.write_text("managed\n", encoding="utf-8")

    first = _run(environment, "--host", "grok", "--lang", "python", "--uninstall")
    second = _run(environment, "--host", "grok", "--lang", "python", "--uninstall")

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert not hook.exists()


def test_uninstall_removes_unchanged_codex_agents_and_keeps_edited_agents(
    tmp_path: Path,
) -> None:
    environment, _ = _environment(tmp_path, ("codex",), ("writing-python",))
    installed = _run(environment, "--host", "codex", "--lang", "python")
    assert installed.returncode == 0, installed.stderr
    agents = tmp_path / "home/.codex/agents"
    kept = agents / "python-implementer.toml"
    kept.write_text("local edit\n", encoding="utf-8")

    first = _run(environment, "--host", "codex", "--lang", "python", "--uninstall")
    second = _run(environment, "--host", "codex", "--lang", "python", "--uninstall")

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert kept.read_text(encoding="utf-8") == "local edit\n"
    assert not (agents / "python-reviewer.toml").exists()


def test_uninstall_does_not_need_a_staged_marketplace(tmp_path: Path) -> None:
    environment, log = _environment(
        tmp_path, ("claude", "codex", "grok", "agy"), ("writing-python",)
    )

    result = _run(
        environment,
        "--host",
        "claude,codex,grok,agy",
        "--lang",
        "python",
        "--uninstall",
    )

    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "data").exists()
    calls = log.read_text(encoding="utf-8")
    assert "writing-python@agent-practice-writing-code-local" in calls
    assert "agy plugin uninstall writing-python" in calls


def test_reinstall_preserves_a_locally_edited_codex_agent(tmp_path: Path) -> None:
    environment, _ = _environment(tmp_path, ("codex",), ("writing-python",))
    first = _run(environment, "--host", "codex", "--lang", "python")
    assert first.returncode == 0, first.stderr
    agent = tmp_path / "home/.codex/agents/python-implementer.toml"
    agent.write_text("locally edited\n", encoding="utf-8")

    second = _run(environment, "--host", "codex", "--lang", "python")

    assert second.returncode == 1
    assert "may hold your own edits" in second.stderr
    assert agent.read_text(encoding="utf-8") == "locally edited\n"


@pytest.mark.parametrize("host", ["claude", "codex", "grok", "agy"])
def test_auto_selects_only_detected_host(tmp_path: Path, host: str) -> None:
    environment, log = _environment(tmp_path, (host,), ("writing-bash",))

    result = _run(environment, "--lang", "bash")

    assert result.returncode == 0, result.stderr
    calls = log.read_text(encoding="utf-8")
    assert f"{host} plugin" in calls
    for other in {"claude", "codex", "grok", "agy"}.difference({host}):
        assert f"{other} plugin" not in calls


def test_uninstall_after_losing_stage_recognizes_historical_agents(
    tmp_path: Path,
) -> None:
    environment, _ = _environment(tmp_path, ("codex",))
    checkout = tmp_path / "copy"
    for folder in ("release", "scripts", "marketplace/plugins/writing-python"):
        shutil.copytree(
            ROOT / folder,
            checkout / folder,
            ignore=shutil.ignore_patterns("tests", "__pycache__"),
        )
    shutil.copy2(INSTALL, checkout / "install.sh")
    (checkout / "components.toml").write_text(
        '[[plugin]]\nname = "writing-python"\ntest = ["true"]\n'
    )
    old = b"# previously shipped agent\n"
    registry_path = checkout / "release/agent-hashes.json"
    registry = load_registry(registry_path)
    key = "marketplace/plugins/writing-python/agents/python-reviewer.toml"
    registry["agents"][key] = sorted(
        [*registry["agents"][key], hashlib.sha256(old).hexdigest()]
    )
    write_registry(registry, registry_path)
    agent = tmp_path / "home/.codex/agents/python-reviewer.toml"
    agent.parent.mkdir(parents=True)
    agent.write_bytes(old)
    subprocess.run(
        [
            str(checkout / "install.sh"),
            "--host",
            "codex",
            "--lang",
            "python",
            "--uninstall",
        ],
        env=environment,
        check=True,
    )
    assert not agent.exists()
