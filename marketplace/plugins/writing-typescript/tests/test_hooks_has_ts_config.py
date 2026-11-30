from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from conftest import PLUGIN_DIR

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT = PLUGIN_DIR / "hooks/common/has_ts_config.sh"


def _run(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), str(path)], capture_output=True, text=True
    )


def test_requires_nearest_package_tsconfig_and_eslint_config(tmp_path: Path) -> None:
    source = tmp_path / "src/file.ts"
    source.parent.mkdir()
    source.write_text("export {};\n", encoding="utf-8")
    assert _run(source).returncode != 0
    (tmp_path / "package.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "tsconfig.json").write_text("{}\n", encoding="utf-8")
    assert _run(source).returncode != 0
    (tmp_path / "eslint.config.mjs").write_text(
        "export default [];\n", encoding="utf-8"
    )
    assert _run(source).returncode == 0


def test_rejects_non_typescript_files(tmp_path: Path) -> None:
    source = tmp_path / "file.js"
    source.write_text("export {};\n", encoding="utf-8")
    assert _run(source).returncode != 0
