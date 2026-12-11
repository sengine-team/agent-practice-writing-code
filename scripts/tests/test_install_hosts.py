"""Host registration, uninstall and error-path checks for install.sh."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from typing import TYPE_CHECKING

from install_test_helpers import INSTALL, ROOT, make_environment, run_install

from build_agent_hash_registry import load_registry, write_registry

if TYPE_CHECKING:
    from pathlib import Path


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


def test_selected_language_builds_and_registers_each_host(tmp_path: Path) -> None:
    environment, log = make_environment(
        tmp_path,
        ("claude", "codex", "grok", "agy"),
        ("writing-python",),
    )

    result = run_install(
        environment, "--host", "claude,codex,grok,agy", "--lang", "python"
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
    environment, log = make_environment(tmp_path, ("claude",), ("writing-posix-shell",))

    result = run_install(environment, "--host", "claude", "--lang", "posix-shell")

    assert result.returncode == 0, result.stderr
    assert "writing-posix-shell@agent-practice-writing-code-local" in log.read_text(
        encoding="utf-8"
    )


def test_grok_removes_duplicate_repo_keys_before_each_reinstall(tmp_path: Path) -> None:
    environment, log = make_environment(tmp_path, ("grok",))
    _write_grok_with_duplicates(tmp_path / "bin/grok", log)

    first = run_install(environment, "--host", "grok", "--lang", "python")
    second = run_install(environment, "--host", "grok", "--lang", "python")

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
    environment, log = make_environment(tmp_path, ("claude",))
    _write_claude_with_obsolete_marketplace(tmp_path / "bin/claude", log)

    result = run_install(environment, "--host", "claude", "--lang", "python")

    assert result.returncode == 0, result.stderr
    calls = log.read_text(encoding="utf-8")
    assert "claude plugin marketplace remove agent-practice-writing-code-local" in calls
    assert "claude plugin marketplace add" in calls
    assert "writing-python@agent-practice-writing-code-local" in calls
    assert "writing-rust@agent-practice-writing-code-local" in calls


def test_uninstall_removes_managed_grok_hook_and_is_idempotent(tmp_path: Path) -> None:
    environment, _ = make_environment(tmp_path, ("grok",))
    hook = tmp_path / "home/.grok/hooks/writing-python-gate.json"
    hook.parent.mkdir(parents=True)
    hook.write_text("managed\n", encoding="utf-8")

    first = run_install(
        environment, "--host", "grok", "--lang", "python", "--uninstall"
    )
    second = run_install(
        environment, "--host", "grok", "--lang", "python", "--uninstall"
    )

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert not hook.exists()


def test_uninstall_removes_unchanged_codex_agents_and_keeps_edited_agents(
    tmp_path: Path,
) -> None:
    environment, _ = make_environment(tmp_path, ("codex",), ("writing-python",))
    installed = run_install(environment, "--host", "codex", "--lang", "python")
    assert installed.returncode == 0, installed.stderr
    agents = tmp_path / "home/.codex/agents"
    kept = agents / "python-implementer.toml"
    kept.write_text("local edit\n", encoding="utf-8")

    first = run_install(
        environment, "--host", "codex", "--lang", "python", "--uninstall"
    )
    second = run_install(
        environment, "--host", "codex", "--lang", "python", "--uninstall"
    )

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert kept.read_text(encoding="utf-8") == "local edit\n"
    assert not (agents / "python-reviewer.toml").exists()


def test_uninstall_does_not_need_a_staged_marketplace(tmp_path: Path) -> None:
    environment, log = make_environment(
        tmp_path, ("claude", "codex", "grok", "agy"), ("writing-python",)
    )

    result = run_install(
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
    environment, _ = make_environment(tmp_path, ("codex",), ("writing-python",))
    first = run_install(environment, "--host", "codex", "--lang", "python")
    assert first.returncode == 0, first.stderr
    agent = tmp_path / "home/.codex/agents/python-implementer.toml"
    agent.write_text("locally edited\n", encoding="utf-8")

    second = run_install(environment, "--host", "codex", "--lang", "python")

    assert second.returncode == 1
    assert "may hold your own edits" in second.stderr
    assert agent.read_text(encoding="utf-8") == "locally edited\n"


def test_uninstall_after_losing_stage_recognizes_historical_agents(
    tmp_path: Path,
) -> None:
    environment, _ = make_environment(tmp_path, ("codex",))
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


def test_codex_marketplace_add_failure_stops_before_plugin_add(tmp_path: Path) -> None:
    environment, log = make_environment(tmp_path, ("codex",))
    (tmp_path / "bin/codex").write_text(
        "#!/bin/sh\n"
        f"printf 'codex %s\\n' \"$*\" >> {str(log)!r}\n"
        'if [ "$1 $2 $3" = "plugin list --json" ]; then printf "[]"; exit 0; fi\n'
        'if [ "$1 $2 $3 $4" = "plugin marketplace list --json" ]; then printf "[]"; exit 0; fi\n'
        'if [ "$1 $2 $3" = "plugin marketplace add" ]; then echo "boom" >&2; exit 1; fi\n',
        encoding="utf-8",
    )
    (tmp_path / "bin/codex").chmod(0o755)

    result = run_install(environment, "--host", "codex", "--lang", "python")

    assert result.returncode == 1
    assert "plugin marketplace add" in result.stderr
    assert "codex plugin add" not in log.read_text(encoding="utf-8")


def test_agy_validation_failure_stops_before_install(tmp_path: Path) -> None:
    environment, log = make_environment(tmp_path, ("agy",))
    (tmp_path / "bin/agy").write_text(
        "#!/bin/sh\n"
        f"printf 'agy %s\\n' \"$*\" >> {str(log)!r}\n"
        'if [ "$1 $2 $3" = "plugin list --json" ]; then printf "[]"; exit 0; fi\n'
        'if [ "$1 $2" = "plugin validate" ]; then echo "bad manifest" >&2; exit 1; fi\n',
        encoding="utf-8",
    )
    (tmp_path / "bin/agy").chmod(0o755)

    result = run_install(environment, "--host", "agy", "--lang", "python")

    assert result.returncode == 1
    assert "plugin validate" in result.stderr
    assert "agy plugin install" not in log.read_text(encoding="utf-8")


def test_invalid_json_or_missing_post_install_listing_fails_cleanly(
    tmp_path: Path,
) -> None:
    env_bad, _ = make_environment(tmp_path / "bad", ("claude",))
    (tmp_path / "bad/bin/claude").write_text(
        "#!/bin/sh\nprintf '{not json'\n", encoding="utf-8"
    )
    (tmp_path / "bad/bin/claude").chmod(0o755)
    bad = run_install(env_bad, "--host", "claude", "--lang", "python")
    assert bad.returncode == 1
    assert "invalid JSON" in bad.stderr

    env_missing, _ = make_environment(tmp_path / "missing", ("claude",), ())
    missing = run_install(env_missing, "--host", "claude", "--lang", "python")
    assert missing.returncode == 1
    assert "host did not report installed plugins: writing-python" in missing.stderr
