"""TypeFlow 增量分析的共享结果模型与稳定键工具。"""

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
    """保存模块摘要及其生成时的修订向量。"""

    module_name: str
    summary: ModuleSummary
    revisions: dict[str, int]
    dependency_signatures: dict[str, object]
    definitions_revision: int = 0
    options_revision: int = 0


@dataclass(frozen=True)
class IncrementalAnalysisResult:
    """保存一次会话级模块分析的结果。"""

    module_name: str
    result: TypeFlowResult
    reused_modules: tuple[str, ...]
    recomputed_modules: tuple[str, ...]
    revisions: dict[str, int]


def hashable(value: object) -> bool:
    """判断值是否可用于增量 summary 的稳定键。"""

    try:
        _ = hash(value)
    except TypeError:
        return False
    return True
