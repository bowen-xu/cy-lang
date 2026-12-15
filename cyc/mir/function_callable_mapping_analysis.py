"""Function map callable storage analysis."""

from __future__ import annotations

__all__: list[str] = ["FunctionCallableMappingAnalysisMixin"]

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirSubscript,
    HirTupleType,
)
from cyc.hir.type_identity import std_container_legacy_type_view
from cyc.mir.function_host import FunctionLoweringHost


class FunctionCallableMappingAnalysisMixin:
    """Encapsulate MIR lowering behavior related to callable_storage_analysis."""

    def _expr_is_clean_callable_list_literal(
        self: FunctionLoweringHost,
        expr: HirListLiteral,
        clean_locals: set[str] | None,
        clean_list_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool:
        """Prove the callable ABI of a list literal by each element's recursive storage shape."""

        list_type = std_container_legacy_type_view(
            self._canonical_type((expr).resolved_type), self._classes
        )
        if not isinstance(list_type, HirListType):
            return False
        if not expr.elements:
            return True
        expected_storage_abi = self._callable_storage_abi_for_clean_signature(list_type)
        if (
            expected_storage_abi is not None
            and (expected_storage_abi).kind == "list"
            and self._expr_matches_clean_callable_storage(
                expr,
                list_type,
                expected_storage_abi,
                clean_locals,
            )
        ):
            return True
        if isinstance(self._canonical_type(list_type.inner), HirFuncType):
            return all(
                self._expr_is_clean_callable_value(element, clean_locals)
                for element in expr.elements
            )
        if (
            self._list_elem_list_elem_callable_abi_for_clean_signature(list_type)
            == "clean"
        ):
            return all(
                self._expr_is_clean_callable_list_value(
                    element,
                    clean_locals,
                    clean_list_names,
                    clean_tuple_names,
                    clean_dict_names,
                )
                for element in expr.elements
            )
        if (
            self._list_elem_tuple_callable_abis_for_clean_signature(list_type)
            is not None
        ):
            if isinstance(
                std_container_legacy_type_view(
                    self._canonical_type(list_type.inner), self._classes
                ),
                HirListType,
            ):
                return all(
                    self._expr_is_clean_callable_list_value(
                        element,
                        clean_locals,
                        clean_list_names,
                        clean_tuple_names,
                        clean_dict_names,
                    )
                    for element in expr.elements
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    element, clean_locals, clean_tuple_names
                )
                for element in expr.elements
            )
        if (
            self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                list_type
            )
            is not None
        ):
            if isinstance(
                std_container_legacy_type_view(
                    self._canonical_type(list_type.inner), self._classes
                ),
                HirListType,
            ):
                return all(
                    self._expr_is_clean_callable_list_value(
                        element,
                        clean_locals,
                        clean_list_names,
                        clean_tuple_names,
                        clean_dict_names,
                    )
                    for element in expr.elements
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    element,
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                )
                for element in expr.elements
            )
        if (
            self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                list_type
            )
            is not None
        ):
            if isinstance(
                std_container_legacy_type_view(
                    self._canonical_type(list_type.inner), self._classes
                ),
                HirListType,
            ):
                return all(
                    self._expr_is_clean_callable_list_value(
                        element,
                        clean_locals,
                        clean_list_names,
                        clean_tuple_names,
                        clean_dict_names,
                    )
                    for element in expr.elements
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    element,
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                )
                for element in expr.elements
            )
        if (
            self._list_elem_dict_value_callable_abi_for_clean_signature(list_type)
            is not None
        ):
            return all(
                self._expr_is_clean_callable_dict_value(
                    element,
                    clean_locals,
                    clean_dict_names=clean_dict_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_list_names=clean_list_names,
                )
                for element in expr.elements
            )
        if (
            self._list_elem_dict_tuple_callable_abis_for_clean_signature(list_type)
            is not None
        ):
            return all(
                self._expr_is_clean_callable_dict_value(
                    element,
                    clean_locals,
                    clean_dict_names=clean_dict_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_list_names=clean_list_names,
                )
                for element in expr.elements
            )
        if (
            self._list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(
                list_type
            )
            is not None
            or self._list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(
                list_type
            )
            is not None
            or self._list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(
                list_type
            )
            is not None
        ):
            return all(
                self._expr_is_clean_callable_dict_value(
                    element,
                    clean_locals,
                    clean_dict_names=clean_dict_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_list_names=clean_list_names,
                )
                for element in expr.elements
            )
        return False

    def _expr_is_clean_callable_list_element(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_list_names: set[str] | None = None,
        *,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type((expr).resolved_type), HirFuncType):
            return False
        return self._expr_is_clean_callable_list_value(
            expr.obj,
            clean_list_names=clean_list_names,
            clean_dict_names=clean_dict_names,
            clean_tuple_names=clean_tuple_names,
        )

    def _expr_is_clean_callable_dict_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_list_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_dict_names or set())
        # Prove container element reads recursively along source storage to avoid mixing type combinations in the dispatcher.
        if isinstance(expr, HirSubscript):
            return self._expr_is_clean_callable_dict_subscript(
                expr,
                clean_locals,
                clean_dict_names,
                clean_tuple_names,
                clean_list_names,
            )
        if isinstance(expr, HirAttr):
            field_type = self._class_field_type_for_attr(expr) or (expr).resolved_type
            class_hint = self._class_hint_for_expr(expr.obj)
            return (
                self._class_field_clean_callable_storage_abi_kind(
                    class_hint,
                    expr.name,
                    field_type,
                    "dict_value",
                )
                or self._class_field_clean_callable_dict_value_abi(
                    class_hint,
                    expr.name,
                    field_type,
                )
                is not None
                or self._class_field_clean_callable_dict_list_elem_abi(
                    class_hint,
                    expr.name,
                    field_type,
                )
                is not None
                or self._class_field_clean_callable_dict_tuple_abis(
                    class_hint,
                    expr.name,
                    field_type,
                )
                is not None
            )
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, "dict_value"):
                return True
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            dict_type = self._canonical_type((expr).resolved_type)
            expected = self._callable_storage_abi_for_clean_signature(dict_type)
            if (
                expected is not None
                and (expected).kind == "dict_value"
                and self._call_returns_clean_callable_storage_matching(expr, expected)
            ):
                return True
            targets = self._call_target_functions(expr)
            return bool(targets) and all(
                self._function_returns_clean_callable_dict_value(resolved)
                for resolved in targets
            )
        if not isinstance(expr, HirDictLiteral):
            return False
        return self._expr_is_clean_callable_dict_literal(
            expr,
            clean_locals,
            clean_dict_names,
            clean_tuple_names,
            clean_list_names,
        )

    def _expr_is_clean_callable_dict_subscript(
        self: FunctionLoweringHost,
        expr: HirSubscript,
        clean_locals: set[str] | None,
        clean_dict_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
    ) -> bool:
        """Prove that a dict subscript result inherits the source container's clean callable storage."""

        result_type = std_container_legacy_type_view(
            self._canonical_type((expr).resolved_type), self._classes
        )
        obj_type = std_container_legacy_type_view(
            self._canonical_type((expr.obj).resolved_type), self._classes
        )
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirDictType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and self._type_is_top_level_callable_dict_value(obj_type)
        ):
            return self._expr_is_clean_callable_dict_value(
                expr.obj,
                clean_locals,
                clean_dict_names=clean_dict_names,
                clean_tuple_names=clean_tuple_names,
                clean_list_names=clean_list_names,
            )
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirListType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and (
                self._list_elem_dict_value_callable_abi_for_clean_signature(obj_type)
                is not None
                or self._list_elem_dict_tuple_callable_abis_for_clean_signature(
                    obj_type
                )
                is not None
                or self._list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(
                    obj_type
                )
                is not None
            )
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names=clean_list_names,
                clean_tuple_names=clean_tuple_names,
                clean_dict_names=clean_dict_names,
            )
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirTupleType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and self._tuple_type_dict_value_callable_abis_for_clean_signature(obj_type)
            is not None
        ):
            return self._expr_is_clean_callable_tuple_value(
                expr.obj,
                clean_locals,
                clean_tuple_names,
                clean_list_names=clean_list_names,
                clean_dict_names=clean_dict_names,
            )
        return False
