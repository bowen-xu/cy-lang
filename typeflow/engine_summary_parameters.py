"""Prepare function-summary parameter environments and return values."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from typeflow.domain import AbstractValue, TypeEnv, TypeSet
from typeflow.engine_helpers import (
    summary_param_contained_object_id,
    summary_param_local_ref_id,
    summary_param_object_id,
)
from typeflow.engine_model import BlockResult
from typeflow.functions import FunctionDef, FunctionKey
from typeflow.types import TypeKey

__all__: list[str] = [
    "SummaryParameterCallbacks",
    "normalize_summary_return_value",
    "prepare_summary_parameters",
]


@dataclass(frozen=True, slots=True)
class SummaryParameterCallbacks:
    """Concrete callback bundle crossing the summary parameter boundary."""

    resolve_annotation: Callable[[str | None], str | None]
    effective_param_annotation: Callable[[object, AbstractValue], str | None]
    check_assignable: Callable[[str, AbstractValue], None]
    coerce_value_for_declared_storage: Callable[[str, AbstractValue], AbstractValue]
    param_const_value: Callable[[object, str | None, AbstractValue], object]
    is_param_ref_boundary: Callable[[str | None, AbstractValue], bool]
    annotation_members: Callable[[str], tuple[TypeKey, ...]]


def prepare_summary_parameters(
    callbacks: SummaryParameterCallbacks,
    function: FunctionDef,
    key: FunctionKey,
    args: list[AbstractValue],
    env: TypeEnv,
) -> TypeEnv:
    """Normalize call arguments into summary placeholders and local bindings."""

    current = env
    for index, (param, arg) in enumerate(zip(function.params, args, strict=True)):
        original_arg = arg
        param_annotation = callbacks.resolve_annotation(
            callbacks.effective_param_annotation(param, arg)
        )
        if param_annotation is not None:
            callbacks.check_assignable(param_annotation, arg)
            arg = callbacks.coerce_value_for_declared_storage(param_annotation, arg)
        object_placeholder_ids: frozenset[str] = (
            frozenset({summary_param_object_id(key, index)})
            if arg.object_ids
            else frozenset()
        )
        contained_placeholder_ids: frozenset[str] = (
            frozenset({summary_param_contained_object_id(key, index)})
            if arg.contained_object_ids
            else frozenset()
        )
        const_source = original_arg if param.is_args or param.is_kwargs else arg
        const_value = callbacks.param_const_value(
            param, param_annotation, const_source
        )
        param_ref_targets: frozenset[str] = (
            frozenset({param.name})
            if callbacks.is_param_ref_boundary(param_annotation, arg)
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


def normalize_summary_return_value(
    callbacks: SummaryParameterCallbacks,
    function: FunctionDef,
    result: BlockResult,
    return_annotation: str | None,
) -> AbstractValue:
    """Normalize a CFG return value against the declared return annotation."""

    return_value = result.returns
    if return_annotation is None:
        return return_value
    if return_value.type_set.is_bottom:
        return_value = AbstractValue.from_type_set(
            TypeSet.from_iterable(callbacks.annotation_members(return_annotation)),
            storage_type=return_annotation,
            origin=f"return {function.name}",
        )
    callbacks.check_assignable(return_annotation, return_value)
    return callbacks.coerce_value_for_declared_storage(return_annotation, return_value)
