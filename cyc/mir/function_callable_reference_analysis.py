"""Function reference callable storage analysis."""

from __future__ import annotations

__all__: list[str] = ["FunctionCallableReferenceAnalysisMixin"]

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirCrefType,
    HirExpression,
    HirFuncType,
    HirLiteral,
    HirNameRef,
    HirPtrType,
    HirRefType,
    HirSubscript,
    HirTupleType,
    HirVarDecl,
)
from cyc.hir.type_identity import std_container_type_args
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.function_host import FunctionLoweringHost


class FunctionCallableReferenceAnalysisMixin:
    """Encapsulate MIR lowering behavior related to callable_storage_analysis."""

    def _expr_is_clean_ref_callable_deref(
        self: FunctionLoweringHost, expr: HirExpression | None
    ) -> bool:
        if not isinstance(expr, HirCall):
            return False
        if expr.args or expr.kwargs or self._call_has_runtime_kwargs_unpack(expr):
            return False
        callee = expr.callee
        if not self._expr_is_clean_ref_callable_storage_source(callee):
            return False
        canonical_type = self._canonical_type
        callee_type = canonical_type(callee.resolved_type)
        result_type = canonical_type(expr.resolved_type)
        return (
            isinstance(callee_type, (HirRefType, HirCrefType))
            and isinstance(canonical_type(callee_type.inner), HirFuncType)
            and isinstance(result_type, HirFuncType)
        )

    def _expr_is_clean_ref_callable_tuple_deref(
        self: FunctionLoweringHost, expr: HirExpression | None
    ) -> bool:
        if not isinstance(expr, HirCall):
            return False
        if expr.args or expr.kwargs or self._call_has_runtime_kwargs_unpack(expr):
            return False
        callee = expr.callee
        if not self._expr_is_clean_ref_callable_storage_source(callee):
            return False
        canonical_type = self._canonical_type
        callee_type = canonical_type(callee.resolved_type)
        result_type = canonical_type(expr.resolved_type)
        return (
            isinstance(callee_type, (HirRefType, HirCrefType))
            and isinstance(canonical_type(callee_type.inner), HirTupleType)
            and isinstance(result_type, HirTupleType)
            and self._type_is_top_level_callable_tuple(result_type)
        )

    def _expr_is_clean_ref_callable_storage_deref(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        expected_kind: str | None = None,
    ) -> bool:
        if not isinstance(expr, HirCall):
            return False
        if expr.args or expr.kwargs or self._call_has_runtime_kwargs_unpack(expr):
            return False
        callee = expr.callee
        if not self._expr_is_clean_ref_callable_storage_source(callee):
            return False
        canonical_type = self._canonical_type
        storage_abi_for_type = self._callable_storage_abi_for_clean_signature
        callee_type = canonical_type(callee.resolved_type)
        result_type = canonical_type(expr.resolved_type)
        if not isinstance(callee_type, (HirRefType, HirCrefType)):
            return False
        callee_inner_abi = storage_abi_for_type(callee_type.inner)
        result_abi = storage_abi_for_type(result_type)
        if callee_inner_abi is None or result_abi is None:
            return False
        if expected_kind is not None and result_abi.kind != expected_kind:
            return False
        return callee_inner_abi.describe() == result_abi.describe()

    def _expr_is_clean_ref_callable_storage_source(
        self: FunctionLoweringHost, expr: HirExpression | None
    ) -> bool:
        if expr is not None:
            resolved_expr_type = self._canonical_type(expr.resolved_type)
            if (
                isinstance(resolved_expr_type, HirPtrType)
                and self._callable_storage_abi_for_clean_signature(
                    resolved_expr_type.inner
                )
                is not None
            ):
                return True
        if isinstance(expr, HirNameRef):
            return True
        if isinstance(expr, HirSubscript):
            canonical_type = self._canonical_type
            result_type = canonical_type(expr.resolved_type)
            if not isinstance(result_type, (HirRefType, HirCrefType)):
                return False
            obj_type = canonical_type(expr.obj.resolved_type)
            storage_abi_for_type = self._callable_storage_abi_for_clean_signature
            storage_abi = storage_abi_for_type(obj_type)
            child_abi: CallableStorageAbi | None = None
            if isinstance(obj_type, HirTupleType):
                child_abi = self._tuple_static_subscript_callable_storage_child_abi(
                    expr, storage_abi
                )
            elif isinstance(obj_type, HirArrayType):
                child_abi = self._array_element_callable_storage_abi(None, storage_abi)
            elif isinstance(obj_type, HirPtrType):
                child_abi = self._ref_inner_callable_storage_abi(None, storage_abi)
            elif storage_abi is not None and storage_abi.kind == "fields":
                list_args = std_container_type_args(obj_type, self._classes, "list")
                dict_args = std_container_type_args(obj_type, self._classes, "dict")
                if list_args is not None and len(list_args) == 1:
                    child_abi = self._ref_inner_callable_storage_abi(
                        None, storage_abi.field("__data")
                    )
                elif dict_args is not None and len(dict_args) == 2:
                    child_abi = self._ref_inner_callable_storage_abi(
                        None, storage_abi.field("__values")
                    )
            result_inner_storage_abi = storage_abi_for_type(result_type.inner)
            if (
                child_abi is not None
                and child_abi.kind == "ref"
                and result_inner_storage_abi is not None
            ):
                ref_child_abi = self._ref_inner_callable_storage_abi(None, child_abi)
                return (
                    ref_child_abi is not None
                    and ref_child_abi.has_clean_callable()
                )
            return False
        if not isinstance(expr, HirCall):
            return False
        if self._call_has_runtime_kwargs_unpack(expr):
            return False
        canonical_type = self._canonical_type
        result_type = canonical_type(expr.resolved_type)
        if not isinstance(result_type, (HirRefType, HirCrefType)):
            return False
        if (
            self._vref_dynamic_call_can_use_clean_abi(expr)
            and self._callable_storage_abi_for_clean_signature(result_type.inner)
            is not None
        ):
            return True
        targets = self._call_target_functions(expr)
        if not targets:
            targets = self._vref_dynamic_call_actual_methods(expr)
        if not targets:
            return False
        return all(
            self._function_returns_clean_ref_callable_storage_value(target)
            for target in targets
        )

    def _tuple_static_subscript_callable_storage_child_abi(
        self: FunctionLoweringHost,
        expr: HirSubscript,
        storage_abi: CallableStorageAbi | None,
    ) -> CallableStorageAbi | None:
        if storage_abi is None or storage_abi.kind != "tuple":
            return None
        index_expr = expr.index
        if not isinstance(index_expr, HirLiteral) or index_expr.kind != "int":
            return None
        index = index_expr.value
        if not isinstance(index, int):
            return None
        return self._tuple_child_callable_storage_abi(storage_abi, index)

    def _expr_is_legacy_callable_boundary_source(
        self: FunctionLoweringHost, expr: HirExpression | None
    ) -> bool:
        if not isinstance(expr, HirCall):
            return False
        if self._call_has_runtime_kwargs_unpack(expr):
            return False
        result_type = self._canonical_type(expr.resolved_type)
        if not isinstance(result_type, HirFuncType):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        return not all(
            self._function_returns_clean_callable_value(resolved)
            for resolved in targets
        )

    def _expr_is_clean_callable_value_or_storage_element(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
    ) -> bool:
        return (
            self._expr_is_clean_callable_value(expr, clean_callable_names)
            or self._expr_is_clean_callable_list_element(
                expr,
                clean_callable_list_names,
                clean_dict_names=clean_callable_dict_names,
                clean_tuple_names=clean_callable_tuple_names,
            )
            or self._expr_is_clean_callable_dict_element(
                expr,
                clean_callable_dict_names,
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
            )
            or self._expr_is_clean_callable_tuple_element(
                expr,
                clean_callable_tuple_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
            )
            or self._expr_is_clean_callable_array_element(
                expr, clean_callable_array_names
            )
        )

    def _list_decl_uses_clean_callable_storage(
        self: FunctionLoweringHost,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or stmt.resolved_type)
        if not self._type_is_top_level_callable_list(typ):
            return False
        return self._expr_is_clean_callable_list_value(
            stmt.initializer,
            clean_locals,
            clean_list_names,
            clean_tuple_names,
            clean_dict_names,
        )

    def _dict_decl_uses_clean_callable_storage(
        self: FunctionLoweringHost,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or stmt.resolved_type)
        if not self._type_is_top_level_callable_dict_value(typ):
            return False
        return self._expr_is_clean_callable_dict_value(
            stmt.initializer,
            clean_locals,
            clean_dict_names,
            clean_tuple_names,
            clean_list_names,
        )

    def _set_decl_uses_clean_callable_storage(
        self: FunctionLoweringHost,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_set_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or stmt.resolved_type)
        if not self._type_is_top_level_callable_set(typ):
            return False
        return self._expr_is_clean_callable_set_value(
            stmt.initializer, clean_locals, clean_set_names
        )

    def _array_decl_uses_clean_callable_storage(
        self: FunctionLoweringHost,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_array_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or stmt.resolved_type)
        if not self._type_is_top_level_callable_array(typ):
            return False
        return self._expr_is_clean_callable_array_value(
            stmt.initializer, clean_locals, clean_array_names
        )

    def _tuple_decl_uses_clean_callable_storage(
        self: FunctionLoweringHost,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or stmt.resolved_type)
        if not self._type_is_top_level_callable_tuple(typ):
            return False
        return self._expr_is_clean_callable_tuple_value(
            stmt.initializer,
            clean_locals,
            clean_tuple_names,
            clean_list_names=clean_list_names,
            clean_dict_names=clean_dict_names,
        )
