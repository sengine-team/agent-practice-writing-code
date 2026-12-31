"""`load_components` rejects malformed registries."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from components import load_components, run_component_tests

if TYPE_CHECKING:
    from pathlib import Path


def _registry(tmp_path: Path, body: str, plugins: tuple[str, ...] = ("a", "b")) -> Path:
    for name in plugins:
        (tmp_path / "marketplace" / "plugins" / name).mkdir(parents=True)
    path = tmp_path / "components.toml"
    path.write_text(body)
    return path


def test_loads_in_registry_order(tmp_path: Path) -> None:
    path = _registry(
        tmp_path,
        '[[plugin]]\nname = "b"\ntest = ["true"]\n[[plugin]]\nname = "a"\ntest = ["x", "y"]\n',
    )
    got = load_components(path)
    assert [c.name for c in got] == ["b", "a"]
    assert got[1].test_command == ("x", "y")


def test_duplicate_names_rejected(tmp_path: Path) -> None:
    path = _registry(
        tmp_path,
        '[[plugin]]\nname = "a"\ntest = ["t"]\n[[plugin]]\nname = "a"\ntest = ["t"]\n',
    )
    with pytest.raises(ValueError, match="duplicate plugin name: a"):
        load_components(path)


def test_unknown_plugin_field_rejected(tmp_path: Path) -> None:
    path = _registry(tmp_path, '[[plugin]]\nname = "a"\ntest = ["t"]\nextra = 1\n')
    with pytest.raises(ValueError, match="unknown fields: \\['extra'\\]"):
        load_components(path)


def test_unknown_top_level_field_rejected(tmp_path: Path) -> None:
    path = _registry(tmp_path, 'other = 1\n[[plugin]]\nname = "a"\ntest = ["t"]\n')
    with pytest.raises(ValueError, match="unknown top-level fields"):
        load_components(path)


@pytest.mark.parametrize("item", ["../outside/run.sh", "/etc/passwd", "~/x", ".."])
def test_command_paths_outside_repo_rejected(tmp_path: Path, item: str) -> None:
    path = _registry(
        tmp_path, f'[[plugin]]\nname = "a"\ntest = ["{item}"]\n', plugins=("a",)
    )
    with pytest.raises(ValueError, match="path outside repository"):
        load_components(path)


def test_command_paths_inside_repo_allowed(tmp_path: Path) -> None:
    path = _registry(
        tmp_path, '[[plugin]]\nname = "a"\ntest = ["scripts/run.sh"]\n', plugins=("a",)
    )
    assert load_components(path)[0].test_command == ("scripts/run.sh",)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("", "missing \\[\\[plugin\\]\\]"),
        ("plugin = []\n", "must not be empty"),
        ("plugin = 3\n", "array of tables"),
        ('[[plugin]]\ntest = ["t"]\n', "name must be a non-empty string"),
        ('[[plugin]]\nname = "a"\n', "test must be a non-empty array"),
        ('[[plugin]]\nname = "a"\ntest = [1]\n', "non-empty string"),
        ('[[plugin]]\nname = "ghost"\ntest = ["t"]\n', "root missing"),
        ("not toml [", "invalid TOML"),
    ],
)
def test_malformed_registries_rejected(tmp_path: Path, body: str, message: str) -> None:
    path = _registry(tmp_path, body, plugins=("a",))
    with pytest.raises(ValueError, match=message):
        load_components(path)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_components(tmp_path / "components.toml")


def test_run_component_tests_preserves_order_isolates_tmpdir_and_first_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 'first' waits for 'second' via a file barrier, proving concurrency while
    # verifying deterministic registry-order output, isolated TMPDIR, and first-error rc.
    worker = tmp_path / "worker.py"
    worker.write_text(
        "\n".join(
            [
                "import os, pathlib, sys, time",
                "name, rc_s, marker_s, mode = sys.argv[1:5]",
                "marker = pathlib.Path(marker_s)",
                "if mode == 'wait':",
                "    deadline = time.monotonic() + 5.0",
                "    while not marker.exists() and time.monotonic() < deadline:",
                "        time.sleep(0.01)",
                "    assert marker.exists(), 'workers did not run concurrently'",
                "else:",
                "    marker.write_text('ok')",
                "print(f'ran:{name}:tmpdir={os.environ[\"TMPDIR\"]}')",
                "sys.exit(int(rc_s))",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    entries = [
        ("first", 0, "wait"),
        ("second", 3, "signal"),
        ("third", 7, "signal"),
    ]
    body = "".join(
        f'[[plugin]]\nname = "{name}"\n'
        f"test = {json.dumps(['python3', 'worker.py', name, str(rc), 'fast.done', mode])}\n"
        for name, rc, mode in entries
    )
    registry = _registry(tmp_path, body, plugins=("first", "second", "third"))
    rc = run_component_tests(registry, repo_root=tmp_path, max_workers=3)
    assert rc == 3
    lines = capsys.readouterr().out.splitlines()
    assert [line for line in lines if line.startswith("==> ")] == [
        "==> first",
        "==> second",
        "==> third",
    ]
    tmpdirs = [line.split("tmpdir=", 1)[1] for line in lines if "tmpdir=" in line]
    assert len(tmpdirs) == 3
    assert len(set(tmpdirs)) == 3


def test_run_component_tests_rejects_invalid_max_workers(tmp_path: Path) -> None:
    registry = _registry(
        tmp_path,
        '[[plugin]]\nname = "a"\ntest = ["true"]\n',
        plugins=("a",),
    )
    with pytest.raises(ValueError, match="max_workers"):
        run_component_tests(registry, repo_root=tmp_path, max_workers=0)
