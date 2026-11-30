"""The pinned toolchain is present and new enough for edition 2024."""

from __future__ import annotations

import tomllib

from conftest import FIXTURES_DIR, requires_cargo, run_cargo


def test_pinned_channel_supports_edition_2024() -> None:
    with (FIXTURES_DIR / "rust-toolchain.toml").open("rb") as handle:
        pinned = tomllib.load(handle)
    channel = pinned["toolchain"]["channel"]
    major, minor, _ = (int(part) for part in channel.split("."))
    assert (major, minor) >= (1, 85), f"edition 2024 needs 1.85+, pinned {channel}"


@requires_cargo
def test_clippy_and_rustfmt_are_installed() -> None:
    assert run_cargo("clippy", "--version").returncode == 0
    assert run_cargo("fmt", "--version").returncode == 0
