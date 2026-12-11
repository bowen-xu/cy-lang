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
    """Base class for TypeFlow expression nodes."""


class Stmt:
    """Base class for TypeFlow statement nodes."""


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
    """Represent the TypeFlow model node Pass."""


@dataclass(frozen=True)
class Literal(Expr):
    """Represent the TypeFlow model node Literal."""

    value: object


@dataclass(frozen=True)
class ListLiteral(Expr):
    """Represent the TypeFlow model node ListLiteral."""

    elements: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class ArrayLiteral(Expr):
    """Represent the TypeFlow model node ArrayLiteral."""

    element_type: str
    elements: tuple[Expr, ...] = ()
    size: int | str | None = None
    default_initialized: bool = False


@dataclass(frozen=True)
class SetLiteral(Expr):
    """Represent the TypeFlow model node SetLiteral."""

    elements: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class TupleLiteral(Expr):
    """Represent the TypeFlow model node TupleLiteral."""

    elements: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class DictLiteral(Expr):
    """Represent the TypeFlow model node DictLiteral."""

    entries: tuple[tuple[Expr, Expr], ...] = ()


@dataclass(frozen=True)
class BoolLiteral(Expr):
    """Represent the TypeFlow model node BoolLiteral."""

    value: bool


@dataclass(frozen=True)
class Name(Expr):
    """Represent the TypeFlow model node Name."""

    name: str


@dataclass(frozen=True)
class Move(Expr):
    """Represent the TypeFlow model node Move."""

    target: Expr


@dataclass(frozen=True)
class IsInstance(Expr):
    """Represent the TypeFlow model node IsInstance."""

    expr: Expr
    type_name: str


@dataclass(frozen=True)
class TypeOf(Expr):
    """Represent the TypeFlow model node TypeOf."""

    expr: Expr


@dataclass(frozen=True)
class TypeLiteral(Expr):
    """Represent the TypeFlow model node TypeLiteral."""

    type_name: str


@dataclass(frozen=True)
class VariantCons(Expr):
    """Represent the TypeFlow model node VariantCons."""

    variant_type: str
    value: Expr
    selected_index: int | None = None


@dataclass(frozen=True)
class UnsafeCast(Expr):
    """Represent the TypeFlow model node UnsafeCast."""

    target_type: str
    value: Expr


@dataclass(frozen=True)
class TypeIs(Expr):
    """Represent the TypeFlow model node TypeIs."""

    expr: Expr
    type_name: str


@dataclass(frozen=True)
class MatchPattern:
    """Represent the TypeFlow model node MatchPattern."""

    kind: str
    type_name: str | None = None
    literal: Expr | None = None
    elements: tuple[MatchPattern, ...] = ()
    fields: tuple[tuple[str, MatchPattern], ...] = ()
    bind_name: str | None = None


@dataclass(frozen=True)
class TuplePatternMatch(Expr):
    """Represent the TypeFlow model node TuplePatternMatch."""

    subject: Expr
    elements: tuple[MatchPattern, ...]


@dataclass(frozen=True)
class ClassPatternMatch(Expr):
    """Represent the TypeFlow model node ClassPatternMatch."""

    subject: Expr
    pattern: MatchPattern


@dataclass(frozen=True)
class LiteralPatternMatch(Expr):
    """Represent the TypeFlow model node LiteralPatternMatch."""

    subject: Expr
    literal: Expr


@dataclass(frozen=True)
class HasAttr(Expr):
    """Represent the TypeFlow model node HasAttr."""

    expr: Expr
    attr_name: str


@dataclass(frozen=True)
class BinOp(Expr):
    """Represent the TypeFlow model node BinOp."""

    op: str
    left: Expr
    right: Expr


@dataclass(frozen=True)
class UnaryOp(Expr):
    """Represent the TypeFlow model node UnaryOp."""

    op: str
    operand: Expr


@dataclass(frozen=True)
class ConditionalExpr(Expr):
    """Represent the TypeFlow model node ConditionalExpr."""

    condition: Expr
    true_expr: Expr
    false_expr: Expr


@dataclass(frozen=True)
class Call(Expr):
    """Represent the TypeFlow model node Call."""

    name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class StarArg(Expr):
    """Represent the TypeFlow model node StarArg."""

    value: Expr


@dataclass(frozen=True)
class KwStarArg(Expr):
    """Represent the TypeFlow model node KwStarArg."""

    value: Expr


@dataclass(frozen=True)
class LambdaExpr(Expr):
    """Represent the TypeFlow model node LambdaExpr."""

    params: tuple[FunctionParam, ...]
    body: tuple[Stmt, ...]
    return_annotation: str | None = None


@dataclass(frozen=True)
class LocalFunctionExpr(Expr):
    """Represent the TypeFlow model node LocalFunctionExpr."""

    name: str
    params: tuple[FunctionParam, ...]
    body: tuple[Stmt, ...]
    return_annotation: str | None = None
    site_key: object | None = None


@dataclass(frozen=True)
class Invoke(Expr):
    """Represent the TypeFlow model node Invoke."""

    callable_expr: Expr
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()
    allow_ref_deref: bool = False


@dataclass(frozen=True)
class NewObject(Expr):
    """Represent the TypeFlow model node NewObject."""

    class_name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class PlacementNew(Expr):
    """Represent the TypeFlow model node PlacementNew."""

    placement: Expr
    class_name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class PlacementArray(Expr):
    """Represent the TypeFlow model node PlacementArray."""

    placement: Expr
    array: ArrayLiteral


@dataclass(frozen=True)
class FieldAccess(Expr):
    """Represent the TypeFlow model node FieldAccess."""

    receiver: Expr
    field_name: str


@dataclass(frozen=True)
class MethodCall(Expr):
    """Represent the TypeFlow model node MethodCall."""

    receiver: Expr
    method_name: str
    args: tuple[Expr, ...] = ()
    kwargs: tuple[tuple[str, Expr], ...] = ()
    kwarg_unpacks: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class IndexAccess(Expr):
    """Represent the TypeFlow model node IndexAccess."""

    receiver: Expr
    index: Expr


@dataclass(frozen=True)
class SliceExpr(Expr):
    """Represent the TypeFlow model node SliceExpr."""

    start: Expr | None = None
    stop: Expr | None = None
    step: Expr | None = None


@dataclass(frozen=True)
class IndexAssign(Stmt):
    """Represent the TypeFlow model node IndexAssign."""

    receiver: Expr
    index: Expr
    value: Expr


@dataclass(frozen=True)
class RefOf(Expr):
    """Represent the TypeFlow model node RefOf."""

    target: Expr
    kind: str = "ref"
    target_type: str | None = None


@dataclass(frozen=True)
class Deref(Expr):
    """Represent the TypeFlow model node Deref."""

    ref: Expr


@dataclass(frozen=True)
class VarDecl(Stmt):
    """Represent the TypeFlow model node VarDecl."""

    name: str
    initializer: Expr | None = None
    annotation: str | None = None


@dataclass(frozen=True)
class Assign(Stmt):
    """Represent the TypeFlow model node Assign."""

    name: str
    value: Expr


@dataclass(frozen=True)
class TupleAssign(Stmt):
    """Represent the TypeFlow model node TupleAssign."""

    targets: tuple[Expr, ...]
    value: Expr


@dataclass(frozen=True)
class FieldAssign(Stmt):
    """Represent the TypeFlow model node FieldAssign."""

    receiver: Expr
    field_name: str
    value: Expr


@dataclass(frozen=True)
class RefAssign(Stmt):
    """Represent the TypeFlow model node RefAssign."""

    ref: Expr
    value: Expr


@dataclass(frozen=True)
class Del(Stmt):
    """Represent the TypeFlow model node Del."""

    target: Expr


@dataclass(frozen=True)
class Escape(Stmt):
    """Represent the TypeFlow model node Escape."""

    value: Expr


@dataclass(frozen=True)
class GlobalDecl(Stmt):
    """Represent the TypeFlow model node GlobalDecl."""

    names: tuple[str, ...]


@dataclass(frozen=True)
class NonlocalDecl(Stmt):
    """Represent the TypeFlow model node NonlocalDecl."""

    names: tuple[str, ...]


@dataclass(frozen=True)
class ExprStmt(Stmt):
    """Represent the TypeFlow model node ExprStmt."""

    expr: Expr


@dataclass(frozen=True)
class If(Stmt):
    """Represent the TypeFlow model node If."""

    condition: Expr
    then_body: list[Stmt] = field(default_factory=list)
    else_body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class While(Stmt):
    """Represent the TypeFlow model node While."""

    condition: Expr
    body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class For(Stmt):
    """Represent the TypeFlow model node For."""

    target: AssignmentTarget
    iterable: Expr
    body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class ForIterBinding(Stmt):
    """Represent the TypeFlow model node ForIterBinding."""

    target: AssignmentTarget
    iterable: Expr


@dataclass(frozen=True)
class ForIterableNonEmpty(Expr):
    """Represent the TypeFlow model node ForIterableNonEmpty."""

    iterable: Expr
    after_first: bool = False


@dataclass(frozen=True)
class Break(Stmt):
    """Represent the TypeFlow model node Break."""


@dataclass(frozen=True)
class Continue(Stmt):
    """Represent the TypeFlow model node Continue."""


@dataclass(frozen=True)
class Raise(Stmt):
    """Represent the TypeFlow model node Raise."""

    value: Expr | None = None


@dataclass(frozen=True)
class ExceptHandler:
    """Represent the TypeFlow model node ExceptHandler."""

    body: list[Stmt] = field(default_factory=list)
    type_name: str | None = None
    name: str | None = None
    binding_annotation: str | None = None


@dataclass(frozen=True)
class ExceptionBind(Stmt):
    """Represent the TypeFlow model node ExceptionBind."""

    name: str
    type_name: str | None = None
    binding_annotation: str | None = None


@dataclass(frozen=True)
class Try(Stmt):
    """Represent the TypeFlow model node Try."""

    try_body: list[Stmt] = field(default_factory=list)
    handlers: list[ExceptHandler] = field(default_factory=list)
    finally_body: list[Stmt] = field(default_factory=list)


@dataclass(frozen=True)
class MatchCase:
    """Represent the TypeFlow model node MatchCase."""

    body: list[Stmt] = field(default_factory=list)
    type_name: str | None = None
    literal: Expr | None = None
    tuple_pattern: tuple[MatchPattern, ...] | None = None
    class_pattern: MatchPattern | None = None
    guard: Expr | None = None
    bind_name: str | None = None


@dataclass(frozen=True)
class Match(Stmt):
    """Represent the TypeFlow model node Match."""

    subject: Expr
    cases: list[MatchCase] = field(default_factory=list)


@dataclass(frozen=True)
class MatchBind(Stmt):
    """Represent the TypeFlow model node MatchBind."""

    subject: Expr
    pattern: MatchPattern


@dataclass(frozen=True)
class MatchUnbind(Stmt):
    """Represent the TypeFlow model node MatchUnbind."""

    names: tuple[str, ...]


@dataclass(frozen=True)
class MatchNonExhaustive(Stmt):
    """Represent the TypeFlow model node MatchNonExhaustive."""

    subject: Expr


@dataclass(frozen=True)
class Return(Stmt):
    """Represent the TypeFlow model node Return."""

    value: Expr | None = None
