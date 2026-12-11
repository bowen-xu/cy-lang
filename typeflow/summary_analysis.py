"""TypeFlow summary iteration analysis context and lifecycle."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from typeflow.cfg_models import ControlFlowGraph
from typeflow.domain import AbstractValue, TypeEnv
from typeflow.engine_model import BlockResult, EffectContext
from typeflow.functions import FunctionDef, FunctionKey
from typeflow.model import Stmt

__all__: list[str] = [
    "SummaryAnalysisCallbacks",
    "analyze_summary_iteration",
]


@dataclass(frozen=True, slots=True)
class SummaryAnalysisCallbacks:
    """Hold explicit phase callbacks required for summary CFG analysis."""

    prepare_summary_parameters: Callable[
        [FunctionDef, FunctionKey, list[AbstractValue], TypeEnv], TypeEnv
    ]
    function_base_env: Callable[[FunctionDef], TypeEnv]
    build_cfg: Callable[[list[Stmt]], ControlFlowGraph]
    analyze_cfg: Callable[[ControlFlowGraph, TypeEnv], BlockResult]


def analyze_summary_iteration(
    *,
    function: FunctionDef,
    key: FunctionKey,
    args: list[AbstractValue],
    base_env: TypeEnv | None,
    resolved_return_annotation: str | None,
    active_summaries: set[FunctionKey],
    effect_stack: list[EffectContext],
    return_annotation_stack: list[str | None],
    callbacks: SummaryAnalysisCallbacks,
) -> tuple[BlockResult, TypeEnv, EffectContext]:
    """Run one pass of summary active-stack, parameter-environment, and CFG analysis."""

    active_summaries.add(key)
    effect_context = EffectContext(
        {param.name: index for index, param in enumerate(function.params)}
    )
    effect_stack.append(effect_context)
    return_annotation_stack.append(resolved_return_annotation)
    try:
        function_base_env = base_env or callbacks.function_base_env(function)
        env = callbacks.prepare_summary_parameters(
            function,
            key,
            args,
            function_base_env,
        )
        result = callbacks.analyze_cfg(
            callbacks.build_cfg(list(function.body)),
            env,
        )
    finally:
        _ = return_annotation_stack.pop()
        _ = effect_stack.pop()
        active_summaries.remove(key)
    return result, function_base_env, effect_context
