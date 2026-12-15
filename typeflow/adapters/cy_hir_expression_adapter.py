"""Adapt Cy HIR expressions, types, and assignment shapes into TypeFlow models."""

from __future__ import annotations

from copy import copy
from typing import TYPE_CHECKING, override

from cyc.hir.generic_subscript_fallback import generic_subscript_fallback_index
from cyc.hir.nodes import HirIf

if TYPE_CHECKING:
    from typeflow.adapters.cy_hir_contract import (
        CyHIRAdapterContract as _CyHIRAdapterHost,
    )
else:
    _CyHIRAdapterHost = object
__all__: list[str] = ["CyHIRExpressionAdapter"]

from typeflow.adapters.cy_hir_context import (
    BUILTIN_EXCEPTIONS,
    cy,
    primitive_name,
)
from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import optional_attribute
from typeflow.model import (
    ArrayLiteral,
    Assign,
    AssignmentTarget,
    BinOp,
    BoolLiteral,
    ConditionalExpr,
    Deref,
    DictLiteral,
    Expr,
    FieldAccess,
    FieldAssign,
    HasAttr,
    If,
    IndexAccess,
    IndexAssign,
    Invoke,
    IsInstance,
    ListLiteral,
    Literal,
    Name,
    NewObject,
    PlacementArray,
    PlacementNew,
    RefAssign,
    RefOf,
    SetLiteral,
    SliceExpr,
    Stmt,
    TupleAssign,
    TupleLiteral,
    TypeLiteral,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VariantCons,
)


# Statically inherit host contract only
class CyHIRExpressionAdapter(  # pyright: ignore[reportImplicitAbstractClass]
    _CyHIRAdapterHost
):
    """Internal implementation slice preserving the original collaborator method contract."""

    @override
    def adapt_expr(self: _CyHIRAdapterHost, node: object) -> Expr:
        """Provide the adapt_expr operation for TypeFlow."""
        for handler in (
            self._adapt_expr_fallback,
            self._adapt_expr_basic,
            self._adapt_expr_reference,
            self._adapt_expr_construction,
            self._adapt_expr_type_query,
        ):
            result = handler(node)
            if result is not None:
                return result
        raise UnsupportedHIRNode(node)

    @override
    def _adapt_expr_fallback(self: _CyHIRAdapterHost, node: object) -> Expr | None:
        if (
            isinstance(node, cy.HirGenericClassTypeObjectExpr)
            and node.subscript_fallback is not None
        ):
            return self.adapt_expr(node.subscript_fallback)
        if isinstance(node, cy.HirExpression):
            call_fallback = node.call_metadata.fallback
            if call_fallback is not None:
                return self.adapt_expr(call_fallback)
        if isinstance(node, cy.HirGenericClassTypeObjectExpr):
            target = node.resolved_def
            if (
                target is not None
                and not isinstance(target, cy.HirClass)
                and node.resolved_type is None
                and len(node.type_args) == 1
            ):
                type_arg = node.type_args[0]
                if isinstance(type_arg, cy.HirExpression) and type_arg.scope is None:
                    # The reducer populates scope; the adaptation pass must not mutate the original HIR.
                    type_arg = copy(type_arg)
                index = generic_subscript_fallback_index(type_arg, node.scope)
                if index is not None:
                    receiver = cy.HirNameRef(node.class_name, resolved_def=target)
                    return IndexAccess(
                        self.adapt_expr(receiver), self.adapt_expr(index)
                    )
        return None

    @override
    def _adapt_expr_basic(self: _CyHIRAdapterHost, node: object) -> Expr | None:
        if isinstance(node, cy.HirLiteral):
            if node.kind == "bool":
                if not isinstance(node.value, bool):
                    raise UnsupportedHIRNode(node)
                return BoolLiteral(node.value)
            return Literal(node.value)
        if isinstance(node, cy.HirNameRef):
            function_value = self._function_value_expr(node)
            if function_value is not None:
                return function_value
            type_object_name = self._type_object_name_ref_target(node)
            if type_object_name is not None:
                return TypeLiteral(type_object_name)
            class_name = self._class_alias_name(node)
            if class_name is not None:
                return TypeLiteral(class_name)
            if node.name in BUILTIN_EXCEPTIONS:
                return TypeLiteral(node.name)
            return Name(node.name)
        if isinstance(node, cy.HirBinOp):
            return BinOp(
                self._adapt_binop_name(node.op),
                self.adapt_expr(node.left),
                self.adapt_expr(node.right),
            )
        if isinstance(node, cy.HirUnaryOp):
            return UnaryOp(node.op, self.adapt_expr(node.operand))
        if isinstance(node, cy.HirTernary):
            return ConditionalExpr(
                self.adapt_expr(node.cond),
                self.adapt_expr(node.true_val),
                self.adapt_expr(node.false_val),
            )
        if isinstance(node, cy.HirListLiteral):
            return ListLiteral(
                tuple(self.adapt_expr(element) for element in node.elements)
            )
        if isinstance(node, cy.HirSetLiteral):
            return SetLiteral(
                tuple(self.adapt_expr(element) for element in node.elements)
            )
        if isinstance(node, cy.HirTupleLiteral):
            return TupleLiteral(
                tuple(self.adapt_expr(element) for element in node.elements)
            )
        if isinstance(node, cy.HirDictLiteral):
            return DictLiteral(
                tuple(
                    (self.adapt_expr(key), self.adapt_expr(value))
                    for key, value in node.entries
                )
            )
        if isinstance(node, cy.HirSubscript):
            return IndexAccess(self.adapt_expr(node.obj), self.adapt_expr(node.index))
        if isinstance(node, cy.HirSlice):
            return SliceExpr(
                self.adapt_expr(node.start) if node.start is not None else None,
                self.adapt_expr(node.stop) if node.stop is not None else None,
                self.adapt_expr(node.step) if node.step is not None else None,
            )
        if isinstance(node, cy.HirAttr):
            return FieldAccess(self.adapt_expr(node.obj), node.name)
        if isinstance(node, cy.HirCall):
            return self._adapt_call(node)
        return None

    @override
    def _adapt_expr_reference(self: _CyHIRAdapterHost, node: object) -> Expr | None:
        if isinstance(node, cy.HirRefExpr):
            return RefOf(
                self.adapt_expr(node.target),
                "ref",
                self._ref_expr_target_type(node, cy.HirRefType),
            )
        if isinstance(node, cy.HirCrefExpr):
            return RefOf(
                self.adapt_expr(node.target),
                "cref",
                self._ref_expr_target_type(node, cy.HirCrefType),
            )
        if isinstance(node, cy.HirCrefLoadExpr):
            return Deref(self.adapt_expr(node.source))
        if isinstance(node, cy.HirVrefExpr):
            return RefOf(
                self.adapt_expr(node.target), "vref", self.adapt_type(node.target_type)
            )
        if isinstance(node, cy.HirUnsafeCastExpr):
            return UnsafeCast(
                self.adapt_type(node.target_type) or "unknown",
                self.adapt_expr(node.value),
            )
        return None

    @override
    def _adapt_expr_construction(self: _CyHIRAdapterHost, node: object) -> Expr | None:
        if isinstance(node, cy.HirArrayConsExpr):
            return ArrayLiteral(
                self.adapt_type(node.element_type) or "unknown",
                tuple(self.adapt_expr(element) for element in node.elements),
                self._array_size(node.size),
                node.default_initialized,
            )
        if isinstance(node, cy.HirVariantConsExpr):
            return VariantCons(
                self.adapt_type(node.variant_type) or "unknown",
                self.adapt_expr(node.value),
                node.selected_index,
            )
        if isinstance(node, cy.HirNewExpr):
            array_literal = self._adapt_array_new_expr(node)
            if array_literal is not None:
                if node.placement is not None:
                    return PlacementArray(
                        self.adapt_expr(node.placement), array_literal
                    )
                return array_literal
            if node.placement is not None:
                return PlacementNew(
                    self.adapt_expr(node.placement),
                    self.adapt_type(node.target_type) or "unknown",
                    self._adapt_call_args(node.args),
                    self._adapt_call_kwargs(node.kwargs),
                    self._adapt_kwarg_unpacks(node.kw_unpack_args),
                )
            new_object = NewObject(
                self.adapt_type(node.target_type) or "unknown",
                self._adapt_call_args(node.args),
                self._adapt_call_kwargs(node.kwargs),
                self._adapt_kwarg_unpacks(node.kw_unpack_args),
            )
            ref_kind = self._new_expr_ref_kind(node)
            if ref_kind is not None:
                return RefOf(new_object, ref_kind, self.adapt_type(node.target_type))
            return new_object
        if isinstance(node, cy.HirGenericClassConsExpr):
            target = node.resolved_def
            if (
                target is not None
                and not isinstance(target, cy.HirClass)
                and node.resolved_type is None
                and len(node.type_args) == 1
            ):
                type_arg = node.type_args[0]
                if isinstance(type_arg, cy.HirExpression) and type_arg.scope is None:
                    type_arg = copy(type_arg)
                index = generic_subscript_fallback_index(type_arg, node.scope)
                if index is not None:
                    receiver = cy.HirNameRef(node.class_name, resolved_def=target)
                    return Invoke(
                        IndexAccess(self.adapt_expr(receiver), self.adapt_expr(index)),
                        self._adapt_call_args(node.args),
                        self._adapt_call_kwargs(node.kwargs),
                        self._adapt_kwarg_unpacks(node.kw_unpack_args),
                        allow_ref_deref=not (
                            node.args or node.kwargs or node.kw_unpack_args
                        ),
                    )
            resolved_name = self.adapt_type(
                optional_attribute(node, "resolved_type", None)
            )
            class_name = (
                resolved_name
                if resolved_name is not None and "Unresolved_" not in resolved_name
                else self._generic_class_name(node.class_name, node.type_args)
            )
            return NewObject(
                class_name,
                self._adapt_call_args(node.args),
                self._adapt_call_kwargs(node.kwargs),
                self._adapt_kwarg_unpacks(node.kw_unpack_args),
            )
        return None

    @override
    def _adapt_expr_type_query(self: _CyHIRAdapterHost, node: object) -> Expr | None:
        if isinstance(node, cy.HirIsinstance):
            return IsInstance(
                self.adapt_expr(node.expr), self.adapt_type(node.type) or "unknown"
            )
        if isinstance(node, cy.HirHasattr):
            return HasAttr(self.adapt_expr(node.obj), node.name)
        if isinstance(node, cy.HirTypeExpr):
            return TypeOf(self.adapt_expr(node.expr))
        if isinstance(node, cy.HirGenericClassTypeObjectExpr):
            resolved_type = optional_attribute(node, "resolved_type", None)
            if isinstance(resolved_type, cy.HirTypeObjectType):
                return TypeLiteral(
                    self.adapt_type(resolved_type.inner)
                    or self._generic_class_name(node.class_name, node.type_args)
                )
            return TypeLiteral(
                self._generic_class_name(node.class_name, node.type_args)
            )
        if isinstance(node, cy.HirVarDecl):
            return Name(node.name)
        return None

    @override
    def adapt_type(self: _CyHIRAdapterHost, node: object | None) -> str | None:
        """Provide the adapt_type operation for TypeFlow."""
        if node is None:
            return None
        if isinstance(node, str):
            return node
        if isinstance(node, cy.HirPrimitiveType):
            return primitive_name(node.kind)
        if isinstance(node, cy.HirUnresolvedType):
            return self._resolve_local_type_name(node.name)
        if isinstance(node, cy.HirPtrType):
            return f"ptr[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirRefType):
            return f"ref[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirCrefType):
            return f"cref[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirUrefType):
            return "uref"
        if isinstance(node, cy.HirVrefType):
            return f"vref[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirConstType):
            return self.adapt_type(node.inner)
        if isinstance(node, cy.HirTypeObjectType):
            return f"type[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirFuncType):
            params = ", ".join(self._adapt_type_name(param) for param in node.params)
            ret = self._adapt_type_name(node.return_type, "NoneType")
            return f"callable[[{params}], {ret}]"
        if isinstance(node, cy.HirListType):
            return f"list[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirIListType):
            return f"ilist[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirDictType):
            return f"dict[{self._adapt_type_name(node.key)}, {self._adapt_type_name(node.value)}]"
        if isinstance(node, cy.HirSetType):
            return f"set[{self._adapt_type_name(node.inner)}]"
        if isinstance(node, cy.HirArrayType):
            return f"array[{self._adapt_type_name(node.inner)}, {self._array_size(node.size)}]"
        if isinstance(node, cy.HirTupleType):
            element_types = ", ".join(
                self._adapt_type_name(element) for element in node.elements
            )
            return f"tuple[{element_types}]"
        if isinstance(node, cy.HirVariantType):
            return f"variant[{', '.join(self._adapt_type_name(member) for member in node.members)}]"
        if isinstance(node, cy.HirUnionType):
            return " | ".join(self._adapt_type_name(member) for member in node.members)
        if isinstance(node, cy.HirGenericClassType):
            if node.name == "dict_values" and len(node.type_args) == 2:
                return f"dict_values[{self._adapt_type_name(node.type_args[1])}]"
            return self._generic_class_name(node.name, node.type_args)
        if isinstance(node, cy.HirAssociatedTypeRef):
            return f"{node.protocol_name}.{node.name}"
        if isinstance(node, cy.HirConstrainedProtocolType):
            if not node.associated_types:
                return node.name
            bindings = ", ".join(
                f"{name}={self._adapt_type_name(typ)}"
                for name, typ in sorted(node.associated_types.items())
            )
            return f"{node.name}[{bindings}]"
        raise UnsupportedHIRNode(node)

    @override
    def _adapt_type_name(
        self: _CyHIRAdapterHost, node: object | None, fallback: str = "unknown"
    ) -> str:
        return self.adapt_type(node) or fallback

    @override
    def _adapt_exception_type(
        self: _CyHIRAdapterHost, node: object | None
    ) -> str | None:
        return self.adapt_type(node)

    @override
    def _adapt_array_new_expr(
        self: _CyHIRAdapterHost, node: object
    ) -> ArrayLiteral | None:
        if not isinstance(node, cy.HirNewExpr) or not isinstance(
            node.target_type, cy.HirArrayType
        ):
            return None
        elements: tuple[Expr, ...] = ()
        if len(node.args) == 1 and isinstance(node.args[0], cy.HirListLiteral):
            elements = tuple(
                self.adapt_expr(element) for element in node.args[0].elements
            )
        elif node.args:
            raise UnsupportedHIRNode(node)
        return ArrayLiteral(
            self.adapt_type(node.target_type.inner) or "unknown",
            elements,
            self._array_size(node.target_type.size),
        )

    @override
    def _new_expr_ref_kind(self: _CyHIRAdapterHost, node: object) -> str | None:
        resolved_type = optional_attribute(node, "resolved_type", None)
        if isinstance(resolved_type, cy.HirRefType):
            return "ref"
        if isinstance(resolved_type, cy.HirCrefType):
            return "cref"
        if isinstance(resolved_type, cy.HirVrefType):
            return "vref"
        return None

    @override
    def _adapt_assignment(
        self: _CyHIRAdapterHost, target: object, value: object
    ) -> Stmt:
        if isinstance(target, cy.HirNameRef):
            return Assign(target.name, self.adapt_expr(value))
        if isinstance(target, cy.HirAttr):
            return FieldAssign(
                self.adapt_expr(target.obj), target.name, self.adapt_expr(value)
            )
        if isinstance(target, cy.HirSubscript):
            return IndexAssign(
                self.adapt_expr(target.obj),
                self.adapt_expr(target.index),
                self.adapt_expr(value),
            )
        if isinstance(target, cy.HirCall):
            return RefAssign(
                self._adapt_call_lvalue_ref(target), self.adapt_expr(value)
            )
        if isinstance(target, (cy.HirTupleLiteral, cy.HirListLiteral)):
            return TupleAssign(
                self._adapt_destructure_targets(target), self.adapt_expr(value)
            )
        raise UnsupportedHIRNode(target)

    @override
    def _adapt_destructure_targets(
        self: _CyHIRAdapterHost, target: object
    ) -> tuple[Expr, ...]:
        if not isinstance(target, (cy.HirTupleLiteral, cy.HirListLiteral)):
            raise UnsupportedHIRNode(target)
        return tuple(self.adapt_expr(element) for element in target.elements)

    @override
    def _adapt_for_target(self: _CyHIRAdapterHost, target: object) -> AssignmentTarget:
        if isinstance(target, str):
            return target
        if isinstance(target, cy.HirNameRef):
            return Name(target.name)
        if isinstance(target, cy.HirAttr):
            return FieldAccess(self.adapt_expr(target.obj), target.name)
        if isinstance(target, cy.HirSubscript):
            return IndexAccess(
                self.adapt_expr(target.obj), self.adapt_expr(target.index)
            )
        if isinstance(target, cy.HirCall):
            return Deref(self._adapt_call_lvalue_ref(target))
        if isinstance(target, (cy.HirTupleLiteral, cy.HirListLiteral)):
            return tuple(self._adapt_for_target(element) for element in target.elements)
        raise UnsupportedHIRNode(target)

    @override
    def _adapt_call_lvalue_ref(self: _CyHIRAdapterHost, target: object) -> Expr:
        if (
            not isinstance(target, cy.HirCall)
            or target.args
            or target.kwargs
            or target.kw_unpack_args
        ):
            raise UnsupportedHIRNode(target)
        if not isinstance(
            optional_attribute(target.callee, "resolved_type", None),
            (cy.HirRefType, cy.HirPtrType),
        ):
            raise UnsupportedHIRNode(target)
        return self.adapt_expr(target.callee)

    @override
    def _adapt_if(self: _CyHIRAdapterHost, node: object) -> If:
        if not isinstance(node, HirIf):
            raise UnsupportedHIRNode(node)
        else_body: list[Stmt] = self.adapt_stmts(node.else_body or [])
        for cond, body in reversed(node.elif_clauses):
            else_body = [If(self.adapt_expr(cond), self.adapt_stmts(body), else_body)]
        return If(
            self.adapt_expr(node.cond), self.adapt_stmts(node.then_body), else_body
        )
