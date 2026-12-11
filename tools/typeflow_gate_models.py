"""Immutable configuration and result records for TypeFlow gates."""

from __future__ import annotations

from dataclasses import dataclass

__all__: list[str] = []


@dataclass(frozen=True)
class TypeFlowGate:
    """Represents TypeFlowGate data or behavior in the tools layer."""

    name: str
    category: str
    description: str
    command: tuple[str, ...]


@dataclass(frozen=True)
class TypeFlowGatePreset:
    """Represents TypeFlowGatePreset data or behavior in the tools layer."""

    name: str
    description: str
    gates: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()


@dataclass(frozen=True)
class TypeFlowGateRunRecord:
    """Represents TypeFlowGateRunRecord data or behavior in the tools layer."""

    name: str
    category: str
    description: str
    command: tuple[str, ...]
    returncode: int | None
    skipped: bool
    stdout: str
    stderr: str
