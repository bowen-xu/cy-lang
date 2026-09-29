"""TypeFlow function-summary solving responsibilities."""

from __future__ import annotations

__all__ = ["SummarySolver"]

from dataclasses import replace

from typeflow.domain import (
    AbstractValue,
    BindingFact,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_helpers import (
    summary_param_contained_object_id,
    summary_param_local_ref_id,
    summary_param_object_id,
)
from typeflow.engine_model import (
    BlockResult,
    EffectContext,
    TypeFlowError,
)
from typeflow.external_function_summary_phase import ExternalFunctionSummaryPhase
from typeflow.functions import (
    EffectSet,
    FunctionDef,
    FunctionKey,
    FunctionSummary,
    SummaryStatus,
)


class SummarySolver(ExternalFunctionSummaryPhase):
    """求解函数 summary 并合并返回值、effects 与递归状态。"""

    def _solve_function_summary(
        self,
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
            previous = summary.return_value
            self._initialize_summary_metadata(function, summary)
            previous_effects = summary.effects
            previous_global_writes = dict(summary.global_writes)
            previous_captured_writes = dict(summary.captured_writes)
            previous_param_field_writes = dict(summary.param_field_writes)
            previous_maybe_param_field_writes = dict(summary.maybe_param_field_writes)
            previous_param_index_writes = dict(summary.param_index_writes)
            previous_maybe_param_index_writes = dict(summary.maybe_param_index_writes)
            previous_param_field_index_writes = dict(summary.param_field_index_writes)
            previous_maybe_param_field_index_writes = dict(
                summary.maybe_param_field_index_writes
            )
            previous_param_index_field_writes = dict(summary.param_index_field_writes)
            previous_maybe_param_index_field_writes = dict(
                summary.maybe_param_index_field_writes
            )
            previous_param_field_index_field_writes = dict(
                summary.param_field_index_field_writes
            )
            previous_maybe_param_field_index_field_writes = dict(
                summary.maybe_param_field_index_field_writes
            )
            previous_maybe_param_contained_field_writes = dict(
                summary.maybe_param_contained_field_writes
            )
            previous_return_field_writes = dict(summary.return_field_writes)
            previous_maybe_return_field_writes = dict(summary.maybe_return_field_writes)
            previous_param_deletes = summary.param_deletes
            previous_maybe_param_deletes = summary.maybe_param_deletes
            previous_param_field_deletes = summary.param_field_deletes
            previous_param_index_deletes = summary.param_index_deletes
            previous_param_field_index_deletes = summary.param_field_index_deletes
            previous_param_index_field_deletes = summary.param_index_field_deletes
            previous_param_field_index_field_deletes = (
                summary.param_field_index_field_deletes
            )
            previous_maybe_param_field_deletes = summary.maybe_param_field_deletes
            previous_maybe_param_index_deletes = summary.maybe_param_index_deletes
            previous_maybe_param_field_index_deletes = (
                summary.maybe_param_field_index_deletes
            )
            previous_maybe_param_index_field_deletes = (
                summary.maybe_param_index_field_deletes
            )
            previous_maybe_param_field_index_field_deletes = (
                summary.maybe_param_field_index_field_deletes
            )
            resolved_return_annotation = self._resolve_annotation(
                function.return_annotation
            )
            for iteration in range(self.max_summary_iterations):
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
                (
                    current_global_writes,
                    next_global_writes,
                    current_captured_writes,
                    next_captured_writes,
                ) = (
                    self._join_summary_global_and_captured_writes(
                        function_base_env,
                        result.effect_env,
                        previous_global_writes,
                        previous_captured_writes,
                    )
                )
                (
                    current_param_field_writes,
                    next_param_field_writes,
                    current_maybe_param_field_writes,
                    next_maybe_param_field_writes,
                ) = self._join_summary_param_field_writes(
                    key,
                    result.effect_env,
                    previous_param_field_writes,
                    previous_maybe_param_field_writes,
                )
                (
                    current_param_index_writes,
                    next_param_index_writes,
                    current_maybe_param_index_writes,
                    next_maybe_param_index_writes,
                ) = self._join_summary_param_index_writes(
                    effect_context,
                    result.effect_env,
                    previous_param_index_writes,
                    previous_maybe_param_index_writes,
                )
                (
                    current_param_field_index_writes,
                    next_param_field_index_writes,
                    current_maybe_param_field_index_writes,
                    next_maybe_param_field_index_writes,
                ) = self._join_summary_param_field_index_writes(
                    effect_context,
                    result.effect_env,
                    previous_param_field_index_writes,
                    previous_maybe_param_field_index_writes,
                )
                current_param_index_field_writes = (
                    self._param_index_field_writes_from_result(
                        effect_context.param_indices,
                        result.effect_env,
                    )
                )
                next_param_index_field_writes = self._join_index_field_writes(
                    previous_param_index_field_writes,
                    current_param_index_field_writes,
                )
                current_maybe_param_index_field_writes = (
                    self._param_index_field_writes_from_result(
                        effect_context.param_indices,
                        result.effect_env,
                        include_maybe=True,
                    )
                )
                next_maybe_param_index_field_writes = self._join_index_field_writes(
                    previous_maybe_param_index_field_writes,
                    current_maybe_param_index_field_writes,
                )
                current_param_field_index_field_writes = (
                    self._param_field_index_field_writes_from_result(
                        effect_context.param_indices,
                        result.effect_env,
                    )
                )
                next_param_field_index_field_writes = (
                    self._join_field_index_field_writes(
                        previous_param_field_index_field_writes,
                        current_param_field_index_field_writes,
                    )
                )
                current_maybe_param_field_index_field_writes = (
                    self._param_field_index_field_writes_from_result(
                        effect_context.param_indices,
                        result.effect_env,
                        include_maybe=True,
                    )
                )
                next_maybe_param_field_index_field_writes = (
                    self._join_field_index_field_writes(
                        previous_maybe_param_field_index_field_writes,
                        current_maybe_param_field_index_field_writes,
                    )
                )
                current_maybe_param_contained_field_writes = (
                    self._param_contained_field_writes_from_result(
                        key,
                        result.effect_env,
                        include_maybe=True,
                    )
                )
                next_maybe_param_contained_field_writes = self._join_field_writes(
                    previous_maybe_param_contained_field_writes,
                    current_maybe_param_contained_field_writes,
                )
                current_param_deletes = self._param_deletes_from_result(
                    key, result.effect_env
                )
                next_param_deletes = previous_param_deletes | current_param_deletes
                current_maybe_param_deletes = self._param_deletes_from_result(
                    key,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_deletes = (
                    previous_maybe_param_deletes | current_maybe_param_deletes
                )
                (
                    current_param_field_deletes,
                    current_param_index_deletes,
                    current_param_field_index_deletes,
                    current_param_index_field_deletes,
                    current_param_field_index_field_deletes,
                ) = self._param_child_deletes_from_result(
                    effect_context.param_indices, result.effect_env
                )
                (
                    current_maybe_param_field_deletes,
                    current_maybe_param_index_deletes,
                    current_maybe_param_field_index_deletes,
                    current_maybe_param_index_field_deletes,
                    current_maybe_param_field_index_field_deletes,
                ) = self._param_child_deletes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                    include_maybe=True,
                )
                next_param_field_deletes = (
                    previous_param_field_deletes | current_param_field_deletes
                )
                next_param_index_deletes = (
                    previous_param_index_deletes | current_param_index_deletes
                )
                next_param_field_index_deletes = (
                    previous_param_field_index_deletes
                    | current_param_field_index_deletes
                )
                next_param_index_field_deletes = (
                    previous_param_index_field_deletes
                    | current_param_index_field_deletes
                )
                next_param_field_index_field_deletes = (
                    previous_param_field_index_field_deletes
                    | current_param_field_index_field_deletes
                )
                next_maybe_param_field_deletes = (
                    previous_maybe_param_field_deletes
                    | current_maybe_param_field_deletes
                )
                next_maybe_param_index_deletes = (
                    previous_maybe_param_index_deletes
                    | current_maybe_param_index_deletes
                )
                next_maybe_param_field_index_deletes = (
                    previous_maybe_param_field_index_deletes
                    | current_maybe_param_field_index_deletes
                )
                next_maybe_param_index_field_deletes = (
                    previous_maybe_param_index_field_deletes
                    | current_maybe_param_index_field_deletes
                )
                next_maybe_param_field_index_field_deletes = (
                    previous_maybe_param_field_index_field_deletes
                    | current_maybe_param_field_index_field_deletes
                )
                inferred_effects = effect_context.effects.join(
                    EffectSet(deletes_params=current_param_deletes)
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
                next_value = previous.join(
                    return_value, max_members=self.max_variant_members
                )
                next_effects = previous_effects.join(summary_effects)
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
                        *(
                            binding.value
                            for binding in current_captured_writes.values()
                        ),
                    ),
                )
                next_return_field_writes = self._join_return_field_writes(
                    previous_return_field_writes,
                    current_return_field_writes,
                )
                current_maybe_return_field_writes = (
                    self._return_field_writes_from_result(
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
                            *(
                                binding.value
                                for binding in current_global_writes.values()
                            ),
                            *(
                                binding.value
                                for binding in current_captured_writes.values()
                            ),
                        ),
                        include_maybe=True,
                    )
                )
                next_maybe_return_field_writes = self._join_return_field_writes(
                    previous_maybe_return_field_writes,
                    current_maybe_return_field_writes,
                )
                next_summary = replace(summary)
                next_summary.return_value = next_value
                next_summary.effects = next_effects
                next_summary.global_writes = next_global_writes
                next_summary.captured_writes = next_captured_writes
                next_summary.param_field_writes = next_param_field_writes
                next_summary.maybe_param_field_writes = next_maybe_param_field_writes
                next_summary.param_index_writes = next_param_index_writes
                next_summary.maybe_param_index_writes = next_maybe_param_index_writes
                next_summary.param_field_index_writes = next_param_field_index_writes
                next_summary.maybe_param_field_index_writes = (
                    next_maybe_param_field_index_writes
                )
                next_summary.param_index_field_writes = next_param_index_field_writes
                next_summary.maybe_param_index_field_writes = (
                    next_maybe_param_index_field_writes
                )
                next_summary.param_field_index_field_writes = (
                    next_param_field_index_field_writes
                )
                next_summary.maybe_param_field_index_field_writes = (
                    next_maybe_param_field_index_field_writes
                )
                next_summary.maybe_param_contained_field_writes = (
                    next_maybe_param_contained_field_writes
                )
                next_summary.return_field_writes = next_return_field_writes
                next_summary.maybe_return_field_writes = next_maybe_return_field_writes
                next_summary.param_deletes = next_param_deletes
                next_summary.maybe_param_deletes = next_maybe_param_deletes
                next_summary.param_field_deletes = next_param_field_deletes
                next_summary.param_index_deletes = next_param_index_deletes
                next_summary.param_field_index_deletes = next_param_field_index_deletes
                next_summary.param_index_field_deletes = next_param_index_field_deletes
                next_summary.param_field_index_field_deletes = (
                    next_param_field_index_field_deletes
                )
                next_summary.maybe_param_field_deletes = next_maybe_param_field_deletes
                next_summary.maybe_param_index_deletes = next_maybe_param_index_deletes
                next_summary.maybe_param_field_index_deletes = (
                    next_maybe_param_field_index_deletes
                )
                next_summary.maybe_param_index_field_deletes = (
                    next_maybe_param_index_field_deletes
                )
                next_summary.maybe_param_field_index_field_deletes = (
                    next_maybe_param_field_index_field_deletes
                )
                if next_summary == summary:
                    summary.status = SummaryStatus.SOLVED
                    return summary.return_value
                self._copy_summary_effect_state(summary, next_summary)
                previous = next_value
                previous_effects = next_effects
                previous_global_writes = next_global_writes
                previous_captured_writes = next_captured_writes
                previous_param_field_writes = next_param_field_writes
                previous_maybe_param_field_writes = next_maybe_param_field_writes
                previous_param_index_writes = next_param_index_writes
                previous_maybe_param_index_writes = next_maybe_param_index_writes
                previous_param_field_index_writes = next_param_field_index_writes
                previous_maybe_param_field_index_writes = (
                    next_maybe_param_field_index_writes
                )
                previous_param_index_field_writes = next_param_index_field_writes
                previous_maybe_param_index_field_writes = (
                    next_maybe_param_index_field_writes
                )
                previous_param_field_index_field_writes = (
                    next_param_field_index_field_writes
                )
                previous_maybe_param_field_index_field_writes = (
                    next_maybe_param_field_index_field_writes
                )
                previous_maybe_param_contained_field_writes = (
                    next_maybe_param_contained_field_writes
                )
                previous_return_field_writes = next_return_field_writes
                previous_maybe_return_field_writes = next_maybe_return_field_writes
                previous_param_deletes = next_param_deletes
                previous_maybe_param_deletes = next_maybe_param_deletes
                previous_param_field_deletes = next_param_field_deletes
                previous_param_index_deletes = next_param_index_deletes
                previous_param_field_index_deletes = next_param_field_index_deletes
                previous_param_index_field_deletes = next_param_index_field_deletes
                previous_param_field_index_field_deletes = (
                    next_param_field_index_field_deletes
                )
                previous_maybe_param_field_deletes = next_maybe_param_field_deletes
                previous_maybe_param_index_deletes = next_maybe_param_index_deletes
                previous_maybe_param_field_index_deletes = (
                    next_maybe_param_field_index_deletes
                )
                previous_maybe_param_index_field_deletes = (
                    next_maybe_param_index_field_deletes
                )
                previous_maybe_param_field_index_field_deletes = (
                    next_maybe_param_field_index_field_deletes
                )
            summary.status = SummaryStatus.FAILED
            raise TypeFlowError(
                f"function summary '{function.name}' did not converge after "
                f"{self.max_summary_iterations} iteration(s)"
            )
        finally:
            self.current_module = previous_module

    def _copy_summary_effect_state(
        self,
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
        self,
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
        self,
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
        self,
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
        self,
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
        self,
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
        self,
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
        self,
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
        self,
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
