"""The defect corpus compiles and carries exactly seventeen numbered defects."""

from __future__ import annotations

import re
from typing import Final

from conftest import FIXTURES_DIR, requires_cargo, run_cargo

CORPUS: Final = FIXTURES_DIR / "corpus"
_DEFECT_FN: Final = re.compile(r"^pub fn defect_(\d{2})_", re.MULTILINE)


def test_corpus_declares_seventeen_numbered_defects() -> None:
    source = (CORPUS / "src" / "lib.rs").read_text(encoding="utf-8")
    numbers = [int(match) for match in _DEFECT_FN.findall(source)]
    assert numbers == list(range(1, 18))


@requires_cargo
def test_corpus_compiles() -> None:
    result = run_cargo("check", "--manifest-path", str(CORPUS / "Cargo.toml"))
    assert result.returncode == 0, result.stderr
