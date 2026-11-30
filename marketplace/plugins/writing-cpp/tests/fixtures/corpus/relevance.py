"""Which clang-tidy diagnostics count as catching each corpus defect.

The table is the tidy column of the ``R`` relevance table from the 2026-10-19 writing-cpp
research (``aggregate.py``). A defect counts as caught only when a diagnostic names it, so the
corpus-wide noise (``misc-use-internal-linkage`` and similar) never earns credit. Defects that
tidy cannot name (d05, d12, d13, d14, ...) have no entry. This module reads no result files and
runs nothing.
"""

from __future__ import annotations

import re
from typing import Final

SUFFIX: Final = ",-warnings-as-errors"

RELEVANCE: Final[dict[str, re.Pattern[str]]] = {
    "d01": re.compile(r"dangling-handle|StackAddress"),
    "d02": re.compile(r"use-after-move"),
    "d03": re.compile(r"virtual-class-destructor"),
    "d04": re.compile(r"narrowing-conversions"),
    "d06": re.compile(r"unchecked-optional-access"),
    "d07": re.compile(r"slicing"),
    "d08": re.compile(r"owning-memory|NewDeleteLeaks"),
    "d09": re.compile(r"cstyle-cast|avoid-c-style-cast"),
    "d10": re.compile(r"unused-return-value"),
    "d11": re.compile(r"cert-err33-c"),
    "d16": re.compile(r"member-init|UndefReturn"),
    "d17": re.compile(r"StackAddressEscape"),
    "d21": re.compile(r"StackAddressEscape"),
    "d22": re.compile(r"unnecessary-value-param"),
    "d23": re.compile(r"pro-type-const-cast"),
    "d27": re.compile(r"undefined-memory-manipulation"),
    "d28": re.compile(r"empty-catch"),
    "d29": re.compile(r"special-member-functions|NewDelete"),
    "d31": re.compile(r"use-override"),
    "d33": re.compile(r"err34-c"),
    "d34": re.compile(r"VirtualCall"),
    "d35": re.compile(r"NullDereference"),
    "d36": re.compile(r"NewDelete"),
    "d37": re.compile(r"avoid-const-or-ref-data-members"),
    "d38": re.compile(r"assignment-in-if-condition"),
    "d40": re.compile(r"integer-division"),
    "d41": re.compile(r"move-const-arg"),
    "d42": re.compile(r"for-range-copy"),
    "d43": re.compile(r"analyzer-core.uninitialized.Assign|use-default-member-init"),
    "d47": re.compile(r"exception-escape"),
}


def tidy_catches(results: dict[str, list[str]]) -> set[str]:
    """The corpus files whose tidy diagnostics include one that names the defect.

    *results* maps a corpus file stem (``d01_dangling_string_view``) to the check names it
    produced, each possibly carrying the ``,-warnings-as-errors`` suffix tidy prints.
    """
    caught: set[str] = set()
    for stem, checks in results.items():
        pattern = RELEVANCE.get(stem[:3])
        if pattern is None:
            continue
        names = [check.removesuffix(SUFFIX) for check in checks]
        if any(pattern.search(name) for name in names):
            caught.add(stem)
    return caught
