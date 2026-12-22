"""The installer keeps working hook paths across upgrades and failed builds."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

import install

if TYPE_CHECKING:
    from pathlib import Path


def test_upgrade_keeps_published_versions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = "first"

    def build(*, target: Path, **_: object) -> None:
        target.mkdir()
        (target / "hook").write_text(payload)

    monkeypatch.setattr(install, "build_marketplace", build)
    install.publish(tmp_path, "claude")
    current = tmp_path / "claude-local"
    first = current.resolve(strict=True)
    install.publish(tmp_path, "claude")
    assert current.resolve(strict=True) == first
    payload = "second"
    install.publish(tmp_path, "claude")
    assert (current / "hook").read_text() == "second"
    assert (first / "hook").read_text() == "first"

    def broken_build(*, target: Path, **_: object) -> None:
        build(target=target)
        raise OSError("interrupted build")

    monkeypatch.setattr(install, "build_marketplace", broken_build)
    with pytest.raises(OSError, match="interrupted build"):
        install.publish(tmp_path, "claude")
    assert (current / "hook").read_text() == "second"
    assert len(list((tmp_path / "releases").iterdir())) == 2
