"""TypeFlow function-summary solving responsibilities."""

from __future__ import annotations

__all__ = ["SummarySolver"]

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    BindingFact,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_analysis import AnalysisOrchestrationHost
from typeflow.engine_helpers import (
    summary_param_contained_object_id,
    summary_param_local_ref_id,
    summary_param_object_id,
)
from typeflow.engine_initialization import EngineInitializationHost
from typeflow.engine_model import (
    BlockResult,
    EffectContext,
    TypeFlowError,
)
from typeflow.engine_summary_joins import SummaryJoinsHost
from typeflow.engine_summary_writes import SummaryWritesHost
from typeflow.external_function_summary_phase import (
    ExternalFunctionSummaryHost,
    ExternalFunctionSummaryPhase,
)
from typeflow.functions import (
    EffectSet,
    FunctionDef,
    FunctionKey,
    FunctionSummary,
    SummaryStatus,
)


@dataclass(frozen=True, slots=True)
class _SummaryDeleteState:
    """保存一轮 summary 求解后的 parameter delete 集合。"""

    current_param_deletes: frozenset[int]
    next_param_deletes: frozenset[int]
    next_maybe_param_deletes: frozenset[int]
    next_param_field_deletes: frozenset[tuple[int, tuple[str, ...]]]
    next_param_index_deletes: frozenset[tuple[int, object]]
    next_param_field_index_deletes: frozenset[
        tuple[int, tuple[str, ...], object]
    ]
    next_param_index_field_deletes: frozenset[
        tuple[int, object, tuple[str, ...]]
    ]
    next_param_field_index_field_deletes: frozenset[
        tuple[int, tuple[str, ...], object, tuple[str, ...]]
    ]
    next_maybe_param_field_deletes: frozenset[tuple[int, tuple[str, ...]]]
    next_maybe_param_index_deletes: frozenset[tuple[int, object]]
    next_maybe_param_field_index_deletes: frozenset[
        tuple[int, tuple[str, ...], object]
    ]
    next_maybe_param_index_field_deletes: frozenset[
        tuple[int, object, tuple[str, ...]]
    ]
    next_maybe_param_field_index_field_deletes: frozenset[
        tuple[int, tuple[str, ...], object, tuple[str, ...]]
    ]


_GlobalWrites = dict[str, BindingFact]
_ParamFieldWrites = dict[tuple[int, str], AbstractValue]
_ParamIndexWrites = dict[tuple[int, object], AbstractValue]
_ParamFieldIndexWrites = dict[tuple[int, tuple[str, ...], object], AbstractValue]
_ParamIndexFieldWrites = dict[tuple[int, object, tuple[str, ...]], AbstractValue]
_ParamFieldIndexFieldWrites = dict[
    tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue
]


@dataclass(frozen=True, slots=True)
class _SummaryWriteState:
    """保存一轮 summary 求解的 definite/maybe write 集合。"""

    current_global_writes: _GlobalWrites
    next_global_writes: _GlobalWrites
    current_captured_writes: _GlobalWrites
    next_captured_writes: _GlobalWrites
    current_param_field_writes: _ParamFieldWrites
    next_param_field_writes: _ParamFieldWrites
    current_maybe_param_field_writes: _ParamFieldWrites
    next_maybe_param_field_writes: _ParamFieldWrites
    current_param_index_writes: _ParamIndexWrites
    next_param_index_writes: _ParamIndexWrites
    current_maybe_param_index_writes: _ParamIndexWrites
    next_maybe_param_index_writes: _ParamIndexWrites
    current_param_field_index_writes: _ParamFieldIndexWrites
    next_param_field_index_writes: _ParamFieldIndexWrites
    current_maybe_param_field_index_writes: _ParamFieldIndexWrites
    next_maybe_param_field_index_writes: _ParamFieldIndexWrites
    current_param_index_field_writes: _ParamIndexFieldWrites
    next_param_index_field_writes: _ParamIndexFieldWrites
    current_maybe_param_index_field_writes: _ParamIndexFieldWrites
    next_maybe_param_index_field_writes: _ParamIndexFieldWrites
    current_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    next_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    current_maybe_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    next_maybe_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    current_maybe_param_contained_field_writes: _ParamFieldWrites
    next_maybe_param_contained_field_writes: _ParamFieldWrites


@dataclass(frozen=True, slots=True)
class _SummaryNestedWriteState:
    """保存一轮深层 parameter write 路径的 definite/maybe 结果。"""

    current_param_index_field_writes: _ParamIndexFieldWrites
    next_param_index_field_writes: _ParamIndexFieldWrites
    current_maybe_param_index_field_writes: _ParamIndexFieldWrites
    next_maybe_param_index_field_writes: _ParamIndexFieldWrites
    current_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    next_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    current_maybe_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    next_maybe_param_field_index_field_writes: _ParamFieldIndexFieldWrites
    current_maybe_param_contained_field_writes: _ParamFieldWrites
    next_maybe_param_contained_field_writes: _ParamFieldWrites


@dataclass(frozen=True, slots=True)
class _SummaryDirectWriteState:
    """保存 global/captured 与一层 parameter write 的合并结果。"""

    current_global_writes: _GlobalWrites
    next_global_writes: _GlobalWrites
    current_captured_writes: _GlobalWrites
    next_captured_writes: _GlobalWrites
    current_param_field_writes: _ParamFieldWrites
    next_param_field_writes: _ParamFieldWrites
    current_maybe_param_field_writes: _ParamFieldWrites
    next_maybe_param_field_writes: _ParamFieldWrites
    current_param_index_writes: _ParamIndexWrites
    next_param_index_writes: _ParamIndexWrites
    current_maybe_param_index_writes: _ParamIndexWrites
    next_maybe_param_index_writes: _ParamIndexWrites
    current_param_field_index_writes: _ParamFieldIndexWrites
    next_param_field_index_writes: _ParamFieldIndexWrites
    current_maybe_param_field_index_writes: _ParamFieldIndexWrites
    next_maybe_param_field_index_writes: _ParamFieldIndexWrites


class _SummarySolverHost(
    AnalysisOrchestrationHost,
    EngineInitializationHost,
    ExternalFunctionSummaryHost,
    SummaryJoinsHost,
    SummaryWritesHost,
    Protocol,
):
    """summary 收敛阶段访问的显式状态与职责协作边界。"""

    current_module: str | None = None
    _active_summaries: set[FunctionKey]
    _effect_stack: list[EffectContext]
    _return_annotation_stack: list[str | None]

    _solve_external_function_summary: Callable[
        [FunctionDef, FunctionSummary], AbstractValue
    ]
    _initialize_summary_metadata: Callable[[FunctionDef, FunctionSummary], None]
    _analyze_summary_iteration: Callable[
        ...,
        tuple[BlockResult, TypeEnv, EffectContext],
    ]
    _normalize_summary_return_value: Callable[
        [FunctionDef, BlockResult, str | None], AbstractValue
    ]
    _join_summary_global_and_captured_writes: Callable[
        ...,
        tuple[
            dict[str, BindingFact],
            dict[str, BindingFact],
            dict[str, BindingFact],
            dict[str, BindingFact],
        ],
    ]
    _join_summary_param_field_writes: Callable[
        ...,
        tuple[
            dict[tuple[int, str], AbstractValue],
            dict[tuple[int, str], AbstractValue],
            dict[tuple[int, str], AbstractValue],
            dict[tuple[int, str], AbstractValue],
        ],
    ]
    _join_summary_param_index_writes: Callable[
        ...,
        tuple[
            dict[tuple[int, object], AbstractValue],
            dict[tuple[int, object], AbstractValue],
            dict[tuple[int, object], AbstractValue],
            dict[tuple[int, object], AbstractValue],
        ],
    ]
    _join_summary_param_field_index_writes: Callable[
        ...,
        tuple[
            dict[tuple[int, tuple[str, ...], object], AbstractValue],
            dict[tuple[int, tuple[str, ...], object], AbstractValue],
            dict[tuple[int, tuple[str, ...], object], AbstractValue],
            dict[tuple[int, tuple[str, ...], object], AbstractValue],
        ],
    ]
    _prepare_summary_parameters: Callable[
        [FunctionDef, FunctionKey, list[AbstractValue], TypeEnv], TypeEnv
    ]
    _copy_summary_effect_state: Callable[[FunctionSummary, FunctionSummary], None]
    _build_next_summary: Callable[
        [
            FunctionSummary,
            AbstractValue,
            EffectSet,
            _SummaryWriteState,
            _SummaryDeleteState,
            dict[tuple[str, str], AbstractValue],
            dict[tuple[str, str], AbstractValue],
        ],
        FunctionSummary,
    ]

    _check_assignable: Callable[[str, AbstractValue], None]
    _coerce_value_for_declared_storage: Callable[
        [str, AbstractValue], AbstractValue
    ]
    _effect_subset: Callable[[EffectSet, EffectSet], bool]
    _param_const_value: Callable[[object, str | None, AbstractValue], object]
    _is_param_ref_boundary: Callable[[str | None, AbstractValue], bool]
    _effective_param_annotation: Callable[[object, AbstractValue], str | None]

    _direct_return_param_field: Callable[
        [FunctionDef], tuple[int, str] | None
    ]
    _direct_return_param_field_path: Callable[
        [FunctionDef], tuple[int, tuple[str, ...]] | None
    ]
    _direct_return_param_field_index: Callable[
        [FunctionDef], tuple[int, tuple[str, ...], object] | None
    ]
    _direct_return_param_field_index_param: Callable[
        [FunctionDef], tuple[int, tuple[str, ...], int] | None
    ]
    _direct_return_param_field_index_param_field: Callable[
        [FunctionDef], tuple[int, tuple[str, ...], int, tuple[str, ...]] | None
    ]
    _direct_return_param_field_index_field: Callable[
        [FunctionDef], tuple[int, tuple[str, ...], object, tuple[str, ...]] | None
    ]
    _direct_return_param_index: Callable[
        [FunctionDef], tuple[int, object] | None
    ]
    _direct_return_param_index_param: Callable[
        [FunctionDef], tuple[int, int] | None
    ]
    _direct_return_param_index_param_field: Callable[
        [FunctionDef], tuple[int, int, tuple[str, ...]] | None
    ]
    _direct_return_param_index_field: Callable[
        [FunctionDef], tuple[int, object, tuple[str, ...]] | None
    ]
    _direct_return_deref_param: Callable[[FunctionDef], int | None]

    _global_writes_from_result: Callable[
        [TypeEnv, TypeEnv], dict[str, BindingFact]
    ]
    _captured_writes_from_result: Callable[
        [TypeEnv, TypeEnv], dict[str, BindingFact]
    ]
    _return_field_writes_from_result: Callable[..., dict[tuple[str, str], AbstractValue]]
    _param_contained_field_writes_from_result: Callable[..., dict[tuple[int, str], AbstractValue]]
    _param_deletes_from_result: Callable[..., frozenset[int]]
    _param_child_deletes_from_result: Callable[
        ...,
        tuple[
            frozenset[tuple[int, tuple[str, ...]]],
            frozenset[tuple[int, object]],
            frozenset[tuple[int, tuple[str, ...], object]],
            frozenset[tuple[int, object, tuple[str, ...]]],
            frozenset[tuple[int, tuple[str, ...], object, tuple[str, ...]]],
        ],
    ]
    _join_summary_param_deletes: Callable[..., _SummaryDeleteState]
    _join_summary_writes: Callable[..., _SummaryWriteState]
    _join_summary_nested_writes: Callable[..., _SummaryNestedWriteState]
    _join_summary_direct_writes: Callable[..., _SummaryDirectWriteState]
    _join_global_writes: Callable[
        [dict[str, BindingFact], dict[str, BindingFact]], dict[str, BindingFact]
    ]
    _join_field_writes: Callable[
        [dict[tuple[int, str], AbstractValue], dict[tuple[int, str], AbstractValue]],
        dict[tuple[int, str], AbstractValue],
    ]
    _join_index_writes: Callable[
        [dict[tuple[int, object], AbstractValue], dict[tuple[int, object], AbstractValue]],
        dict[tuple[int, object], AbstractValue],
    ]
    _join_field_index_writes: Callable[
        [
            dict[tuple[int, tuple[str, ...], object], AbstractValue],
            dict[tuple[int, tuple[str, ...], object], AbstractValue],
        ],
        dict[tuple[int, tuple[str, ...], object], AbstractValue],
    ]
    _join_index_field_writes: Callable[
        [
            dict[tuple[int, object, tuple[str, ...]], AbstractValue],
            dict[tuple[int, object, tuple[str, ...]], AbstractValue],
        ],
        dict[tuple[int, object, tuple[str, ...]], AbstractValue],
    ]
    _join_field_index_field_writes: Callable[
        [
            dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
            dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
        ],
        dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
    ]
    _join_return_field_writes: Callable[
        [dict[tuple[str, str], AbstractValue], dict[tuple[str, str], AbstractValue]],
        dict[tuple[str, str], AbstractValue],
    ]
    _join_summary_return_field_writes: Callable[..., tuple[
        dict[tuple[str, str], AbstractValue],
        dict[tuple[str, str], AbstractValue],
    ]]
    _param_field_writes_from_result: Callable[
        ..., dict[tuple[int, str], AbstractValue]
    ]
    _param_index_writes_from_result: Callable[
        ..., dict[tuple[int, object], AbstractValue]
    ]
    _param_field_index_writes_from_result: Callable[
        ..., dict[tuple[int, tuple[str, ...], object], AbstractValue]
    ]
    _param_index_field_writes_from_result: Callable[
        ..., dict[tuple[int, object, tuple[str, ...]], AbstractValue]
    ]
    _param_field_index_field_writes_from_result: Callable[
        ...,
        dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
    ]
    _function_base_env: Callable[[FunctionDef], TypeEnv]


class SummarySolver(ExternalFunctionSummaryPhase):
    """求解函数 summary 并合并返回值、effects 与递归状态。"""

    current_module: str | None = None

    def _solve_function_summary(
        self: _SummarySolverHost,
        function: FunctionDef,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        base_env: TypeEnv | None = None,
    ) -> AbstractValue:
        summary = self._summaries[key]
        previous_module = self.current_module
        try:
            if function.module is not None:
                self.current_module = function.module
            if function.external:
                return self._solve_external_function_summary(function, summary)
            self._initialize_summary_metadata(function, summary)
            resolved_return_annotation = self._resolve_annotation(
                function.return_annotation
            )
            for iteration in range(self.max_summary_iterations):
                previous = summary.return_value
                summary.status = SummaryStatus.IN_PROGRESS
                summary.iterations = iteration + 1
                result, function_base_env, effect_context = (
                    self._analyze_summary_iteration(
                        function,
                        key,
                        args,
                        base_env,
                        resolved_return_annotation,
                    )
                )
                return_value = self._normalize_summary_return_value(
                    function, result, resolved_return_annotation
                )
                write_state = self._join_summary_writes(
                    key=key,
                    effect_context=effect_context,
                    effect_env=result.effect_env,
                    function_base_env=function_base_env,
                    summary=summary,
                )
                delete_state = self._join_summary_param_deletes(
                    key=key,
                    effect_context=effect_context,
                    effect_env=result.effect_env,
                    summary=summary,
                )
                inferred_effects = effect_context.effects.join(
                    EffectSet(deletes_params=delete_state.current_param_deletes)
                )
                summary_effects = inferred_effects
                if function.declared_effects is not None:
                    if not self._effect_subset(
                        inferred_effects, function.declared_effects
                    ):
                        raise TypeFlowError(
                            f"function '{function.name}' effects exceed declared effect contract"
                        )
                    summary_effects = function.declared_effects
                (
                    return_field_writes,
                    maybe_return_field_writes,
                ) = self._join_summary_return_field_writes(
                    key=key,
                    return_value=return_value,
                    result=result,
                    summary=summary,
                    write_state=write_state,
                )
                next_summary = self._build_next_summary(
                    summary,
                    previous.join(
                        return_value, max_members=self.max_variant_members
                    ),
                    summary.effects.join(summary_effects),
                    write_state,
                    delete_state,
                    return_field_writes,
                    maybe_return_field_writes,
                )
                if next_summary == summary:
                    summary.status = SummaryStatus.SOLVED
                    return summary.return_value
                self._copy_summary_effect_state(summary, next_summary)
            summary.status = SummaryStatus.FAILED
            message = (
                f"function summary '{function.name}' did not converge after "
                + f"{self.max_summary_iterations} iteration(s)"
            )
            raise TypeFlowError(message)
        finally:
            self.current_module = previous_module

    def _build_next_summary(
        self,
        summary: FunctionSummary,
        return_value: AbstractValue,
        effects: EffectSet,
        write_state: _SummaryWriteState,
        delete_state: _SummaryDeleteState,
        return_field_writes: dict[tuple[str, str], AbstractValue],
        maybe_return_field_writes: dict[tuple[str, str], AbstractValue],
    ) -> FunctionSummary:
        """将一次 iteration 的写入与删除状态安装到 summary 快照。"""

        next_summary = replace(summary)
        next_summary.return_value = return_value
        next_summary.effects = effects
        next_summary.global_writes = write_state.next_global_writes
        next_summary.captured_writes = write_state.next_captured_writes
        next_summary.param_field_writes = write_state.next_param_field_writes
        next_summary.maybe_param_field_writes = write_state.next_maybe_param_field_writes
        next_summary.param_index_writes = write_state.next_param_index_writes
        next_summary.maybe_param_index_writes = write_state.next_maybe_param_index_writes
        next_summary.param_field_index_writes = write_state.next_param_field_index_writes
        next_summary.maybe_param_field_index_writes = (
            write_state.next_maybe_param_field_index_writes
        )
        next_summary.param_index_field_writes = write_state.next_param_index_field_writes
        next_summary.maybe_param_index_field_writes = (
            write_state.next_maybe_param_index_field_writes
        )
        next_summary.param_field_index_field_writes = (
            write_state.next_param_field_index_field_writes
        )
        next_summary.maybe_param_field_index_field_writes = (
            write_state.next_maybe_param_field_index_field_writes
        )
        next_summary.maybe_param_contained_field_writes = (
            write_state.next_maybe_param_contained_field_writes
        )
        next_summary.return_field_writes = return_field_writes
        next_summary.maybe_return_field_writes = maybe_return_field_writes
        next_summary.param_deletes = delete_state.next_param_deletes
        next_summary.maybe_param_deletes = delete_state.next_maybe_param_deletes
        next_summary.param_field_deletes = delete_state.next_param_field_deletes
        next_summary.param_index_deletes = delete_state.next_param_index_deletes
        next_summary.param_field_index_deletes = delete_state.next_param_field_index_deletes
        next_summary.param_index_field_deletes = delete_state.next_param_index_field_deletes
        next_summary.param_field_index_field_deletes = (
            delete_state.next_param_field_index_field_deletes
        )
        next_summary.maybe_param_field_deletes = delete_state.next_maybe_param_field_deletes
        next_summary.maybe_param_index_deletes = delete_state.next_maybe_param_index_deletes
        next_summary.maybe_param_field_index_deletes = (
            delete_state.next_maybe_param_field_index_deletes
        )
        next_summary.maybe_param_index_field_deletes = (
            delete_state.next_maybe_param_index_field_deletes
        )
        next_summary.maybe_param_field_index_field_deletes = (
            delete_state.next_maybe_param_field_index_field_deletes
        )
        return next_summary

    def _join_summary_writes(
        self: _SummarySolverHost,
        *,
        key: FunctionKey,
        effect_context: EffectContext,
        effect_env: TypeEnv,
        function_base_env: TypeEnv,
        summary: FunctionSummary,
    ) -> _SummaryWriteState:
        """Extract and join all definite/maybe parameter write facts."""

        direct_writes = self._join_summary_direct_writes(
            key=key,
            effect_context=effect_context,
            effect_env=effect_env,
            function_base_env=function_base_env,
            summary=summary,
        )
        nested_writes = self._join_summary_nested_writes(
            key=key,
            effect_context=effect_context,
            effect_env=effect_env,
            summary=summary,
        )
        return _SummaryWriteState(
            current_global_writes=direct_writes.current_global_writes,
            next_global_writes=direct_writes.next_global_writes,
            current_captured_writes=direct_writes.current_captured_writes,
            next_captured_writes=direct_writes.next_captured_writes,
            current_param_field_writes=direct_writes.current_param_field_writes,
            next_param_field_writes=direct_writes.next_param_field_writes,
            current_maybe_param_field_writes=direct_writes.current_maybe_param_field_writes,
            next_maybe_param_field_writes=direct_writes.next_maybe_param_field_writes,
            current_param_index_writes=direct_writes.current_param_index_writes,
            next_param_index_writes=direct_writes.next_param_index_writes,
            current_maybe_param_index_writes=direct_writes.current_maybe_param_index_writes,
            next_maybe_param_index_writes=direct_writes.next_maybe_param_index_writes,
            current_param_field_index_writes=direct_writes.current_param_field_index_writes,
            next_param_field_index_writes=direct_writes.next_param_field_index_writes,
            current_maybe_param_field_index_writes=(
                direct_writes.current_maybe_param_field_index_writes
            ),
            next_maybe_param_field_index_writes=(
                direct_writes.next_maybe_param_field_index_writes
            ),
            current_param_index_field_writes=nested_writes.current_param_index_field_writes,
            next_param_index_field_writes=nested_writes.next_param_index_field_writes,
            current_maybe_param_index_field_writes=(
                nested_writes.current_maybe_param_index_field_writes
            ),
            next_maybe_param_index_field_writes=(
                nested_writes.next_maybe_param_index_field_writes
            ),
            current_param_field_index_field_writes=(
                nested_writes.current_param_field_index_field_writes
            ),
            next_param_field_index_field_writes=(
                nested_writes.next_param_field_index_field_writes
            ),
            current_maybe_param_field_index_field_writes=(
                nested_writes.current_maybe_param_field_index_field_writes
            ),
            next_maybe_param_field_index_field_writes=(
                nested_writes.next_maybe_param_field_index_field_writes
            ),
            current_maybe_param_contained_field_writes=(
                nested_writes.current_maybe_param_contained_field_writes
            ),
            next_maybe_param_contained_field_writes=(
                nested_writes.next_maybe_param_contained_field_writes
            ),
        )

    def _join_summary_direct_writes(
        self: _SummarySolverHost,
        *,
        key: FunctionKey,
        effect_context: EffectContext,
        effect_env: TypeEnv,
        function_base_env: TypeEnv,
        summary: FunctionSummary,
    ) -> _SummaryDirectWriteState:
        """合并 global/captured 与一层 parameter writes。"""

        (
            current_global_writes,
            next_global_writes,
            current_captured_writes,
            next_captured_writes,
        ) = self._join_summary_global_and_captured_writes(
            function_base_env,
            effect_env,
            summary.global_writes,
            summary.captured_writes,
        )
        (
            current_param_field_writes,
            next_param_field_writes,
            current_maybe_param_field_writes,
            next_maybe_param_field_writes,
        ) = self._join_summary_param_field_writes(
            key,
            effect_env,
            summary.param_field_writes,
            summary.maybe_param_field_writes,
        )
        (
            current_param_index_writes,
            next_param_index_writes,
            current_maybe_param_index_writes,
            next_maybe_param_index_writes,
        ) = self._join_summary_param_index_writes(
            effect_context,
            effect_env,
            summary.param_index_writes,
            summary.maybe_param_index_writes,
        )
        (
            current_param_field_index_writes,
            next_param_field_index_writes,
            current_maybe_param_field_index_writes,
            next_maybe_param_field_index_writes,
        ) = self._join_summary_param_field_index_writes(
            effect_context,
            effect_env,
            summary.param_field_index_writes,
            summary.maybe_param_field_index_writes,
        )
        return _SummaryDirectWriteState(
            current_global_writes=current_global_writes,
            next_global_writes=next_global_writes,
            current_captured_writes=current_captured_writes,
            next_captured_writes=next_captured_writes,
            current_param_field_writes=current_param_field_writes,
            next_param_field_writes=next_param_field_writes,
            current_maybe_param_field_writes=current_maybe_param_field_writes,
            next_maybe_param_field_writes=next_maybe_param_field_writes,
            current_param_index_writes=current_param_index_writes,
            next_param_index_writes=next_param_index_writes,
            current_maybe_param_index_writes=current_maybe_param_index_writes,
            next_maybe_param_index_writes=next_maybe_param_index_writes,
            current_param_field_index_writes=current_param_field_index_writes,
            next_param_field_index_writes=next_param_field_index_writes,
            current_maybe_param_field_index_writes=(
                current_maybe_param_field_index_writes
            ),
            next_maybe_param_field_index_writes=(
                next_maybe_param_field_index_writes
            ),
        )

    def _join_summary_nested_writes(
        self: _SummarySolverHost,
        *,
        key: FunctionKey,
        effect_context: EffectContext,
        effect_env: TypeEnv,
        summary: FunctionSummary,
    ) -> _SummaryNestedWriteState:
        """合并 index/field-index/contained 的深层 parameter writes。"""

        current_param_index_field_writes = self._param_index_field_writes_from_result(
            effect_context.param_indices, effect_env
        )
        current_maybe_param_index_field_writes = self._param_index_field_writes_from_result(
            effect_context.param_indices, effect_env, include_maybe=True
        )
        current_param_field_index_field_writes = (
            self._param_field_index_field_writes_from_result(
                effect_context.param_indices, effect_env
            )
        )
        current_maybe_param_field_index_field_writes = (
            self._param_field_index_field_writes_from_result(
                effect_context.param_indices, effect_env, include_maybe=True
            )
        )
        current_maybe_param_contained_field_writes = (
            self._param_contained_field_writes_from_result(
                key, effect_env, include_maybe=True
            )
        )
        return _SummaryNestedWriteState(
            current_param_index_field_writes=current_param_index_field_writes,
            next_param_index_field_writes=self._join_index_field_writes(
                summary.param_index_field_writes, current_param_index_field_writes
            ),
            current_maybe_param_index_field_writes=current_maybe_param_index_field_writes,
            next_maybe_param_index_field_writes=self._join_index_field_writes(
                summary.maybe_param_index_field_writes,
                current_maybe_param_index_field_writes,
            ),
            current_param_field_index_field_writes=current_param_field_index_field_writes,
            next_param_field_index_field_writes=self._join_field_index_field_writes(
                summary.param_field_index_field_writes,
                current_param_field_index_field_writes,
            ),
            current_maybe_param_field_index_field_writes=(
                current_maybe_param_field_index_field_writes
            ),
            next_maybe_param_field_index_field_writes=(
                self._join_field_index_field_writes(
                    summary.maybe_param_field_index_field_writes,
                    current_maybe_param_field_index_field_writes,
                )
            ),
            current_maybe_param_contained_field_writes=(
                current_maybe_param_contained_field_writes
            ),
            next_maybe_param_contained_field_writes=self._join_field_writes(
                summary.maybe_param_contained_field_writes,
                current_maybe_param_contained_field_writes,
            ),
        )

    def _join_summary_param_deletes(
        self: _SummarySolverHost,
        *,
        key: FunctionKey,
        effect_context: EffectContext,
        effect_env: TypeEnv,
        summary: FunctionSummary,
    ) -> _SummaryDeleteState:
        """Extract and join definite and maybe parameter delete effects."""

        current_param_deletes = self._param_deletes_from_result(key, effect_env)
        current_maybe_param_deletes = self._param_deletes_from_result(
            key,
            effect_env,
            include_maybe=True,
        )
        (
            current_param_field_deletes,
            current_param_index_deletes,
            current_param_field_index_deletes,
            current_param_index_field_deletes,
            current_param_field_index_field_deletes,
        ) = self._param_child_deletes_from_result(
            effect_context.param_indices,
            effect_env,
        )
        (
            current_maybe_param_field_deletes,
            current_maybe_param_index_deletes,
            current_maybe_param_field_index_deletes,
            current_maybe_param_index_field_deletes,
            current_maybe_param_field_index_field_deletes,
        ) = self._param_child_deletes_from_result(
            effect_context.param_indices,
            effect_env,
            include_maybe=True,
        )
        return _SummaryDeleteState(
            current_param_deletes=current_param_deletes,
            next_param_deletes=summary.param_deletes | current_param_deletes,
            next_maybe_param_deletes=(
                summary.maybe_param_deletes | current_maybe_param_deletes
            ),
            next_param_field_deletes=(
                summary.param_field_deletes | current_param_field_deletes
            ),
            next_param_index_deletes=(
                summary.param_index_deletes | current_param_index_deletes
            ),
            next_param_field_index_deletes=(
                summary.param_field_index_deletes
                | current_param_field_index_deletes
            ),
            next_param_index_field_deletes=(
                summary.param_index_field_deletes
                | current_param_index_field_deletes
            ),
            next_param_field_index_field_deletes=(
                summary.param_field_index_field_deletes
                | current_param_field_index_field_deletes
            ),
            next_maybe_param_field_deletes=(
                summary.maybe_param_field_deletes
                | current_maybe_param_field_deletes
            ),
            next_maybe_param_index_deletes=(
                summary.maybe_param_index_deletes
                | current_maybe_param_index_deletes
            ),
            next_maybe_param_field_index_deletes=(
                summary.maybe_param_field_index_deletes
                | current_maybe_param_field_index_deletes
            ),
            next_maybe_param_index_field_deletes=(
                summary.maybe_param_index_field_deletes
                | current_maybe_param_index_field_deletes
            ),
            next_maybe_param_field_index_field_deletes=(
                summary.maybe_param_field_index_field_deletes
                | current_maybe_param_field_index_field_deletes
            ),
        )

    def _join_summary_return_field_writes(
        self: _SummarySolverHost,
        *,
        key: FunctionKey,
        return_value: AbstractValue,
        result: BlockResult,
        summary: FunctionSummary,
        write_state: _SummaryWriteState,
    ) -> tuple[
        dict[tuple[str, str], AbstractValue],
        dict[tuple[str, str], AbstractValue],
    ]:
        """Join definite and maybe return-field writes from one summary iteration."""

        current_global_writes = write_state.current_global_writes
        current_captured_writes = write_state.current_captured_writes
        current_param_field_writes = write_state.current_param_field_writes
        current_param_index_writes = write_state.current_param_index_writes
        current_param_field_index_writes = (
            write_state.current_param_field_index_writes
        )
        current_param_index_field_writes = (
            write_state.current_param_index_field_writes
        )
        current_param_field_index_field_writes = (
            write_state.current_param_field_index_field_writes
        )
        current_maybe_param_field_writes = (
            write_state.current_maybe_param_field_writes
        )
        current_maybe_param_index_writes = (
            write_state.current_maybe_param_index_writes
        )
        current_maybe_param_field_index_writes = (
            write_state.current_maybe_param_field_index_writes
        )
        current_maybe_param_index_field_writes = (
            write_state.current_maybe_param_index_field_writes
        )
        current_maybe_param_field_index_field_writes = (
            write_state.current_maybe_param_field_index_field_writes
        )
        current_maybe_param_contained_field_writes = (
            write_state.current_maybe_param_contained_field_writes
        )

        current_return_field_writes = self._return_field_writes_from_result(
            key,
            return_value,
            result.effect_env,
            extra_roots=(
                *current_param_field_writes.values(),
                *current_param_index_writes.values(),
                *current_param_field_index_writes.values(),
                *current_param_index_field_writes.values(),
                *current_param_field_index_field_writes.values(),
                *(binding.value for binding in current_global_writes.values()),
                *(binding.value for binding in current_captured_writes.values()),
            ),
        )
        next_return_field_writes = self._join_return_field_writes(
            summary.return_field_writes,
            current_return_field_writes,
        )
        current_maybe_return_field_writes = self._return_field_writes_from_result(
            key,
            return_value,
            result.effect_env,
            extra_roots=(
                *current_maybe_param_field_writes.values(),
                *current_maybe_param_index_writes.values(),
                *current_maybe_param_field_index_writes.values(),
                *current_maybe_param_index_field_writes.values(),
                *current_maybe_param_field_index_field_writes.values(),
                *current_maybe_param_contained_field_writes.values(),
                *(binding.value for binding in current_global_writes.values()),
                *(binding.value for binding in current_captured_writes.values()),
            ),
            include_maybe=True,
        )
        next_maybe_return_field_writes = self._join_return_field_writes(
            summary.maybe_return_field_writes,
            current_maybe_return_field_writes,
        )
        return next_return_field_writes, next_maybe_return_field_writes

    def _copy_summary_effect_state(
        self: _SummarySolverHost,
        target: FunctionSummary,
        source: FunctionSummary,
    ) -> None:
        """复制一轮 convergence 计算产生的 effect state。"""
        target.return_value = source.return_value
        target.effects = source.effects
        target.global_writes = source.global_writes
        target.captured_writes = source.captured_writes
        target.param_field_writes = source.param_field_writes
        target.maybe_param_field_writes = source.maybe_param_field_writes
        target.param_index_writes = source.param_index_writes
        target.maybe_param_index_writes = source.maybe_param_index_writes
        target.param_field_index_writes = source.param_field_index_writes
        target.maybe_param_field_index_writes = source.maybe_param_field_index_writes
        target.param_index_field_writes = source.param_index_field_writes
        target.maybe_param_index_field_writes = source.maybe_param_index_field_writes
        target.param_field_index_field_writes = source.param_field_index_field_writes
        target.maybe_param_field_index_field_writes = (
            source.maybe_param_field_index_field_writes
        )
        target.maybe_param_contained_field_writes = (
            source.maybe_param_contained_field_writes
        )
        target.return_field_writes = source.return_field_writes
        target.maybe_return_field_writes = source.maybe_return_field_writes
        target.param_deletes = source.param_deletes
        target.maybe_param_deletes = source.maybe_param_deletes
        target.param_field_deletes = source.param_field_deletes
        target.param_index_deletes = source.param_index_deletes
        target.param_field_index_deletes = source.param_field_index_deletes
        target.param_index_field_deletes = source.param_index_field_deletes
        target.param_field_index_field_deletes = source.param_field_index_field_deletes
        target.maybe_param_field_deletes = source.maybe_param_field_deletes
        target.maybe_param_index_deletes = source.maybe_param_index_deletes
        target.maybe_param_field_index_deletes = source.maybe_param_field_index_deletes
        target.maybe_param_index_field_deletes = source.maybe_param_index_field_deletes
        target.maybe_param_field_index_field_deletes = (
            source.maybe_param_field_index_field_deletes
        )

    def _join_summary_global_and_captured_writes(
        self: _SummarySolverHost,
        function_base_env: TypeEnv,
        effect_env: TypeEnv,
        previous_global_writes: dict[str, BindingFact],
        previous_captured_writes: dict[str, BindingFact],
    ) -> tuple[
        dict[str, BindingFact],
        dict[str, BindingFact],
        dict[str, BindingFact],
        dict[str, BindingFact],
    ]:
        """提取并合并 global/captured writes 两类共享环境 effect。"""
        current_global_writes = self._global_writes_from_result(
            function_base_env, effect_env
        )
        next_global_writes = self._join_global_writes(
            previous_global_writes, current_global_writes
        )
        current_captured_writes = self._captured_writes_from_result(
            function_base_env, effect_env
        )
        next_captured_writes = self._join_global_writes(
            previous_captured_writes, current_captured_writes
        )
        return (
            current_global_writes,
            next_global_writes,
            current_captured_writes,
            next_captured_writes,
        )

    def _join_summary_param_field_writes(
        self: _SummarySolverHost,
        key: FunctionKey,
        effect_env: TypeEnv,
        previous_writes: dict[tuple[int, str], AbstractValue],
        previous_maybe_writes: dict[tuple[int, str], AbstractValue],
    ) -> tuple[
        dict[tuple[int, str], AbstractValue],
        dict[tuple[int, str], AbstractValue],
        dict[tuple[int, str], AbstractValue],
        dict[tuple[int, str], AbstractValue],
    ]:
        """提取并合并参数字段必写/可能写 facts。"""
        current_writes = self._param_field_writes_from_result(key, effect_env)
        next_writes = self._join_field_writes(previous_writes, current_writes)
        current_maybe_writes = self._param_field_writes_from_result(
            key, effect_env, include_maybe=True
        )
        next_maybe_writes = self._join_field_writes(
            previous_maybe_writes, current_maybe_writes
        )
        return current_writes, next_writes, current_maybe_writes, next_maybe_writes

    def _join_summary_param_index_writes(
        self: _SummarySolverHost,
        effect_context: EffectContext,
        effect_env: TypeEnv,
        previous_writes: dict[tuple[int, object], AbstractValue],
        previous_maybe_writes: dict[tuple[int, object], AbstractValue],
    ) -> tuple[
        dict[tuple[int, object], AbstractValue],
        dict[tuple[int, object], AbstractValue],
        dict[tuple[int, object], AbstractValue],
        dict[tuple[int, object], AbstractValue],
    ]:
        """提取并合并参数 index 必写/可能写 facts。"""
        current_writes = self._param_index_writes_from_result(
            effect_context.param_indices, effect_env
        )
        next_writes = self._join_index_writes(previous_writes, current_writes)
        current_maybe_writes = self._param_index_writes_from_result(
            effect_context.param_indices, effect_env, include_maybe=True
        )
        next_maybe_writes = self._join_index_writes(
            previous_maybe_writes, current_maybe_writes
        )
        return current_writes, next_writes, current_maybe_writes, next_maybe_writes

    def _join_summary_param_field_index_writes(
        self: _SummarySolverHost,
        effect_context: EffectContext,
        effect_env: TypeEnv,
        previous_writes: dict[tuple[int, tuple[str, ...], object], AbstractValue],
        previous_maybe_writes: dict[tuple[int, tuple[str, ...], object], AbstractValue],
    ) -> tuple[
        dict[tuple[int, tuple[str, ...], object], AbstractValue],
        dict[tuple[int, tuple[str, ...], object], AbstractValue],
        dict[tuple[int, tuple[str, ...], object], AbstractValue],
        dict[tuple[int, tuple[str, ...], object], AbstractValue],
    ]:
        """提取并合并参数 field-index 必写/可能写 facts。"""
        current_writes = self._param_field_index_writes_from_result(
            effect_context.param_indices, effect_env
        )
        next_writes = self._join_field_index_writes(previous_writes, current_writes)
        current_maybe_writes = self._param_field_index_writes_from_result(
            effect_context.param_indices, effect_env, include_maybe=True
        )
        next_maybe_writes = self._join_field_index_writes(
            previous_maybe_writes, current_maybe_writes
        )
        return current_writes, next_writes, current_maybe_writes, next_maybe_writes

    def _initialize_summary_metadata(
        self: _SummarySolverHost,
        function: FunctionDef,
        summary: FunctionSummary,
    ) -> None:
        """从函数声明准备 summary 的返回与参数 metadata。"""
        summary.return_param = function.declared_return_param
        summary.return_param_contained = function.declared_return_param_contained
        summary.return_param_field = (
            function.declared_return_param_field
            or self._direct_return_param_field(function)
        )
        summary.return_param_field_path = (
            function.declared_return_param_field_path
            or self._direct_return_param_field_path(function)
        )
        summary.return_param_field_index = self._direct_return_param_field_index(function)
        if function.declared_return_param_field_index is not None:
            summary.return_param_field_index = function.declared_return_param_field_index
        summary.return_param_field_index_param = (
            function.declared_return_param_field_index_param
            or self._direct_return_param_field_index_param(function)
        )
        summary.return_param_field_index_param_field = (
            function.declared_return_param_field_index_param_field
            or self._direct_return_param_field_index_param_field(function)
        )
        summary.return_param_field_index_field = (
            function.declared_return_param_field_index_field
            or self._direct_return_param_field_index_field(function)
        )
        summary.return_param_contained_field = function.declared_return_param_contained_field
        summary.return_param_index = (
            function.declared_return_param_index
            or self._direct_return_param_index(function)
        )
        summary.return_param_index_param = (
            function.declared_return_param_index_param
            or self._direct_return_param_index_param(function)
        )
        summary.return_param_index_param_field = (
            function.declared_return_param_index_param_field
            or self._direct_return_param_index_param_field(function)
        )
        summary.return_param_index_field = (
            function.declared_return_param_index_field
            or self._direct_return_param_index_field(function)
        )
        summary.return_deref_param = function.declared_return_deref_param
        if summary.return_deref_param is None:
            summary.return_deref_param = self._direct_return_deref_param(function)
        summary.param_names = tuple(param.name for param in function.params)

    def _prepare_summary_parameters(
        self: _SummarySolverHost,
        function: FunctionDef,
        key: FunctionKey,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        """将调用参数规范化为 summary 的占位对象与局部环境。"""
        current = env
        for index, (param, arg) in enumerate(zip(function.params, args, strict=True)):
            original_arg = arg
            param_annotation = self._resolve_annotation(
                self._effective_param_annotation(param, arg)
            )
            if param_annotation is not None:
                self._check_assignable(param_annotation, arg)
                arg = self._coerce_value_for_declared_storage(param_annotation, arg)
            object_placeholder_ids = (
                frozenset({summary_param_object_id(key, index)})
                if arg.object_ids
                else frozenset()
            )
            contained_placeholder_ids = (
                frozenset({summary_param_contained_object_id(key, index)})
                if arg.contained_object_ids
                else frozenset()
            )
            const_source = original_arg if param.is_args or param.is_kwargs else arg
            const_value = self._param_const_value(param, param_annotation, const_source)
            param_ref_targets = (
                frozenset({param.name})
                if self._is_param_ref_boundary(param_annotation, arg)
                else frozenset()
            )
            arg = replace(
                arg,
                const_value=const_value,
                object_ids=object_placeholder_ids,
                contained_object_ids=contained_placeholder_ids,
                ref_targets=frozenset(),
                borrow_targets=frozenset(),
                lvalue_targets=frozenset(),
                local_ref_targets=frozenset({summary_param_local_ref_id(key, index)}),
                param_ref_targets=param_ref_targets,
            )
            current = current.assign(
                param.name,
                arg,
                declared_type=param_annotation,
                storage_type=param_annotation
                or arg.storage_type
                or arg.type_set.to_storage_type(),
                scope="local",
            )
        return current

    def _normalize_summary_return_value(
        self: _SummarySolverHost,
        function: FunctionDef,
        result: BlockResult,
        return_annotation: str | None,
    ) -> AbstractValue:
        """按 declared return annotation 归一化 CFG 返回值。"""
        return_value = result.returns
        if return_annotation is None:
            return return_value
        if return_value.type_set.is_bottom:
            return_value = AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(return_annotation)),
                storage_type=return_annotation,
                origin=f"return {function.name}",
            )
        self._check_assignable(return_annotation, return_value)
        return self._coerce_value_for_declared_storage(return_annotation, return_value)

    def _analyze_summary_iteration(
        self: _SummarySolverHost,
        function: FunctionDef,
        key: FunctionKey,
        args: list[AbstractValue],
        base_env: TypeEnv | None,
        resolved_return_annotation: str | None,
    ) -> tuple[BlockResult, TypeEnv, EffectContext]:
        """执行一轮 summary 的 active-stack、参数环境与 CFG 分析。"""
        self._active_summaries.add(key)
        effect_context = EffectContext(
            {param.name: index for index, param in enumerate(function.params)}
        )
        self._effect_stack.append(effect_context)
        self._return_annotation_stack.append(resolved_return_annotation)
        try:
            function_base_env = base_env or self._function_base_env(function)
            env = self._prepare_summary_parameters(function, key, args, function_base_env)
            result = self._analyze_cfg(self._build_cfg(list(function.body)), env)
        finally:
            self._return_annotation_stack.pop()
            self._effect_stack.pop()
            self._active_summaries.remove(key)
        return result, function_base_env, effect_context
