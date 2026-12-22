"""Bad fixture: each item violates a CONFIG-ENFORCED §3 rule; must FAIL basedpyright strict."""

from typing import cast


class Base:
    def label(self) -> str:
        return "base"


class Child(Base):
    def label(self) -> str:  # §3.1 missing @override -> reportImplicitOverride
        return "child"


def total(values):  # §3.6 unannotated param -> reportMissingParameterType
    return sum(values)


def first(items: list) -> object:  # §3.5 bare list -> reportMissingTypeArgument
    return items[0]


def five(x: int) -> int:
    return cast(int, x)  # §3.2 unnecessary cast -> reportUnnecessaryCast
