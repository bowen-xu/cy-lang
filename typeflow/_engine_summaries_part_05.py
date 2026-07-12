"""EngineSummaries 职责的第 5 个有界实现分片。"""

from __future__ import annotations

__all__: list[str] = []

from typeflow._engine_model import (
    AbstractValue,
    EffectSet,
    FunctionDef,
    FunctionKey,
    SummaryStatus,
    TypeEnv,
    TypeFlowError,
    TypeSet,
    _EffectContext,
    replace,
)
from typeflow._engine_helpers import (
    _summary_param_contained_object_id,
    _summary_param_local_ref_id,
    _summary_param_object_id,
)

class _EngineSummariesPart05:
    """保持原 TypeFlowEngine 私有方法契约的内聚分片。"""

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
                return_value = self._external_function_return(function)
                summary.return_value = return_value
                summary.return_param = function.declared_return_param
                summary.return_param_contained = function.declared_return_param_contained
                summary.return_param_field = function.declared_return_param_field
                summary.return_param_field_path = function.declared_return_param_field_path
                summary.return_param_field_index = function.declared_return_param_field_index
                summary.return_param_field_index_param = function.declared_return_param_field_index_param
                summary.return_param_field_index_param_field = function.declared_return_param_field_index_param_field
                summary.return_param_field_index_field = function.declared_return_param_field_index_field
                summary.return_param_contained_field = function.declared_return_param_contained_field
                summary.return_param_index = function.declared_return_param_index
                summary.return_param_index_param = function.declared_return_param_index_param
                summary.return_param_index_param_field = function.declared_return_param_index_param_field
                summary.return_param_index_field = function.declared_return_param_index_field
                summary.return_deref_param = function.declared_return_deref_param
                summary.param_names = tuple(param.name for param in function.params)
                summary.effects = function.declared_effects or EffectSet.empty()
                summary.param_field_writes = self._declared_param_field_writes(function.declared_param_field_writes)
                summary.maybe_param_field_writes = self._declared_param_field_writes(
                    function.declared_maybe_param_field_writes
                )
                summary.param_index_writes = self._declared_param_index_writes(function.declared_param_index_writes)
                summary.maybe_param_index_writes = self._declared_param_index_writes(
                    function.declared_maybe_param_index_writes
                )
                summary.param_field_index_writes = self._declared_param_field_index_writes(
                    function.declared_param_field_index_writes
                )
                summary.maybe_param_field_index_writes = self._declared_param_field_index_writes(
                    function.declared_maybe_param_field_index_writes
                )
                summary.param_index_field_writes = self._declared_param_index_field_writes(
                    function.declared_param_index_field_writes
                )
                summary.maybe_param_index_field_writes = self._declared_param_index_field_writes(
                    function.declared_maybe_param_index_field_writes
                )
                summary.param_field_index_field_writes = self._declared_param_field_index_field_writes(
                    function.declared_param_field_index_field_writes
                )
                summary.maybe_param_field_index_field_writes = self._declared_param_field_index_field_writes(
                    function.declared_maybe_param_field_index_field_writes
                )
                summary.param_contained_field_writes = self._declared_param_field_writes(
                    function.declared_param_contained_field_writes
                )
                summary.maybe_param_contained_field_writes = self._declared_param_field_writes(
                    function.declared_maybe_param_contained_field_writes
                )
                summary.param_field_deletes = function.declared_param_field_deletes
                summary.param_index_deletes = function.declared_param_index_deletes
                summary.param_field_index_deletes = function.declared_param_field_index_deletes
                summary.param_index_field_deletes = function.declared_param_index_field_deletes
                summary.param_field_index_field_deletes = function.declared_param_field_index_field_deletes
                summary.maybe_param_deletes = function.declared_maybe_param_deletes
                summary.maybe_param_field_deletes = function.declared_maybe_param_field_deletes
                summary.maybe_param_index_deletes = function.declared_maybe_param_index_deletes
                summary.maybe_param_field_index_deletes = function.declared_maybe_param_field_index_deletes
                summary.maybe_param_index_field_deletes = function.declared_maybe_param_index_field_deletes
                summary.maybe_param_field_index_field_deletes = (
                    function.declared_maybe_param_field_index_field_deletes
                )
                summary.return_field_writes = self._declared_return_field_writes(
                    function.declared_return_field_writes,
                    root_annotation=function.return_annotation,
                )
                summary.maybe_return_field_writes = self._declared_return_field_writes(
                    function.declared_maybe_return_field_writes,
                    root_annotation=function.return_annotation,
                )
                summary.global_writes = self._declared_global_writes(function.declared_global_writes)
                summary.maybe_global_writes = self._declared_global_writes(function.declared_maybe_global_writes)
                summary.status = SummaryStatus.SOLVED
                summary.iterations = 1
                return summary.return_value
            previous = summary.return_value
            summary.return_param = function.declared_return_param
            summary.return_param_contained = function.declared_return_param_contained
            summary.return_param_field = function.declared_return_param_field or self._direct_return_param_field(function)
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
            previous_effects = summary.effects
            previous_global_writes = dict(summary.global_writes)
            previous_captured_writes = dict(summary.captured_writes)
            previous_param_field_writes = dict(summary.param_field_writes)
            previous_maybe_param_field_writes = dict(summary.maybe_param_field_writes)
            previous_param_index_writes = dict(summary.param_index_writes)
            previous_maybe_param_index_writes = dict(summary.maybe_param_index_writes)
            previous_param_field_index_writes = dict(summary.param_field_index_writes)
            previous_maybe_param_field_index_writes = dict(summary.maybe_param_field_index_writes)
            previous_param_index_field_writes = dict(summary.param_index_field_writes)
            previous_maybe_param_index_field_writes = dict(summary.maybe_param_index_field_writes)
            previous_param_field_index_field_writes = dict(summary.param_field_index_field_writes)
            previous_maybe_param_field_index_field_writes = dict(summary.maybe_param_field_index_field_writes)
            previous_maybe_param_contained_field_writes = dict(summary.maybe_param_contained_field_writes)
            previous_return_field_writes = dict(summary.return_field_writes)
            previous_maybe_return_field_writes = dict(summary.maybe_return_field_writes)
            previous_param_deletes = summary.param_deletes
            previous_maybe_param_deletes = summary.maybe_param_deletes
            previous_param_field_deletes = summary.param_field_deletes
            previous_param_index_deletes = summary.param_index_deletes
            previous_param_field_index_deletes = summary.param_field_index_deletes
            previous_param_index_field_deletes = summary.param_index_field_deletes
            previous_param_field_index_field_deletes = summary.param_field_index_field_deletes
            previous_maybe_param_field_deletes = summary.maybe_param_field_deletes
            previous_maybe_param_index_deletes = summary.maybe_param_index_deletes
            previous_maybe_param_field_index_deletes = summary.maybe_param_field_index_deletes
            previous_maybe_param_index_field_deletes = summary.maybe_param_index_field_deletes
            previous_maybe_param_field_index_field_deletes = summary.maybe_param_field_index_field_deletes
            resolved_return_annotation = self._resolve_annotation(function.return_annotation)
            for iteration in range(self.max_summary_iterations):
                summary.status = SummaryStatus.IN_PROGRESS
                summary.iterations = iteration + 1
                self._active_summaries.add(key)
                effect_context = _EffectContext(
                    {param.name: index for index, param in enumerate(function.params)}
                )
                self._effect_stack.append(effect_context)
                self._return_annotation_stack.append(resolved_return_annotation)
                try:
                    function_base_env = base_env or self._function_base_env(function)
                    env = function_base_env
                    for index, (param, arg) in enumerate(zip(function.params, args, strict=True)):
                        original_arg = arg
                        param_annotation = self._resolve_annotation(self._effective_param_annotation(param, arg))
                        if param_annotation is not None:
                            self._check_assignable(param_annotation, arg)
                            arg = self._coerce_value_for_declared_storage(param_annotation, arg)
                        object_placeholder_ids = (
                            frozenset({_summary_param_object_id(key, index)}) if arg.object_ids else frozenset()
                        )
                        contained_placeholder_ids = (
                            frozenset({_summary_param_contained_object_id(key, index)})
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
                            local_ref_targets=frozenset({_summary_param_local_ref_id(key, index)}),
                            param_ref_targets=param_ref_targets,
                        )
                        env = env.assign(
                            param.name,
                            arg,
                            declared_type=param_annotation,
                            storage_type=param_annotation or arg.storage_type or arg.type_set.to_storage_type(),
                            scope="local",
                        )
                    result = self._analyze_cfg(self._build_cfg(list(function.body)), env)
                finally:
                    self._return_annotation_stack.pop()
                    self._effect_stack.pop()
                    self._active_summaries.remove(key)
                return_value = result.returns
                return_annotation = resolved_return_annotation
                if return_annotation is not None:
                    if return_value.type_set.is_bottom:
                        return_value = AbstractValue.from_type_set(
                            TypeSet.from_iterable(self._annotation_members(return_annotation)),
                            storage_type=return_annotation,
                            origin=f"return {function.name}",
                        )
                    self._check_assignable(return_annotation, return_value)
                    return_value = self._coerce_value_for_declared_storage(return_annotation, return_value)
                current_global_writes = self._global_writes_from_result(function_base_env, result.effect_env)
                next_global_writes = self._join_global_writes(previous_global_writes, current_global_writes)
                current_captured_writes = self._captured_writes_from_result(function_base_env, result.effect_env)
                next_captured_writes = self._join_global_writes(previous_captured_writes, current_captured_writes)
                current_param_field_writes = self._param_field_writes_from_result(key, result.effect_env)
                next_param_field_writes = self._join_field_writes(
                    previous_param_field_writes,
                    current_param_field_writes,
                )
                current_maybe_param_field_writes = self._param_field_writes_from_result(
                    key,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_field_writes = self._join_field_writes(
                    previous_maybe_param_field_writes,
                    current_maybe_param_field_writes,
                )
                current_param_index_writes = self._param_index_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                )
                next_param_index_writes = self._join_index_writes(
                    previous_param_index_writes,
                    current_param_index_writes,
                )
                current_maybe_param_index_writes = self._param_index_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_index_writes = self._join_index_writes(
                    previous_maybe_param_index_writes,
                    current_maybe_param_index_writes,
                )
                current_param_field_index_writes = self._param_field_index_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                )
                next_param_field_index_writes = self._join_field_index_writes(
                    previous_param_field_index_writes,
                    current_param_field_index_writes,
                )
                current_maybe_param_field_index_writes = self._param_field_index_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_field_index_writes = self._join_field_index_writes(
                    previous_maybe_param_field_index_writes,
                    current_maybe_param_field_index_writes,
                )
                current_param_index_field_writes = self._param_index_field_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                )
                next_param_index_field_writes = self._join_index_field_writes(
                    previous_param_index_field_writes,
                    current_param_index_field_writes,
                )
                current_maybe_param_index_field_writes = self._param_index_field_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_index_field_writes = self._join_index_field_writes(
                    previous_maybe_param_index_field_writes,
                    current_maybe_param_index_field_writes,
                )
                current_param_field_index_field_writes = self._param_field_index_field_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                )
                next_param_field_index_field_writes = self._join_field_index_field_writes(
                    previous_param_field_index_field_writes,
                    current_param_field_index_field_writes,
                )
                current_maybe_param_field_index_field_writes = self._param_field_index_field_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_field_index_field_writes = self._join_field_index_field_writes(
                    previous_maybe_param_field_index_field_writes,
                    current_maybe_param_field_index_field_writes,
                )
                current_maybe_param_contained_field_writes = self._param_contained_field_writes_from_result(
                    key,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_contained_field_writes = self._join_field_writes(
                    previous_maybe_param_contained_field_writes,
                    current_maybe_param_contained_field_writes,
                )
                current_param_deletes = self._param_deletes_from_result(key, result.effect_env)
                next_param_deletes = previous_param_deletes | current_param_deletes
                current_maybe_param_deletes = self._param_deletes_from_result(
                    key,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_deletes = previous_maybe_param_deletes | current_maybe_param_deletes
                (
                    current_param_field_deletes,
                    current_param_index_deletes,
                    current_param_field_index_deletes,
                    current_param_index_field_deletes,
                    current_param_field_index_field_deletes,
                ) = self._param_child_deletes_from_result(effect_context.param_indices, result.effect_env)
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
                next_param_field_deletes = previous_param_field_deletes | current_param_field_deletes
                next_param_index_deletes = previous_param_index_deletes | current_param_index_deletes
                next_param_field_index_deletes = previous_param_field_index_deletes | current_param_field_index_deletes
                next_param_index_field_deletes = previous_param_index_field_deletes | current_param_index_field_deletes
                next_param_field_index_field_deletes = (
                    previous_param_field_index_field_deletes | current_param_field_index_field_deletes
                )
                next_maybe_param_field_deletes = (
                    previous_maybe_param_field_deletes | current_maybe_param_field_deletes
                )
                next_maybe_param_index_deletes = (
                    previous_maybe_param_index_deletes | current_maybe_param_index_deletes
                )
                next_maybe_param_field_index_deletes = (
                    previous_maybe_param_field_index_deletes | current_maybe_param_field_index_deletes
                )
                next_maybe_param_index_field_deletes = (
                    previous_maybe_param_index_field_deletes | current_maybe_param_index_field_deletes
                )
                next_maybe_param_field_index_field_deletes = (
                    previous_maybe_param_field_index_field_deletes | current_maybe_param_field_index_field_deletes
                )
                inferred_effects = effect_context.effects.join(EffectSet(deletes_params=current_param_deletes))
                summary_effects = inferred_effects
                if function.declared_effects is not None:
                    if not self._effect_subset(inferred_effects, function.declared_effects):
                        raise TypeFlowError(f"function '{function.name}' effects exceed declared effect contract")
                    summary_effects = function.declared_effects
                next_value = previous.join(return_value, max_members=self.max_variant_members)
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
                        *(binding.value for binding in current_captured_writes.values()),
                    ),
                )
                next_return_field_writes = self._join_return_field_writes(
                    previous_return_field_writes,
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
                    previous_maybe_return_field_writes,
                    current_maybe_return_field_writes,
                )
                if (
                    next_value == previous
                    and next_effects == previous_effects
                    and next_global_writes == previous_global_writes
                    and next_captured_writes == previous_captured_writes
                    and next_param_field_writes == previous_param_field_writes
                    and next_maybe_param_field_writes == previous_maybe_param_field_writes
                    and next_param_index_writes == previous_param_index_writes
                    and next_maybe_param_index_writes == previous_maybe_param_index_writes
                    and next_param_field_index_writes == previous_param_field_index_writes
                    and next_maybe_param_field_index_writes == previous_maybe_param_field_index_writes
                    and next_param_index_field_writes == previous_param_index_field_writes
                    and next_maybe_param_index_field_writes == previous_maybe_param_index_field_writes
                    and next_param_field_index_field_writes == previous_param_field_index_field_writes
                    and next_maybe_param_field_index_field_writes == previous_maybe_param_field_index_field_writes
                    and next_maybe_param_contained_field_writes == previous_maybe_param_contained_field_writes
                    and next_return_field_writes == previous_return_field_writes
                    and next_maybe_return_field_writes == previous_maybe_return_field_writes
                    and next_param_deletes == previous_param_deletes
                    and next_maybe_param_deletes == previous_maybe_param_deletes
                    and next_param_field_deletes == previous_param_field_deletes
                    and next_param_index_deletes == previous_param_index_deletes
                    and next_param_field_index_deletes == previous_param_field_index_deletes
                    and next_param_index_field_deletes == previous_param_index_field_deletes
                    and next_param_field_index_field_deletes == previous_param_field_index_field_deletes
                    and next_maybe_param_field_deletes == previous_maybe_param_field_deletes
                    and next_maybe_param_index_deletes == previous_maybe_param_index_deletes
                    and next_maybe_param_field_index_deletes == previous_maybe_param_field_index_deletes
                    and next_maybe_param_index_field_deletes == previous_maybe_param_index_field_deletes
                    and next_maybe_param_field_index_field_deletes == previous_maybe_param_field_index_field_deletes
                ):
                    summary.return_value = next_value
                    summary.effects = next_effects
                    summary.global_writes = next_global_writes
                    summary.captured_writes = next_captured_writes
                    summary.param_field_writes = next_param_field_writes
                    summary.maybe_param_field_writes = next_maybe_param_field_writes
                    summary.param_index_writes = next_param_index_writes
                    summary.maybe_param_index_writes = next_maybe_param_index_writes
                    summary.param_field_index_writes = next_param_field_index_writes
                    summary.maybe_param_field_index_writes = next_maybe_param_field_index_writes
                    summary.param_index_field_writes = next_param_index_field_writes
                    summary.maybe_param_index_field_writes = next_maybe_param_index_field_writes
                    summary.param_field_index_field_writes = next_param_field_index_field_writes
                    summary.maybe_param_field_index_field_writes = next_maybe_param_field_index_field_writes
                    summary.maybe_param_contained_field_writes = next_maybe_param_contained_field_writes
                    summary.return_field_writes = next_return_field_writes
                    summary.maybe_return_field_writes = next_maybe_return_field_writes
                    summary.param_deletes = next_param_deletes
                    summary.maybe_param_deletes = next_maybe_param_deletes
                    summary.param_field_deletes = next_param_field_deletes
                    summary.param_index_deletes = next_param_index_deletes
                    summary.param_field_index_deletes = next_param_field_index_deletes
                    summary.param_index_field_deletes = next_param_index_field_deletes
                    summary.param_field_index_field_deletes = next_param_field_index_field_deletes
                    summary.maybe_param_field_deletes = next_maybe_param_field_deletes
                    summary.maybe_param_index_deletes = next_maybe_param_index_deletes
                    summary.maybe_param_field_index_deletes = next_maybe_param_field_index_deletes
                    summary.maybe_param_index_field_deletes = next_maybe_param_index_field_deletes
                    summary.maybe_param_field_index_field_deletes = next_maybe_param_field_index_field_deletes
                    summary.status = SummaryStatus.SOLVED
                    return summary.return_value
                summary.return_value = next_value
                summary.effects = next_effects
                summary.global_writes = next_global_writes
                summary.captured_writes = next_captured_writes
                summary.param_field_writes = next_param_field_writes
                summary.maybe_param_field_writes = next_maybe_param_field_writes
                summary.param_index_writes = next_param_index_writes
                summary.maybe_param_index_writes = next_maybe_param_index_writes
                summary.param_field_index_writes = next_param_field_index_writes
                summary.maybe_param_field_index_writes = next_maybe_param_field_index_writes
                summary.param_index_field_writes = next_param_index_field_writes
                summary.maybe_param_index_field_writes = next_maybe_param_index_field_writes
                summary.param_field_index_field_writes = next_param_field_index_field_writes
                summary.maybe_param_field_index_field_writes = next_maybe_param_field_index_field_writes
                summary.maybe_param_contained_field_writes = next_maybe_param_contained_field_writes
                summary.return_field_writes = next_return_field_writes
                summary.maybe_return_field_writes = next_maybe_return_field_writes
                summary.param_deletes = next_param_deletes
                summary.maybe_param_deletes = next_maybe_param_deletes
                summary.param_field_deletes = next_param_field_deletes
                summary.param_index_deletes = next_param_index_deletes
                summary.param_field_index_deletes = next_param_field_index_deletes
                summary.param_index_field_deletes = next_param_index_field_deletes
                summary.param_field_index_field_deletes = next_param_field_index_field_deletes
                summary.maybe_param_field_deletes = next_maybe_param_field_deletes
                summary.maybe_param_index_deletes = next_maybe_param_index_deletes
                summary.maybe_param_field_index_deletes = next_maybe_param_field_index_deletes
                summary.maybe_param_index_field_deletes = next_maybe_param_index_field_deletes
                summary.maybe_param_field_index_field_deletes = next_maybe_param_field_index_field_deletes
                previous = next_value
                previous_effects = next_effects
                previous_global_writes = next_global_writes
                previous_captured_writes = next_captured_writes
                previous_param_field_writes = next_param_field_writes
                previous_maybe_param_field_writes = next_maybe_param_field_writes
                previous_param_index_writes = next_param_index_writes
                previous_maybe_param_index_writes = next_maybe_param_index_writes
                previous_param_field_index_writes = next_param_field_index_writes
                previous_maybe_param_field_index_writes = next_maybe_param_field_index_writes
                previous_param_index_field_writes = next_param_index_field_writes
                previous_maybe_param_index_field_writes = next_maybe_param_index_field_writes
                previous_param_field_index_field_writes = next_param_field_index_field_writes
                previous_maybe_param_field_index_field_writes = next_maybe_param_field_index_field_writes
                previous_maybe_param_contained_field_writes = next_maybe_param_contained_field_writes
                previous_return_field_writes = next_return_field_writes
                previous_maybe_return_field_writes = next_maybe_return_field_writes
                previous_param_deletes = next_param_deletes
                previous_maybe_param_deletes = next_maybe_param_deletes
                previous_param_field_deletes = next_param_field_deletes
                previous_param_index_deletes = next_param_index_deletes
                previous_param_field_index_deletes = next_param_field_index_deletes
                previous_param_index_field_deletes = next_param_index_field_deletes
                previous_param_field_index_field_deletes = next_param_field_index_field_deletes
                previous_maybe_param_field_deletes = next_maybe_param_field_deletes
                previous_maybe_param_index_deletes = next_maybe_param_index_deletes
                previous_maybe_param_field_index_deletes = next_maybe_param_field_index_deletes
                previous_maybe_param_index_field_deletes = next_maybe_param_index_field_deletes
                previous_maybe_param_field_index_field_deletes = next_maybe_param_field_index_field_deletes
            summary.status = SummaryStatus.FAILED
            raise TypeFlowError(
                f"function summary '{function.name}' did not converge after {self.max_summary_iterations} iteration(s)"
            )
        finally:
            self.current_module = previous_module
