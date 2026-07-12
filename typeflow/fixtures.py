"""JSON fixture runner for TypeFlow golden tests."""

from __future__ import annotations

from dataclasses import dataclass

from typing import Any

from typeflow.classes import ClassDef, FieldDef, InterfaceDef

from typeflow.domain import UNKNOWN_CONST, AbstractValue, TypeEnv, TypeSet

from typeflow.engine import TypeFlowEngine, TypeFlowError

from typeflow.functions import EffectSet, FunctionDef, FunctionParam, ModuleDef

from typeflow.model import (
    Assign,
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    Break,
    Call,
    ConditionalExpr,
    Continue,
    Del,
    DictLiteral,
    Deref,
    Escape,
    ExceptHandler,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    For,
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
    LocalFunctionExpr,
    Match,
    MatchCase,
    MatchPattern,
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
    Try,
    TupleAssign,
    TupleLiteral,
    TypeIs,
    TypeLiteral,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    While,
)

from typeflow.policy import TypeFlowPolicy

from typeflow.types import TypeKind, parse_type, type_members_from_storage_type

@dataclass(frozen=True)
class FixtureOutcome:
    name: str
    return_type: str | None
    bindings: dict[str, str]
    diagnostics: tuple[str, ...]

from ._fixtures_part_01 import (
    _assert_fixture_const,
    _fixture_const,
    _initial_env,
    _initial_value_for_storage,
    _policy,
)
from ._fixtures_part_02 import (
    _stmts,
    _stmt,
    _expr,
    _pattern,
    _param,
    _optional_param_index,
    _param_index,
    _return_param_field,
    _field_path,
    _delete_param_field,
)
from ._fixtures_part_03 import (
    _return_param_field_path,
    _return_param_field_index,
    _return_param_field_index_param,
    _return_param_field_index_param_field,
    _return_param_field_index_field,
    _return_param_index,
    _return_param_index_param,
    _return_param_index_param_field,
    _return_param_index_field,
    _param_field_writes,
    _param_index_writes,
    _delete_param_index,
    _delete_param_field_index,
    _delete_param_field_index_param,
    _delete_param_index_field,
    _delete_param_index_param,
    _delete_param_index_param_field,
    _delete_param_field_index_field,
    _delete_param_field_index_param_field,
    _effect_index_marker,
    _compact_index_marker,
    _dynamic_index_param,
)
from ._fixtures_part_04 import (
    _param_field_index_writes,
    _param_index_field_writes,
    _param_field_index_field_writes,
    _param_field_deletes,
    _param_index_deletes,
    _param_field_index_deletes,
    _param_index_field_deletes,
    _param_field_index_field_deletes,
    _delete_items,
    _delete_param_index_for_effect,
    _delete_param_field_index_for_effect,
    _delete_param_index_field_for_effect,
    _delete_param_field_index_field_for_effect,
    _return_field_writes,
    _return_field_spec,
    _effects,
)
from ._fixtures_part_05 import (
    run_fixture,
    _function,
    _optional_int,
    _module,
    _class,
    _interface,
)

__all__: list[str] = [
    "run_fixture",
    "FixtureOutcome",
]

# 保持公开函数的模块身份，兼容基于限定名的诊断与序列化。
for _function_name in ['run_fixture', '_assert_fixture_const', '_fixture_const', '_initial_env', '_initial_value_for_storage', '_policy', '_stmts', '_stmt', '_expr', '_pattern', '_param', '_function', '_optional_int', '_optional_param_index', '_param_index', '_return_param_field', '_return_param_field_path', '_return_param_field_index', '_return_param_field_index_param', '_return_param_field_index_param_field', '_return_param_field_index_field', '_field_path', '_return_param_index', '_return_param_index_param', '_return_param_index_param_field', '_return_param_index_field', '_param_field_writes', '_param_index_writes', '_param_field_index_writes', '_param_index_field_writes', '_param_field_index_field_writes', '_param_field_deletes', '_param_index_deletes', '_param_field_index_deletes', '_param_index_field_deletes', '_param_field_index_field_deletes', '_delete_items', '_delete_param_field', '_delete_param_index', '_delete_param_index_for_effect', '_delete_param_field_index', '_delete_param_field_index_for_effect', '_delete_param_field_index_param', '_delete_param_index_field', '_delete_param_index_field_for_effect', '_delete_param_index_param', '_delete_param_index_param_field', '_delete_param_field_index_field', '_delete_param_field_index_field_for_effect', '_delete_param_field_index_param_field', '_effect_index_marker', '_compact_index_marker', '_dynamic_index_param', '_return_field_writes', '_return_field_spec', '_effects', '_module', '_class', '_interface']:
    globals()[_function_name].__module__ = __name__
