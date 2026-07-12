"""Function lowering 的 dynamic_abi_analysis 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirArrayType,
    HirAttr,
    HirBinOp,
    HirCall,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirGenericClassTypeObjectExpr,
    HirListType,
    HirNameRef,
    HirNewExpr,
    HirRefType,
    HirSetType,
    HirSubscript,
    HirTupleType,
    HirType,
    HirVarDecl,
    HirVrefType,
    direct_hir_children,
    is_variant_family_type,
)

class _FunctionLoweringDynamicAbiAnalysis01:
    """封装 dynamic_abi_analysis 相关的 MIR lowering 行为。"""

    def _expr_is_legacy_callable_storage_element(self, expr: HirExpression | None) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        obj_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        return self._type_contains_raw_dynamic_callable_storage(obj_type)

    def _type_contains_raw_dynamic_callable_storage(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return False
        if isinstance(typ, (HirFuncType, HirVrefType)):
            return True
        if isinstance(typ, HirConstType):
            return self._type_contains_raw_dynamic_callable_storage(typ.inner)
        if isinstance(typ, (HirRefType, HirCrefType, HirArrayType, HirListType, HirSetType)):
            return self._type_contains_raw_dynamic_callable_storage(typ.inner)
        if isinstance(typ, HirDictType):
            return (
                self._type_contains_raw_dynamic_callable_storage(typ.key)
                or self._type_contains_raw_dynamic_callable_storage(typ.value)
            )
        if isinstance(typ, HirTupleType):
            return any(self._type_contains_raw_dynamic_callable_storage(element) for element in typ.elements)
        if is_variant_family_type(typ):
            return any(self._type_contains_raw_dynamic_callable_storage(member) for member in typ.members)
        return False

    def _expr_is_top_level_legacy_callable_boundary_value(
        self,
        expr: HirExpression | None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirNameRef):
            return False
        if expr.name in (legacy_callable_boundary_names or set()):
            return True
        resolved = getattr(expr, "resolved_def", None)
        return isinstance(resolved, HirVarDecl) and self._expr_is_legacy_callable_boundary_source(
            getattr(resolved, "initializer", None)
        )

    def _expr_calls_explicit_exception_abi_function(
        self,
        expr,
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
                and self._sequence_protocol_expr_calls_unbridgeable_explicit_exception_abi_function(node)
            ):
                return True
            if (
                isinstance(node, HirBinOp)
                and self._operator_expr_calls_unbridgeable_explicit_exception_abi_function(node)
            ):
                return True
            if self._protocol_method_expr_calls_unbridgeable_explicit_exception_abi_function(node):
                return True
            if isinstance(node, HirNewExpr):
                elem_ctor = getattr(node, "resolved_elem_ctor", None)
                if self._static_function_uses_unbridgeable_explicit_exception_abi(elem_ctor):
                    return True
            if not isinstance(node, HirCall):
                continue
            callee = getattr(node, "callee", None)
            if (
                isinstance(callee, HirAttr)
                and isinstance(callee.obj, HirGenericClassTypeObjectExpr)
                and getattr(callee.obj, "_subscript_fallback", None) is None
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
            if self._expr_is_top_level_legacy_callable_boundary_value(callee, legacy_callable_boundary_names):
                continue
            for resolved in self._call_target_functions(node):
                if not isinstance(resolved, HirFunction) or resolved is current_func:
                    continue
                if self._call_target_uses_unbridgeable_explicit_exception_abi(node, resolved):
                    return True
        return False

    def _sequence_protocol_expr_calls_unbridgeable_explicit_exception_abi_function(self, expr) -> bool:
        len_method = getattr(expr, "_sequence_len_func", None)
        getitem_method = getattr(expr, "_sequence_getitem_func", None)
        if len_method is None and getitem_method is None:
            return False
        receiver = getattr(expr, "_cref_membership_receiver", getattr(expr, "right", None))
        return not self._sequence_protocol_methods_support_zero_cost_fast_path(
            len_method,
            getitem_method,
        )

    def _operator_expr_calls_unbridgeable_explicit_exception_abi_function(self, expr) -> bool:
        resolved = getattr(expr, "resolved_func", None)
        return self._static_function_uses_unbridgeable_explicit_exception_abi(resolved)

    def _static_function_uses_unbridgeable_explicit_exception_abi(self, resolved) -> bool:
        return self._function_is_unsupported_exception_abi_boundary(resolved)

    def _call_target_uses_unbridgeable_explicit_exception_abi(
        self,
        call: HirCall,
        resolved,
    ) -> bool:
        return self._function_is_unsupported_exception_abi_boundary(resolved)

    def _protocol_method_expr_calls_unbridgeable_explicit_exception_abi_function(self, expr) -> bool:
        method = None
        receiver = None
        if isinstance(expr, HirSubscript):
            method = getattr(expr, "resolved_func", None)
            if method is None:
                return False
            receiver = getattr(expr, "obj", None)
        elif (
            isinstance(expr, HirCall)
            and isinstance(getattr(expr, "callee", None), HirNameRef)
            and expr.callee.name in {"len", "iter"}
            and getattr(expr, "resolved_func", None) is not None
        ):
            method = getattr(expr, "resolved_func", None)
            receiver = getattr(expr, "_cref_protocol_receiver", expr.args[0] if expr.args else None)
        else:
            return False
        return not self._sequence_protocol_method_supports_zero_cost_fast_path(method)

    def _call_has_runtime_kwargs_unpack(self, call: HirCall) -> bool:
        return bool(getattr(call, "_runtime_kwarg_sources", None) or getattr(call, "kw_unpack_args", None))

    def _expr_call_is_clean_callable_iterator_construction(
        self,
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
        callee = getattr(call, "callee", None)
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

    def _stmt_expressions(self, stmt) -> list[HirExpression]:
        return [child for child in direct_hir_children(stmt) if isinstance(child, HirExpression)]

    def _walk_expressions(self, expr):
        stack = [expr]
        seen: set[int] = set()
        while stack:
            node = stack.pop()
            if not isinstance(node, HirExpression) or id(node) in seen:
                continue
            seen.add(id(node))
            yield node
            stack.extend(child for child in direct_hir_children(node) if isinstance(child, HirExpression))
