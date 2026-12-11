"""Validate and parse the committed agent-hash registry file."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from json_io import is_object_dict, is_object_list

if TYPE_CHECKING:
    from pathlib import Path

SCHEMA = 1
_DIGEST_LEN = 64


class AgentHashRegistry(TypedDict):
    schema: int
    agents: dict[str, list[str]]


def parse_registry(raw: object, *, path: Path) -> AgentHashRegistry:
    if not is_object_dict(raw):
        raise ValueError(f"{path}: root must be a JSON object")
    unknown = sorted(set(raw) - {"schema", "agents"})
    if unknown:
        raise ValueError(f"{path}: unknown top-level fields: {unknown}")
    if "schema" not in raw or "agents" not in raw:
        raise ValueError(f"{path}: required keys are 'schema' and 'agents'")

    schema = raw["schema"]
    if not isinstance(schema, int) or isinstance(schema, bool):
        raise ValueError(f"{path}: schema must be an integer")
    if schema != SCHEMA:
        raise ValueError(f"{path}: unsupported schema {schema}; expected {SCHEMA}")

    agents_raw = raw["agents"]
    if not is_object_dict(agents_raw):
        raise ValueError(f"{path}: agents must be a JSON object")

    agents: dict[str, list[str]] = {}
    for rel, digests_raw in agents_raw.items():
        if not rel:
            raise ValueError(f"{path}: agent paths must be non-empty strings")
        digests = _parse_digest_list(digests_raw, path=path, rel=rel)
        agents[rel] = digests

    if list(agents) != sorted(agents):
        raise ValueError(f"{path}: agent paths must be bytewise-sorted")

    return {"schema": schema, "agents": agents}


def _parse_digest_list(raw: object, *, path: Path, rel: str) -> list[str]:
    if not is_object_list(raw):
        raise ValueError(f"{path}: digests for {rel} must be a list")
    digests: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            raise ValueError(f"{path}: digests for {rel} must be strings")
        if (
            len(item) != _DIGEST_LEN
            or item != item.lower()
            or any(c not in "0123456789abcdef" for c in item)
        ):
            raise ValueError(
                f"{path}: digest for {rel} must be lowercase 64-char sha256: {item!r}"
            )
        if item in seen:
            raise ValueError(f"{path}: duplicate digest for {rel}: {item}")
        seen.add(item)
        digests.append(item)
    if digests != sorted(digests):
        raise ValueError(f"{path}: digests for {rel} must be sorted")
    return digests
