"""The shells a POSIX project must work in, and what they can do."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from shell_gate_common import command

if TYPE_CHECKING:
    from pathlib import Path

    from shell_config import ShellConfig

_TARGETS = {
    "dash": ("dash",),
    "busybox-ash": ("busybox", "ash"),
    "bash-posix": ("bash", "--posix"),
}
# POSIX.1-2024 added both pipefail and dollar-single-quotes. A process that
# merely accepts set -o pipefail has not established pipeline status behavior.
_CAPABILITY_2024 = "set -o pipefail || exit 1\nfalse | true\n[ \"$?\" -ne 0 ] || exit 1\n[ $'a\\nb' = \"$(printf 'a\\nb')\" ]\n"
_TOOLING_2024 = "#!/bin/sh\nset -eu\nset -o pipefail\nprintf '%s\\n' $'a\\nb'\n"


@dataclass(frozen=True)
class ShellTarget:
    """A named interpreter with its argument vector kept intact."""

    name: str
    argv: tuple[str, ...]


def resolve_shells(config: ShellConfig) -> tuple[ShellTarget, ...]:
    """Resolve supported names and require two independent implementations."""
    names = config.posix_shells or ("dash", "busybox-ash")
    unknown = set(names).difference(_TARGETS)
    if unknown:
        raise ValueError(f"unknown POSIX targets: {sorted(unknown)}")
    if len(names) != len(set(names)):
        raise ValueError("duplicate POSIX targets")
    if not {"dash", "busybox-ash"}.issubset(names):
        raise ValueError(
            "required POSIX matrix includes dash and busybox-ash; bash-posix is supplementary"
        )
    unknown_recipes = {name for name, _ in config.posix_tests}.difference(names)
    if unknown_recipes:
        raise ValueError(
            f"posix.tests targets are not configured: {sorted(unknown_recipes)}"
        )
    if config.posix_standard not in {None, "2017", "2024"}:
        raise ValueError(f"unsupported POSIX standard: {config.posix_standard!r}")
    return tuple(ShellTarget(name, _TARGETS[name]) for name in names)


def standard_capability(
    root: Path, config: ShellConfig, targets: tuple[ShellTarget, ...]
) -> int:
    if config.posix_standard != "2024":
        return 0
    status = 0
    for target in targets:
        code, _ = command([*target.argv, "-c", _CAPABILITY_2024], root, capture=True)
        if code:
            print(
                f"note: POSIX.1-2024 capability unsupported for {target.name}: {list(target.argv)}"
            )
            status = 2
    for argv in (
        ["shfmt", "-ln", "posix"],
        ["shellcheck", "--norc", "--shell=sh", "-"],
    ):
        code, _ = command(argv, root, capture=True, data=_TOOLING_2024)
        if code:
            print(
                f"note: POSIX.1-2024 tooling unsupported: {argv[0]}; required checks incomplete"
            )
            status = 2
    return status


def print_version(root: Path, target: ShellTarget) -> None:
    # dash does not expose its release through a shell variable or --version.
    # Report that limit, without guessing a release from its name or features.
    if target.name == "dash":
        print(
            f"note: target dash argv={list(target.argv)}; runtime does not expose a version; record deployed package/build version separately"
        )
        return
    argv = ["busybox"] if target.name == "busybox-ash" else ["bash", "--version"]
    _, output = command(argv, root, capture=True)
    print(
        f"note: target {target.name} argv={list(target.argv)}; version: {output.splitlines()[0] if output.splitlines() else 'unavailable'}"
    )
