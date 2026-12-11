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
    """Declare the current write snapshot required for return-field join."""

    @property
    def current_global_writes(self) -> _GlobalWrites:
        """Return current definite global writes."""
        ...

    @property
    def current_captured_writes(self) -> _GlobalWrites:
        """Return current definite capture writes."""
        ...

    @property
    def current_param_field_writes(self) -> _ParamFieldWrites:
        """Return current definite parameter field writes."""
        ...

    @property
    def current_param_index_writes(self) -> _ParamIndexWrites:
        """Return current definite parameter index writes."""
        ...

    @property
    def current_param_field_index_writes(self) -> _ParamFieldIndexWrites:
        """Return current definite parameter field-index writes."""
        ...

    @property
    def current_param_index_field_writes(self) -> _ParamIndexFieldWrites:
        """Return current definite parameter index-field writes."""
        ...

    @property
    def current_param_field_index_field_writes(
        self,
    ) -> _ParamFieldIndexFieldWrites:
        """Return current definite parameter field-index-field writes."""
        ...

    @property
    def current_maybe_param_field_writes(self) -> _ParamFieldWrites:
        """Return current maybe parameter field writes."""
        ...

    @property
    def current_maybe_param_index_writes(self) -> _ParamIndexWrites:
        """Return current maybe parameter index writes."""
        ...

    @property
    def current_maybe_param_field_index_writes(
        self,
    ) -> _ParamFieldIndexWrites:
        """Return current maybe parameter field-index writes."""
        ...

    @property
    def current_maybe_param_index_field_writes(
        self,
    ) -> _ParamIndexFieldWrites:
        """Return current maybe parameter index-field writes."""
        ...

    @property
    def current_maybe_param_field_index_field_writes(
        self,
    ) -> _ParamFieldIndexFieldWrites:
        """Return current maybe parameter field-index-field writes."""
        ...

    @property
    def current_maybe_param_contained_field_writes(self) -> _ParamFieldWrites:
        """Return current maybe parameter contained-object field writes."""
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
    """Merge definite/maybe return-field writes for a single summary iteration."""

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
