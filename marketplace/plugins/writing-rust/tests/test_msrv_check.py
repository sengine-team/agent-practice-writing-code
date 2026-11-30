"""The MSRV step checks lib and bins against the declared rust-version."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from pathlib import Path

from conftest import (
    FIXTURES_DIR,
    MSRV_TOOLCHAIN,
    requires_cargo,
    run_cargo,
    rustup_for_toolchain,
)

_ARGS: Final = ("check", "--lib", "--bins", "--all-features", "--manifest-path")


def _rustup_proxy(tmp_path: Path, exit_code: int) -> Path:
    proxy = tmp_path / "rustup"
    proxy.write_text(f"#!/bin/sh\nexit {exit_code}\n", encoding="utf-8")
    proxy.chmod(0o755)
    return proxy


def test_rustup_for_handles_no_installed_proxy(tmp_path: Path) -> None:
    missing = tmp_path / "missing-rustup"

    assert rustup_for_toolchain(MSRV_TOOLCHAIN, [str(missing)]) is None


def test_rustup_for_rejects_an_unavailable_toolchain(tmp_path: Path) -> None:
    rustup = _rustup_proxy(tmp_path, exit_code=1)

    assert rustup_for_toolchain(MSRV_TOOLCHAIN, [str(rustup)]) is None


def test_rustup_for_selects_a_proxy_with_the_required_toolchain(tmp_path: Path) -> None:
    rustup = _rustup_proxy(tmp_path, exit_code=0)

    assert rustup_for_toolchain(MSRV_TOOLCHAIN, [str(rustup)]) == str(rustup)


@requires_cargo
def test_declared_floor_passes_on_conforming_code() -> None:
    manifest = str(FIXTURES_DIR / "msrv_ok_crate" / "Cargo.toml")
    result = run_cargo(f"+{MSRV_TOOLCHAIN}", *_ARGS, manifest)
    assert result.returncode == 0, result.stderr


@requires_cargo
def test_declared_floor_fails_on_a_newer_feature() -> None:
    manifest = str(FIXTURES_DIR / "msrv_violation_crate" / "Cargo.toml")
    result = run_cargo(f"+{MSRV_TOOLCHAIN}", *_ARGS, manifest)
    assert result.returncode != 0
    assert "async" in result.stderr
