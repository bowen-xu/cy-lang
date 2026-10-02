"""Assemble the immutable snapshot produced by one summary iteration."""

from __future__ import annotations

from dataclasses import replace
from typing import Protocol

from typeflow.domain import AbstractValue, BindingFact
from typeflow.functions import EffectSet, FunctionSummary

__all__: list[str] = ["build_next_summary"]


_GlobalWrites = dict[str, BindingFact]
_ParamFieldWrites = dict[tuple[int, str], AbstractValue]
_ParamIndexWrites = dict[tuple[int, object], AbstractValue]
_ParamFieldIndexWrites = dict[tuple[int, tuple[str, ...], object], AbstractValue]
_ParamIndexFieldWrites = dict[tuple[int, object, tuple[str, ...]], AbstractValue]
_ParamFieldIndexFieldWrites = dict[
    tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue
]


class _SummaryWriteStateLike(Protocol):
    """提供 summary 快照所需的下一轮 write 状态。"""

    @property
    def next_global_writes(self) -> _GlobalWrites:
        """返回下一轮确定的全局写入。"""
        ...

    @property
    def next_captured_writes(self) -> _GlobalWrites:
        """返回下一轮确定的捕获写入。"""
        ...

    @property
    def next_param_field_writes(self) -> _ParamFieldWrites:
        """返回下一轮确定的参数字段写入。"""
        ...

    @property
    def next_maybe_param_field_writes(self) -> _ParamFieldWrites:
        """返回下一轮可能的参数字段写入。"""
        ...

    @property
    def next_param_index_writes(self) -> _ParamIndexWrites:
        """返回下一轮确定的参数索引写入。"""
        ...

    @property
    def next_maybe_param_index_writes(self) -> _ParamIndexWrites:
        """返回下一轮可能的参数索引写入。"""
        ...

    @property
    def next_param_field_index_writes(self) -> _ParamFieldIndexWrites:
        """返回下一轮确定的参数字段索引写入。"""
        ...

    @property
    def next_maybe_param_field_index_writes(self) -> _ParamFieldIndexWrites:
        """返回下一轮可能的参数字段索引写入。"""
        ...

    @property
    def next_param_index_field_writes(self) -> _ParamIndexFieldWrites:
        """返回下一轮确定的参数索引字段写入。"""
        ...

    @property
    def next_maybe_param_index_field_writes(self) -> _ParamIndexFieldWrites:
        """返回下一轮可能的参数索引字段写入。"""
        ...

    @property
    def next_param_field_index_field_writes(
        self,
    ) -> _ParamFieldIndexFieldWrites:
        """返回下一轮确定的参数字段索引字段写入。"""
        ...

    @property
    def next_maybe_param_field_index_field_writes(
        self,
    ) -> _ParamFieldIndexFieldWrites:
        """返回下一轮可能的参数字段索引字段写入。"""
        ...

    @property
    def next_maybe_param_contained_field_writes(self) -> _ParamFieldWrites:
        """返回下一轮可能的参数包含对象字段写入。"""
        ...


class _SummaryDeleteStateLike(Protocol):
    """提供 summary 快照所需的下一轮 delete 状态。"""

    @property
    def next_param_deletes(self) -> frozenset[int]:
        """返回下一轮确定删除的参数。"""
        ...

    @property
    def next_maybe_param_deletes(self) -> frozenset[int]:
        """返回下一轮可能删除的参数。"""
        ...

    @property
    def next_param_field_deletes(
        self,
    ) -> frozenset[tuple[int, tuple[str, ...]]]:
        """返回下一轮确定删除的参数字段。"""
        ...

    @property
    def next_param_index_deletes(self) -> frozenset[tuple[int, object]]:
        """返回下一轮确定删除的参数索引。"""
        ...

    @property
    def next_param_field_index_deletes(
        self,
    ) -> frozenset[tuple[int, tuple[str, ...], object]]:
        """返回下一轮确定删除的参数字段索引。"""
        ...

    @property
    def next_param_index_field_deletes(
        self,
    ) -> frozenset[tuple[int, object, tuple[str, ...]]]:
        """返回下一轮确定删除的参数索引字段。"""
        ...

    @property
    def next_param_field_index_field_deletes(
        self,
    ) -> frozenset[
        tuple[int, tuple[str, ...], object, tuple[str, ...]]
    ]:
        """返回下一轮确定删除的参数字段索引字段。"""
        ...

    @property
    def next_maybe_param_field_deletes(
        self,
    ) -> frozenset[tuple[int, tuple[str, ...]]]:
        """返回下一轮可能删除的参数字段。"""
        ...

    @property
    def next_maybe_param_index_deletes(
        self,
    ) -> frozenset[tuple[int, object]]:
        """返回下一轮可能删除的参数索引。"""
        ...

    @property
    def next_maybe_param_field_index_deletes(
        self,
    ) -> frozenset[tuple[int, tuple[str, ...], object]]:
        """返回下一轮可能删除的参数字段索引。"""
        ...

    @property
    def next_maybe_param_index_field_deletes(
        self,
    ) -> frozenset[tuple[int, object, tuple[str, ...]]]:
        """返回下一轮可能删除的参数索引字段。"""
        ...

    @property
    def next_maybe_param_field_index_field_deletes(
        self,
    ) -> frozenset[
        tuple[int, tuple[str, ...], object, tuple[str, ...]]
    ]:
        """返回下一轮可能删除的参数字段索引字段。"""
        ...


def build_next_summary(
    summary: FunctionSummary,
    return_value: AbstractValue,
    effects: EffectSet,
    write_state: _SummaryWriteStateLike,
    delete_state: _SummaryDeleteStateLike,
    return_field_writes: dict[tuple[str, str], AbstractValue],
    maybe_return_field_writes: dict[tuple[str, str], AbstractValue],
) -> FunctionSummary:
    """将一次 summary iteration 的 write/delete 状态安装到新快照。"""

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
