"""Shared result models and stable-key utilities for incremental TypeFlow analysis."""

from __future__ import annotations

from dataclasses import dataclass

from typeflow.engine import TypeFlowResult
from typeflow.functions import ModuleSummary

__all__: list[str] = [
    "NO_STATIC_CONST",
    "UNSET_OPTION",
    "UNSUPPORTED_STATIC_SIGNATURE",
    "IncrementalAnalysisResult",
    "IncrementalModuleSummary",
    "hashable",
]


UNSUPPORTED_STATIC_SIGNATURE = object()
NO_STATIC_CONST = object()
UNSET_OPTION = object()


@dataclass(frozen=True)
class IncrementalModuleSummary:
    """Store a module summary along with the revision vector at generation time."""

    module_name: str
    summary: ModuleSummary
    revisions: dict[str, int]
    dependency_signatures: dict[str, object]
    definitions_revision: int = 0
    options_revision: int = 0


@dataclass(frozen=True)
class IncrementalAnalysisResult:
    """Store the result of a session-level module analysis."""

    module_name: str
    result: TypeFlowResult
    reused_modules: tuple[str, ...]
    recomputed_modules: tuple[str, ...]
    revisions: dict[str, int]


def hashable(value: object) -> bool:
    """Return whether a value can serve as a stable key for incremental summaries."""

    try:
        _ = hash(value)
    except TypeError:
        return False
    return True
