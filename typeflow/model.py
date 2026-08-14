"""Small structured IR used by the typeflow prototype tests.

The real compiler will eventually provide an adapter from HIR.  Keeping this
model tiny makes the abstract execution algorithm testable without depending
on the current semantic-analysis implementation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, TypeAlias

if TYPE_CHECKING:
    from typeflow.functions import FunctionParam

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
    pass


class Stmt:
    pass


AssignmentTarget: TypeAlias = str | Expr | tuple["AssignmentTarget", ...]


@dataclass(frozen=True)
class Pass(Stmt):
    pass


@dataclass(frozen=True)
class Literal(Expr):
    value: Any


@dataclass(frozen=True)
class ListLiteral(Expr):
    elements: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class ArrayLiteral(Expr):
    element_type: str
    elements: tuple[Expr, ...] = ()
    size: int | str | None = None
    default_initialized: bool = False


@dataclass(frozen=True)
class SetLiteral(Expr):
    elements: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class TupleLiteral(Expr):
    elements: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class DictLiteral(Expr):
    entries: tuple[tuple[Expr, Expr], ...] = ()


@dataclass(frozen=True)
class BoolLiteral(Expr):
    value: bool


@dataclass(frozen=True)
class Name(Expr):
    name: str


@dataclass(frozen=True)
class Move(Expr):
    target: Expr


@dataclass(frozen=True)
class IsInstance(Expr):
    expr: Expr
    type_name: str


@dataclass(frozen=True)
class TypeOf(Expr):
    expr: Expr


@dataclass(frozen=True)
class TypeLiteral(Expr):
    type_name: str


@dataclass(frozen=True)
class VariantCons(Expr):
    variant_type: str
    value: Expr
    selected_index: int | None = None


@dataclass(frozen=True)
class UnsafeCast(Expr):
    target_type: str
    value: Expr


@dataclass(frozen=True)
class TypeIs(Expr):
    expr: Expr
    type_name: str


@dataclass(frozen=True)
class MatchPattern:
    kind: str
    type_name: str | None = None
    literal: Expr | None = None
    elements: tuple[MatchPattern, ...] = ()
    fields: tuple[tuple[str, MatchPattern], ...] = ()
    bind_name: str | None = None


@dataclass(frozen=True)
class TuplePatternMatch(Expr):
    subject: Expr
    elements: tuple[MatchPattern, ...]


@dataclass(frozen=True)
class ClassPatternMatch(Expr):
    subject: Expr
    pattern: MatchPattern


@dataclass(frozen=True)
class LiteralPatternMatch(Expr):
    subject: Expr
    literal: Expr


@dataclass(frozen=True)
class HasAttr(Expr):
    expr: Expr
    attr_name: str


@dataclass(frozen=True)
class BinOp(Expr):
    op: str
    left: Expr
    right: Expr


@dataclass(frozen=True)
class UnaryOp(Expr):
    op: str
    operand: Expr


@dataclass(frozen=True)
class ConditionalExpr(Expr):
    condition: Expr
    true_expr: Expr
    false_expr: Expr


@dataclass(frozen=True)
class Call(Expr):
    name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class StarArg(Expr):
    value: Expr


@dataclass(frozen=True)
class KwStarArg(Expr):
    value: Expr


@dataclass(frozen=True)
class LambdaExpr(Expr):
    params: tuple[FunctionParam, ...]
    body: tuple[Stmt, ...]
    return_annotation: str | None = None


@dataclass(frozen=True)
class LocalFunctionExpr(Expr):
    name: str
    params: tuple[FunctionParam, ...]
    body: tuple[Stmt, ...]
    return_annotation: str | None = None
    site_key: object | None = None


@dataclass(frozen=True)
class Invoke(Expr):
    callable_expr: Expr
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class NewObject(Expr):
    class_name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class PlacementNew(Expr):
    placement: Expr
    class_name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class PlacementArray(Expr):
    placement: Expr
    array: ArrayLiteral


@dataclass(frozen=True)
class FieldAccess(Expr):
    receiver: Expr
    field_name: str


@dataclass(frozen=True)
class MethodCall(Expr):
    receiver: Expr
    method_name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class IndexAccess(Expr):
    receiver: Expr
    index: Expr


@dataclass(frozen=True)
class SliceExpr(Expr):
    start: Expr | None = None
    stop: Expr | None = None
    step: Expr | None = None


@dataclass(frozen=True)
class IndexAssign(Stmt):
    receiver: Expr
    index: Expr
    value: Expr


@dataclass(frozen=True)
class RefOf(Expr):
    target: Expr
    kind: str = "ref"
    target_type: str | None = None


@dataclass(frozen=True)
class Deref(Expr):
    ref: Expr


@dataclass(frozen=True)
class VarDecl(Stmt):
    name: str
    initializer: Expr | None = None
    annotation: str | None = None


@dataclass(frozen=True)
class Assign(Stmt):
    name: str
    value: Expr


@dataclass(frozen=True)
class TupleAssign(Stmt):
    targets: tuple[Expr, ...]
    value: Expr


@dataclass(frozen=True)
class FieldAssign(Stmt):
    receiver: Expr
    field_name: str
    value: Expr


@dataclass(frozen=True)
class RefAssign(Stmt):
    ref: Expr
    value: Expr


@dataclass(frozen=True)
class Del(Stmt):
    target: Expr


@dataclass(frozen=True)
class Escape(Stmt):
    value: Expr


@dataclass(frozen=True)
class GlobalDecl(Stmt):
    names: tuple[str, ...]


@dataclass(frozen=True)
class NonlocalDecl(Stmt):
    names: tuple[str, ...]


@dataclass(frozen=True)
class ExprStmt(Stmt):
    expr: Expr


@dataclass(frozen=True)
class If(Stmt):
    condition: Expr
    then_body: list[Stmt] = field(default_factory=list)
    else_body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class While(Stmt):
    condition: Expr
    body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class For(Stmt):
    target: AssignmentTarget
    iterable: Expr
    body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class ForIterBinding(Stmt):
    target: AssignmentTarget
    iterable: Expr


@dataclass(frozen=True)
class ForIterableNonEmpty(Expr):
    iterable: Expr
    after_first: bool = False


@dataclass(frozen=True)
class Break(Stmt):
    pass


@dataclass(frozen=True)
class Continue(Stmt):
    pass


@dataclass(frozen=True)
class Raise(Stmt):
    value: Expr | None = None


@dataclass(frozen=True)
class ExceptHandler:
    body: list[Stmt] = field(default_factory=list)
    type_name: str | None = None
    name: str | None = None
    binding_annotation: str | None = None


@dataclass(frozen=True)
class ExceptionBind(Stmt):
    name: str
    type_name: str | None = None
    binding_annotation: str | None = None


@dataclass(frozen=True)
class Try(Stmt):
    try_body: list[Stmt] = field(default_factory=list)
    handlers: list[ExceptHandler] = field(default_factory=list)
    finally_body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class MatchCase:
    body: list[Stmt] = field(default_factory=list)
    type_name: str | None = None
    literal: Expr | None = None
    tuple_pattern: tuple[MatchPattern, ...] | None = None
    class_pattern: MatchPattern | None = None
    guard: Expr | None = None
    bind_name: str | None = None


@dataclass(frozen=True)
class Match(Stmt):
    subject: Expr
    cases: list[MatchCase] = field(default_factory=list)


@dataclass(frozen=True)
class MatchBind(Stmt):
    subject: Expr
    pattern: MatchPattern


@dataclass(frozen=True)
class MatchUnbind(Stmt):
    names: tuple[str, ...]


@dataclass(frozen=True)
class MatchNonExhaustive(Stmt):
    subject: Expr


@dataclass(frozen=True)
class Return(Stmt):
    value: Expr | None = None
