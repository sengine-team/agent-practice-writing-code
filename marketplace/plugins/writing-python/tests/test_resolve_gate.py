"""Port of test-resolve-gate.bash — validate resolve_gate.sh output for four project shapes."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from conftest import SKILL_DIR, TESTS_DIR

if TYPE_CHECKING:
    from pathlib import Path

_GATE = SKILL_DIR / "resolve_gate.sh"
_FIXTURES = TESTS_DIR / "fixtures"


def _run_gate(project_dir: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(_GATE), str(project_dir)],
        capture_output=True,
        text=True,
    )


def _run_gate_exec(project_dir: Path) -> subprocess.CompletedProcess[str]:
    """Invoke resolve_gate.sh in --run mode (resolve, then execute lint + typecheck)."""
    return subprocess.run(
        ["bash", str(_GATE), "--run", str(project_dir)],
        capture_output=True,
        text=True,
    )


def _run_gate_file(
    target: str,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Invoke resolve_gate.sh --run-file <target> (ruff-only, isolated, read-only)."""
    return subprocess.run(
        ["bash", str(_GATE), "--run-file", target],
        capture_output=True,
        text=True,
        env=env,
        cwd=cwd,
    )


def test_gate_makefile_with_lint_typecheck_test(tmp_path: Path) -> None:
    """(a) Makefile with lint + typecheck + test targets → make commands."""
    mk = tmp_path / "mk"
    mk.mkdir()
    (mk / "Makefile").write_text(
        "lint:\n\t@true\ntypecheck:\n\t@true\ntest:\n\t@true\n"
    )
    result = _run_gate(mk)
    assert "make lint" in result.stdout, (
        f"Makefile case should resolve to make lint; got:\n{result.stdout}"
    )


def test_gate_pyproject_with_ruff(tmp_path: Path) -> None:
    """(b) Dir with only pyproject.toml containing [tool.ruff] → uv run ruff."""
    py = tmp_path / "py"
    py.mkdir()
    (py / "pyproject.toml").write_text('[tool.ruff]\ntarget-version = "py312"\n')
    result = _run_gate(py)
    assert "uv run ruff" in result.stdout, (
        f"pyproject case should resolve to uv run ruff; got:\n{result.stdout}"
    )
    assert "uv run basedpyright" in result.stdout, (
        f"ruff-only pyproject still defaults typecheck to basedpyright; got:\n{result.stdout}"
    )


@pytest.mark.parametrize("configured", [False, True])
def test_default_lint_only_edits_touched_path(tmp_path: Path, configured: bool) -> None:
    if shutil.which("ruff") is None:
        pytest.skip(
            "missing tool: ruff (mise.toml pins it; run `just setup` "
            "or run the tests with `just test`)"
        )
    if configured:
        (tmp_path / "pyproject.toml").write_text("[tool.ruff]\n")
    untouched = tmp_path / "untouched.py"
    untouched.write_bytes(b"x=1\n")
    changed = tmp_path / "changed file.py"
    changed.write_bytes(b"y=2\n")
    result = _run_gate(tmp_path)
    assert result.returncode == 0
    lint = next(row for row in result.stdout.splitlines() if row.startswith("lint:"))
    command = lint.split(":", 1)[1].replace("<touched>", '"changed file.py"')
    subprocess.run(["bash", "-c", command], cwd=tmp_path, check=True)
    assert changed.read_bytes() == b"y = 2\n"
    assert untouched.read_bytes() == b"x=1\n"


def test_gate_pyproject_typecheck_mypy(tmp_path: Path) -> None:
    py = tmp_path / "py"
    py.mkdir()
    (py / "pyproject.toml").write_text(
        "[tool.ruff]\n\n[tool.mypy]\nstrict = true\n",
        encoding="utf-8",
    )
    result = _run_gate(py)
    assert "uv run mypy" in result.stdout, result.stdout
    assert "basedpyright" not in result.stdout


def test_gate_pyproject_typecheck_pyright(tmp_path: Path) -> None:
    py = tmp_path / "py"
    py.mkdir()
    (py / "pyproject.toml").write_text(
        '[tool.ruff]\n\n[tool.pyright]\ntypeCheckingMode = "strict"\n',
        encoding="utf-8",
    )
    result = _run_gate(py)
    assert "uv run pyright" in result.stdout, result.stdout


def test_gate_pyproject_typecheck_basedpyright_wins_over_mypy(tmp_path: Path) -> None:
    py = tmp_path / "py"
    py.mkdir()
    (py / "pyproject.toml").write_text(
        "[tool.ruff]\n\n[tool.basedpyright]\n\n[tool.mypy]\n",
        encoding="utf-8",
    )
    result = _run_gate(py)
    assert "uv run basedpyright" in result.stdout, result.stdout
    assert "mypy" not in result.stdout


def test_gate_bare_typecheck_ty(tmp_path: Path) -> None:
    """No [tool.ruff] → bare lint; [tool.ty] selects ty for typecheck."""
    bare = tmp_path / "bare"
    bare.mkdir()
    (bare / "pyproject.toml").write_text("[tool.ty]\n", encoding="utf-8")
    result = _run_gate(bare)
    assert "typecheck: ty" in result.stdout, result.stdout
    assert "uv run" not in result.stdout


def test_gate_empty_dir_bare_tools(tmp_path: Path) -> None:
    """(c) Empty dir → bare ruff/basedpyright (no uv run)."""
    bare = tmp_path / "bare"
    bare.mkdir()
    result = _run_gate(bare)
    assert "ruff check" in result.stdout, (
        f"bare case should resolve to ruff check; got:\n{result.stdout}"
    )
    assert "uv run" not in result.stdout, (
        f"bare case must NOT use uv run; got:\n{result.stdout}"
    )


def test_gate_partial_makefile_no_lint_target(tmp_path: Path) -> None:
    """(d) Makefile with ONLY test: (no lint/typecheck) and no pyproject → falls through to bare."""
    partial = tmp_path / "partial"
    partial.mkdir()
    (partial / "Makefile").write_text("test:\n\t@true\n")
    result = _run_gate(partial)
    assert "make lint" not in result.stdout, (
        f"partial Makefile must NOT resolve to make lint; got:\n{result.stdout}"
    )
    assert "ruff check" in result.stdout, (
        f"partial Makefile should fall through to bare ruff check; got:\n{result.stdout}"
    )


def test_explicit_makefile_gate_wins_over_pyproject_tools(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "Makefile").write_text("gate:\n\t@true\n", encoding="utf-8")
    (project / "pyproject.toml").write_text(
        "[tool.ruff]\n\n[tool.basedpyright]\n",
        encoding="utf-8",
    )

    result = _run_gate(project)

    assert result.returncode == 0
    assert "typecheck: make gate" in result.stdout
    assert "uv run basedpyright" not in result.stdout


# ---------------------------------------------------------------------------
# --run mode (the operationalized backstop): resolve, then actually run
# lint + typecheck. These go through uvx (warm cache, ~1s each).
# ---------------------------------------------------------------------------


def test_gate_run_passes_on_good_fixture(strict_project: Path) -> None:
    """--run on a strict project containing the good fixture must exit 0."""
    shutil.copy(_FIXTURES / "good.py", strict_project / "good.py")
    result = _run_gate_exec(strict_project)
    assert result.returncode == 0, (
        f"--run should pass on good.py; rc={result.returncode}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert "ruff@" in result.stdout, (
        "--run should echo the pinned ruff@PIN like --run-file "
        f"(stdout:\n{result.stdout})"
    )


def test_gate_run_fails_on_bad_fixture(strict_project: Path) -> None:
    """--run on a strict project containing the bad fixture must exit non-zero."""
    shutil.copy(_FIXTURES / "bad.py", strict_project / "bad.py")
    result = _run_gate_exec(strict_project)
    assert result.returncode != 0, (
        f"--run should FAIL on bad.py; rc={result.returncode}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


# ---------------------------------------------------------------------------
# --run-file mode (Phase 1): ruff-only, isolated, READ-ONLY single-file lint.
# Per the post-Phase-0 design: per-file = ruff only (no basedpyright flood);
# uv-level isolation (--no-config --isolated, pinned ruff) closes the K3
# supply-chain vector; no --fix keeps it read-only; distinct exit 2 for
# "tool could not run" vs exit 1 for "violation found".
# ---------------------------------------------------------------------------


def test_run_file_passes_on_good_fixture(strict_project: Path) -> None:
    """--run-file on a clean file (good.py) under the strict config exits 0."""
    target = strict_project / "good.py"
    shutil.copy(_FIXTURES / "good.py", target)
    result = _run_gate_file(str(target))
    assert result.returncode == 0, (
        f"--run-file should pass on good.py; rc={result.returncode}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def test_run_file_fails_on_bad_fixture_and_names_it(strict_project: Path) -> None:
    """--run-file on the golden bad fixture exits 1 and surfaces ruff's OWN diagnostic.

    Asserts on the ruff rule code (TC006), not just the filename — the script header echoes the
    path unconditionally, so a filename match alone would pass even if ruff reported nothing.
    """
    target = strict_project / "bad.py"
    shutil.copy(_FIXTURES / "bad.py", target)
    result = _run_gate_file(str(target))
    assert result.returncode == 1, (
        f"--run-file should exit 1 (violation) on bad.py; rc={result.returncode}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    combined = result.stdout + result.stderr
    assert "TC006" in combined, (
        f"--run-file should surface ruff's own diagnostic (TC006) for bad.py; got:\n{combined}"
    )


def test_run_file_is_read_only(strict_project: Path) -> None:
    """--run-file must NOT mutate the file (no --fix), on a file with a genuinely fixable rule."""
    target = strict_project / "ruff_fixable.py"
    shutil.copy(_FIXTURES / "ruff_fixable.py", target)
    before = hashlib.sha256(target.read_bytes()).hexdigest()
    result = _run_gate_file(str(target))
    # The fixture must actually trip a fixable rule, else the no-mutation assertion is vacuous.
    assert result.returncode == 1, (
        "ruff_fixable.py must trip a (fixable) ruff rule for this test to be meaningful; "
        f"rc={result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    after = hashlib.sha256(target.read_bytes()).hexdigest()
    assert before == after, (
        "--run-file modified the file; it must be read-only (no --fix)"
    )


def test_run_file_does_not_pollute_the_repo(strict_project: Path) -> None:
    """--run-file must not create ANY file/dir in the repo (e.g. ruff's .ruff_cache).

    The read-only invariant is "never touch the untrusted repo", not just "don't edit the target":
    ruff otherwise writes a .ruff_cache/ at the project root, which a per-write hook would litter
    into every repo on every save. Stronger than the per-file hash check.
    """
    target = strict_project / "good.py"
    shutil.copy(_FIXTURES / "good.py", target)
    before = {p.name for p in strict_project.iterdir()}
    _run_gate_file(str(target))
    after = {p.name for p in strict_project.iterdir()}
    assert after == before, (
        f"--run-file created entries in the repo: {sorted(after - before)}"
    )


def test_run_file_rejects_leading_dash(strict_project: Path) -> None:
    """A path beginning with '-' must be rejected (exit 2), never parsed as a ruff flag (M1)."""
    result = _run_gate_file("-rf")
    assert result.returncode == 2, (
        f"--run-file should exit 2 (usage) on a leading-dash arg; rc={result.returncode}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    # Prove the dash-rejection branch fired specifically (exit 2 is shared with file-not-found).
    assert "begins with '-'" in result.stderr, (
        f"expected the leading-dash refusal message; got stderr:\n{result.stderr}"
    )


def test_run_file_requires_a_path(strict_project: Path) -> None:
    """--run-file with no path is a usage error (exit 2), not a silent run."""
    result = subprocess.run(
        ["bash", str(_GATE), "--run-file"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2, (
        f"--run-file with no path should exit 2 (usage); rc={result.returncode}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def test_run_file_infra_failure_is_not_a_violation(strict_project: Path) -> None:
    """If ruff cannot be produced (unresolvable pin / offline), exit 2 — NOT 1 (red-team I4).

    uvx returns exit 1 on a resolution failure, which must NOT be conflated with ruff's own
    exit-1 'violations found'. A phantom violation on a clean file would train the model to
    ignore the advisory. Simulated via an unresolvable pin override.
    """
    import os

    target = strict_project / "good.py"
    shutil.copy(_FIXTURES / "good.py", target)
    env = dict(os.environ, WRITING_PYTHON_RUFF_PIN="99.99.99")
    result = _run_gate_file(str(target), env=env)
    assert result.returncode == 2, (
        "an unresolvable ruff pin must exit 2 (could-not-run), not 1 (violation); "
        f"rc={result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def test_run_file_hardening_flags_present() -> None:
    """Hardening contract: the ruff invocation keeps its K3/I4/M1 controls (catches removal).

    These are defense-in-depth + determinism controls, asserted structurally because the
    threat they guard (a redirected/varying tool fetch) cannot be triggered behaviorally here
    (uvx does not read repo-side uv config — see test_run_file_unaffected_by_repo_uv_config).
      * pinned `ruff@<ver>`           — deterministic; no "latest floods advisories" (I4)
      * `--no-config` + `--isolated`  — uv ignores ambient (user/global) config (K3 defense-in-depth)
      * `UV_NO_CONFIG=1`              — same, via env
      * ` -- `                        — arg separator so a path can't be parsed as a flag (M1)
      * `--no-cache`                   — ruff must not write .ruff_cache into the repo (read-only)
    (The no-`--fix` / file-unchanged invariant is covered behaviorally by test_run_file_is_read_only;
     the no-repo-pollution invariant by test_run_file_does_not_pollute_the_repo.)
    """
    body = _GATE.read_text()
    assert "ruff@${RUFF_PIN}" in body, "ruff must be version-pinned (I4)"
    assert "--no-config" in body, "uv isolation flags missing (K3)"
    assert "--isolated" in body, "uv isolation flags missing (K3)"
    assert "UV_NO_CONFIG=1" in body, "UV_NO_CONFIG isolation missing (K3)"
    assert "check --no-cache -- " in body, (
        "ruff must use --no-cache and the -- arg separator"
    )


def test_run_file_unaffected_by_repo_uv_config(strict_project: Path) -> None:
    """A hostile repo uv.toml cannot break or redirect the per-file gate.

    Honest scope: empirically `uvx` reads only operator config (~/.config/uv, UV_CONFIG_FILE),
    NOT the repo's cwd uv.toml / [tool.uv], so the red-team's K3 (repo→tool-fetch redirection)
    does not reproduce for the ruff path. This pins that property: a hostile uv.toml sitting in
    the repo (and as the process cwd) leaves a clean file's result at exit 0.
    """
    (strict_project / "uv.toml").write_text(
        'index-url = "https://example.invalid/this-index-does-not-exist/simple"\n'
    )
    target = strict_project / "good.py"
    shutil.copy(_FIXTURES / "good.py", target)
    result = _run_gate_file(str(target), cwd=strict_project)
    assert result.returncode == 0, (
        "a repo-side hostile uv.toml must not affect the per-file gate; "
        f"rc={result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
