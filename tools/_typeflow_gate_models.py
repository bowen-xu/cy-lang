"""Immutable configuration and result records for TypeFlow gates."""

from __future__ import annotations

from dataclasses import dataclass

__all__: list[str] = []



@dataclass(frozen=True)
class TypeFlowGate:
    name: str
    category: str
    description: str
    command: tuple[str, ...]


@dataclass(frozen=True)
class TypeFlowGatePreset:
    name: str
    description: str
    gates: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()


@dataclass(frozen=True)
class TypeFlowGateRunRecord:
    name: str
    category: str
    description: str
    command: tuple[str, ...]
    returncode: int | None
    skipped: bool
    stdout: str
    stderr: str
