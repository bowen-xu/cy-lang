"""Value objects emitted by the exception ABI audits."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

__all__: list[str] = []


@dataclass(frozen=True)
class ResidualCategory:
    """表示工具层的 ResidualCategory 数据或行为。"""

    name: str
    paths: frozenset[str]
    reason: str


@dataclass(frozen=True)
class ResidualHit:
    """表示工具层的 ResidualHit 数据或行为。"""

    path: str
    line: int
    column: int
    token: str
    text: str
    category: str | None


@dataclass(frozen=True)
class LegacyApiUsageHit:
    """表示工具层的 LegacyApiUsageHit 数据或行为。"""

    path: str
    line: int
    column: int
    api: str
    usage: str
    allowed_paths: tuple[str, ...]


@dataclass(frozen=True)
class LegacyCallableAdapterInventoryHit:
    """表示工具层的 LegacyCallableAdapterInventoryHit 数据或行为。"""

    path: str
    line: int
    column: int
    symbol: str
    text: str


@dataclass(frozen=True)
class MirExceptionAbiFunction:
    """表示工具层的 MirExceptionAbiFunction 数据或行为。"""

    name: str
    mode: str
    uses_explicit_state: bool
    external: bool
    fallback_reason: str | None = None


@dataclass(frozen=True)
class IrLegacyMarkerFunction:
    """表示工具层的 IrLegacyMarkerFunction 数据或行为。"""

    name: str
    counts: Counter[str]


@dataclass(frozen=True)
class CyFileExceptionAbiAudit:
    """表示工具层的 CyFileExceptionAbiAudit 数据或行为。"""

    path: Path
    total_functions: int
    explicit_functions: tuple[MirExceptionAbiFunction, ...]
    marker_functions: tuple[IrLegacyMarkerFunction, ...]
    legacy_callable_storage_targets: tuple[str, ...] = ()
    error: str | None = None
