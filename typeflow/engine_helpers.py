"""Stateless pure functions used by the TypeFlow engine."""

from __future__ import annotations

import math

__all__: list[str] = [
    "dynamic_dict_key_marker",
    "dynamic_dict_key_type_set",
    "dynamic_dict_marker_static_key",
    "dynamic_dict_remove_key_marker",
    "escape_subject",
    "is_dynamic_dict_key_marker",
    "is_dynamic_dict_remove_key_marker",
    "is_static_dict_key",
    "is_variant_candidate",
    "join_static_set_entries",
    "kwstar_value",
    "normalize_static_dict_entries",
    "operator_method_binary_op",
    "operator_method_names",
    "operator_method_reflected_binary_op",
    "operator_method_unary_op",
    "reflected_operator_method_names",
    "slice_const",
    "summary_param_contained_object_id",
    "summary_param_local_ref_id",
    "summary_param_object_id",
    "summary_return_object_id",
    "target_label",
    "unary_operator_method_name",
]

from typing import TypeAlias, TypeGuard, cast

from typeflow.domain import UNKNOWN_CONST, AbstractValue, TypeSet
from typeflow.engine_constants import (
    DICT_DYNAMIC_KEY_MARKER,
    DICT_DYNAMIC_REMOVE_KEY_MARKER,
)
from typeflow.functions import FunctionKey
from typeflow.model import (
    AssignmentTarget,
    Escape,
    Expr,
    KwStarArg,
    ListLiteral,
    Literal,
    Name,
    TupleLiteral,
)
from typeflow.types import TypeKey

_DynamicDictKeyMarker: TypeAlias = (
    tuple[str, tuple[TypeKey, ...]] | tuple[str, tuple[TypeKey, ...], object]
)


def is_variant_candidate(value: AbstractValue) -> bool:
    """Check whether a value contains multiple concrete types that can converge to a variant."""

    return (
        not value.type_set.is_top
        and not value.type_set.is_bottom
        and len(value.type_set.members) > 1
    )


def escape_subject(stmt: Escape) -> str:
    """Return a human-readable subject for an escape statement."""

    return stmt.value.name if isinstance(stmt.value, Name) else "escape"


def normalize_static_dict_entries(
    entries: tuple[tuple[object, AbstractValue], ...],
) -> tuple[tuple[object, AbstractValue], ...]:
    """Merge the latest values for static dict keys in first-seen order."""

    order: list[object] = []
    latest: dict[object, AbstractValue] = {}
    for key, value in entries:
        if key not in latest:
            order.append(key)
        latest[key] = value
    return tuple((key, latest[key]) for key in order)


def join_static_set_entries(
    left: tuple[AbstractValue, ...],
    right: tuple[AbstractValue, ...],
) -> tuple[AbstractValue, ...]:
    """Merge two sets of static collection facts while preserving stable order."""

    entries = list(left)
    known = {
        entry.const_value for entry in left if entry.const_value is not UNKNOWN_CONST
    }
    for entry in right:
        if entry.const_value is UNKNOWN_CONST:
            entries.append(entry)
            continue
        if entry.const_value not in known:
            entries.append(entry)
            known.add(entry.const_value)
    return tuple(entries)


def is_static_dict_key(value: object) -> bool:
    """Check whether a value is valid as a static dict key."""

    if value is UNKNOWN_CONST:
        return False
    if isinstance(value, float) and math.isnan(value):
        return False
    return isinstance(value, (str, int, bool, float))


def dynamic_dict_key_marker(value: AbstractValue) -> tuple[str, tuple[TypeKey, ...]]:
    """Build a stable type marker for a dynamic dict key."""

    members = (
        ()
        if value.type_set.is_top or value.type_set.is_bottom
        else tuple(sorted(value.type_set.members))
    )
    return (DICT_DYNAMIC_KEY_MARKER, members)


def dynamic_dict_remove_key_marker(
    value: AbstractValue, static_key: object = UNKNOWN_CONST
) -> tuple[object, ...]:
    """Build a stable type and key marker for a dynamically deleted dict key."""

    members = (
        ()
        if value.type_set.is_top or value.type_set.is_bottom
        else tuple(sorted(value.type_set.members))
    )
    if is_static_dict_key(static_key):
        return (DICT_DYNAMIC_REMOVE_KEY_MARKER, members, static_key)
    return (DICT_DYNAMIC_REMOVE_KEY_MARKER, members)


def is_dynamic_dict_key_marker(value: object) -> TypeGuard[_DynamicDictKeyMarker]:
    """Check whether an object is a valid dynamic dict key marker."""

    if not isinstance(value, tuple):
        return False
    marker = cast(tuple[object, ...], value)
    if len(marker) not in {2, 3}:
        return False
    if marker[0] not in {DICT_DYNAMIC_KEY_MARKER, DICT_DYNAMIC_REMOVE_KEY_MARKER}:
        return False
    members = marker[1]
    if not isinstance(members, tuple):
        return False
    member_values = cast(tuple[object, ...], members)
    if not all(isinstance(member, TypeKey) for member in member_values):
        return False
    return len(marker) == 2 or is_static_dict_key(marker[2])


def is_dynamic_dict_remove_key_marker(value: object) -> bool:
    """Check whether an object is a dynamically deleted dict key marker."""

    return (
        is_dynamic_dict_key_marker(value) and value[0] == DICT_DYNAMIC_REMOVE_KEY_MARKER
    )


def dynamic_dict_key_type_set(value: object) -> TypeSet:
    """Extract the set of types from a dynamic dict key marker."""

    if not is_dynamic_dict_key_marker(value):
        return TypeSet.bottom()
    marker = cast(tuple[str, tuple[TypeKey, ...], object], value)
    members = marker[1]
    return TypeSet.from_iterable(members) if members else TypeSet.top()


def dynamic_dict_marker_static_key(value: object) -> object:
    """Extract the optional static key from a dynamic dict marker."""

    if not is_dynamic_dict_key_marker(value) or len(value) != 3:
        return UNKNOWN_CONST
    return value[2]


def summary_param_object_id(key: FunctionKey, index: int) -> str:
    """Generate a stable object identity for a function parameter."""

    module = key.module or ""
    signature = ",".join(item or "" for item in key.param_signature)
    args = ",".join(key.arg_storage_types)
    static = ",".join(key.arg_static_values)
    return f"summary-param:{module}:{key.name}:{signature}:{args}:{static}:{index}"


def summary_param_contained_object_id(key: FunctionKey, index: int) -> str:
    """Generate a stable identity for an object contained in a function parameter."""

    module = key.module or ""
    signature = ",".join(item or "" for item in key.param_signature)
    args = ",".join(key.arg_storage_types)
    static = ",".join(key.arg_static_values)
    return f"summary-param-contained:{module}:{key.name}:{signature}:{args}:{static}:{index}"


def summary_param_local_ref_id(key: FunctionKey, index: int) -> str:
    """Generate a stable identity for a local reference to a function parameter."""

    module = key.module or ""
    signature = ",".join(item or "" for item in key.param_signature)
    args = ",".join(key.arg_storage_types)
    static = ",".join(key.arg_static_values)
    return f"summary-param-local-ref:{module}:{key.name}:{signature}:{args}:{static}:{index}"


def summary_return_object_id(
    key: FunctionKey, materialization_site: str | None, object_id: str
) -> str:
    """Generate a stable identity for an object returned by a summary."""

    module = key.module or ""
    signature = ",".join(item or "" for item in key.param_signature)
    args = ",".join(key.arg_storage_types)
    static = ",".join(key.arg_static_values)
    site = materialization_site or "summary"
    return f"summary-return:{module}:{key.name}:{signature}:{args}:{static}:{site}:{object_id}"


def kwstar_value(expr: Expr) -> Expr:
    """Return the underlying value carried by a keyword unpacking expression."""

    if isinstance(expr, KwStarArg):
        return expr.value
    return expr


def _target_names(target: AssignmentTarget) -> tuple[str, ...]:
    if isinstance(target, str):
        return (target,)
    if isinstance(target, Name):
        return (target.name,)
    if isinstance(target, tuple):
        return tuple(name for item in target for name in _target_names(item))
    if isinstance(target, (TupleLiteral, ListLiteral)):
        return tuple(name for item in target.elements for name in _target_names(item))
    return ()


def target_label(target: AssignmentTarget) -> str:
    """Convert an assignment target into a stable label for diagnostics."""

    names = _target_names(target)
    return ", ".join(names) if names else "target"


def operator_method_names(op: str) -> tuple[str, ...]:
    """Return the forward method name for a binary operator."""

    return {
        "+": ("__add__",),
        "-": ("__sub__",),
        "*": ("__mul__",),
        "/": ("__div__",),
        "//": ("__truncdiv__",),
        "%": ("__mod__",),
        "**": ("__pow__",),
        "&": ("__and__",),
        "|": ("__or__",),
        "^": ("__xor__",),
        "<<": ("__lshift__",),
        ">>": ("__rshift__",),
        "==": ("__eq__",),
        "!=": ("__ne__",),
        "<": ("__lt__",),
        "<=": ("__le__",),
        ">": ("__gt__",),
        ">=": ("__ge__",),
    }.get(op, ())


def unary_operator_method_name(op: str) -> str | None:
    """Return the method name corresponding to a unary operator."""

    return {
        "+": "__pos__",
        "-": "__neg__",
        "~": "__invert__",
        "abs": "__abs__",
    }.get(op)


def operator_method_unary_op(name: str) -> str | None:
    """Map a unary operator method name back to its operator."""

    return {
        "__pos__": "+",
        "__neg__": "-",
        "__invert__": "~",
        "__abs__": "abs",
    }.get(name)


def operator_method_binary_op(name: str) -> str | None:
    """Map a forward binary operator method name back to its operator."""

    for op in (
        "+",
        "-",
        "*",
        "/",
        "//",
        "%",
        "**",
        "&",
        "|",
        "^",
        "<<",
        ">>",
        "==",
        "!=",
        "<",
        "<=",
        ">",
        ">=",
    ):
        if name in operator_method_names(op):
            return op
    return None


def operator_method_reflected_binary_op(name: str) -> str | None:
    """Map a reflected binary operator method name back to its operator."""

    for op in ("+", "-", "*", "/", "//", "%", "**", "&", "|", "^", "<<", ">>"):
        if name in reflected_operator_method_names(op):
            return op
    return None


def reflected_operator_method_names(op: str) -> tuple[str, ...]:
    """Return the reflected method name corresponding to a binary operator."""

    return {
        "+": ("__radd__",),
        "-": ("__rsub__",),
        "*": ("__rmul__",),
        "/": ("__rdiv__",),
        "//": ("__rtruncdiv__",),
        "%": ("__rmod__",),
        "**": ("__rpow__",),
        "&": ("__rand__",),
        "|": ("__ror__",),
        "^": ("__rxor__",),
        "<<": ("__rlshift__",),
        ">>": ("__rrshift__",),
        "==": ("__eq__",),
        "!=": ("__ne__",),
        "<": ("__gt__",),
        "<=": ("__ge__",),
        ">": ("__lt__",),
        ">=": ("__le__",),
    }.get(op, ())


def slice_const(expr: Expr | None) -> int | None:
    """Extract statically evaluable integer slice bounds."""

    if expr is None:
        return None
    if isinstance(expr, Literal) and isinstance(expr.value, int):
        return expr.value
    return None
