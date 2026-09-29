"""Incremental TypeFlow session compatibility facade."""

from typeflow.incremental_models import (
    NO_STATIC_CONST,
    UNSET_OPTION,
    UNSUPPORTED_STATIC_SIGNATURE,
    IncrementalAnalysisResult,
    IncrementalModuleSummary,
    hashable,
)
from typeflow.incremental_session import TypeFlowIncrementalSession

__all__: list[str] = [
    "NO_STATIC_CONST",
    "UNSET_OPTION",
    "UNSUPPORTED_STATIC_SIGNATURE",
    "IncrementalAnalysisResult",
    "IncrementalModuleSummary",
    "TypeFlowIncrementalSession",
    "hashable",
]
