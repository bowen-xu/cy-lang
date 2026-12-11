"""HIR statement node definitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import override

from cyc.hir.expression_nodes import (
    HirExpression,
)
from cyc.hir.metadata import HirLoopDispatchMetadata, HirRaiseMetadata
from cyc.hir.type_nodes import (
    HirNode,
    HirType,
)

__all__: list[str] = [
    "HirAssign",
    "HirBreak",
    "HirContinue",
    "HirDel",
    "HirExprStmt",
    "HirFor",
    "HirGlobal",
    "HirIf",
    "HirMatch",
    "HirMatchCase",
    "HirNonlocal",
    "HirPass",
    "HirRaise",
    "HirReturn",
    "HirStatement",
    "HirTry",
    "HirVarDecl",
    "HirWhile",
]


@dataclass
class HirStatement(HirNode):
    """Common base class for all HIR statement nodes."""

    predeclared_variant_union_decls: list[HirVarDecl] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )


@dataclass
class HirVarDecl(HirStatement, HirExpression):
    """Variable declaration: name : type = init.

    Acts as both statement and expression (evaluates to the var ref).
    """

    name: str
    type_annotation: HirType | None = None
    initializer: HirExpression | None = None
    is_const: bool = False
    is_nonlocal: bool = False
    is_global: bool = False
    is_redefinition: bool = False
    redefined_target: HirVarDecl | None = field(default=None, repr=False)
    protocol_annotation: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    static_name_resolution_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    class_alias_target: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    class_assign_function: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    class_assign_arguments: list[HirExpression] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    function_alias_target: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    parameter_declaration: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    is_exception_binding: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    exception_type_name: str | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    type_alias_target: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    is_variant_union_initial_write: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    is_synthetic_call_unpack_temp: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    is_implicit_assignment_helper: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    const_value: int | float | str | bool | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    has_const_value: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"VarDecl({self.name})"


@dataclass
class HirAssign(HirStatement):
    """Assignment: target = expr (when target already defined)."""

    target: HirExpression
    value: HirExpression
    class_assign_function: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    class_assign_arguments: list[HirExpression] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return "Assign"


@dataclass
class HirDel(HirStatement):
    """Manual heap destruction: del ref_value."""

    target: HirExpression

    @override
    def __repr__(self) -> str:
        return "Del"


@dataclass
class HirReturn(HirStatement):
    """Return statement."""

    value: HirExpression | None = None

    @override
    def __repr__(self) -> str:
        return f"Return({self.value})"


@dataclass
class HirExprStmt(HirStatement):
    """Expression used as statement (e.g., function call)."""

    expr: HirExpression

    @override
    def __repr__(self) -> str:
        return f"ExprStmt({self.expr})"


@dataclass
class HirIf(HirStatement):
    """If/elif/else statement."""

    cond: HirExpression
    then_body: list[HirStatement]
    elif_clauses: list[tuple[HirExpression, list[HirStatement]]] = field(
        default_factory=list
    )
    else_body: list[HirStatement] | None = None
    # Branch indices follow then, each elif, and else; used by MIR after resolution to restore name bindings.
    isolated_exit_branches: set[int] = field(
        default_factory=set, init=False, repr=False, compare=False
    )
    is_elif_clause: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return "If"


@dataclass
class HirWhile(HirStatement):
    """While loop."""

    cond: HirExpression
    body: list[HirStatement]

    @override
    def __repr__(self) -> str:
        return "While"


@dataclass
class HirFor(HirStatement):
    """For loop."""

    target: str
    iterable: HirExpression
    body: list[HirStatement]
    targets: list[str] = field(default_factory=list)
    target_declarations: list[HirVarDecl] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    primary_target_declaration: HirVarDecl | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    loop_dispatch: HirLoopDispatchMetadata[HirNode, HirExpression] = field(
        default_factory=HirLoopDispatchMetadata,
        init=False,
        repr=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        if not self.targets:
            self.targets = [self.target]

    @override
    def __repr__(self) -> str:
        return f"For({', '.join(self.targets)})"


@dataclass
class HirMatchCase(HirNode):
    """One match/case arm."""

    kind: str  # "wildcard", "literal", "type", "tuple", or "class"
    body: list[HirStatement]
    pattern_expr: HirExpression | None = None
    pattern_type: HirType | None = None
    pattern_elements: list[HirMatchCase] = field(default_factory=list)
    pattern_fields: list[HirMatchCase] = field(default_factory=list)
    field_name: str | None = None
    guard: HirExpression | None = None
    bind_name: str | None = None
    bind_decl: HirVarDecl | None = None
    narrowed_subject_decl: HirVarDecl | None = field(default=None, repr=False)
    is_rest: bool = False


@dataclass
class HirMatch(HirStatement):
    """match statement with first-match case semantics."""

    subject: HirExpression
    cases: list[HirMatchCase] = field(default_factory=list)
    subject_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"Match({len(self.cases)} cases)"


@dataclass
class HirBreak(HirStatement):
    """Terminate the current loop."""


@dataclass
class HirContinue(HirStatement):
    """Continue to the next iteration of the current loop."""


@dataclass
class HirPass(HirStatement):
    """No-op placeholder statement."""


@dataclass
class HirNonlocal(HirStatement):
    """nonlocal x, y, z declaration."""

    names: list[str] = field(default_factory=list)


@dataclass
class HirGlobal(HirStatement):
    """global x, y, z declaration."""

    names: list[str] = field(default_factory=list)


@dataclass
class HirTry(HirStatement):
    """try/except block."""

    body: list[HirStatement]
    except_clauses: list[
        tuple[str, str | None, list[HirStatement]]
    ]  # (exc_type, as_name, body)
    finally_body: list[HirStatement] = field(default_factory=list)
    except_decls: list[HirVarDecl | None] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        suffix = ", finally" if self.finally_body else ""
        return f"Try({len(self.except_clauses)} excepts{suffix})"


@dataclass
class HirRaise(HirStatement):
    """Raise an exception or re-raise the current exception."""

    expr: HirExpression | None = None
    raise_metadata: HirRaiseMetadata = field(
        default_factory=HirRaiseMetadata,
        init=False,
        repr=False,
        compare=False,
    )
