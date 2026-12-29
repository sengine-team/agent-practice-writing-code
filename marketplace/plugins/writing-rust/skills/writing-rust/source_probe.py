"""Read cargo's JSON events and report source attributes that allow the pedantic group away.

resolve_gate.sh runs this on stdin; its _source_group_status explains the probe and the tokens
printed here.
"""

from __future__ import annotations

import json
import sys
from typing import cast

# The exact `level(lint)` heads that mean "the whole pedantic group was allowed away".
# `warnings` is listed because it is the strictly broader hammer: it silences pedantic together
# with every other warn-level lint, so treating it as anything but the same violation would
# leave a one-word bypass of this check sitting in plain sight.
BLANKET = frozenset(
    f"{level}({lint})"
    for level in ("allow", "expect")
    for lint in ("clippy::pedantic", "warnings")
)


def main() -> None:
    finished = False
    found: set[str] = set()
    for event in map(_event, sys.stdin):
        reason = event.get("reason")
        if reason == "build-finished":
            finished = True
        elif reason == "compiler-message":
            message = _table(event.get("message"))
            if head := _blanket_head(message):
                found.add(f"  {_place(message)}  {head}")
    if not finished:
        print("probe-incomplete")
    elif found:
        print("source-group-allowed", *sorted(found), sep="\n")
    else:
        print("source-clean")


def _event(line: str) -> dict[str, object]:
    """Parse one line; anything that is not a JSON object is an empty event."""
    try:
        return _table(json.loads(line))
    except ValueError:
        return {}


def _table(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


def _blanket_head(message: dict[str, object]) -> str:
    """Return the `level(lint)` of a group-level allow, or "" for any other diagnostic."""
    if _table(message.get("code")).get("code") != "forbidden_lint_groups":
        return ""
    text = message.get("message")
    # "allow(clippy::pedantic) incompatible with previous forbid" -> "allow(clippy::pedantic)".
    head = text.split(" ", 1)[0] if isinstance(text, str) else ""
    return head if head in BLANKET else ""


def _place(message: dict[str, object]) -> str:
    spans = message.get("spans")
    for span in map(_table, cast("list[object]", spans) if isinstance(spans, list) else ()):
        if span.get("is_primary"):
            return f"{span.get('file_name')}:{span.get('line_start')}:{span.get('column_start')}"
    return "<unknown>"


if __name__ == "__main__":
    main()
