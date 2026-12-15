"""Tuple callable storage analysis for functions."""

from __future__ import annotations

__all__: list[str] = ["FunctionCallableTupleAnalysisMixin"]

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListType,
    HirNameRef,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
)
from cyc.hir.type_identity import std_container_legacy_type_view
from cyc.mir.function_host import FunctionLoweringHost


class FunctionCallableTupleAnalysisMixin:
    """Encapsulate MIR lowering behavior related to callable_storage_analysis."""

    def _expr_is_clean_callable_dict_literal(
        self: FunctionLoweringHost,
        expr: HirDictLiteral,
        clean_locals: set[str] | None,
        clean_dict_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
    ) -> bool:
        """Prove the callable ABI of a dict literal from the recursive storage shape of its values."""

        dict_type = std_container_legacy_type_view(
            self._canonical_type((expr).resolved_type), self._classes
        )
        if not isinstance(dict_type, HirDictType):
            return False
        expected_storage_abi = self._callable_storage_abi_for_clean_signature(dict_type)
        if (
            expected_storage_abi is not None
            and (expected_storage_abi).kind == "dict_value"
            and self._expr_matches_clean_callable_storage(
                expr,
                dict_type,
                expected_storage_abi,
                clean_locals,
            )
        ):
            return True
        if self._dict_value_callable_abi_for_clean_signature(dict_type) == "clean":
            return all(
                self._expr_is_clean_callable_value(value, clean_locals)
                for _, value in expr.entries
            )
        if (
            self._dict_value_list_elem_callable_abi_for_clean_signature(dict_type)
            == "clean"
        ):
            value_type = std_container_legacy_type_view(
                self._canonical_type(dict_type.value), self._classes
            )
            if isinstance(value_type, HirDictType):
                return all(
                    self._expr_is_clean_callable_dict_value(
                        value,
                        clean_locals,
                        clean_dict_names=clean_dict_names,
                        clean_tuple_names=clean_tuple_names,
                        clean_list_names=clean_list_names,
                    )
                    for _, value in expr.entries
                )
            return all(
                self._expr_is_clean_callable_list_value(
                    value,
                    clean_locals,
                    clean_list_names=clean_list_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_dict_names=clean_dict_names,
                )
                for _, value in expr.entries
            )
        if (
            self._dict_value_tuple_callable_abis_for_clean_signature(dict_type)
            is not None
        ):
            if isinstance(
                std_container_legacy_type_view(
                    self._canonical_type(dict_type.value), self._classes
                ),
                HirListType,
            ):
                return all(
                    self._expr_is_clean_callable_list_value(
                        value,
                        clean_locals,
                        clean_list_names=clean_list_names,
                        clean_tuple_names=clean_tuple_names,
                    )
                    for _, value in expr.entries
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    value, clean_locals, clean_tuple_names
                )
                for _, value in expr.entries
            )
        if (
            self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(
                dict_type
            )
            is not None
        ):
            if isinstance(
                std_container_legacy_type_view(
                    self._canonical_type(dict_type.value), self._classes
                ),
                HirListType,
            ):
                return all(
                    self._expr_is_clean_callable_list_value(
                        value,
                        clean_locals,
                        clean_list_names=clean_list_names,
                        clean_tuple_names=clean_tuple_names,
                    )
                    for _, value in expr.entries
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    value,
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                )
                for _, value in expr.entries
            )
        if (
            self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
                dict_type
            )
            is not None
        ):
            if isinstance(
                std_container_legacy_type_view(
                    self._canonical_type(dict_type.value), self._classes
                ),
                HirListType,
            ):
                return all(
                    self._expr_is_clean_callable_list_value(
                        value,
                        clean_locals,
                        clean_list_names=clean_list_names,
                        clean_tuple_names=clean_tuple_names,
                        clean_dict_names=clean_dict_names,
                    )
                    for _, value in expr.entries
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    value,
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                )
                for _, value in expr.entries
            )
        if (
            self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(
                dict_type
            )
            is not None
        ):
            if isinstance(
                std_container_legacy_type_view(
                    self._canonical_type(dict_type.value), self._classes
                ),
                HirListType,
            ):
                return all(
                    self._expr_is_clean_callable_list_value(
                        value,
                        clean_locals,
                        clean_list_names=clean_list_names,
                        clean_tuple_names=clean_tuple_names,
                        clean_dict_names=clean_dict_names,
                    )
                    for _, value in expr.entries
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    value,
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                )
                for _, value in expr.entries
            )
        return False

    def _expr_is_clean_callable_dict_element(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_dict_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type((expr).resolved_type), HirFuncType):
            return False
        return self._expr_is_clean_callable_dict_value(
            expr.obj,
            clean_dict_names=clean_dict_names,
            clean_tuple_names=clean_tuple_names,
            clean_list_names=clean_list_names,
        )

    def _expr_is_clean_callable_tuple_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_tuple_names or set())
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, "tuple"):
                return True
            if self._expr_is_clean_ref_callable_tuple_deref(expr):
                return True
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            tuple_type = self._canonical_type((expr).resolved_type)
            expected = self._callable_storage_abi_for_clean_signature(tuple_type)
            if (
                expected is not None
                and (expected).kind == "tuple"
                and self._call_returns_clean_callable_storage_matching(expr, expected)
            ):
                return True
            targets = self._call_target_functions(expr)
            return bool(targets) and all(
                self._function_returns_clean_callable_tuple_value(resolved)
                for resolved in targets
            )
        if isinstance(expr, HirCrefLoadExpr):
            result_type = self._canonical_type((expr).resolved_type)
            return (
                isinstance(result_type, HirTupleType)
                and self._type_is_top_level_callable_tuple(result_type)
                and self._expr_is_clean_ref_callable_storage_source(expr.source)
            )
        if isinstance(expr, HirAttr):
            field_type = self._class_field_type_for_attr(expr) or (expr).resolved_type
            class_hint = self._class_hint_for_expr(expr.obj)
            return self._class_field_clean_callable_storage_abi_kind(
                class_hint,
                expr.name,
                field_type,
                "tuple",
            ) or self._class_field_uses_clean_callable_tuple_storage(
                class_hint,
                expr.name,
                field_type,
            )
        # Step 1: For subscript, prove the source container first, then verify the recursive storage shape of the result tuple.
        if isinstance(expr, HirSubscript):
            return self._expr_is_clean_callable_tuple_subscript(
                expr,
                clean_locals,
                clean_tuple_names,
                clean_list_names,
                clean_dict_names,
            )

        # Step 2: For literal, validate each actual element in the order of declared element types.
        if not isinstance(expr, HirTupleLiteral):
            return False
        return self._expr_is_clean_callable_tuple_literal(
            expr,
            clean_locals,
            clean_tuple_names,
            clean_list_names,
            clean_dict_names,
        )

    def _expr_is_clean_callable_tuple_subscript(
        self: FunctionLoweringHost,
        expr: HirSubscript,
        clean_locals: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool:
        """Prove that a tuple subscript result inherits clean callable storage from its source container."""

        result_type = self._canonical_type((expr).resolved_type)
        result_storage_abi = self._callable_storage_abi_for_clean_signature(result_type)
        if result_storage_abi is None:
            return False
        if (
            self._tuple_type_callable_abis_for_clean_signature(result_type) is None
            and self._tuple_type_list_elem_callable_abis_for_clean_signature(
                result_type
            )
            is None
            and self._tuple_type_tuple_elem_callable_abis_for_clean_signature(
                result_type
            )
            is None
            and self._tuple_type_dict_value_callable_abis_for_clean_signature(
                result_type
            )
            is None
            and (result_storage_abi).kind != "tuple"
        ):
            return False
        obj_type = std_container_legacy_type_view(
            self._canonical_type((expr.obj).resolved_type), self._classes
        )
        if isinstance(expr.obj, HirNameRef) and (result_storage_abi).kind == "tuple":
            if expr.obj.name in (clean_list_names or set()):
                return True
            if expr.obj.name in (clean_dict_names or set()):
                return True
        # Prefer proving container -> tuple child via recursive CallableStorageAbi;
        # fixed-depth helpers are retained only for legacy metadata during migration.
        source_storage_abi = self._callable_storage_abi_for_clean_signature(obj_type)
        if isinstance(obj_type, HirListType):
            child_storage_abi = self._list_element_callable_storage_abi(
                None, source_storage_abi
            )
            if (
                child_storage_abi is not None
                and child_storage_abi.describe() == result_storage_abi.describe()
            ):
                return self._expr_is_clean_callable_list_value(
                    expr.obj,
                    clean_list_names=clean_list_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_dict_names=clean_dict_names,
                )
        if isinstance(obj_type, HirDictType):
            child_storage_abi = self._dict_value_callable_storage_abi(
                None, source_storage_abi
            )
            if (
                child_storage_abi is not None
                and child_storage_abi.describe() == result_storage_abi.describe()
            ):
                return self._expr_is_clean_callable_dict_value(
                    expr.obj,
                    clean_dict_names=clean_dict_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_list_names=clean_list_names,
                )
        if isinstance(obj_type, HirListType) and (
            self._list_elem_tuple_callable_abis_for_clean_signature(obj_type)
            is not None
            or self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(
                obj_type
            )
            is not None
            or self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                obj_type
            )
            is not None
            or self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                obj_type
            )
            is not None
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_list_names=clean_list_names,
                clean_tuple_names=clean_tuple_names,
                clean_dict_names=clean_dict_names,
            )
        if (
            isinstance(obj_type, HirTupleType)
            and isinstance(result_type, HirTupleType)
            and self._tuple_type_tuple_elem_callable_abis_for_clean_signature(obj_type)
            is not None
            and self._type_is_top_level_callable_tuple(result_type)
        ):
            return self._expr_is_clean_callable_tuple_value(
                expr.obj,
                clean_locals,
                clean_tuple_names,
                clean_list_names=clean_list_names,
                clean_dict_names=clean_dict_names,
            )
        if isinstance(obj_type, HirDictType) and (
            self._dict_value_tuple_callable_abis_for_clean_signature(obj_type)
            is not None
            or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(
                obj_type
            )
            is not None
            or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
                obj_type
            )
            is not None
            or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(
                obj_type
            )
            is not None
        ):
            return self._expr_is_clean_callable_dict_value(
                expr.obj,
                clean_dict_names=clean_dict_names,
                clean_tuple_names=clean_tuple_names,
                clean_list_names=clean_list_names,
            )
        return False
