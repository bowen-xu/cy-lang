"""Neutral result model for the TypeFlow fixture runner."""

from __future__ import annotations

from dataclasses import dataclass

__all__: list[str] = ["FixtureOutcome"]


@dataclass(frozen=True)
class FixtureOutcome:
    """Describe the stable output of a JSON fixture."""

    name: str
    return_type: str | None
    bindings: dict[str, str]
    diagnostics: tuple[str, ...]
