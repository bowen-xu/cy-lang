"""TypeFlow 引擎各职责 mixin 共享的数据结构、常量与纯函数。"""

from __future__ import annotations

import math
from copy import deepcopy
from collections import deque
from dataclasses import dataclass, field, fields as dataclass_fields, is_dataclass, replace
from typing import Any, Iterable, Sequence

from typeflow.cfg import CFGBuilder, ControlFlowGraph, ExceptionRoute
from typeflow.classes import ClassDef, FieldDef, InterfaceDef
from typeflow.domain import (
    AbstractValue,
    BindingFact,
    DELETED_CONST,
    LazyIteratorEffect,
    TypeEnv,
    TypeSet,
    UNKNOWN_CONST,
    literal_type,
)
from typeflow.functions import (
    EffectSet,
    FunctionDef,
    FunctionKey,
    FunctionParam,
    FunctionSummary,
    ModuleDef,
    ModuleSummary,
    SummaryStatus,
    module_import_dependencies,
)
from typeflow.policy import TypeFlowPolicy, VariantPolicy
from typeflow.types import TypeAliasResolver, TypeKey, parse_type, storage_type_from_members
from typeflow.types import TypeKind, type_members_from_storage_type, variant_members_in_source_order
from typeflow.validation import ValidationIssue, validate_lowering_ready
from typeflow.model import (
    Assign,
    AssignmentTarget,
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    Call,
    ClassPatternMatch,
    ConditionalExpr,
    Del,
    DictLiteral,
    Escape,
    ExceptionBind,
    ExceptHandler,
    Expr,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    ForIterableNonEmpty,
    ForIterBinding,
    GlobalDecl,
    HasAttr,
    If,
    IsInstance,
    IndexAccess,
    IndexAssign,
    Invoke,
    KwStarArg,
    LambdaExpr,
    Literal,
    LiteralPatternMatch,
    ListLiteral,
    LocalFunctionExpr,
    MatchBind,
    MatchUnbind,
    MethodCall,
    MatchPattern,
    Move,
    Match,
    Name,
    NewObject,
    MatchNonExhaustive,
    Deref,
    NonlocalDecl,
    Pass,
    PlacementArray,
    PlacementNew,
    Raise,
    RefAssign,
    RefOf,
    Return,
    SetLiteral,
    SliceExpr,
    StarArg,
    Stmt,
    TupleAssign,
    TupleLiteral,
    TuplePatternMatch,
    Try,
    TypeIs,
    TypeLiteral,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    For,
    While,
)


class TypeFlowError(Exception):
    pass


_NOT_CREF_PARAM = object()
_DYNAMIC_SLICE_BOUND = object()
_STATIC_SEARCH_MISSING = object()
_MIN_MAX_KEY_MARKER = object()
_MIN_MAX_DEFAULT_MARKER = object()
_ZIP_STRICT_MARKER = object()
_PRINT_SEP_MARKER = object()
_PRINT_END_MARKER = object()
_SET_MAYBE_PRESENT_ORIGIN = "set maybe-present dynamic member"
_DICT_DYNAMIC_KEY_MARKER = "typeflow_dynamic_dict_key"
_DICT_DYNAMIC_REMOVE_KEY_MARKER = "typeflow_dynamic_dict_remove_key"
_WIDENED_ALLOC_GENERATION = 1_000_000_000
_INTEGER_PRIMITIVES = frozenset(parse_type(name) for name in (
    "int8",
    "int16",
    "int32",
    "int64",
    "uint8",
    "uint16",
    "uint32",
    "uint64",
))
_BOOL_PRIMITIVE = parse_type("bool")
_INTEGER_LIKE_PRIMITIVES = frozenset((*_INTEGER_PRIMITIVES, _BOOL_PRIMITIVE))
_FLOAT_PRIMITIVES = frozenset(parse_type(name) for name in ("float32", "float64"))
_DYNAMIC_KWARGS_NAME = "**dynamic"
_STR_PREDICATE_METHODS = frozenset((
    "isascii",
    "isalnum",
    "isalpha",
    "isdecimal",
    "isdigit",
    "isnumeric",
    "isspace",
    "islower",
    "isupper",
    "isidentifier",
    "isprintable",
    "istitle",
))


@dataclass
class TypeFlowResult:
    env: TypeEnv
    return_value: AbstractValue = field(default_factory=AbstractValue.bottom)
    diagnostics: list[str] = field(default_factory=list)
    return_env: TypeEnv | None = None
    return_site_values: dict[int, AbstractValue] = field(default_factory=dict)
    return_site_envs: dict[int, TypeEnv] = field(default_factory=dict)
    escape_site_contexts: dict[int, tuple[str, AbstractValue, TypeEnv]] = field(default_factory=dict)

    @property
    def return_type(self) -> str | None:
        if self.return_value.type_set.is_bottom:
            return None
        return self.return_value.type_set.to_storage_type()

    def lowering_issues(self) -> tuple[ValidationIssue, ...]:
        return_site_contexts = {
            key: (value, self.return_site_envs[key])
            for key, value in self.return_site_values.items()
            if key in self.return_site_envs
        }
        return validate_lowering_ready(
            self.env,
            self.return_value,
            return_env=self.return_env,
            return_site_contexts=return_site_contexts,
            escape_site_contexts=self.escape_site_contexts,
        )

    def validate_for_lowering(self) -> None:
        issues = self.lowering_issues()
        if issues:
            details = "; ".join(f"{issue.subject}: {issue.message}" for issue in issues)
            raise TypeFlowError(f"typeflow result is not ready for lowering: {details}")


@dataclass
class _BlockResult:
    env: TypeEnv
    returns: AbstractValue = field(default_factory=AbstractValue.bottom)
    effect_env: TypeEnv = field(default_factory=TypeEnv.unreachable)
    return_sites: dict[int, AbstractValue] = field(default_factory=dict)
    return_site_envs: dict[int, TypeEnv] = field(default_factory=dict)
    escape_sites: dict[int, tuple[str, AbstractValue, TypeEnv]] = field(default_factory=dict)

    def join(self, other: "_BlockResult", *, max_members: int) -> "_BlockResult":
        return _BlockResult(
            env=self.env.join(other.env, max_members=max_members),
            returns=self.returns.join(other.returns, max_members=max_members),
            effect_env=self.effect_env.join(other.effect_env, max_members=max_members),
            return_sites=_join_return_site_values(self.return_sites, other.return_sites, max_members=max_members),
            return_site_envs=_join_return_site_envs(self.return_site_envs, other.return_site_envs, max_members=max_members),
            escape_sites=_join_escape_site_contexts(self.escape_sites, other.escape_sites, max_members=max_members),
        )


@dataclass
class _EffectContext:
    param_indices: dict[str, int]
    effects: EffectSet = field(default_factory=EffectSet.empty)
    param_field_deletes: frozenset[tuple[int, tuple[str, ...]]] = frozenset()
    param_index_deletes: frozenset[tuple[int, object]] = frozenset()
    param_field_index_deletes: frozenset[tuple[int, tuple[str, ...], object]] = frozenset()
    param_index_field_deletes: frozenset[tuple[int, object, tuple[str, ...]]] = frozenset()
    param_field_index_field_deletes: frozenset[tuple[int, tuple[str, ...], object, tuple[str, ...]]] = (
        frozenset()
    )

    def record_mutation(self, name: str) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params | {index},
                escapes_params=self.effects.escapes_params,
                consumes_params=self.effects.consumes_params,
                deletes_params=self.effects.deletes_params,
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_escape(self, name: str) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params,
                escapes_params=self.effects.escapes_params | {index},
                consumes_params=self.effects.consumes_params,
                deletes_params=self.effects.deletes_params,
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_consume(self, name: str) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params,
                escapes_params=self.effects.escapes_params,
                consumes_params=self.effects.consumes_params | {index},
                deletes_params=self.effects.deletes_params,
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_delete(self, name: str) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.effects = EffectSet(
                mutates_params=self.effects.mutates_params,
                escapes_params=self.effects.escapes_params,
                consumes_params=self.effects.consumes_params,
                deletes_params=self.effects.deletes_params | {index},
                raises_stop_iteration=self.effects.raises_stop_iteration,
            )

    def record_field_delete(self, name: str, field_path: tuple[str, ...]) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.param_field_deletes = self.param_field_deletes | {(index, field_path)}

    def record_index_delete(self, name: str, index_value: object) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.param_index_deletes = self.param_index_deletes | {(index, index_value)}

    def record_field_index_delete(self, name: str, field_path: tuple[str, ...], index_value: object) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.param_field_index_deletes = self.param_field_index_deletes | {(index, field_path, index_value)}

    def record_index_field_delete(self, name: str, index_value: object, field_path: tuple[str, ...]) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.param_index_field_deletes = self.param_index_field_deletes | {(index, index_value, field_path)}

    def record_field_index_field_delete(
        self,
        name: str,
        container_path: tuple[str, ...],
        index_value: object,
        field_path: tuple[str, ...],
    ) -> None:
        index = self.param_indices.get(name)
        if index is not None:
            self.param_field_index_field_deletes = self.param_field_index_field_deletes | {
                (index, container_path, index_value, field_path)
            }

    def record_stop_iteration(self) -> None:
        self.effects = EffectSet(
            mutates_params=self.effects.mutates_params,
            escapes_params=self.effects.escapes_params,
            consumes_params=self.effects.consumes_params,
            deletes_params=self.effects.deletes_params,
            raises_stop_iteration=True,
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
    if isinstance(value, float) and value != value:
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
