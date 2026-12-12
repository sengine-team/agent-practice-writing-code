"""Shared fake host CLIs and environment builders for installer tests."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "install.sh"
PLUGINS = (
    "writing-bash",
    "writing-cpp",
    "writing-posix-shell",
    "writing-python",
    "writing-rust",
    "writing-typescript",
    "writing-js",
    "writing-css",
    "writing-html",
)


def write_host(path: Path, host: str, log: Path, installed: tuple[str, ...]) -> None:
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


def write_agent_ops(path: Path, log: Path) -> None:
    path.write_text(
        f"#!/bin/sh\nprintf 'agent-ops %s\\n' \"$*\" >> {str(log)!r}\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


def link_system_tools(bin_dir: Path) -> None:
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


def make_environment(
    tmp_path: Path, hosts: tuple[str, ...], installed: tuple[str, ...] = ()
) -> tuple[dict[str, str], Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    log = tmp_path / "calls.log"
    for host in hosts:
        write_host(bin_dir / host, host, log, installed)
    write_agent_ops(bin_dir / "agent-ops", log)
    link_system_tools(bin_dir)
    return (
        {
            "HOME": str(tmp_path / "home"),
            "XDG_DATA_HOME": str(tmp_path / "data"),
            "PATH": str(bin_dir),
        },
        log,
    )


def run_install(
    env: dict[str, str], *args: str, cwd: Path = ROOT
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(INSTALL), *args],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
