"""Static hooks never run target bodies or project recipes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bash_hook_support import event, invoke, setup_repo
from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path


def test_real_hooks_never_execute_or_rewrite(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    source = "#!/bin/bash\nset -euo pipefail\ntouch ran-body\necho unquoted $variable\n"
    path = repo / "script"
    path.write_text(source)
    (repo / "Makefile").write_text("gate:\n\ttouch ran-recipe\n")
    (repo / "shell-conventions.toml").write_text(
        '[bash.gate]\nsyntax="touch ran-syntax"\nformat="touch ran-format"\nlint="touch ran-lint"\ntest="touch ran-test"\n'
    )
    env["WRITING_BASH_GATE_RESOLVER"] = str(
        PLUGIN_DIR / "skills/writing-bash/resolve_gate.sh"
    )
    post_edit = invoke(repo, env, "post_edit.sh", event(path))
    stop = invoke(repo, env, "coarse_check.sh", {"session_id": "session"})
    for checked in (post_edit, stop):
        assert checked.returncode == 0
        assert "syntax: 'script': status 0" in checked.stdout
        assert "lint: 'script': status 1" in checked.stdout
    assert "Stop advisory" in stop.stdout
    assert invoke(repo, env, "coarse_check.sh", {"session_id": "session"}).stdout == ""
    assert not list(repo.glob("ran-*"))
    assert path.read_text() == source


def test_missing_resolver_is_advisory(tmp_path: Path) -> None:
    repo, env = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    env["WRITING_BASH_GATE_RESOLVER"] = str(tmp_path / "missing")
    result = invoke(repo, env, "post_edit.sh", event(path))
    assert result.returncode == 0
    assert "advisory" in result.stdout
    assert "No such file" in result.stdout


def test_missing_static_tools_are_advisory(tmp_path: Path) -> None:
    import shutil
    import sys

    repo, env = setup_repo(tmp_path)
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("bash", "dirname", "git"):
        executable = shutil.which(name)
        assert executable is not None
        (tools / name).symlink_to(executable)
    (tools / "python3").symlink_to(sys.executable)
    env["PATH"] = str(tools)
    result = invoke(repo, env, "post_edit.sh", event(path))
    assert result.returncode == 0
    assert "advisory" in result.stdout
    assert "missing" in result.stdout


def test_missing_predicate_helper_fails_open(tmp_path: Path) -> None:
    import shutil
    import subprocess

    from conftest import PLUGIN_DIR

    repo, env = setup_repo(tmp_path)
    payload = tmp_path / "installed"
    shutil.copytree(PLUGIN_DIR / "hooks", payload / "hooks")
    shutil.copytree(PLUGIN_DIR / "skills", payload / "skills")
    (payload / "hooks/common/file_predicate.py").unlink()
    path = repo / "script"
    path.write_text("#!/bin/bash\nset -euo pipefail\n")
    import json

    result = subprocess.run(
        ["bash", str(payload / "hooks/common/post_edit.sh")],
        cwd=repo,
        env=env,
        input=json.dumps(event(path)),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout == ""
