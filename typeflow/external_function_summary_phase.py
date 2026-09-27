"""外部函数摘要的声明式物化阶段。"""

from __future__ import annotations

from typeflow.domain import AbstractValue
from typeflow.functions import (
    EffectSet,
    FunctionDef,
    FunctionSummary,
    SummaryStatus,
)

__all__: list[str] = [
    "ExternalFunctionSummaryPhase",
]


class ExternalFunctionSummaryPhase:
    """把外部声明中的 ABI effect 复制到可消费摘要。"""

    def _solve_external_function_summary(
        self, function: FunctionDef, summary: FunctionSummary
    ) -> AbstractValue:
        return_value = self._external_function_return(function)

        summary.return_value = return_value

        summary.return_param = function.declared_return_param

        summary.return_param_contained = function.declared_return_param_contained

        summary.return_param_field = function.declared_return_param_field

        summary.return_param_field_path = function.declared_return_param_field_path

        summary.return_param_field_index = function.declared_return_param_field_index

        summary.return_param_field_index_param = (
            function.declared_return_param_field_index_param
        )

        summary.return_param_field_index_param_field = (
            function.declared_return_param_field_index_param_field
        )

        summary.return_param_field_index_field = (
            function.declared_return_param_field_index_field
        )

        summary.return_param_contained_field = (
            function.declared_return_param_contained_field
        )

        summary.return_param_index = function.declared_return_param_index

        summary.return_param_index_param = function.declared_return_param_index_param

        summary.return_param_index_param_field = (
            function.declared_return_param_index_param_field
        )

        summary.return_param_index_field = function.declared_return_param_index_field

        summary.return_deref_param = function.declared_return_deref_param

        summary.param_names = tuple(param.name for param in function.params)

        summary.effects = function.declared_effects or EffectSet.empty()

        summary.param_field_writes = self._declared_param_field_writes(
            function.declared_param_field_writes
        )

        summary.maybe_param_field_writes = self._declared_param_field_writes(
            function.declared_maybe_param_field_writes
        )

        summary.param_index_writes = self._declared_param_index_writes(
            function.declared_param_index_writes
        )

        summary.maybe_param_index_writes = self._declared_param_index_writes(
            function.declared_maybe_param_index_writes
        )

        summary.param_field_index_writes = self._declared_param_field_index_writes(
            function.declared_param_field_index_writes
        )

        summary.maybe_param_field_index_writes = (
            self._declared_param_field_index_writes(
                function.declared_maybe_param_field_index_writes
            )
        )

        summary.param_index_field_writes = self._declared_param_index_field_writes(
            function.declared_param_index_field_writes
        )

        summary.maybe_param_index_field_writes = (
            self._declared_param_index_field_writes(
                function.declared_maybe_param_index_field_writes
            )
        )

        summary.param_field_index_field_writes = (
            self._declared_param_field_index_field_writes(
                function.declared_param_field_index_field_writes
            )
        )

        summary.maybe_param_field_index_field_writes = (
            self._declared_param_field_index_field_writes(
                function.declared_maybe_param_field_index_field_writes
            )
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

        summary.param_field_index_field_deletes = (
            function.declared_param_field_index_field_deletes
        )

        summary.maybe_param_deletes = function.declared_maybe_param_deletes

        summary.maybe_param_field_deletes = function.declared_maybe_param_field_deletes

        summary.maybe_param_index_deletes = function.declared_maybe_param_index_deletes

        summary.maybe_param_field_index_deletes = (
            function.declared_maybe_param_field_index_deletes
        )

        summary.maybe_param_index_field_deletes = (
            function.declared_maybe_param_index_field_deletes
        )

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

        summary.global_writes = self._declared_global_writes(
            function.declared_global_writes
        )

        summary.maybe_global_writes = self._declared_global_writes(
            function.declared_maybe_global_writes
        )

        summary.status = SummaryStatus.SOLVED

        summary.iterations = 1

        return summary.return_value
