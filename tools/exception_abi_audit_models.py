"""Value objects emitted by the exception ABI audits."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

__all__: list[str] = []


@dataclass(frozen=True)
class ResidualCategory:
    """Represent tool-layer ResidualCategory data or behavior."""

    name: str
    paths: frozenset[str]
    reason: str


@dataclass(frozen=True)
class ResidualHit:
    """Represent tool-layer ResidualHit data or behavior."""

    path: str
    line: int
    column: int
    token: str
    text: str
    category: str | None


@dataclass(frozen=True)
class LegacyApiUsageHit:
    """Represent tool-layer LegacyApiUsageHit data or behavior."""

    path: str
    line: int
    column: int
    api: str
    usage: str
    allowed_paths: tuple[str, ...]


@dataclass(frozen=True)
class LegacyCallableAdapterInventoryHit:
    """Represent tool-layer LegacyCallableAdapterInventoryHit data or behavior."""

    path: str
    line: int
    column: int
    symbol: str
    text: str


@dataclass(frozen=True)
class MirExceptionAbiFunction:
    """Represent tool-layer MirExceptionAbiFunction data or behavior."""

    name: str
    mode: str
    uses_explicit_state: bool
    external: bool
    fallback_reason: str | None = None


@dataclass(frozen=True)
class IrLegacyMarkerFunction:
    """Represent tool-layer IrLegacyMarkerFunction data or behavior."""

    name: str
    counts: Counter[str]


@dataclass(frozen=True)
class CyFileExceptionAbiAudit:
    """Represent tool-layer CyFileExceptionAbiAudit data or behavior."""

    path: Path
    total_functions: int
    explicit_functions: tuple[MirExceptionAbiFunction, ...]
    marker_functions: tuple[IrLegacyMarkerFunction, ...]
    legacy_callable_storage_targets: tuple[str, ...] = ()
    error: str | None = None
