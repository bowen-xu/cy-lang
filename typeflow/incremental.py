"""Incremental TypeFlow session over module-level summaries.

The core engine is already incremental inside a CFG through its worklist.  This
module adds the next granularity: a reusable session that tracks module import
dependencies, invalidates affected module summaries after edits, and reuses
clean summaries between requests.
"""
from __future__ import annotations

import ast
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.domain import AbstractValue, TypeEnv, TypeSet
from typeflow.engine import TypeFlowEngine, TypeFlowResult
from typeflow.functions import (
    FunctionDef,
    FunctionKey,
    FunctionSummary,
    ModuleDef,
    ModuleSummary,
    module_import_dependencies,
)
from typeflow.model import Stmt
from typeflow.policy import TypeFlowPolicy
from typeflow.types import type_members_from_storage_type

_UNSUPPORTED_STATIC_SIGNATURE = object()
_NO_STATIC_CONST = object()
_UNSET_OPTION = object()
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

def _hashable(value: object) -> bool:
    try:
        hash(value)
    except TypeError:
        return False
    return True

from ._incremental_session_part_01 import _TypeFlowIncrementalSessionPart01
from ._incremental_session_part_02 import _TypeFlowIncrementalSessionPart02
from ._incremental_session_part_03 import _TypeFlowIncrementalSessionPart03


class TypeFlowIncrementalSession(
    _TypeFlowIncrementalSessionPart01,
    _TypeFlowIncrementalSessionPart02,
    _TypeFlowIncrementalSessionPart03,
):
    """通过有界职责分片组合原有 TypeFlowIncrementalSession 行为。"""
