"""TypeFlow 引擎各职责 mixin 共享的数据结构、常量与纯函数。"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable, Sequence
from copy import deepcopy
from dataclasses import dataclass, field, is_dataclass, replace
from dataclasses import fields as dataclass_fields
from typing import Any

from typeflow.cfg import CFGBuilder, ControlFlowGraph, ExceptionRoute
from typeflow.classes import ClassDef, FieldDef, InterfaceDef
from typeflow.domain import (
    DELETED_CONST,
    UNKNOWN_CONST,
    AbstractValue,
    BindingFact,
    LazyIteratorEffect,
    TypeEnv,
    TypeSet,
    literal_type,
)
from typeflow.engine_result_join import (
    join_escape_site_contexts,
    join_return_site_envs,
    join_return_site_values,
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
from typeflow.model import (
    ArrayLiteral,
    Assign,
    AssignmentTarget,
    BinOp,
    BoolLiteral,
    Call,
    ClassPatternMatch,
    ConditionalExpr,
    Del,
    Deref,
    DictLiteral,
    Escape,
    ExceptHandler,
    ExceptionBind,
    Expr,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    For,
    ForIterableNonEmpty,
    ForIterBinding,
    GlobalDecl,
    HasAttr,
    If,
    IndexAccess,
    IndexAssign,
    Invoke,
    IsInstance,
    KwStarArg,
    LambdaExpr,
    ListLiteral,
    Literal,
    LiteralPatternMatch,
    LocalFunctionExpr,
    Match,
    MatchBind,
    MatchNonExhaustive,
    MatchPattern,
    MatchUnbind,
    MethodCall,
    Move,
    Name,
    NewObject,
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
    Try,
    TupleAssign,
    TupleLiteral,
    TuplePatternMatch,
    TypeIs,
    TypeLiteral,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    While,
)
from typeflow.policy import TypeFlowPolicy, VariantPolicy
from typeflow.types import (
    TypeAliasResolver,
    TypeKey,
    TypeKind,
    parse_type,
    storage_type_from_members,
    type_members_from_storage_type,
    variant_members_in_source_order,
)
from typeflow.validation import ValidationIssue, validate_lowering_ready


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

    def join(self, other: _BlockResult, *, max_members: int) -> _BlockResult:
        return _BlockResult(
            env=self.env.join(other.env, max_members=max_members),
            returns=self.returns.join(other.returns, max_members=max_members),
            effect_env=self.effect_env.join(other.effect_env, max_members=max_members),
            return_sites=join_return_site_values(
                self.return_sites,
                other.return_sites,
                max_members=max_members,
            ),
            return_site_envs=join_return_site_envs(
                self.return_site_envs,
                other.return_site_envs,
                max_members=max_members,
            ),
            escape_sites=join_escape_site_contexts(
                self.escape_sites,
                other.escape_sites,
                max_members=max_members,
            ),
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

__all__: list[str] = ["TypeFlowError", "TypeFlowResult"]
