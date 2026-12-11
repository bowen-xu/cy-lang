"""TypeFlow function-summary solving responsibilities."""

from __future__ import annotations

__all__ = ["SummarySolver"]

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    BindingFact,
    TypeEnv,
)
from typeflow.engine_analysis import AnalysisOrchestrationHost
from typeflow.engine_initialization import EngineInitializationHost
from typeflow.engine_model import (
    BlockResult,
    EffectContext,
    TypeFlowError,
)
from typeflow.engine_summary_joins import SummaryJoinsHost
from typeflow.engine_summary_parameters import (
    SummaryParameterCallbacks,
    normalize_summary_return_value,
    prepare_summary_parameters,
)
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
from typeflow.summary_analysis import SummaryAnalysisCallbacks
from typeflow.summary_delete_join import (
    SummaryDeleteState,
    join_summary_param_deletes,
)
from typeflow.summary_direct_writes import (
    SummaryDirectWriteState,
    join_summary_direct_writes,
)
from typeflow.summary_iteration import (
    SummaryIterationCallbacks,
    compose_summary_iteration,
)
from typeflow.summary_metadata import (
    SummaryReturnMetadataResolvers,
    initialize_summary_metadata,
)
from typeflow.summary_nested_writes import (
    SummaryNestedWriteState,
    join_summary_nested_writes,
)
from typeflow.summary_return_field_writes import join_summary_return_field_writes
from typeflow.summary_state_copy import copy_summary_effect_state
from typeflow.summary_write_state import (
    SummaryWriteState,
    combine_summary_write_state,
)


class _SummarySolverHost(
    AnalysisOrchestrationHost,
    EngineInitializationHost,
    ExternalFunctionSummaryHost,
    SummaryJoinsHost,
    SummaryWritesHost,
    Protocol,
):
    """Explicit state and responsibility collaboration boundary accessed during summary convergence."""

    current_module: str | None = None
    _active_summaries: set[FunctionKey]
    _effect_stack: list[EffectContext]
    _return_annotation_stack: list[str | None]

    _solve_external_function_summary: Callable[
        [FunctionDef, FunctionSummary], AbstractValue
    ]
    _initialize_summary_metadata: Callable[[FunctionDef, FunctionSummary], None]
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
    _summary_parameter_callbacks: Callable[[], SummaryParameterCallbacks]
    _copy_summary_effect_state: Callable[[FunctionSummary, FunctionSummary], None]

    _check_assignable: Callable[[str, AbstractValue], None]
    _coerce_value_for_declared_storage: Callable[[str, AbstractValue], AbstractValue]
    _effect_subset: Callable[[EffectSet, EffectSet], bool]
    _param_const_value: Callable[[object, str | None, AbstractValue], object]
    _is_param_ref_boundary: Callable[[str | None, AbstractValue], bool]
    _effective_param_annotation: Callable[[object, AbstractValue], str | None]

    _direct_return_param_field: Callable[[FunctionDef], tuple[int, str] | None]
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
    _direct_return_param_index: Callable[[FunctionDef], tuple[int, object] | None]
    _direct_return_param_index_param: Callable[[FunctionDef], tuple[int, int] | None]
    _direct_return_param_index_param_field: Callable[
        [FunctionDef], tuple[int, int, tuple[str, ...]] | None
    ]
    _direct_return_param_index_field: Callable[
        [FunctionDef], tuple[int, object, tuple[str, ...]] | None
    ]
    _direct_return_deref_param: Callable[[FunctionDef], int | None]

    _global_writes_from_result: Callable[[TypeEnv, TypeEnv], dict[str, BindingFact]]
    _captured_writes_from_result: Callable[[TypeEnv, TypeEnv], dict[str, BindingFact]]
    _return_field_writes_from_result: Callable[
        ..., dict[tuple[str, str], AbstractValue]
    ]
    _param_contained_field_writes_from_result: Callable[
        ..., dict[tuple[int, str], AbstractValue]
    ]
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
    _join_summary_param_deletes: Callable[..., SummaryDeleteState]
    _join_summary_writes: Callable[..., SummaryWriteState]
    _join_summary_nested_writes: Callable[..., SummaryNestedWriteState]
    _join_summary_direct_writes: Callable[..., SummaryDirectWriteState]
    _join_global_writes: Callable[
        [dict[str, BindingFact], dict[str, BindingFact]], dict[str, BindingFact]
    ]
    _join_field_writes: Callable[
        [dict[tuple[int, str], AbstractValue], dict[tuple[int, str], AbstractValue]],
        dict[tuple[int, str], AbstractValue],
    ]
    _join_index_writes: Callable[
        [
            dict[tuple[int, object], AbstractValue],
            dict[tuple[int, object], AbstractValue],
        ],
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
    _join_summary_return_field_writes: Callable[
        ...,
        tuple[
            dict[tuple[str, str], AbstractValue],
            dict[tuple[str, str], AbstractValue],
        ],
    ]
    _param_field_writes_from_result: Callable[..., dict[tuple[int, str], AbstractValue]]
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
    """Solve function summary and merge return values, effects, and recursion state."""

    current_module: str | None = None

    def _solve_function_summary(
        self: _SummarySolverHost,
        function: FunctionDef,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        base_env: TypeEnv | None = None,
    ) -> AbstractValue:
        summaries = (
            # Cross-concern host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        solve_external_function_summary = (
            # Cross-concern host contract.
            self._solve_external_function_summary  # pyright: ignore[reportPrivateUsage]
        )
        initialize_summary_metadata = (
            # Cross-concern host contract.
            self._initialize_summary_metadata  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-concern host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        active_summaries = (
            # Cross-concern host contract.
            self._active_summaries  # pyright: ignore[reportPrivateUsage]
        )
        effect_stack = (
            # Cross-concern host contract.
            self._effect_stack  # pyright: ignore[reportPrivateUsage]
        )
        return_annotation_stack = (
            # Cross-concern host contract.
            self._return_annotation_stack  # pyright: ignore[reportPrivateUsage]
        )
        prepare_summary_parameters = (
            # Cross-concern host contract.
            self._prepare_summary_parameters  # pyright: ignore[reportPrivateUsage]
        )
        function_base_env_for_summary = (
            # Cross-concern host contract.
            self._function_base_env  # pyright: ignore[reportPrivateUsage]
        )
        build_cfg = (
            # Cross-concern host contract.
            self._build_cfg  # pyright: ignore[reportPrivateUsage]
        )
        analyze_cfg = (
            # Cross-concern host contract.
            self._analyze_cfg  # pyright: ignore[reportPrivateUsage]
        )
        normalize_summary_return_value = (
            # Cross-concern host contract.
            self._normalize_summary_return_value  # pyright: ignore[reportPrivateUsage]
        )
        join_summary_writes = (
            # Cross-concern host contract.
            self._join_summary_writes  # pyright: ignore[reportPrivateUsage]
        )
        join_summary_param_deletes = (
            # Cross-concern host contract.
            self._join_summary_param_deletes  # pyright: ignore[reportPrivateUsage]
        )
        effect_subset = (
            # Cross-concern host contract.
            self._effect_subset  # pyright: ignore[reportPrivateUsage]
        )
        join_summary_return_field_writes = (
            # Cross-concern host contract.
            self._join_summary_return_field_writes  # pyright: ignore[reportPrivateUsage]
        )
        copy_summary_effect_state = (
            # Cross-concern host contract.
            self._copy_summary_effect_state  # pyright: ignore[reportPrivateUsage]
        )
        summary = summaries[key]
        iteration_callbacks = SummaryIterationCallbacks(
            analysis=SummaryAnalysisCallbacks(
                prepare_summary_parameters=prepare_summary_parameters,
                function_base_env=function_base_env_for_summary,
                build_cfg=build_cfg,
                analyze_cfg=analyze_cfg,
            ),
            normalize_return=normalize_summary_return_value,
            join_writes=join_summary_writes,
            join_deletes=join_summary_param_deletes,
        )
        previous_module = self.current_module
        try:
            if function.module is not None:
                self.current_module = function.module
            if function.external:
                return solve_external_function_summary(function, summary)
            initialize_summary_metadata(function, summary)
            resolved_return_annotation = resolve_annotation(function.return_annotation)
            for iteration in range(self.max_summary_iterations):
                previous = summary.return_value
                summary.status = SummaryStatus.IN_PROGRESS
                summary.iterations = iteration + 1
                next_summary = compose_summary_iteration(
                    function=function,
                    key=key,
                    args=args,
                    base_env=base_env,
                    resolved_return_annotation=resolved_return_annotation,
                    active_summaries=active_summaries,
                    effect_stack=effect_stack,
                    return_annotation_stack=return_annotation_stack,
                    summary=summary,
                    previous_return_value=previous,
                    max_variant_members=self.max_variant_members,
                    effect_subset=effect_subset,
                    join_return_field_writes=join_summary_return_field_writes,
                    callbacks=iteration_callbacks,
                )
                if next_summary == summary:
                    summary.status = SummaryStatus.SOLVED
                    return summary.return_value
                copy_summary_effect_state(summary, next_summary)
            summary.status = SummaryStatus.FAILED
            message = (
                f"function summary '{function.name}' did not converge after "
                + f"{self.max_summary_iterations} iteration(s)"
            )
            raise TypeFlowError(message)
        finally:
            self.current_module = previous_module

    def _join_summary_writes(
        self: _SummarySolverHost,
        *,
        key: FunctionKey,
        effect_context: EffectContext,
        effect_env: TypeEnv,
        function_base_env: TypeEnv,
        summary: FunctionSummary,
    ) -> SummaryWriteState:
        """Extract and join all definite/maybe parameter write facts."""
        join_summary_direct_writes = (
            # Cross-concern host contract.
            self._join_summary_direct_writes  # pyright: ignore[reportPrivateUsage]
        )
        join_summary_nested_writes = (
            # Cross-concern host contract.
            self._join_summary_nested_writes  # pyright: ignore[reportPrivateUsage]
        )
        direct_writes = join_summary_direct_writes(
            key=key,
            effect_context=effect_context,
            effect_env=effect_env,
            function_base_env=function_base_env,
            summary=summary,
        )
        nested_writes = join_summary_nested_writes(
            key=key,
            effect_context=effect_context,
            effect_env=effect_env,
            summary=summary,
        )
        return combine_summary_write_state(
            direct_writes,
            nested_writes,
        )

    def _join_summary_direct_writes(
        self: _SummarySolverHost,
        *,
        key: FunctionKey,
        effect_context: EffectContext,
        effect_env: TypeEnv,
        function_base_env: TypeEnv,
        summary: FunctionSummary,
    ) -> SummaryDirectWriteState:
        """Merge global/captured and one-level parameter writes."""
        join_summary_global_and_captured_writes = (
            # Cross-concern host contract.
            self._join_summary_global_and_captured_writes  # pyright: ignore[reportPrivateUsage]
        )
        join_summary_param_field_writes = (
            # Cross-concern host contract.
            self._join_summary_param_field_writes  # pyright: ignore[reportPrivateUsage]
        )
        join_summary_param_index_writes = (
            # Cross-concern host contract.
            self._join_summary_param_index_writes  # pyright: ignore[reportPrivateUsage]
        )
        join_summary_param_field_index_writes = (
            # Cross-concern host contract.
            self._join_summary_param_field_index_writes  # pyright: ignore[reportPrivateUsage]
        )
        return join_summary_direct_writes(
            join_global_and_captured_writes=(join_summary_global_and_captured_writes),
            join_param_field_writes=join_summary_param_field_writes,
            join_param_index_writes=join_summary_param_index_writes,
            join_param_field_index_writes=(join_summary_param_field_index_writes),
            key=key,
            effect_context=effect_context,
            effect_env=effect_env,
            function_base_env=function_base_env,
            summary=summary,
        )

    def _join_summary_nested_writes(
        self: _SummarySolverHost,
        *,
        key: FunctionKey,
        effect_context: EffectContext,
        effect_env: TypeEnv,
        summary: FunctionSummary,
    ) -> SummaryNestedWriteState:
        """Merge deep index/field-index/contained parameter writes."""
        param_index_field_writes_from_result = (
            # Cross-concern host contract.
            self._param_index_field_writes_from_result  # pyright: ignore[reportPrivateUsage]
        )
        param_field_index_field_writes_from_result = (
            # Cross-concern host contract.
            self._param_field_index_field_writes_from_result  # pyright: ignore[reportPrivateUsage]
        )
        param_contained_field_writes_from_result = (
            # Cross-concern host contract.
            self._param_contained_field_writes_from_result  # pyright: ignore[reportPrivateUsage]
        )
        join_index_field_writes = (
            # Cross-concern host contract.
            self._join_index_field_writes  # pyright: ignore[reportPrivateUsage]
        )
        join_field_index_field_writes = (
            # Cross-concern host contract.
            self._join_field_index_field_writes  # pyright: ignore[reportPrivateUsage]
        )
        join_field_writes = (
            # Cross-concern host contract.
            self._join_field_writes  # pyright: ignore[reportPrivateUsage]
        )
        return join_summary_nested_writes(
            param_index_field_writes_from_result=param_index_field_writes_from_result,
            param_field_index_field_writes_from_result=(
                param_field_index_field_writes_from_result
            ),
            param_contained_field_writes_from_result=(
                param_contained_field_writes_from_result
            ),
            join_index_field_writes=join_index_field_writes,
            join_field_index_field_writes=join_field_index_field_writes,
            join_field_writes=join_field_writes,
            key=key,
            effect_context=effect_context,
            effect_env=effect_env,
            summary=summary,
        )

    def _join_summary_param_deletes(
        self: _SummarySolverHost,
        *,
        key: FunctionKey,
        effect_context: EffectContext,
        effect_env: TypeEnv,
        summary: FunctionSummary,
    ) -> SummaryDeleteState:
        """Extract and join definite and maybe parameter delete effects."""
        param_deletes_from_result = (
            # Cross-concern host contract.
            self._param_deletes_from_result  # pyright: ignore[reportPrivateUsage]
        )
        param_child_deletes_from_result = (
            # Cross-concern host contract.
            self._param_child_deletes_from_result  # pyright: ignore[reportPrivateUsage]
        )
        return join_summary_param_deletes(
            param_deletes_from_result=param_deletes_from_result,
            param_child_deletes_from_result=param_child_deletes_from_result,
            key=key,
            effect_context=effect_context,
            effect_env=effect_env,
            summary=summary,
        )

    def _join_summary_return_field_writes(
        self: _SummarySolverHost,
        *,
        key: FunctionKey,
        return_value: AbstractValue,
        result: BlockResult,
        summary: FunctionSummary,
        write_state: SummaryWriteState,
    ) -> tuple[
        dict[tuple[str, str], AbstractValue],
        dict[tuple[str, str], AbstractValue],
    ]:
        """Join definite and maybe return-field writes from one summary iteration."""
        return_field_writes_from_result = (
            # Cross-concern host contract.
            self._return_field_writes_from_result  # pyright: ignore[reportPrivateUsage]
        )
        join_return_field_writes = (
            # Cross-concern host contract.
            self._join_return_field_writes  # pyright: ignore[reportPrivateUsage]
        )
        return join_summary_return_field_writes(
            return_field_writes_from_result=return_field_writes_from_result,
            join_return_field_writes=join_return_field_writes,
            key=key,
            return_value=return_value,
            result=result,
            summary=summary,
            write_state=write_state,
        )

    def _copy_summary_effect_state(
        self: _SummarySolverHost,
        target: FunctionSummary,
        source: FunctionSummary,
    ) -> None:
        """Copy the effect state produced by a convergence pass."""
        copy_summary_effect_state(target, source)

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
        """Extract and merge shared-environment effects for global/captured writes."""
        global_writes_from_result = (
            # Cross-concern host contract.
            self._global_writes_from_result  # pyright: ignore[reportPrivateUsage]
        )
        captured_writes_from_result = (
            # Cross-concern host contract.
            self._captured_writes_from_result  # pyright: ignore[reportPrivateUsage]
        )
        join_global_writes = (
            # Cross-responsibility host contract.
            self._join_global_writes  # pyright: ignore[reportPrivateUsage]
        )
        current_global_writes = global_writes_from_result(function_base_env, effect_env)
        next_global_writes = join_global_writes(
            previous_global_writes, current_global_writes
        )
        current_captured_writes = captured_writes_from_result(
            function_base_env, effect_env
        )
        next_captured_writes = join_global_writes(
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
        """Extract and merge parameter field must-write/may-write facts."""
        param_field_writes_from_result = (
            # Cross-responsibility host contract.
            self._param_field_writes_from_result  # pyright: ignore[reportPrivateUsage]
        )
        join_field_writes = (
            # Cross-responsibility host contract.
            self._join_field_writes  # pyright: ignore[reportPrivateUsage]
        )
        current_writes = param_field_writes_from_result(key, effect_env)
        next_writes = join_field_writes(previous_writes, current_writes)
        current_maybe_writes = param_field_writes_from_result(
            key, effect_env, include_maybe=True
        )
        next_maybe_writes = join_field_writes(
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
        """Extract and merge parameter index must-write/may-write facts."""
        param_index_writes_from_result = (
            # Cross-responsibility host contract.
            self._param_index_writes_from_result  # pyright: ignore[reportPrivateUsage]
        )
        join_index_writes = (
            # Cross-responsibility host contract.
            self._join_index_writes  # pyright: ignore[reportPrivateUsage]
        )
        current_writes = param_index_writes_from_result(
            effect_context.param_indices, effect_env
        )
        next_writes = join_index_writes(previous_writes, current_writes)
        current_maybe_writes = param_index_writes_from_result(
            effect_context.param_indices, effect_env, include_maybe=True
        )
        next_maybe_writes = join_index_writes(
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
        """Extract and merge parameter field-index must-write/may-write facts."""
        param_field_index_writes_from_result = (
            # Cross-responsibility host contract.
            self._param_field_index_writes_from_result  # pyright: ignore[reportPrivateUsage]
        )
        join_field_index_writes = (
            # Cross-responsibility host contract.
            self._join_field_index_writes  # pyright: ignore[reportPrivateUsage]
        )
        current_writes = param_field_index_writes_from_result(
            effect_context.param_indices, effect_env
        )
        next_writes = join_field_index_writes(previous_writes, current_writes)
        current_maybe_writes = param_field_index_writes_from_result(
            effect_context.param_indices, effect_env, include_maybe=True
        )
        next_maybe_writes = join_field_index_writes(
            previous_maybe_writes, current_maybe_writes
        )
        return current_writes, next_writes, current_maybe_writes, next_maybe_writes

    def _initialize_summary_metadata(
        self: _SummarySolverHost,
        function: FunctionDef,
        summary: FunctionSummary,
    ) -> None:
        """Prepare return and parameter metadata for summary from a function declaration."""
        direct_return_param_field = (
            # Cross-responsibility host contract.
            self._direct_return_param_field  # pyright: ignore[reportPrivateUsage]
        )
        direct_return_param_field_path = (
            # Cross-responsibility host contract.
            self._direct_return_param_field_path  # pyright: ignore[reportPrivateUsage]
        )
        direct_return_param_field_index = (
            # Cross-responsibility host contract.
            self._direct_return_param_field_index  # pyright: ignore[reportPrivateUsage]
        )
        direct_return_param_field_index_param = (
            # Cross-responsibility host contract.
            self._direct_return_param_field_index_param  # pyright: ignore[reportPrivateUsage]
        )
        direct_return_param_field_index_param_field = (
            # Cross-responsibility host contract.
            self._direct_return_param_field_index_param_field  # pyright: ignore[reportPrivateUsage]
        )
        direct_return_param_field_index_field = (
            # Cross-responsibility host contract.
            self._direct_return_param_field_index_field  # pyright: ignore[reportPrivateUsage]
        )
        direct_return_param_index = (
            # Cross-responsibility host contract.
            self._direct_return_param_index  # pyright: ignore[reportPrivateUsage]
        )
        direct_return_param_index_param = (
            # Cross-responsibility host contract.
            self._direct_return_param_index_param  # pyright: ignore[reportPrivateUsage]
        )
        direct_return_param_index_param_field = (
            # Cross-responsibility host contract.
            self._direct_return_param_index_param_field  # pyright: ignore[reportPrivateUsage]
        )
        direct_return_param_index_field = (
            # Cross-responsibility host contract.
            self._direct_return_param_index_field  # pyright: ignore[reportPrivateUsage]
        )
        direct_return_deref_param = (
            # Cross-responsibility host contract.
            self._direct_return_deref_param  # pyright: ignore[reportPrivateUsage]
        )
        initialize_summary_metadata(
            function,
            summary,
            SummaryReturnMetadataResolvers(
                direct_return_param_field=direct_return_param_field,
                direct_return_param_field_path=direct_return_param_field_path,
                direct_return_param_field_index=direct_return_param_field_index,
                direct_return_param_field_index_param=(
                    direct_return_param_field_index_param
                ),
                direct_return_param_field_index_param_field=(
                    direct_return_param_field_index_param_field
                ),
                direct_return_param_field_index_field=(
                    direct_return_param_field_index_field
                ),
                direct_return_param_index=direct_return_param_index,
                direct_return_param_index_param=(direct_return_param_index_param),
                direct_return_param_index_param_field=(
                    direct_return_param_index_param_field
                ),
                direct_return_param_index_field=(direct_return_param_index_field),
                direct_return_deref_param=direct_return_deref_param,
            ),
        )

    def _prepare_summary_parameters(
        self: _SummarySolverHost,
        function: FunctionDef,
        key: FunctionKey,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        """Normalize call arguments into placeholder objects and local environment for summary."""
        summary_parameter_callbacks = (
            # Cross-responsibility host contract.
            self._summary_parameter_callbacks  # pyright: ignore[reportPrivateUsage]
        )
        return prepare_summary_parameters(
            summary_parameter_callbacks(), function, key, args, env
        )

    def _summary_parameter_callbacks(
        self: _SummarySolverHost,
    ) -> SummaryParameterCallbacks:
        """Assemble shared semantic callbacks for summary parameters and return values."""
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        effective_param_annotation = (
            # Cross-responsibility host contract.
            self._effective_param_annotation  # pyright: ignore[reportPrivateUsage]
        )
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        coerce_value_for_declared_storage = (
            # Cross-responsibility host contract.
            self._coerce_value_for_declared_storage  # pyright: ignore[reportPrivateUsage]
        )
        param_const_value = (
            # Cross-responsibility host contract.
            self._param_const_value  # pyright: ignore[reportPrivateUsage]
        )
        is_param_ref_boundary = (
            # Cross-responsibility host contract.
            self._is_param_ref_boundary  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        return SummaryParameterCallbacks(
            resolve_annotation=resolve_annotation,
            effective_param_annotation=effective_param_annotation,
            check_assignable=check_assignable,
            coerce_value_for_declared_storage=coerce_value_for_declared_storage,
            param_const_value=param_const_value,
            is_param_ref_boundary=is_param_ref_boundary,
            annotation_members=annotation_members,
        )

    def _normalize_summary_return_value(
        self: _SummarySolverHost,
        function: FunctionDef,
        result: BlockResult,
        return_annotation: str | None,
    ) -> AbstractValue:
        """Normalize CFG return values according to the declared return annotation."""
        summary_parameter_callbacks = (
            # Cross-responsibility host contract.
            self._summary_parameter_callbacks  # pyright: ignore[reportPrivateUsage]
        )
        return normalize_summary_return_value(
            summary_parameter_callbacks(), function, result, return_annotation
        )
