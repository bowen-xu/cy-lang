"""TypeFlow summary return-field write join responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import AbstractValue, BindingFact
from typeflow.engine_model import BlockResult
from typeflow.functions import FunctionKey, FunctionSummary

__all__: list[str] = [
    "SummaryWriteStateView",
    "join_summary_return_field_writes",
]


_GlobalWrites = dict[str, BindingFact]
_ParamFieldWrites = dict[tuple[int, str], AbstractValue]
_ParamIndexWrites = dict[tuple[int, object], AbstractValue]
_ParamFieldIndexWrites = dict[tuple[int, tuple[str, ...], object], AbstractValue]
_ParamIndexFieldWrites = dict[tuple[int, object, tuple[str, ...]], AbstractValue]
_ParamFieldIndexFieldWrites = dict[
    tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue
]
_ReturnFieldWrites = dict[tuple[str, str], AbstractValue]


class SummaryWriteStateView(Protocol):
    """声明 return-field join 所需的当前写入快照。"""

    @property
    def current_global_writes(self) -> _GlobalWrites:
        """返回当前确定的全局写入。"""
        ...

    @property
    def current_captured_writes(self) -> _GlobalWrites:
        """返回当前确定的捕获写入。"""
        ...

    @property
    def current_param_field_writes(self) -> _ParamFieldWrites:
        """返回当前确定的参数字段写入。"""
        ...

    @property
    def current_param_index_writes(self) -> _ParamIndexWrites:
        """返回当前确定的参数索引写入。"""
        ...

    @property
    def current_param_field_index_writes(self) -> _ParamFieldIndexWrites:
        """返回当前确定的参数字段索引写入。"""
        ...

    @property
    def current_param_index_field_writes(self) -> _ParamIndexFieldWrites:
        """返回当前确定的参数索引字段写入。"""
        ...

    @property
    def current_param_field_index_field_writes(
        self,
    ) -> _ParamFieldIndexFieldWrites:
        """返回当前确定的参数字段索引字段写入。"""
        ...

    @property
    def current_maybe_param_field_writes(self) -> _ParamFieldWrites:
        """返回当前可能的参数字段写入。"""
        ...

    @property
    def current_maybe_param_index_writes(self) -> _ParamIndexWrites:
        """返回当前可能的参数索引写入。"""
        ...

    @property
    def current_maybe_param_field_index_writes(
        self,
    ) -> _ParamFieldIndexWrites:
        """返回当前可能的参数字段索引写入。"""
        ...

    @property
    def current_maybe_param_index_field_writes(
        self,
    ) -> _ParamIndexFieldWrites:
        """返回当前可能的参数索引字段写入。"""
        ...

    @property
    def current_maybe_param_field_index_field_writes(
        self,
    ) -> _ParamFieldIndexFieldWrites:
        """返回当前可能的参数字段索引字段写入。"""
        ...

    @property
    def current_maybe_param_contained_field_writes(self) -> _ParamFieldWrites:
        """返回当前可能的参数包含对象字段写入。"""
        ...


def join_summary_return_field_writes(
    *,
    return_field_writes_from_result: Callable[..., _ReturnFieldWrites],
    join_return_field_writes: Callable[
        [_ReturnFieldWrites, _ReturnFieldWrites], _ReturnFieldWrites
    ],
    key: FunctionKey,
    return_value: AbstractValue,
    result: BlockResult,
    summary: FunctionSummary,
    write_state: SummaryWriteStateView,
) -> tuple[_ReturnFieldWrites, _ReturnFieldWrites]:
    """合并一次 summary iteration 的 definite/maybe return-field writes。"""

    current_global_writes = write_state.current_global_writes
    current_captured_writes = write_state.current_captured_writes
    current_return_field_writes = return_field_writes_from_result(
        key,
        return_value,
        result.effect_env,
        extra_roots=(
            *write_state.current_param_field_writes.values(),
            *write_state.current_param_index_writes.values(),
            *write_state.current_param_field_index_writes.values(),
            *write_state.current_param_index_field_writes.values(),
            *write_state.current_param_field_index_field_writes.values(),
            *(binding.value for binding in current_global_writes.values()),
            *(binding.value for binding in current_captured_writes.values()),
        ),
    )
    next_return_field_writes = join_return_field_writes(
        summary.return_field_writes,
        current_return_field_writes,
    )
    current_maybe_return_field_writes = return_field_writes_from_result(
        key,
        return_value,
        result.effect_env,
        extra_roots=(
            *write_state.current_maybe_param_field_writes.values(),
            *write_state.current_maybe_param_index_writes.values(),
            *write_state.current_maybe_param_field_index_writes.values(),
            *write_state.current_maybe_param_index_field_writes.values(),
            *write_state.current_maybe_param_field_index_field_writes.values(),
            *write_state.current_maybe_param_contained_field_writes.values(),
            *(binding.value for binding in current_global_writes.values()),
            *(binding.value for binding in current_captured_writes.values()),
        ),
        include_maybe=True,
    )
    next_maybe_return_field_writes = join_return_field_writes(
        summary.maybe_return_field_writes,
        current_maybe_return_field_writes,
    )
    return next_return_field_writes, next_maybe_return_field_writes
