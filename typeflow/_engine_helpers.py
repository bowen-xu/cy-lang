"""TypeFlow engine 使用的无状态纯函数。"""

from __future__ import annotations

import math

__all__: list[str] = []

from typeflow._engine_model import (
    _DICT_DYNAMIC_KEY_MARKER,
    _DICT_DYNAMIC_REMOVE_KEY_MARKER,
    UNKNOWN_CONST,
    AbstractValue,
    AssignmentTarget,
    Escape,
    Expr,
    FunctionKey,
    KwStarArg,
    ListLiteral,
    Literal,
    Name,
    TupleLiteral,
    TypeEnv,
    TypeKey,
    TypeSet,
)


def _is_variant_candidate(value: AbstractValue) -> bool:
    return not value.type_set.is_top and not value.type_set.is_bottom and len(value.type_set.members) > 1

def _join_return_site_values(
    left: dict[int, AbstractValue],
    right: dict[int, AbstractValue],
    *,
    max_members: int,
) -> dict[int, AbstractValue]:
    result = dict(left)
    for key, value in right.items():
        result[key] = result.get(key, AbstractValue.bottom()).join(value, max_members=max_members)
    return result

def _join_return_site_envs(
    left: dict[int, TypeEnv],
    right: dict[int, TypeEnv],
    *,
    max_members: int,
) -> dict[int, TypeEnv]:
    result = dict(left)
    for key, env in right.items():
        result[key] = result.get(key, TypeEnv.unreachable()).join(env, max_members=max_members)
    return result

def _join_escape_site_contexts(
    left: dict[int, tuple[str, AbstractValue, TypeEnv]],
    right: dict[int, tuple[str, AbstractValue, TypeEnv]],
    *,
    max_members: int,
) -> dict[int, tuple[str, AbstractValue, TypeEnv]]:
    result = dict(left)
    for key, (subject, value, env) in right.items():
        if key not in result:
            result[key] = (subject, value, env)
            continue
        existing_subject, existing_value, existing_env = result[key]
        result[key] = (
            existing_subject,
            existing_value.join(value, max_members=max_members),
            existing_env.join(env, max_members=max_members),
        )
    return result

def _escape_subject(stmt: Escape) -> str:
    return stmt.value.name if isinstance(stmt.value, Name) else "escape"

def _normalize_static_dict_entries(
    entries: tuple[tuple[object, AbstractValue], ...],
) -> tuple[tuple[object, AbstractValue], ...]:
    order: list[object] = []
    latest: dict[object, AbstractValue] = {}
    for key, value in entries:
        if key not in latest:
            order.append(key)
        latest[key] = value
    return tuple((key, latest[key]) for key in order)

def _join_static_set_entries(
    left: tuple[AbstractValue, ...],
    right: tuple[AbstractValue, ...],
) -> tuple[AbstractValue, ...]:
    entries = list(left)
    known = {
        entry.const_value
        for entry in left
        if entry.const_value is not UNKNOWN_CONST
    }
    for entry in right:
        if entry.const_value is UNKNOWN_CONST:
            entries.append(entry)
            continue
        if entry.const_value not in known:
            entries.append(entry)
            known.add(entry.const_value)
    return tuple(entries)

def _is_static_dict_key(value: object) -> bool:
    if value is UNKNOWN_CONST:
        return False
    if isinstance(value, float) and math.isnan(value):
        return False
    return isinstance(value, (str, int, bool, float))

def _dynamic_dict_key_marker(value: AbstractValue) -> tuple[str, tuple[TypeKey, ...]]:
    members = () if value.type_set.is_top or value.type_set.is_bottom else tuple(sorted(value.type_set.members))
    return (_DICT_DYNAMIC_KEY_MARKER, members)

def _dynamic_dict_remove_key_marker(value: AbstractValue, static_key: object = UNKNOWN_CONST) -> tuple[object, ...]:
    members = () if value.type_set.is_top or value.type_set.is_bottom else tuple(sorted(value.type_set.members))
    if _is_static_dict_key(static_key):
        return (_DICT_DYNAMIC_REMOVE_KEY_MARKER, members, static_key)
    return (_DICT_DYNAMIC_REMOVE_KEY_MARKER, members)

def _is_dynamic_dict_key_marker(value: object) -> bool:
    return (
        isinstance(value, tuple)
        and len(value) in {2, 3}
        and value[0] in {_DICT_DYNAMIC_KEY_MARKER, _DICT_DYNAMIC_REMOVE_KEY_MARKER}
        and isinstance(value[1], tuple)
        and all(isinstance(member, TypeKey) for member in value[1])
        and (len(value) == 2 or _is_static_dict_key(value[2]))
    )

def _is_dynamic_dict_remove_key_marker(value: object) -> bool:
    return _is_dynamic_dict_key_marker(value) and value[0] == _DICT_DYNAMIC_REMOVE_KEY_MARKER

def _dynamic_dict_key_type_set(value: object) -> TypeSet:
    if not _is_dynamic_dict_key_marker(value):
        return TypeSet.bottom()
    members = value[1]
    return TypeSet.from_iterable(members) if members else TypeSet.top()

def _dynamic_dict_marker_static_key(value: object) -> object:
    if not _is_dynamic_dict_key_marker(value) or len(value) != 3:
        return UNKNOWN_CONST
    return value[2]

def _summary_param_object_id(key: FunctionKey, index: int) -> str:
    module = key.module or ""
    signature = ",".join(item or "" for item in key.param_signature)
    args = ",".join(key.arg_storage_types)
    static = ",".join(key.arg_static_values)
    return f"summary-param:{module}:{key.name}:{signature}:{args}:{static}:{index}"

def _summary_param_contained_object_id(key: FunctionKey, index: int) -> str:
    module = key.module or ""
    signature = ",".join(item or "" for item in key.param_signature)
    args = ",".join(key.arg_storage_types)
    static = ",".join(key.arg_static_values)
    return f"summary-param-contained:{module}:{key.name}:{signature}:{args}:{static}:{index}"

def _summary_param_local_ref_id(key: FunctionKey, index: int) -> str:
    module = key.module or ""
    signature = ",".join(item or "" for item in key.param_signature)
    args = ",".join(key.arg_storage_types)
    static = ",".join(key.arg_static_values)
    return f"summary-param-local-ref:{module}:{key.name}:{signature}:{args}:{static}:{index}"

def _summary_return_object_id(key: FunctionKey, materialization_site: str | None, object_id: str) -> str:
    module = key.module or ""
    signature = ",".join(item or "" for item in key.param_signature)
    args = ",".join(key.arg_storage_types)
    static = ",".join(key.arg_static_values)
    site = materialization_site or "summary"
    return f"summary-return:{module}:{key.name}:{signature}:{args}:{static}:{site}:{object_id}"

def _kwstar_value(expr: Expr) -> Expr:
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

def _target_label(target: AssignmentTarget) -> str:
    names = _target_names(target)
    return ", ".join(names) if names else "target"

def _operator_method_names(op: str) -> tuple[str, ...]:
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

def _unary_operator_method_name(op: str) -> str | None:
    return {
        "+": "__pos__",
        "-": "__neg__",
        "~": "__invert__",
        "abs": "__abs__",
    }.get(op)

def _operator_method_unary_op(name: str) -> str | None:
    return {
        "__pos__": "+",
        "__neg__": "-",
        "__invert__": "~",
        "__abs__": "abs",
    }.get(name)

def _operator_method_binary_op(name: str) -> str | None:
    for op in ("+", "-", "*", "/", "//", "%", "**", "&", "|", "^", "<<", ">>", "==", "!=", "<", "<=", ">", ">="):
        if name in _operator_method_names(op):
            return op
    return None

def _operator_method_reflected_binary_op(name: str) -> str | None:
    for op in ("+", "-", "*", "/", "//", "%", "**", "&", "|", "^", "<<", ">>"):
        if name in _reflected_operator_method_names(op):
            return op
    return None

def _reflected_operator_method_names(op: str) -> tuple[str, ...]:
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

def _slice_const(expr: Expr | None) -> int | None:
    if expr is None:
        return None
    if isinstance(expr, Literal) and isinstance(expr.value, int):
        return expr.value
    return None
