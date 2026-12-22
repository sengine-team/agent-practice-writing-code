"""Port of test-no-suppression.bash — config must flag unnecessary ignores and avoid noqa families."""

from __future__ import annotations

from conftest import STRICT_CONFIG, load_toml


def test_unnecessary_type_ignore_flagged() -> None:
    bp = load_toml(STRICT_CONFIG)["tool"]["basedpyright"]
    assert bp["reportUnnecessaryTypeIgnoreComment"] is True, (
        "config must flag unnecessary type: ignore comments"
    )


def test_no_forbidden_noqa_families() -> None:
    sel = set(load_toml(STRICT_CONFIG)["tool"]["ruff"]["lint"]["select"])
    forbidden = {"T20", "TRY", "ERA", "ISC", "PLR", "PLW", "S"}
    clash = sel & forbidden
    assert not clash, f"default must not enable noqa-forcing families: {sorted(clash)}"
