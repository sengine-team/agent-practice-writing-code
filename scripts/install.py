"""Stage local marketplaces and register the selected language plugins."""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from build_marketplace import (
    MARKETPLACE_BASENAME,
    ROOT,
    build_marketplace,
    content_token,
    enumerate_plugins,
)
from install_host_cli import preview_host
from install_hosts import register

if TYPE_CHECKING:
    from collections.abc import Generator

HOSTS = ("claude", "codex", "grok", "agy")


def selection(raw: list[str], allowed: set[str], exclusive: set[str]) -> list[str]:
    names = list(dict.fromkeys(word for value in raw for word in value.split(",")))
    for name in names:
        if name not in allowed or (name in exclusive and len(names) != 1):
            raise argparse.ArgumentTypeError(f"invalid selection: {','.join(raw)}")
    return names


def detect_hosts(names: list[str]) -> list[str]:
    if names == ["none"]:
        return []
    automatic = names == ["auto"]
    requested = HOSTS if automatic or names == ["all"] else names
    found: list[str] = []
    for host in requested:
        if shutil.which(host):
            found.append(host)
        elif automatic:
            print(f"Skipping {host}: CLI missing", file=sys.stderr)
        else:
            raise ValueError(f"Required host CLI missing: {host}")
    if not found:
        raise ValueError(
            "No supported host found. Install a host CLI or use --host none."
        )
    return found


def publish(stage: Path, host: str) -> None:
    """Keep live hook paths available while publishing a complete new build."""
    link = stage / f"{host}-local"
    if link.exists() and not link.is_symlink():
        raise ValueError(f"Cannot replace existing directory: {link}")
    releases = stage / "releases"
    releases.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=stage) as work:
        temp = Path(work)
        build = temp / link.name
        build_marketplace(
            host=host,
            mode="local",
            target=build,
            source_root=ROOT,
            repo_url="",
            repo_ref="",
            cachebuster=None,
        )
        release = releases / f"{host}-{content_token(build)}"
        if not release.exists():
            build.rename(release)
        pointer = temp / "pointer"
        pointer.symlink_to(release.relative_to(stage))
        pointer.replace(link)


@contextlib.contextmanager
def stage_lock(stage: Path, *, uninstall: bool) -> Generator[None, None, None]:
    if uninstall and not stage.exists():
        yield
        return
    stage.mkdir(parents=True, exist_ok=True)
    with (stage / ".install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _planned_builds(hosts: list[str], *, uninstall: bool) -> list[str]:
    if uninstall:
        return []
    markets = list(
        dict.fromkeys("claude" if host == "grok" else host for host in hosts)
    )
    return markets or ["claude", "codex", "agy"]


def _print_dry_run(
    hosts: list[str], plugins: list[str], stage: Path, *, uninstall: bool
) -> None:
    for host in hosts:
        for plugin in plugins:
            preview_host(host, plugin, stage, uninstall=uninstall)


def install(
    *, hosts: list[str], plugins: list[str], stage: Path, dry_run: bool, uninstall: bool
) -> None:
    builds = _planned_builds(hosts, uninstall=uninstall)
    for market in builds:
        print(
            f"Build {market} local marketplace at {stage / (market + '-local')}",
            flush=True,
        )
    if dry_run:
        _print_dry_run(hosts, plugins, stage, uninstall=uninstall)
        return
    if not builds and not hosts:
        return
    with stage_lock(stage, uninstall=uninstall):
        for market in builds:
            publish(stage, market)
        for host in hosts:
            register(host, plugins, stage, uninstall=uninstall)
            action = "Removed" if uninstall else "Installed"
            print(f"{action} for {host}: {', '.join(plugins)}", flush=True)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="./install.sh", description=__doc__, allow_abbrev=False
    )
    parser.add_argument(
        "--host",
        action="append",
        metavar="HOST[,HOST...]",
        help="auto (default), all, none, claude, codex, grok, agy",
    )
    parser.add_argument(
        "--lang",
        action="append",
        metavar="LANG[,LANG...]",
        help="all (default), python, rust, typescript, cpp, bash, posix-shell, js, css, html, qml (requires a writing-qml plugin)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the install or removal plan"
    )
    parser.add_argument(
        "--uninstall", action="store_true", help="remove selected host registrations"
    )
    return parser


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    available = [p.name.removeprefix("writing-") for p in enumerate_plugins(ROOT)]
    try:
        hosts = selection(
            args.host or ["auto"],
            {*HOSTS, "auto", "all", "none"},
            {"auto", "all", "none"},
        )
        langs = selection(args.lang or ["all"], {*available, "qml", "all"}, {"all"})
    except argparse.ArgumentTypeError as exc:
        parser.error(str(exc))
    try:
        if "qml" in langs and "qml" not in available:
            raise ValueError("This release does not ship a writing-qml plugin.")
        plugins = [
            f"writing-{lang}" for lang in (available if langs == ["all"] else langs)
        ]
        data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
        install(
            hosts=detect_hosts(hosts),
            plugins=plugins,
            stage=data.absolute() / "agent-practices" / MARKETPLACE_BASENAME,
            dry_run=args.dry_run,
            uninstall=args.uninstall,
        )
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"install.sh: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
