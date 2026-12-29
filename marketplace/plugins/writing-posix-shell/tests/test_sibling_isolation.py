"""Exercise independently staged shell payloads against the same host events."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

REPO_ROOT = PLUGIN_DIR.parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))


@pytest.fixture
def payloads(tmp_path: Path) -> dict[str, Path]:
    import build_marketplace

    installed: dict[str, Path] = {}
    for name in ("writing-bash", "writing-posix-shell"):
        source = tmp_path / f"source-{name}"
        shutil.copytree(PLUGIN_DIR.parent / name, source / "marketplace/plugins" / name)
        (source / "components.toml").write_text(
            f'[[plugin]]\nname = "{name}"\ntest = ["true"]\n'
        )
        (source / "release").mkdir()
        shutil.copy2(
            REPO_ROOT / "release/agent-hashes.json",
            source / "release/agent-hashes.json",
        )
        target = tmp_path / f"installed-{name}"
        build_marketplace.build_marketplace(
            host="codex",
            target=target,
            source_root=source,
            release=build_marketplace.Release(
                "local",
                repo_url="https://github.com/example/example-repo",
                repo_ref="v0.1.0",
                cachebuster="test",
            ),
        )
        shutil.rmtree(source)
        assert [path.name for path in (target / "plugins").iterdir()] == [name]
        installed[name] = target / "plugins" / name
    return installed


def environment(tmp_path: Path, repo: Path) -> dict[str, str]:
    env = dict(os.environ)
    # Shared host data deliberately exercises the plugin-specific subdirectories.
    env.update(
        PLUGIN_DATA=str(tmp_path / "data"),
        CLAUDE_PLUGIN_DATA=str(tmp_path / "data"),
        GROK_PLUGIN_DATA=str(tmp_path / "data"),
        XDG_RUNTIME_DIR=str(tmp_path / "runtime"),
        PYTHONPATH=str(tmp_path / "absent-source"),
    )
    for name, prefix in (
        ("writing-bash", "WRITING_BASH"),
        ("writing-posix-shell", "WRITING_POSIX_SHELL"),
    ):
        for key in tuple(env):
            if key.startswith(prefix + "_"):
                del env[key]
        env[prefix + "_TOUCH_CONTROL_DIR"] = str(tmp_path / (name + "-control"))
        marker = repo / ".claude" / (name + "-gate.local")
        marker.parent.mkdir(exist_ok=True)
        marker.touch()
    return env


def route(
    plugin: Path,
    repo: Path,
    env: dict[str, str],
    host: str,
    path: Path | None,
    session: str = "session",
) -> subprocess.CompletedProcess[str]:
    script = "post_edit.sh" if path is not None else "coarse_check.sh"
    if host != "claude":
        script = host + "_" + script
    payload: dict[str, object] = {
        "sessionId" if host == "grok" else "session_id": session
    }
    if path is not None:
        payload["toolInput" if host == "grok" else "tool_input"] = {
            "filePath" if host == "grok" else "file_path": str(path)
        }
    prefix = "WRITING_BASH" if plugin.name == "writing-bash" else "WRITING_POSIX_SHELL"
    return subprocess.run(
        ["bash", str(plugin / "hooks/common" / script)],
        cwd=repo,
        env={**env, "CLAUDE_PLUGIN_ROOT": str(plugin), prefix + "_HOOK_HOST": host},
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=False,
    )


def _fake_gate(tmp_path: Path, name: str, env: dict[str, str]) -> Path:
    """Point one plugin at a gate that logs its arguments and fails; return the log."""
    log = tmp_path / (name + "-log")
    log.touch()
    gate = tmp_path / (name + "-resolver")
    gate.write_text(
        '#!/bin/bash\nset -euo pipefail\nprintf "%s\\0" "$@" >>'
        + repr(str(log))
        + '\necho "static finding"\nexit 1\n'
    )
    prefix = "WRITING_BASH" if name == "writing-bash" else "WRITING_POSIX_SHELL"
    env[prefix + "_GATE_RESOLVER"] = str(gate)
    return log


@pytest.mark.parametrize("host", ["claude", "codex", "grok"])
def test_staged_plugins_route_mixed_repo_without_cross_touches(
    tmp_path: Path, payloads: dict[str, Path], host: str
) -> None:
    repo = tmp_path / "mixed"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    env = environment(tmp_path, repo)
    cases = {
        "bash-executable": ("#!/bin/bash\nset -euo pipefail\n", "writing-bash"),
        "bash-library": ("# shellcheck shell=bash\necho library\n", "writing-bash"),
        "suite.bats": ('@test "example" { true; }\n', "writing-bash"),
        "posix-executable": ("#!/bin/sh\nset -eu\n", "writing-posix-shell"),
        "posix-library": (
            "# shellcheck shell=sh\necho library\n",
            "writing-posix-shell",
        ),
        "ambiguous.sh": ("echo ambiguous\n", None),
        "README.md": ("ordinary prose\n", None),
    }
    (repo / "shell-conventions.toml").write_text(
        '[bash]\nlibraries=["bash-library"]\n[posix]\nlibraries=["posix-library"]\n'
    )
    logs = {name: _fake_gate(tmp_path, name, env) for name in payloads}
    for filename, (source, owner) in cases.items():
        path = repo / filename
        path.write_text(source)
        for name, plugin in payloads.items():
            log = logs[name]
            before = log.read_bytes()
            session = filename
            post = route(plugin, repo, env, host, path, session)
            assert post.returncode == 0
            if name == owner:
                expected = b"--run\0" + bytes(repo) + b"\0" + bytes(path) + b"\0"
                assert log.read_bytes() == before + expected
                # The other plugin has no matching touch, even in the same host data root.
                sibling = next(value for key, value in payloads.items() if key != name)
                assert route(sibling, repo, env, host, None, session).stdout == ""
                assert (
                    "static finding"
                    in route(plugin, repo, env, host, None, session).stdout
                )
                assert log.read_bytes() == before + expected * 2
            else:
                assert ("routing" in post.stdout) == (filename == "ambiguous.sh")
                assert log.read_bytes() == before
            assert route(plugin, repo, env, host, None, session).stdout == ""
            assert path.read_text() == source


@pytest.mark.parametrize("host", ["claude", "codex", "grok"])
@pytest.mark.parametrize("name", ["writing-bash", "writing-posix-shell"])
def test_real_staged_routes_reach_static_checks_without_execution(
    tmp_path: Path, payloads: dict[str, Path], host: str, name: str
) -> None:
    repo = tmp_path / "project"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    env = environment(tmp_path, repo)
    posix = name == "writing-posix-shell"
    source = "#!/bin/sh\nset -eu\n" if posix else "#!/bin/bash\nset -euo pipefail\n"
    source += "touch ran-body\necho unquoted $variable\n"
    path = repo / "script"
    path.write_text(source)
    (repo / "Makefile").write_text("gate:\n\ttouch ran-make\n")
    (repo / "justfile").write_text("gate:\n    touch ran-just\n")
    (repo / "shell-conventions.toml").write_text(
        '[bash.gate]\nsyntax="touch ran-bash-syntax"\nformat="touch ran-bash-format"\n'
        'lint="touch ran-bash-lint"\ntest="touch ran-bash-test"\n'
        '[posix.gate]\nsyntax="touch ran-posix-syntax"\nformat="touch ran-posix-format"\n'
        'lint="touch ran-posix-lint"\ntest="touch ran-posix-test"\n'
    )
    plugin = payloads[name]
    for checked in (
        route(plugin, repo, env, host, path),
        route(plugin, repo, env, host, None),
    ):
        assert checked.returncode == 0
        assert "lint: 'script': status 1" in checked.stdout
        assert "syntax: 'script':" in checked.stdout
        if posix:
            assert "dash ['dash'] status 0" in checked.stdout
            assert "busybox-ash ['busybox', 'ash'] status 0" in checked.stdout
        else:
            assert "syntax: 'script': status 0" in checked.stdout
    assert route(plugin, repo, env, host, None).stdout == ""
    assert not list(repo.glob("ran-*"))
    assert path.read_text() == source


@pytest.mark.parametrize("host", ["claude", "codex", "grok"])
def test_staged_opt_in_repo_and_session_boundaries(
    tmp_path: Path, payloads: dict[str, Path], host: str
) -> None:
    repo = tmp_path / "enabled"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    env = environment(tmp_path, repo)
    plugin = payloads["writing-posix-shell"]
    path = repo / "script"
    path.write_text("#!/bin/sh\nset -eu\necho unquoted $variable\n")
    marker = repo / ".claude/writing-posix-shell-gate.local"
    marker.unlink()
    assert route(plugin, repo, env, host, path).stdout == ""
    marker.touch()
    assert route(plugin, repo, env, host, None).stdout == ""
    assert "lint: 'script': status 1" in route(plugin, repo, env, host, path).stdout
    assert route(plugin, repo, env, host, None, "other-session").stdout == ""
    other = tmp_path / "other-repo"
    other.mkdir()
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    other_marker = other / ".claude/writing-posix-shell-gate.local"
    other_marker.parent.mkdir()
    other_marker.touch()
    assert route(plugin, other, env, host, None).stdout == ""
    assert "lint: 'script': status 1" in route(plugin, repo, env, host, None).stdout
    subprocess.run(
        ["git", "add", ".claude/writing-posix-shell-gate.local"], cwd=repo, check=True
    )
    assert route(plugin, repo, env, host, path).stdout == ""
    assert route(plugin, repo, env, host, None).stdout == ""
