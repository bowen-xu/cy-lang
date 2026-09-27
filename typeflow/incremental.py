"""Incremental TypeFlow session over module-level summaries.

The core engine is already incremental inside a CFG through its worklist.  This
module adds the next granularity: a reusable session that tracks module import
dependencies, invalidates affected module summaries after edits, and reuses
clean summaries between requests.
"""

from __future__ import annotations

from dataclasses import dataclass

from typeflow.engine import TypeFlowResult
from typeflow.functions import (
    ModuleSummary,
)

__all__: list[str] = [
    "NO_STATIC_CONST",
    "UNSET_OPTION",
    "UNSUPPORTED_STATIC_SIGNATURE",
    "IncrementalAnalysisResult",
    "IncrementalModuleSummary",
    "TypeFlowIncrementalSession",
    "hashable",
]

UNSUPPORTED_STATIC_SIGNATURE = object()
NO_STATIC_CONST = object()
UNSET_OPTION = object()


@dataclass(frozen=True)
class IncrementalModuleSummary:
    """Cached module summary plus the revision vector that produced it."""

    module_name: str
    summary: ModuleSummary
    revisions: dict[str, int]
    dependency_signatures: dict[str, object]
    definitions_revision: int = 0
    options_revision: int = 0


@dataclass(frozen=True)
class IncrementalAnalysisResult:
    """Result of a session-level module analysis."""

    module_name: str
    result: TypeFlowResult
    reused_modules: tuple[str, ...]
    recomputed_modules: tuple[str, ...]
    revisions: dict[str, int]


def hashable(value: object) -> bool:
    """判断值是否可用于增量 summary 的稳定键。"""

    try:
        hash(value)
    except TypeError:
        return False
    return True


from .incremental_session_part_01 import TypeFlowIncrementalSessionPart01
from .incremental_session_part_02 import TypeFlowIncrementalSessionPart02
from .incremental_session_part_03 import TypeFlowIncrementalSessionPart03


class TypeFlowIncrementalSession(
    TypeFlowIncrementalSessionPart01,
    TypeFlowIncrementalSessionPart02,
    TypeFlowIncrementalSessionPart03,
):
    """通过有界职责分片组合原有 TypeFlowIncrementalSession 行为。"""
