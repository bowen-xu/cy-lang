"""Dispatch orchestration and static/module call lowering for attribute calls."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirCall,
    HirClass,
    HirExpression,
    HirModule,
    HirNameRef,
    HirTupleType,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefType,
)
from cyc.mir.attribute_call_contract import (
    AttributeCallResult,
    resolved_call_function,
)
from cyc.mir.attribute_call_host import AttributeCallLoweringContext
from cyc.mir.ir import MirOperand

__all__: list[str] = ["AttributeCallDispatchAndStaticLoweringMixin"]

if TYPE_CHECKING:

    class _AttributeCallDispatchHost(AttributeCallLoweringContext, Protocol):
        """Declare internal module-call collaboration capabilities for the dispatch fragment."""

        def _lower_module_attr_call(self, expr: HirCall) -> AttributeCallResult: ...
        def _lower_sequence_contains_method_call(
            self, expr: HirCall, obj: HirExpression
        ) -> AttributeCallResult | None: ...


def _attribute_method_name(expr: HirCall) -> str:
    if isinstance(expr.callee, HirAttr):
        return expr.callee.name
    return "<unknown>"


def _static_call_owner_from_callee(expr: HirCall) -> str | None:
    if not isinstance(expr.callee, HirAttr):
        return None
    obj = expr.callee.obj
    if not isinstance(obj, HirNameRef):
        return None
    target = obj.resolved_def
    if isinstance(target, HirClass):
        return target.name
    if isinstance(target, HirVarDecl):
        target_type = target.resolved_type
        if isinstance(target_type, HirUnresolvedType):
            return target_type.name
    return None


class AttributeCallDispatchAndStaticLoweringMixin:
    """Orchestrate concrete lowering of attribute calls based on HIR resolved metadata."""

    def _lower_attr_call_expr(
        self: _AttributeCallDispatchHost, expr: HirCall
    ) -> AttributeCallResult:
        if expr.runtime_dispatch.class_static_method_call:
            return self._lower_class_staticmethod_call(expr)
        if expr.runtime_dispatch.type_object_static_method_cases:
            return self._lower_type_object_static_method_call(expr)
        if expr.runtime_dispatch.variant_method_cases:
            return self._lower_variant_method_call(expr)

        if not isinstance(expr.callee, HirAttr):
            raise TypeError("attribute call lowering requires HirAttr callee")

        resolved_func = resolved_call_function(expr)
        if (
            resolved_func is not None
            and isinstance(expr.callee.obj, HirNameRef)
            and isinstance(expr.callee.obj.resolved_def, HirModule)
        ):
            # Composition root preserves a narrow internal dispatch seam for module attribute calls.
            return self._lower_module_attr_call(  # pyright: ignore[reportPrivateUsage]
                expr
            )

        obj = expr.callee.obj
        method_name = expr.callee.name
        if isinstance(obj.resolved_type, HirVrefType):
            return self._lower_vref_method_call(expr, obj, method_name)

        primitive_call = self._lower_primitive_method_call(expr, obj, method_name)
        if primitive_call is not None:
            return primitive_call

        if method_name == "contains" and expr.args:
            sequence_contains = self._lower_sequence_contains_method_call(  # pyright: ignore[reportPrivateUsage]
                expr, obj
            )
            if sequence_contains is not None:
                return sequence_contains

        return self._lower_class_method_call(expr, obj, method_name)

    def _lower_sequence_contains_method_call(
        self: _AttributeCallDispatchHost,
        expr: HirCall,
        obj: HirExpression,
    ) -> AttributeCallResult | None:
        """Lower built-in `.contains(...)` calls on value-type arrays and tuples."""

        collection_type = self._canonical_type(obj.resolved_type)
        if not isinstance(collection_type, (HirArrayType, HirTupleType)):
            return None
        result_type = expr.resolved_type
        if result_type is None:
            raise TypeError("contains call requires a resolved result type")
        if isinstance(collection_type, HirArrayType):
            return (
                self._lower_array_membership(obj, expr.args[0], collection_type),
                result_type,
            )
        return (
            self._lower_tuple_membership(obj, expr.args[0], collection_type),
            result_type,
        )

    def _lower_module_attr_call(
        self: _AttributeCallDispatchHost, expr: HirCall
    ) -> AttributeCallResult:
        resolved_func = resolved_call_function(expr)
        if resolved_func is None:
            raise TypeError("module attribute call requires resolved function metadata")

        call_args = self._complete_call_args(
            resolved_func,
            list(expr.args),
            expr.kwargs,
        )
        lowered_args = self._lower_attr_call_args_with_callable_abi(
            call_args,
            resolved_func,
            call_expr=expr,
        )
        lowered_args = self._materialize_owned_attr_call_args(
            lowered_args,
            call_args,
            resolved_func,
        )
        result = self._current_func.new_var("call")
        result.type = expr.resolved_type
        self._mark_attr_call_callable_return_abi(result, resolved_func)
        _ = self._emit_call_or_invoke(
            callee=MirOperand(
                kind="const",
                value=self._lowered_function_name(resolved_func),
            ),
            args=lowered_args,
            dest=result,
            return_type=expr.resolved_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(
                resolved_func
            ),
        )
        return result, expr.resolved_type

    def _lower_class_staticmethod_call(
        self: _AttributeCallDispatchHost, expr: HirCall
    ) -> AttributeCallResult:
        resolved_method = resolved_call_function(expr)
        if resolved_method is None:
            raise NotImplementedError(
                f"unresolved staticmethod call: {_attribute_method_name(expr)}"
            )

        owner_cls_name = (
            resolved_method.symbol_identity.owner_name
            or _static_call_owner_from_callee(expr)
        )
        if owner_cls_name is None:
            raise NotImplementedError(
                f"staticmethod without owner class: {_attribute_method_name(expr)}"
            )
        mangled = self._function_abi_symbol_name(
            resolved_method,
            fallback_owner_name=owner_cls_name,
        )
        method_args = self._complete_call_args(
            resolved_method,
            list(expr.args),
            expr.kwargs,
        )
        lowered_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            resolved_method,
            call_expr=expr,
        )
        lowered_args = self._materialize_owned_attr_call_args(
            lowered_args,
            method_args,
            resolved_method,
        )
        result = self._current_func.new_var("call")
        result.type = expr.resolved_type
        self._mark_attr_call_callable_return_abi(result, resolved_method)
        _ = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=result,
            return_type=expr.resolved_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(
                resolved_method
            ),
        )
        return result, expr.resolved_type
