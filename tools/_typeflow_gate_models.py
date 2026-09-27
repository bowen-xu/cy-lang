"""Immutable configuration and result records for TypeFlow gates."""

from __future__ import annotations

from dataclasses import dataclass

__all__: list[str] = []


@dataclass(frozen=True)
class TypeFlowGate:
    """表示工具层的 TypeFlowGate 数据或行为。"""

    name: str
    category: str
    description: str
    command: tuple[str, ...]


@dataclass(frozen=True)
class TypeFlowGatePreset:
    """表示工具层的 TypeFlowGatePreset 数据或行为。"""

    name: str
    description: str
    gates: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()


@dataclass(frozen=True)
class TypeFlowGateRunRecord:
    """表示工具层的 TypeFlowGateRunRecord 数据或行为。"""

    name: str
    category: str
    description: str
    command: tuple[str, ...]
    returncode: int | None
    skipped: bool
    stdout: str
    stderr: str
