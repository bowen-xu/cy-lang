"""Define explicit recursion state for exception catch binding analysis."""

from __future__ import annotations

from dataclasses import dataclass, field

__all__: list[str] = [
    "ExceptionRecordAliasState",
    "ExceptionRecordIdentityState",
    "RecordIdentityVisitKey",
]

RecordIdentityVisitKey = tuple[int, str]


@dataclass(slots=True)
class ExceptionRecordAliasState:
    """Maintain name aliases, container aliases, and invalid aliases for record views."""

    record_names: set[str] = field(default_factory=set)
    container_names: set[str] = field(default_factory=set)
    invalid_aliases: set[str] = field(default_factory=set)
    sources: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class ExceptionRecordIdentityState:
    """Maintain active names and recursion visited sets for record identity flow."""

    record_names: set[str] = field(default_factory=set)
    visiting: set[RecordIdentityVisitKey] = field(default_factory=set)
