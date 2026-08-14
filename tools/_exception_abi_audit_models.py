"""Value objects emitted by the exception ABI audits."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

__all__: list[str] = []



@dataclass(frozen=True)
class ResidualCategory:
    name: str
    paths: frozenset[str]
    reason: str


@dataclass(frozen=True)
class ResidualHit:
    path: str
    line: int
    column: int
    token: str
    text: str
    category: str | None


@dataclass(frozen=True)
class LegacyApiUsageHit:
    path: str
    line: int
    column: int
    api: str
    usage: str
    allowed_paths: tuple[str, ...]


@dataclass(frozen=True)
class LegacyCallableAdapterInventoryHit:
    path: str
    line: int
    column: int
    symbol: str
    text: str


@dataclass(frozen=True)
class MirExceptionAbiFunction:
    name: str
    mode: str
    uses_explicit_state: bool
    external: bool
    fallback_reason: str | None = None


@dataclass(frozen=True)
class IrLegacyMarkerFunction:
    name: str
    counts: Counter[str]


@dataclass(frozen=True)
class CyFileExceptionAbiAudit:
    path: Path
    total_functions: int
    explicit_functions: tuple[MirExceptionAbiFunction, ...]
    marker_functions: tuple[IrLegacyMarkerFunction, ...]
    legacy_callable_storage_targets: tuple[str, ...] = ()
    error: str | None = None
