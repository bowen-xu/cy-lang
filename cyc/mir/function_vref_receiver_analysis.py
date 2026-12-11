"""Storage analysis for vref receivers."""

from __future__ import annotations

__all__: list[str] = ["FunctionVrefReceiverAnalysisMixin"]

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirDictType,
    HirExpression,
    HirGenericClassTypeObjectExpr,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirSubscript,
    HirTupleType,
    HirType,
    HirVrefExpr,
    HirVrefType,
)
from cyc.mir.function_host import FunctionLoweringHost


class FunctionVrefReceiverAnalysisMixin:
    """Encapsulate MIR lowering behavior for iterator_storage_analysis."""

    def _effective_vref_receiver_expr(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> HirExpression:
        if isinstance(expr, HirGenericClassTypeObjectExpr):
            fallback = expr.subscript_fallback
            if isinstance(fallback, HirExpression):
                return fallback
        return expr

    def _vref_receiver_expr_can_use_clean_abi(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return True
        if self._vref_receiver_is_type_object_owned_result_view(expr):
            return True
        if self._vref_receiver_is_direct_ref_deref(expr):
            return True
        if self._vref_receiver_is_clean_function_call_result(expr):
            return True
        if self._vref_receiver_is_list_element(expr):
            return True
        if self._vref_receiver_is_dict_value_element(expr):
            return True
        if self._vref_receiver_is_static_tuple_element(expr):
            return True
        if self._vref_receiver_is_dynamic_tuple_element(expr):
            return True
        if isinstance(expr, HirAttr):
            if self._vref_receiver_is_direct_ref_deref_path(expr.obj):
                return True
            if self._expr_creates_cleanup_temporary(expr.obj):
                return False
            return self._vref_receiver_expr_can_use_clean_abi(expr.obj)
        return False

    def _vref_receiver_index_expr_can_use_clean_abi(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        # Subscript lowering materializes owned receiver storage before lowering
        # the index/key expression, so a throwing helper call can use the normal
        # zero-cost cleanup landing. Index/key temporaries with their own
        # ownership are still kept out until their cleanup ordering is explicit.
        return not self._expr_creates_cleanup_temporary(expr)

    def _type_contains_clean_vref_receiver_storage(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = self._canonical_type(typ)
        if self._type_is_vref_like(typ) or self._type_is_vref_tuple(typ):
            return True
        if isinstance(typ, HirListType):
            return self._type_contains_clean_vref_receiver_storage(typ.inner)
        if isinstance(typ, HirDictType):
            return not self._type_contains_explicit_dynamic_exception_abi(
                typ.key
            ) and self._type_contains_clean_vref_receiver_storage(typ.value)
        return False

    def _vref_receiver_storage_expr_can_use_clean_abi(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        expr = self._effective_vref_receiver_expr(expr)
        if not self._type_contains_clean_vref_receiver_storage((expr).resolved_type):
            return False
        if isinstance(expr, HirNameRef):
            return True
        if self._vref_receiver_owned_container_call_result_is_supported(expr):
            return True
        if self._vref_receiver_is_direct_ref_deref(expr):
            return True
        if isinstance(expr, HirSubscript):
            obj_type = self._canonical_type((expr.obj).resolved_type)
            if isinstance(obj_type, HirListType):
                if not self._type_contains_clean_vref_receiver_storage(obj_type.inner):
                    return False
            elif isinstance(obj_type, HirDictType):
                if self._type_contains_explicit_dynamic_exception_abi(
                    obj_type.key
                ) or not self._type_contains_clean_vref_receiver_storage(
                    obj_type.value
                ):
                    return False
            else:
                return False
            if self._expr_creates_cleanup_temporary(
                expr.obj
            ) and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj):
                return False
            if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
                return False
            return (
                isinstance(expr.obj, HirNameRef)
                or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
                or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
                or self._vref_receiver_is_direct_ref_deref(expr.obj)
                or self._vref_receiver_is_clean_function_call_result(expr.obj)
            )
        if isinstance(expr, HirAttr):
            if self._expr_creates_cleanup_temporary(expr.obj):
                return False
            return self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        return False

    def _vref_receiver_is_type_object_owned_result_view(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        return (
            isinstance(expr, HirVrefExpr)
            and expr.uses_owned_type_object_constructor_result
        )

    def _vref_receiver_is_static_tuple_element(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(expr.index, HirLiteral) or expr.index.kind != "int":
            return False
        if not self._type_is_vref_like((expr).resolved_type):
            return False
        tuple_type = self._canonical_type((expr.obj).resolved_type)
        if not isinstance(tuple_type, HirTupleType):
            return False
        literal_value = expr.index.value
        if not isinstance(literal_value, (int, str)):
            return False
        index = int(literal_value)
        if index < 0 or index >= len(tuple_type.elements):
            return False
        if not self._type_is_vref_like(tuple_type.elements[index]):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            and not self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            or self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _vref_receiver_is_list_element(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not self._type_is_vref_like((expr).resolved_type):
            return False
        list_type = self._canonical_type((expr.obj).resolved_type)
        if not isinstance(list_type, HirListType) or not self._type_is_vref_like(
            list_type.inner
        ):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_owned_container_call_result_is_supported(
                expr.obj
            )
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            or self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _vref_receiver_is_vref_tuple_list_element(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        expr = self._effective_vref_receiver_expr(expr)
        if not isinstance(expr, HirSubscript):
            return False
        if not self._type_is_vref_tuple((expr).resolved_type):
            return False
        list_type = self._canonical_type((expr.obj).resolved_type)
        if not isinstance(list_type, HirListType) or not self._type_is_vref_tuple(
            list_type.inner
        ):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_owned_container_call_result_is_supported(
                expr.obj
            )
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_owned_container_call_result_is_supported(expr.obj)
            or self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            or self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _vref_receiver_is_vref_tuple_dict_value(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        expr = self._effective_vref_receiver_expr(expr)
        if not isinstance(expr, HirSubscript):
            return False
        if not self._type_is_vref_tuple((expr).resolved_type):
            return False
        dict_type = self._canonical_type((expr.obj).resolved_type)
        if not isinstance(dict_type, HirDictType) or not self._type_is_vref_tuple(
            dict_type.value
        ):
            return False
        if self._type_contains_explicit_dynamic_exception_abi(dict_type.key):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_owned_container_call_result_is_supported(
                expr.obj
            )
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_owned_container_call_result_is_supported(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _vref_receiver_is_dict_value_element(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not self._type_is_vref_like((expr).resolved_type):
            return False
        dict_type = self._canonical_type((expr.obj).resolved_type)
        if not isinstance(dict_type, HirDictType) or not self._type_is_vref_like(
            dict_type.value
        ):
            return False
        if self._type_contains_explicit_dynamic_exception_abi(dict_type.key):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_owned_container_call_result_is_supported(
                expr.obj
            )
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _vref_receiver_is_dynamic_tuple_element(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if isinstance(expr.index, HirLiteral) and expr.index.kind == "int":
            return False
        if not self._type_is_vref_like((expr).resolved_type):
            return False
        tuple_type = self._canonical_type((expr.obj).resolved_type)
        if not isinstance(tuple_type, HirTupleType):
            return False
        if not tuple_type.elements or not all(
            self._type_is_vref_like(element) for element in tuple_type.elements
        ):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            and not self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            or self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _type_is_vref_like(self: FunctionLoweringHost, typ: HirType | None) -> bool:
        return isinstance(typ, HirVrefType) or isinstance(
            self._canonical_type(typ), HirVrefType
        )

    def _vref_receiver_owned_container_call_result_is_supported(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        if not isinstance(expr, HirCall):
            return False
        result_type = self._canonical_type((expr).resolved_type)
        if isinstance(result_type, HirListType):
            supported_type = self._type_contains_clean_vref_receiver_storage(
                result_type.inner
            )
        elif isinstance(result_type, HirDictType):
            supported_type = not self._type_contains_explicit_dynamic_exception_abi(
                result_type.key
            ) and self._type_contains_clean_vref_receiver_storage(result_type.value)
        else:
            supported_type = False
        if not supported_type:
            return False
        if expr.kw_unpack_args or expr.runtime_kwarg_sources:
            return False
        for arg in list(expr.args) + list((expr.kwargs or {}).values()):
            if self._vref_receiver_runtime_kwargs_subscript_arg_can_use_clean_abi(
                arg,
                allow_vref_storage_value=True,
            ):
                continue
            if self._expr_creates_cleanup_temporary(arg):
                return False
            if self._expr_may_unwind_before_assignment_completes(arg, set()):
                return False
        targets = self._call_target_functions(expr)
        return bool(targets) and all(
            self._function_supports_zero_cost_fast_path(resolved)
            for resolved in targets
        )
