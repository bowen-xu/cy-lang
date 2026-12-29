"""Function dynamic ABI call analysis."""

from __future__ import annotations

from collections.abc import Container, Iterator

__all__: list[str] = ["FunctionDynamicAbiCallAnalysisMixin"]

from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirBinOp,
    HirCall,
    HirConstType,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirRefType,
    HirStatement,
    HirSubscript,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefType,
)
from cyc.hir.traversal import direct_hir_children
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.function_host import FunctionLoweringHost


def _resolved_function(node: HirNode | None) -> HirFunction | None:
    return node if isinstance(node, HirFunction) else None


class FunctionDynamicAbiCallAnalysisMixin:
    """Encapsulate MIR lowering behavior for dynamic_abi_analysis."""

    def _expr_is_legacy_callable_storage_element(
        self: FunctionLoweringHost, expr: HirExpression | None
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        obj_type = self._canonical_type((expr.obj).resolved_type)
        return self._type_contains_raw_dynamic_callable_storage(obj_type)

    def _type_contains_raw_dynamic_callable_storage(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        active_classes: set[str] = set()

        def contains(current: HirType | None) -> bool:
            current = self._canonical_type(current)
            if current is None:
                return False
            if isinstance(current, (HirFuncType, HirVrefType)):
                return True
            if isinstance(current, (HirConstType, HirRefType, HirCrefType, HirArrayType)):
                return contains(current.inner)
            if isinstance(current, HirTupleType):
                return any(contains(element) for element in current.elements)
            if is_variant_family_type(current):
                return any(contains(member) for member in current.members)
            if isinstance(current, HirUnresolvedType):
                if current.name in active_classes:
                    return False
                cls = self._classes.get(current.name)
                if cls is None:
                    return False
                active_classes.add(current.name)
                try:
                    fields = cls.field_types or cls.direct_field_types
                    return any(contains(field_type) for field_type in fields.values())
                finally:
                    active_classes.remove(current.name)
            return False

        return contains(typ)

    def _expr_is_top_level_legacy_callable_boundary_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirNameRef):
            return False
        if expr.name in (legacy_callable_boundary_names or set()):
            return True
        resolved = (expr).resolved_def
        return isinstance(
            resolved, HirVarDecl
        ) and self._expr_is_legacy_callable_boundary_source((resolved).initializer)

    def _expr_calls_explicit_exception_abi_function(
        self: FunctionLoweringHost,
        expr: HirExpression,
        current_func: HirFunction,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        for node in self._walk_expressions(expr):
            if (
                isinstance(node, HirBinOp)
                and node.op in {"in", "notin", "not in"}
                and self._sequence_protocol_expr_calls_unbridgeable_explicit_exception_abi_function(
                    node
                )
            ):
                return True
            if (
                isinstance(node, HirBinOp)
                and self._operator_expr_calls_unbridgeable_explicit_exception_abi_function(
                    node
                )
            ):
                return True
            if self._protocol_method_expr_calls_unbridgeable_explicit_exception_abi_function(
                node
            ):
                return True
            if isinstance(node, HirNewExpr):
                elem_ctor = node.resolved_element_constructor
                if self._static_function_uses_unbridgeable_explicit_exception_abi(
                    _resolved_function(elem_ctor)
                ):
                    return True
            if not isinstance(node, HirCall):
                continue
            callee = (node).callee
            if (
                isinstance(callee, HirAttr)
                and isinstance(callee.obj, HirGenericClassTypeObjectExpr)
                and callee.obj.subscript_fallback is None
            ):
                continue
            if self._vref_dynamic_call_can_use_clean_abi(node):
                continue
            if self._expr_call_is_clean_callable_iterator_construction(
                node,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            ):
                continue
            if self._expr_is_top_level_legacy_callable_boundary_value(
                callee, legacy_callable_boundary_names
            ):
                continue
            for resolved in self._call_target_functions(node):
                if resolved is current_func:
                    continue
                if self._call_target_uses_unbridgeable_explicit_exception_abi(
                    node, resolved
                ):
                    return True
        return False

    def _sequence_protocol_expr_calls_unbridgeable_explicit_exception_abi_function(
        self: FunctionLoweringHost,
        expr: HirBinOp,
    ) -> bool:
        contains_method = _resolved_function(
            expr.membership_dispatch.contains_function
        )
        if (
            contains_method is not None
            and not self._sequence_protocol_method_supports_zero_cost_fast_path(
                contains_method
            )
        ):
            return True
        len_method = _resolved_function(expr.membership_dispatch.sequence_len_function)
        getitem_method = _resolved_function(
            expr.membership_dispatch.sequence_getitem_function
        )
        if len_method is None and getitem_method is None:
            return False
        return not self._sequence_protocol_methods_support_zero_cost_fast_path(
            len_method,
            getitem_method,
        )

    def _operator_expr_calls_unbridgeable_explicit_exception_abi_function(
        self: FunctionLoweringHost,
        expr: HirBinOp,
    ) -> bool:
        resolved = _resolved_function(expr.resolved_operator_function)
        return self._static_function_uses_unbridgeable_explicit_exception_abi(resolved)

    def _static_function_uses_unbridgeable_explicit_exception_abi(
        self: FunctionLoweringHost,
        resolved: HirFunction | None,
    ) -> bool:
        return self._function_is_unsupported_exception_abi_boundary(resolved)

    def _call_target_uses_unbridgeable_explicit_exception_abi(
        self: FunctionLoweringHost,
        call: HirCall,
        resolved: HirFunction | None,
    ) -> bool:
        _ = call
        return self._function_is_unsupported_exception_abi_boundary(resolved)

    def _protocol_method_expr_calls_unbridgeable_explicit_exception_abi_function(
        self: FunctionLoweringHost,
        expr: HirExpression,
    ) -> bool:
        method: HirFunction | None
        if isinstance(expr, HirSubscript):
            method = _resolved_function(expr.resolved_getitem_function)
            if method is None:
                return False
        elif (
            isinstance(expr, HirCall)
            and isinstance((expr).callee, HirNameRef)
            and expr.callee.name in {"len", "iter"}
            and (expr).resolved_func is not None
        ):
            method = _resolved_function(expr.resolved_func)
        else:
            return False
        return not self._sequence_protocol_method_supports_zero_cost_fast_path(method)

    def _call_has_runtime_kwargs_unpack(
        self: FunctionLoweringHost, call: HirCall
    ) -> bool:
        return bool(call.runtime_kwarg_sources or call.kw_unpack_args)

    def _expr_call_is_clean_callable_iterator_construction(
        self: FunctionLoweringHost,
        call: HirCall,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        callee = (call).callee
        if not (
            isinstance(callee, HirNameRef)
            and callee.name in {"iter", "enumerate"}
            and len(call.args) == 1
            and not call.kwargs
        ):
            return False
        source = call.args[0]
        if self._expr_is_clean_callable_list_value(
            source,
            clean_locals=clean_callable_names,
            clean_list_names=clean_callable_list_names,
            clean_tuple_names=clean_callable_tuple_names,
        ):
            return True
        if self._expr_is_clean_callable_tuple_value(
            source,
            clean_locals=clean_callable_names,
            clean_tuple_names=clean_callable_tuple_names,
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
        ):
            return True
        if self._expr_is_clean_callable_set_value(
            source,
            clean_locals=clean_callable_names,
            clean_set_names=clean_callable_set_names,
        ):
            return True
        if self._expr_is_clean_callable_array_value(
            source,
            clean_locals=clean_callable_names,
            clean_array_names=clean_callable_array_names,
        ):
            return True
        if self._expr_is_clean_callable_list_iterator_value(
            source,
            clean_callable_list_names,
            clean_callable_list_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_set_iterator_value(
            source,
            clean_callable_set_names,
            clean_callable_set_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_tuple_iterator_value(
            source,
            clean_callable_tuple_names,
            clean_callable_tuple_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_array_iterator_value(
            source,
            clean_callable_array_names,
            clean_callable_array_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_dict_view_iterator_value(
            source,
            clean_callable_dict_names,
            clean_callable_dict_view_iterator_names,
        ):
            return True
        return (
            isinstance(source, HirCall)
            and isinstance(source.callee, HirAttr)
            and source.callee.name in {"values", "items"}
            and not source.args
            and not source.kwargs
            and self._expr_is_clean_callable_dict_value(
                source.callee.obj,
                clean_locals=clean_callable_names,
                clean_dict_names=clean_callable_dict_names,
                clean_tuple_names=clean_callable_tuple_names,
            )
        )

    def _stmt_expressions(
        self: FunctionLoweringHost,
        stmt: HirStatement,
    ) -> list[HirExpression]:
        return [
            child
            for child in direct_hir_children(stmt)
            if isinstance(child, HirExpression) and not isinstance(child, HirStatement)
        ]

    def _walk_expressions(
        self: FunctionLoweringHost,
        expr: HirExpression,
        *,
        skipped_subtrees: Container[int] = (),
    ) -> Iterator[HirExpression]:
        """Yield an expression and every expression below it, each object once.

        Args:
            expr: Expression to start at.
            skipped_subtrees: Identities of the expressions that are neither yielded nor
                entered, together with everything below them.
        """

        stack = [expr]
        seen: set[int] = set()
        while stack:
            node = stack.pop()
            if id(node) in seen:
                continue
            seen.add(id(node))
            if skipped_subtrees and id(node) in skipped_subtrees:
                continue
            yield node
            if isinstance(node, HirGenericClassConsExpr):
                resolved_cons = node.call_metadata.fallback or node.resolved_call
                if isinstance(resolved_cons, HirExpression):
                    stack.append(resolved_cons)
            stack.extend(
                child
                for child in direct_hir_children(node)
                if isinstance(child, HirExpression)
            )
