"""Port of test-typing-advanced.bash — verify key topics appear in python-typing-advanced.md."""

from __future__ import annotations

import pytest
from conftest import SKILL_DIR

_DOC_TEXT = (SKILL_DIR / "python-typing-advanced.md").read_text()


@pytest.mark.parametrize(
    "topic",
    [
        "TypeVar",
        "Variance",
        "Protocol",
        "overload",
        "ParamSpec",
        "TypeGuard",
        "TYPE_CHECKING",
    ],
)
def test_topic_present(topic: str) -> None:
    assert topic in _DOC_TEXT, f"missing topic in python-typing-advanced.md: {topic}"
