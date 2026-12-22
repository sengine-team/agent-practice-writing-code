# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_explicit.py.tmpl
# Regenerate with: just hooks
"""Which of the [gate] table's key groups a project declared, for gate_discovery.py.

Imported by gate_discovery.py from the same folder; it runs nothing itself.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from gate_profiles import GENERIC_KEYS, LEGACY_KEYS, ExplicitError

if TYPE_CHECKING:
    from collections.abc import Mapping


def gate_strings(gate: Mapping[str, object], keys: tuple[str, ...]) -> dict[str, str]:
    """The non-empty values of *keys* in [gate]; any value that is not a string is an error."""
    found: dict[str, str] = {}
    for key in keys:
        value = gate.get(key, "")
        if not isinstance(value, str):
            raise ExplicitError(f"[gate] {key} must be a string")
        if value:
            found[key] = value
    return found


def explicit_selection(
    gate: Mapping[str, object], lang: str, *, legacy_present: bool
) -> tuple[dict[str, str], dict[str, str]] | None:
    """The (named runner, command keys) a [gate] table picks, or None when it picks neither."""
    given = gate_strings(gate, GENERIC_KEYS)
    if legacy_present:
        if given:
            raise ExplicitError(
                "[gate] cannot mix makefile, justfile or script keys with command keys"
            )
        return None
    named = gate_strings(gate, ("makefile", "justfile"))
    if lang != "typescript" and any(k in gate for k in LEGACY_KEYS):
        raise ExplicitError(
            "[gate] *_script keys name package.json scripts; they apply to the typescript plugin only"
        )
    if not named and not given:
        return None
    if named and given:
        raise ExplicitError("[gate] cannot mix makefile or justfile with command keys")
    if len(named) > 1:
        raise ExplicitError("[gate] names both a makefile and a justfile")
    return named, given
