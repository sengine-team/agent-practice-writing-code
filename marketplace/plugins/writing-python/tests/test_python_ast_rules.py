"""Deterministic Python AST and diff-scoped suppression rule pack tests."""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from conftest import SKILL_DIR, TESTS_DIR

if TYPE_CHECKING:
    from pathlib import Path

_CHECKER = SKILL_DIR / "check_python_ast.py"
_GATE = SKILL_DIR / "resolve_gate.sh"


def _run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_CHECKER), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=cwd,
    )


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True,
        capture_output=True,
    )


@pytest.mark.parametrize(
    ("rule", "source"),
    [
        ("bare-suppression", "x = 1  # type: ignore\n"),
        ("bare-suppression", "x = 1  # pyright: ignore\n"),
        ("bare-suppression", "x = 1  # noqa\n"),
        ("file-blanket-suppression", "# ruff: noqa\nx = 1\n"),
        ("file-blanket-suppression", "# pyright: reportAny=false\nx = 1\n"),
        ("suppression-no-reason", "x = 1  # pyright: ignore[reportAny]\n"),
        ("suppression-no-reason", "x = 1  # noqa: F401\n"),
        ("broad-contextlib-suppress", "import contextlib\nwith contextlib.suppress(Exception):\n    pass\n"),
        ("broad-contextlib-suppress", "from contextlib import suppress\nwith suppress(BaseException):\n    pass\n"),
        ("import-time-io", "from pathlib import Path\nDATA = Path('a.txt').read_text(encoding='utf-8')\n"),
        ("import-time-io", "import requests\nRESP = requests.get('https://example.invalid', timeout=5)\n"),
        ("dict-str-any", "from typing import Any\ndef f(payload: dict[str, Any]) -> None:\n    pass\n"),
        ("high-arity-positional", "def f(a: int, b: int, c: int, d: int, e: int) -> int:\n    return a\n"),
        ("high-arity-positional", "def f(a: int = 1, b: int = 2, c: int = 3) -> int:\n    return a\n"),
        ("property-io", "from pathlib import Path\nclass R:\n    @property\n    def text(self) -> str:\n        return Path('a').read_text(encoding='utf-8')\n"),
        ("open-missing-encoding", "from pathlib import Path\ndef f(p: Path) -> str:\n    return p.read_text()\n"),
        ("open-missing-encoding", "def f(p: str) -> str:\n    with open(p) as fh:\n        return fh.read()\n"),
        ("mutate-while-iterating", "def f(xs: list[int]) -> None:\n    for x in xs:\n        xs.remove(x)\n"),
        ("mutate-while-iterating", "def f(d: dict[str, int]) -> None:\n    for k in d:\n        del d[k]\n"),
        ("list-groupby", "from itertools import groupby\ndef f(xs: list[int]) -> object:\n    return list(groupby(xs))\n"),
        ("live-setdefault", "def f(d: dict[str, object], k: str) -> object:\n    return d.setdefault(k, make(k))\n"),
    ],
)
def test_ast_rule_flags_violation(tmp_path: Path, rule: str, source: str) -> None:
    target = tmp_path / "sample.py"
    target.write_text(source, encoding="utf-8")
    res = _run(str(target))
    assert res.returncode == 1, f"expected {rule} finding:\n{res.stdout}\n{res.stderr}"
    assert rule in res.stdout


@pytest.mark.parametrize(
    "source",
    [
        "s = '# type: ignore # noqa'\n",
        "x = 1  # pyright: ignore[reportUnknownMemberType]  # untyped third-party SDK\n",
        "from contextlib import suppress\nwith suppress(FileNotFoundError):\n    pass\n",
        "from pathlib import Path\nif __name__ == '__main__':\n    Path('a').read_text(encoding='utf-8')\n",
        "import tomllib\nfrom typing import Any\ndef parse(raw: str) -> str:\n    data: dict[str, Any] = tomllib.loads(raw)\n    return str(data['k'])\n",
        "def connect(host: str, port: int, *, timeout: float = 5.0, tls: bool = True, retry: int = 3) -> None:\n    pass\n",
        "def read_bin(p: str) -> bytes:\n    with open(p, 'rb') as fh:\n        return fh.read()\n",
        "def f(xs: list[int]) -> None:\n    for x in list(xs):\n        xs.remove(x)\n",
        "def f(d: dict[str, list[int]], k: str) -> list[int]:\n    return d.setdefault(k, list())\n",
    ],
)
def test_ast_rules_zero_false_positives(tmp_path: Path, source: str) -> None:
    target = tmp_path / "clean.py"
    target.write_text(source, encoding="utf-8")
    res = _run(str(target))
    assert res.returncode == 0, f"unexpected finding:\n{res.stdout}\n{res.stderr}"


def test_good_fixture_passes_ast_checker() -> None:
    res = _run(str(TESTS_DIR / "fixtures" / "good.py"))
    assert res.returncode == 0, res.stdout


def test_changed_since_scopes_to_new_lines_and_untracked_files(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(tmp_path, "init", "-q", "repo")
    legacy = repo / "legacy.py"
    legacy.write_text("x = 1  # type: ignore\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "base")
    assert _run("--changed-since", "HEAD", str(repo)).returncode == 0
    legacy.write_text("x = 1  # type: ignore\ny = 2  # noqa\n", encoding="utf-8")
    added = repo / "added.py"
    added.write_text("z = 3  # pyright: ignore[reportAny]\n", encoding="utf-8")
    res = _run("--changed-since", "HEAD", str(repo))
    assert res.returncode == 1
    assert "legacy.py:2: bare-suppression" in res.stdout
    assert "legacy.py:1:" not in res.stdout
    assert "added.py:1: suppression-no-reason" in res.stdout
    bad_rev = _run("--changed-since", "no-such-rev", str(repo))
    assert bad_rev.returncode == 2


def test_only_suppressions_and_non_git_fallback(tmp_path: Path) -> None:
    target = tmp_path / "m.py"
    target.write_text("from itertools import groupby\nx = list(groupby([]))\n", encoding="utf-8")
    assert _run("--only-suppressions", str(target)).returncode == 0
    res = _run("--changed-since", "HEAD", str(target))
    assert res.returncode == 1
    assert "not in a git work tree" in res.stderr


def test_resolve_gate_run_fails_on_ast_violation(strict_project: Path) -> None:
    (strict_project / "swallow.py").write_text(
        "from __future__ import annotations\n\nimport contextlib\n\n\ndef f() -> None:\n"
        "    with contextlib.suppress(Exception):\n        pass\n",
        encoding="utf-8",
    )
    res = subprocess.run(["bash", str(_GATE), "--run", str(strict_project)], capture_output=True, text=True, check=False)
    assert res.returncode == 1
    assert "broad-contextlib-suppress" in res.stdout
