"""Small structured IR used by the typeflow prototype tests.

The real compiler will eventually provide an adapter from HIR.  Keeping this
model tiny makes the abstract execution algorithm testable without depending
on the current semantic-analysis implementation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TypeAlias

__all__: list[str] = [
    "ArrayLiteral",
    "Assign",
    "AssignmentTarget",
    "BinOp",
    "BoolLiteral",
    "Break",
    "Call",
    "ClassPatternMatch",
    "ConditionalExpr",
    "Continue",
    "Del",
    "Deref",
    "DictLiteral",
    "Escape",
    "ExceptHandler",
    "ExceptionBind",
    "Expr",
    "ExprStmt",
    "FieldAccess",
    "FieldAssign",
    "For",
    "ForIterBinding",
    "ForIterableNonEmpty",
    "FunctionParam",
    "GlobalDecl",
    "HasAttr",
    "If",
    "IndexAccess",
    "IndexAssign",
    "Invoke",
    "IsInstance",
    "KwStarArg",
    "LambdaExpr",
    "ListLiteral",
    "Literal",
    "LiteralPatternMatch",
    "LocalFunctionExpr",
    "Match",
    "MatchBind",
    "MatchCase",
    "MatchNonExhaustive",
    "MatchPattern",
    "MatchUnbind",
    "MethodCall",
    "Move",
    "Name",
    "NewObject",
    "NonlocalDecl",
    "Pass",
    "PlacementArray",
    "PlacementNew",
    "Raise",
    "RefAssign",
    "RefOf",
    "Return",
    "SetLiteral",
    "SliceExpr",
    "StarArg",
    "Stmt",
    "Try",
    "TupleAssign",
    "TupleLiteral",
    "TuplePatternMatch",
    "TypeIs",
    "TypeLiteral",
    "TypeOf",
    "UnaryOp",
    "UnsafeCast",
    "VarDecl",
    "VariantCons",
    "While",
]


class Expr:
    """表示 TypeFlow 表达式节点基类。"""


class Stmt:
    """表示 TypeFlow 语句节点基类。"""


@dataclass(frozen=True)
class FunctionParam:
    """Describe one function parameter and its default or variadic role."""

    name: str
    annotation: str | None = None
    default: Expr | None = None
    is_args: bool = False
    is_kwargs: bool = False


AssignmentTarget: TypeAlias = str | Expr | tuple["AssignmentTarget", ...]


@dataclass(frozen=True)
class Pass(Stmt):
    """表示 TypeFlow 模型节点 Pass。"""


@dataclass(frozen=True)
class Literal(Expr):
    """表示 TypeFlow 模型节点 Literal。"""

    value: object


@dataclass(frozen=True)
class ListLiteral(Expr):
    """表示 TypeFlow 模型节点 ListLiteral。"""

    elements: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class ArrayLiteral(Expr):
    """表示 TypeFlow 模型节点 ArrayLiteral。"""

    element_type: str
    elements: tuple[Expr, ...] = ()
    size: int | str | None = None
    default_initialized: bool = False


@dataclass(frozen=True)
class SetLiteral(Expr):
    """表示 TypeFlow 模型节点 SetLiteral。"""

    elements: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class TupleLiteral(Expr):
    """表示 TypeFlow 模型节点 TupleLiteral。"""

    elements: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class DictLiteral(Expr):
    """表示 TypeFlow 模型节点 DictLiteral。"""

    entries: tuple[tuple[Expr, Expr], ...] = ()


@dataclass(frozen=True)
class BoolLiteral(Expr):
    """表示 TypeFlow 模型节点 BoolLiteral。"""

    value: bool


@dataclass(frozen=True)
class Name(Expr):
    """表示 TypeFlow 模型节点 Name。"""

    name: str


@dataclass(frozen=True)
class Move(Expr):
    """表示 TypeFlow 模型节点 Move。"""

    target: Expr


@dataclass(frozen=True)
class IsInstance(Expr):
    """表示 TypeFlow 模型节点 IsInstance。"""

    expr: Expr
    type_name: str


@dataclass(frozen=True)
class TypeOf(Expr):
    """表示 TypeFlow 模型节点 TypeOf。"""

    expr: Expr


@dataclass(frozen=True)
class TypeLiteral(Expr):
    """表示 TypeFlow 模型节点 TypeLiteral。"""

    type_name: str


@dataclass(frozen=True)
class VariantCons(Expr):
    """表示 TypeFlow 模型节点 VariantCons。"""

    variant_type: str
    value: Expr
    selected_index: int | None = None


@dataclass(frozen=True)
class UnsafeCast(Expr):
    """表示 TypeFlow 模型节点 UnsafeCast。"""

    target_type: str
    value: Expr


@dataclass(frozen=True)
class TypeIs(Expr):
    """表示 TypeFlow 模型节点 TypeIs。"""

    expr: Expr
    type_name: str


@dataclass(frozen=True)
class MatchPattern:
    """表示 TypeFlow 模型节点 MatchPattern。"""

    kind: str
    type_name: str | None = None
    literal: Expr | None = None
    elements: tuple[MatchPattern, ...] = ()
    fields: tuple[tuple[str, MatchPattern], ...] = ()
    bind_name: str | None = None


@dataclass(frozen=True)
class TuplePatternMatch(Expr):
    """表示 TypeFlow 模型节点 TuplePatternMatch。"""

    subject: Expr
    elements: tuple[MatchPattern, ...]


@dataclass(frozen=True)
class ClassPatternMatch(Expr):
    """表示 TypeFlow 模型节点 ClassPatternMatch。"""

    subject: Expr
    pattern: MatchPattern


@dataclass(frozen=True)
class LiteralPatternMatch(Expr):
    """表示 TypeFlow 模型节点 LiteralPatternMatch。"""

    subject: Expr
    literal: Expr


@dataclass(frozen=True)
class HasAttr(Expr):
    """表示 TypeFlow 模型节点 HasAttr。"""

    expr: Expr
    attr_name: str


@dataclass(frozen=True)
class BinOp(Expr):
    """表示 TypeFlow 模型节点 BinOp。"""

    op: str
    left: Expr
    right: Expr


@dataclass(frozen=True)
class UnaryOp(Expr):
    """表示 TypeFlow 模型节点 UnaryOp。"""

    op: str
    operand: Expr


@dataclass(frozen=True)
class ConditionalExpr(Expr):
    """表示 TypeFlow 模型节点 ConditionalExpr。"""

    condition: Expr
    true_expr: Expr
    false_expr: Expr


@dataclass(frozen=True)
class Call(Expr):
    """表示 TypeFlow 模型节点 Call。"""

    name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class StarArg(Expr):
    """表示 TypeFlow 模型节点 StarArg。"""

    value: Expr


@dataclass(frozen=True)
class KwStarArg(Expr):
    """表示 TypeFlow 模型节点 KwStarArg。"""

    value: Expr


@dataclass(frozen=True)
class LambdaExpr(Expr):
    """表示 TypeFlow 模型节点 LambdaExpr。"""

    params: tuple[FunctionParam, ...]
    body: tuple[Stmt, ...]
    return_annotation: str | None = None


@dataclass(frozen=True)
class LocalFunctionExpr(Expr):
    """表示 TypeFlow 模型节点 LocalFunctionExpr。"""

    name: str
    params: tuple[FunctionParam, ...]
    body: tuple[Stmt, ...]
    return_annotation: str | None = None
    site_key: object | None = None


@dataclass(frozen=True)
class Invoke(Expr):
    """表示 TypeFlow 模型节点 Invoke。"""

    callable_expr: Expr
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()
    allow_ref_deref: bool = False


@dataclass(frozen=True)
class NewObject(Expr):
    """表示 TypeFlow 模型节点 NewObject。"""

    class_name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class PlacementNew(Expr):
    """表示 TypeFlow 模型节点 PlacementNew。"""

    placement: Expr
    class_name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class PlacementArray(Expr):
    """表示 TypeFlow 模型节点 PlacementArray。"""

    placement: Expr
    array: ArrayLiteral


@dataclass(frozen=True)
class FieldAccess(Expr):
    """表示 TypeFlow 模型节点 FieldAccess。"""

    receiver: Expr
    field_name: str


@dataclass(frozen=True)
class MethodCall(Expr):
    """表示 TypeFlow 模型节点 MethodCall。"""

    receiver: Expr
    method_name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class IndexAccess(Expr):
    """表示 TypeFlow 模型节点 IndexAccess。"""

    receiver: Expr
    index: Expr


@dataclass(frozen=True)
class SliceExpr(Expr):
    """表示 TypeFlow 模型节点 SliceExpr。"""

    start: Expr | None = None
    stop: Expr | None = None
    step: Expr | None = None


@dataclass(frozen=True)
class IndexAssign(Stmt):
    """表示 TypeFlow 模型节点 IndexAssign。"""

    receiver: Expr
    index: Expr
    value: Expr


@dataclass(frozen=True)
class RefOf(Expr):
    """表示 TypeFlow 模型节点 RefOf。"""

    target: Expr
    kind: str = "ref"
    target_type: str | None = None


@dataclass(frozen=True)
class Deref(Expr):
    """表示 TypeFlow 模型节点 Deref。"""

    ref: Expr


@dataclass(frozen=True)
class VarDecl(Stmt):
    """表示 TypeFlow 模型节点 VarDecl。"""

    name: str
    initializer: Expr | None = None
    annotation: str | None = None


@dataclass(frozen=True)
class Assign(Stmt):
    """表示 TypeFlow 模型节点 Assign。"""

    name: str
    value: Expr


@dataclass(frozen=True)
class TupleAssign(Stmt):
    """表示 TypeFlow 模型节点 TupleAssign。"""

    targets: tuple[Expr, ...]
    value: Expr


@dataclass(frozen=True)
class FieldAssign(Stmt):
    """表示 TypeFlow 模型节点 FieldAssign。"""

    receiver: Expr
    field_name: str
    value: Expr


@dataclass(frozen=True)
class RefAssign(Stmt):
    """表示 TypeFlow 模型节点 RefAssign。"""

    ref: Expr
    value: Expr


@dataclass(frozen=True)
class Del(Stmt):
    """表示 TypeFlow 模型节点 Del。"""

    target: Expr


@dataclass(frozen=True)
class Escape(Stmt):
    """表示 TypeFlow 模型节点 Escape。"""

    value: Expr


@dataclass(frozen=True)
class GlobalDecl(Stmt):
    """表示 TypeFlow 模型节点 GlobalDecl。"""

    names: tuple[str, ...]


@dataclass(frozen=True)
class NonlocalDecl(Stmt):
    """表示 TypeFlow 模型节点 NonlocalDecl。"""

    names: tuple[str, ...]


@dataclass(frozen=True)
class ExprStmt(Stmt):
    """表示 TypeFlow 模型节点 ExprStmt。"""

    expr: Expr


@dataclass(frozen=True)
class If(Stmt):
    """表示 TypeFlow 模型节点 If。"""

    condition: Expr
    then_body: list[Stmt] = field(default_factory=list)
    else_body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class While(Stmt):
    """表示 TypeFlow 模型节点 While。"""

    condition: Expr
    body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class For(Stmt):
    """表示 TypeFlow 模型节点 For。"""

    target: AssignmentTarget
    iterable: Expr
    body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class ForIterBinding(Stmt):
    """表示 TypeFlow 模型节点 ForIterBinding。"""

    target: AssignmentTarget
    iterable: Expr


@dataclass(frozen=True)
class ForIterableNonEmpty(Expr):
    """表示 TypeFlow 模型节点 ForIterableNonEmpty。"""

    iterable: Expr
    after_first: bool = False


@dataclass(frozen=True)
class Break(Stmt):
    """表示 TypeFlow 模型节点 Break。"""


@dataclass(frozen=True)
class Continue(Stmt):
    """表示 TypeFlow 模型节点 Continue。"""


@dataclass(frozen=True)
class Raise(Stmt):
    """表示 TypeFlow 模型节点 Raise。"""

    value: Expr | None = None


@dataclass(frozen=True)
class ExceptHandler:
    """表示 TypeFlow 模型节点 ExceptHandler。"""

    body: list[Stmt] = field(default_factory=list)
    type_name: str | None = None
    name: str | None = None
    binding_annotation: str | None = None


@dataclass(frozen=True)
class ExceptionBind(Stmt):
    """表示 TypeFlow 模型节点 ExceptionBind。"""

    name: str
    type_name: str | None = None
    binding_annotation: str | None = None


@dataclass(frozen=True)
class Try(Stmt):
    """表示 TypeFlow 模型节点 Try。"""

    try_body: list[Stmt] = field(default_factory=list)
    handlers: list[ExceptHandler] = field(default_factory=list)
    finally_body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class MatchCase:
    """表示 TypeFlow 模型节点 MatchCase。"""

    body: list[Stmt] = field(default_factory=list)
    type_name: str | None = None
    literal: Expr | None = None
    tuple_pattern: tuple[MatchPattern, ...] | None = None
    class_pattern: MatchPattern | None = None
    guard: Expr | None = None
    bind_name: str | None = None


@dataclass(frozen=True)
class Match(Stmt):
    """表示 TypeFlow 模型节点 Match。"""

    subject: Expr
    cases: list[MatchCase] = field(default_factory=list)


@dataclass(frozen=True)
class MatchBind(Stmt):
    """表示 TypeFlow 模型节点 MatchBind。"""

    subject: Expr
    pattern: MatchPattern


@dataclass(frozen=True)
class MatchUnbind(Stmt):
    """表示 TypeFlow 模型节点 MatchUnbind。"""

    names: tuple[str, ...]


@dataclass(frozen=True)
class MatchNonExhaustive(Stmt):
    """表示 TypeFlow 模型节点 MatchNonExhaustive。"""

    subject: Expr


@dataclass(frozen=True)
class Return(Stmt):
    """表示 TypeFlow 模型节点 Return。"""

    value: Expr | None = None
