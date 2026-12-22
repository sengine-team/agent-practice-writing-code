"""Port of test-strict-config.bash — validate strict-config.toml content and tool acceptance."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from conftest import STRICT_CONFIG, TESTS_DIR, load_toml, run_tool

if TYPE_CHECKING:
    from pathlib import Path


def test_basedpyright_strict_mode() -> None:
    bp = load_toml(STRICT_CONFIG)["tool"]["basedpyright"]
    assert bp["typeCheckingMode"] == "strict", "basedpyright must be strict"


def test_basedpyright_unnecessary_ignore() -> None:
    bp = load_toml(STRICT_CONFIG)["tool"]["basedpyright"]
    assert bp["reportUnnecessaryTypeIgnoreComment"] is True, (
        "must flag unnecessary ignores"
    )


def test_basedpyright_implicit_override() -> None:
    bp = load_toml(STRICT_CONFIG)["tool"]["basedpyright"]
    assert bp["reportImplicitOverride"] is True, "must require @override"


def test_basedpyright_no_explicit_any_ban() -> None:
    bp = load_toml(STRICT_CONFIG)["tool"]["basedpyright"]
    assert "reportExplicitAny" not in bp, (
        "must NOT ban explicit Any (would force ignores)"
    )


def test_basedpyright_no_fail_on_warnings() -> None:
    bp = load_toml(STRICT_CONFIG)["tool"]["basedpyright"]
    assert bp.get("failOnWarnings", False) is not True, (
        "must NOT failOnWarnings (would escalate advisory warnings into suppression-forcing errors)"
    )


def test_ruff_required_families() -> None:
    sel = load_toml(STRICT_CONFIG)["tool"]["ruff"]["lint"]["select"]
    for fam in ("FA", "PTH", "TC", "PIE", "PLE"):
        assert fam in sel, f"missing required default family {fam}"


def test_ruff_no_forbidden_families() -> None:
    sel = load_toml(STRICT_CONFIG)["tool"]["ruff"]["lint"]["select"]
    for fam in ("T20", "TRY", "ERA", "ISC", "PLR", "PLW", "S"):
        assert fam not in sel, (
            f"forbidden noqa-forcing family {fam} must not be in select"
        )


def test_ruff_ignore_line_length_and_comma() -> None:
    ign = load_toml(STRICT_CONFIG)["tool"]["ruff"]["lint"]["ignore"]
    assert "E501" in ign, "must ignore E501"
    assert "COM812" in ign, "must ignore COM812"


def test_ruff_per_file_ignores_pt011() -> None:
    pfi = load_toml(STRICT_CONFIG)["tool"]["ruff"]["lint"]["per-file-ignores"]
    assert "PT011" in pfi["tests/**/*.py"], "tests/**/*.py must ignore PT011"


def test_tools_accept_config(strict_project: Path) -> None:
    (strict_project / "ok.py").write_text("x: int = 1\n")
    ruff = run_tool("ruff", "check", "ok.py", cwd=strict_project)
    assert ruff.returncode == 0, (
        f"ruff rejected the config:\n{ruff.stdout}\n{ruff.stderr}"
    )
    bp = run_tool("basedpyright", "ok.py", cwd=strict_project)
    assert bp.returncode == 0, (
        f"basedpyright rejected the config:\n{bp.stdout}\n{bp.stderr}"
    )


def test_hermetic_fixtures_declare_requires_python() -> None:
    """Every fixture that builds a project must declare a floor for ruff to read.

    strict-config.toml carries no [project] table by design, so once
    target-version is gone the fixtures are the only place ruff can learn the
    intended Python version. A fixture without this key silently falls back to
    the current unpinned Ruff default.
    """
    for name in ("conftest.py", "test_examples.py", "test_golden.py"):
        source = (TESTS_DIR / name).read_text(encoding="utf-8")
        if "STRICT_CONFIG.read_text()" not in source:
            continue
        assert 'requires-python = ">=3.12"' in source, (
            f"{name} builds a hermetic project without requires-python; "
            "ruff will use its current default once target-version is deleted"
        )


def test_ruff_has_no_target_version() -> None:
    """target-version overrides requires-python, so the shipped config must omit it.

    With the pin at py312, a project declaring >=3.11 is told by UP046 to write
    PEP 695 generic syntax, which is a SyntaxError on 3.11. Deleting the key
    makes ruff read the project's own declared floor instead.
    """
    ruff = load_toml(STRICT_CONFIG)["tool"]["ruff"]
    assert "target-version" not in ruff, (
        "target-version takes precedence over requires-python and would tell a "
        "sub-3.12 project to write syntax it cannot compile"
    )


def _ruff_codes(root: Path, source: str, project: str) -> set[str]:
    (root / "pyproject.toml").write_text(project, encoding="utf-8")
    (root / "m.py").write_text(source, encoding="utf-8")
    result = run_tool("ruff", "check", "--output-format", "concise", "m.py", cwd=root)
    # 0 means clean, 1 means findings. Anything else is a ruff or config error, and
    # returning an empty set there would make every "code not in codes" assertion
    # pass for the wrong reason.
    assert result.returncode in (0, 1), (
        f"ruff exited {result.returncode}, so the probe proves nothing:\n"
        f"{result.stdout}\n{result.stderr}"
    )
    return set(re.findall(r"m\.py:\d+:\d+: ([A-Z]+\d+)", result.stdout))


def _ruff_target_version(root: Path, project: str) -> str:
    (root / "pyproject.toml").write_text(project, encoding="utf-8")
    (root / "m.py").write_text("x: int = 1\n", encoding="utf-8")
    result = run_tool("ruff", "check", "--show-settings", "m.py", cwd=root)
    assert result.returncode == 0, (
        f"ruff exited {result.returncode}, so the target-version probe proves nothing:\n"
        f"{result.stdout}\n{result.stderr}"
    )
    match = re.search(r"analyze\.target_version = (\d+\.\d+)", result.stdout)
    assert match is not None, f"ruff did not report target_version:\n{result.stdout}"
    return match.group(1)


_GENERIC_SOURCE = (
    "from __future__ import annotations\n\n"
    "import typing\n\n"
    'T = typing.TypeVar("T")\n\n\n'
    "class Box(typing.Generic[T]):\n"
    "    def __init__(self, v: T) -> None:\n"
    "        self.v = v\n"
)

_TRY_IN_LOOP_SOURCE = (
    "from __future__ import annotations\n\n\n"
    "def f(items: list[str]) -> list[int]:\n"
    "    out: list[int] = []\n"
    "    for it in items:\n"
    "        try:\n"
    "            out.append(int(it))\n"
    "        except ValueError:\n"
    "            pass\n"
    "    return out\n"
)


def test_ruff_reads_the_declared_floor(tmp_path: Path) -> None:
    """A project declaring >=3.11 must not be told to use PEP 695 generics."""
    project = (
        '[project]\nname = "p"\nversion = "0"\nrequires-python = ">=3.11"\n\n'
        + STRICT_CONFIG.read_text()
    )
    codes = _ruff_codes(tmp_path, _GENERIC_SOURCE, project)
    assert "UP046" not in codes, (
        "ruff suggested PEP 695 generics to a project whose floor is 3.11, where "
        f"that syntax is a SyntaxError; codes fired: {sorted(codes)}"
    )


def test_ruff_falls_back_to_py311_without_a_declared_floor(tmp_path: Path) -> None:
    """Pin the current unpinned-Ruff default so a release cannot change it silently."""
    project = '[project]\nname = "p"\nversion = "0"\n\n' + STRICT_CONFIG.read_text()
    target_version = _ruff_target_version(tmp_path, project)
    assert target_version == "3.11", (
        "the current unpinned Ruff default changed; update python-versions.md and "
        f"this deliberate compatibility probe. Got: {target_version}"
    )


def test_perf203_is_a_real_floor_discriminator(tmp_path: Path) -> None:
    """Guard the test above: PERF203 must actually distinguish py310 from py311."""
    project = (
        '[project]\nname = "p"\nversion = "0"\nrequires-python = ">=3.11"\n\n'
        + STRICT_CONFIG.read_text()
    )
    codes = _ruff_codes(tmp_path, _TRY_IN_LOOP_SOURCE, project)
    assert "PERF203" not in codes, (
        "PERF203 fired at a 3.11 floor, so it no longer discriminates py310 from "
        f"py311 and the fallback test needs a new signal. Codes fired: {sorted(codes)}"
    )


def test_basedpyright_requires_annotated_class_attributes() -> None:
    """basedpyright's own rules are all off under strict, so name this one.

    Measured clean on good.py, on the python-typing-advanced.md examples, and on
    a wrapped untyped boundary, so it adds no false positives here.
    """
    bp = load_toml(STRICT_CONFIG)["tool"]["basedpyright"]
    assert bp.get("reportUnannotatedClassAttribute") is True, (
        "reportUnannotatedClassAttribute is none under strict and must be named"
    )


def test_unannotated_class_attribute_is_reported(strict_project: Path) -> None:
    (strict_project / "m.py").write_text(
        "from __future__ import annotations\n\n\n"
        "class Holder:\n"
        "    attr = 3\n\n"
        "    def get(self) -> int:\n"
        "        return self.attr\n",
        encoding="utf-8",
    )
    result = run_tool("basedpyright", "m.py", cwd=strict_project)
    assert "reportUnannotatedClassAttribute" in result.stdout, (
        f"expected the rule to fire:\n{result.stdout}\n{result.stderr}"
    )


def test_tightened_ruff_and_basedpyright_baseline_rules() -> None:
    sel = set(load_toml(STRICT_CONFIG)["tool"]["ruff"]["lint"]["select"])
    for code in ("BLE001", "S110", "S112", "PGH003", "PGH004", "ASYNC251", "DTZ003", "DTZ005", "G004", "PLW1510", "S113", "S202", "S306", "S506", "S602", "S605"):
        assert code in sel, f"missing tightened Ruff rule {code}"
    bp = load_toml(STRICT_CONFIG)["tool"]["basedpyright"]
    assert bp["reportIgnoreCommentWithoutRule"] is True
    assert bp["reportPropertyTypeMismatch"] is True
    assert bp["reportUnreachable"] is True


def test_swallowed_exceptions_and_blanket_ignores_fire_under_strict_config(tmp_path: Path) -> None:
    project = '[project]\nname = "p"\nversion = "0"\nrequires-python = ">=3.12"\n\n' + STRICT_CONFIG.read_text()
    src = (
        "from __future__ import annotations\n\n\n"
        "def bad() -> int:\n"
        "    x: int = 1  # type: ignore\n"
        "    y = 2  # noqa\n"
        "    try:\n"
        "        return x + y\n"
        "    except Exception:\n"
        "        pass\n"
        "    return 0\n"
    )
    codes = _ruff_codes(tmp_path, src, project)
    for expected in ("BLE001", "S110", "PGH003", "PGH004"):
        assert expected in codes, f"expected {expected} in {sorted(codes)}"
    bp = run_tool("basedpyright", "m.py", cwd=tmp_path)
    assert "reportIgnoreCommentWithoutRule" in bp.stdout, bp.stdout
