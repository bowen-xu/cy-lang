"""Function container callable storage analysis."""

from __future__ import annotations

__all__: list[str] = ["FunctionCallableContainerAnalysisMixin"]

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirParam,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirVariantConsExpr,
)
from cyc.hir.type_identity import semantic_types_equal, std_container_legacy_type_view
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.function_host import FunctionLoweringHost


class FunctionCallableContainerAnalysisMixin:
    """Encapsulate MIR lowering behavior related to callable_storage_analysis."""

    def _expr_is_clean_callable_tuple_literal(
        self: FunctionLoweringHost,
        expr: HirTupleLiteral,
        clean_locals: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool:
        """Prove callable storage ABI for each element of a tuple literal in declaration order."""

        tuple_type = self._canonical_type((expr).resolved_type)
        if not isinstance(tuple_type, HirTupleType):
            return False
        expected_storage_abi = self._callable_storage_abi_for_clean_signature(
            tuple_type
        )
        if (
            expected_storage_abi is not None
            and (expected_storage_abi).kind == "tuple"
            and self._expr_matches_clean_callable_storage(
                expr,
                tuple_type,
                expected_storage_abi,
                clean_locals,
            )
        ):
            return True
        for index, element_type in enumerate(tuple_type.elements):
            element_type = std_container_legacy_type_view(
                self._canonical_type(element_type), self._classes
            )
            if isinstance(element_type, HirFuncType):
                if index >= len(
                    expr.elements
                ) or not self._expr_is_clean_callable_value(
                    expr.elements[index], clean_locals
                ):
                    return False
                continue
            if isinstance(element_type, HirListType) and isinstance(
                self._canonical_type(element_type.inner), HirFuncType
            ):
                if index >= len(
                    expr.elements
                ) or not self._expr_is_clean_callable_list_value(
                    expr.elements[index],
                    clean_locals,
                    clean_tuple_names=clean_tuple_names,
                ):
                    return False
                continue
            if (
                isinstance(element_type, HirTupleType)
                and self._tuple_type_callable_abis_for_clean_signature(element_type)
                is not None
            ):
                if index >= len(
                    expr.elements
                ) or not self._expr_is_clean_callable_tuple_value(
                    expr.elements[index],
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                ):
                    return False
                continue
            if (
                isinstance(element_type, HirDictType)
                and (
                    self._dict_value_callable_abi_for_clean_signature(element_type)
                    == "clean"
                    or self._dict_value_list_elem_callable_abi_for_clean_signature(
                        element_type
                    )
                    is not None
                    or self._dict_value_tuple_callable_abis_for_clean_signature(
                        element_type
                    )
                    is not None
                    or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(
                        element_type
                    )
                    is not None
                    or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
                        element_type
                    )
                    is not None
                    or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(
                        element_type
                    )
                    is not None
                )
                and (
                    index >= len(expr.elements)
                    or not self._expr_is_clean_callable_dict_value(
                        expr.elements[index],
                        clean_locals,
                        clean_dict_names=clean_dict_names,
                        clean_tuple_names=clean_tuple_names,
                        clean_list_names=clean_list_names,
                    )
                )
            ):
                return False
        return True

    def _expr_is_clean_callable_array_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_array_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_array_names or set())
        if expr is None:
            return False
        array_type = self._canonical_type((expr).resolved_type)
        if not isinstance(array_type, HirArrayType):
            return False
        expected = self._callable_storage_abi_for_clean_signature(array_type)
        if expected is None or (expected).kind != "array":
            return False
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, "array"):
                return True
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            return self._call_returns_clean_callable_storage_matching(expr, expected)
        if isinstance(expr, HirArrayConsExpr):
            child = self._array_element_callable_storage_abi(None, expected)
            return all(
                self._expr_matches_clean_callable_storage(
                    element, array_type.inner, child, clean_locals
                )
                for element in expr.elements
            )
        if isinstance(expr, HirAttr):
            field_abi = self._class_field_clean_callable_storage_abi(
                self._class_hint_for_expr(expr.obj),
                expr.name,
                array_type,
            )
            return field_abi is not None and field_abi.describe() == expected.describe()
        return False

    def _expr_is_clean_callable_set_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_set_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_set_names or set())
        if isinstance(expr, HirAttr):
            field_type = self._class_field_type_for_attr(expr) or (expr).resolved_type
            return self._class_field_clean_callable_storage_abi_kind(
                self._class_hint_for_expr(expr.obj),
                expr.name,
                field_type,
                "set",
            )
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, "set"):
                return True
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            targets = self._call_target_functions(expr)
            return bool(targets) and all(
                self._function_returns_clean_callable_set_value(resolved)
                for resolved in targets
            )
        if not isinstance(expr, HirSetLiteral):
            return False
        set_type = std_container_legacy_type_view(
            self._canonical_type((expr).resolved_type), self._classes
        )
        if not isinstance(set_type, HirSetType):
            return False
        expected = self._callable_storage_abi_for_clean_signature(set_type)
        if expected is None or (expected).kind != "set":
            return False
        if self._set_elem_callable_abi_for_clean_signature(set_type) == "clean":
            return all(
                self._expr_is_clean_callable_value(element, clean_locals)
                for element in expr.elements
            )
        return self._set_literal_matches_clean_callable_storage(
            expr, set_type, clean_locals
        )

    def _set_literal_matches_clean_callable_storage(
        self: FunctionLoweringHost,
        expr: HirSetLiteral,
        set_type: HirType,
        clean_locals: set[str] | None = None,
    ) -> bool:
        canonical_set_type = std_container_legacy_type_view(
            self._canonical_type(set_type), self._classes
        )
        if canonical_set_type is None:
            return False
        set_type = canonical_set_type
        if not isinstance(set_type, HirSetType):
            return False
        expected_child = self._callable_storage_abi_for_clean_signature(set_type.inner)
        if expected_child is None:
            return False
        return all(
            self._expr_matches_clean_callable_storage(
                element, set_type.inner, expected_child, clean_locals
            )
            for element in expr.elements
        )

    def _expr_matches_clean_callable_storage(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        typ: HirType,
        expected: CallableStorageAbi | None,
        clean_locals: set[str] | None = None,
    ) -> bool:
        canonical_type = std_container_legacy_type_view(
            self._canonical_type(typ), self._classes
        )
        if canonical_type is None:
            return False
        typ = canonical_type
        if expected is None:
            return True
        if expected.kind == "callable":
            return self._expr_is_clean_callable_value(expr, clean_locals)
        if isinstance(expr, HirAttr):
            attr_type = self._canonical_type(
                self._class_field_type_for_attr(expr) or (expr).resolved_type
            )
            if not semantic_types_equal(attr_type, typ):
                return False
            field_abi = self._class_field_clean_callable_storage_abi(
                self._class_hint_for_expr(expr.obj),
                expr.name,
                attr_type,
            )
            return field_abi is not None and field_abi.describe() == expected.describe()
        if isinstance(expr, HirNameRef):
            return False
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, expected.kind):
                return True
            return self._call_returns_clean_callable_storage_matching(expr, expected)
        if (
            expected.kind == "ref"
            and isinstance(typ, (HirRefType, HirCrefType))
            and isinstance(expr, (HirRefExpr, HirCrefExpr))
        ):
            child = self._ref_inner_callable_storage_abi(None, expected)
            return self._expr_matches_clean_callable_storage(
                expr.target, typ.inner, child, clean_locals
            )
        if (
            expected.kind == "tuple"
            and isinstance(typ, HirTupleType)
            and isinstance(expr, HirTupleLiteral)
        ):
            for index, child in enumerate(
                self._tuple_child_callable_storage_abis(expected)
            ):
                if child is None:
                    continue
                if index >= len(expr.elements):
                    return False
                if not self._expr_matches_clean_callable_storage(
                    expr.elements[index],
                    typ.elements[index],
                    child,
                    clean_locals,
                ):
                    return False
            return True
        if (
            expected.kind == "list"
            and isinstance(typ, HirListType)
            and isinstance(expr, HirListLiteral)
        ):
            child = self._list_element_callable_storage_abi(None, expected)
            return all(
                self._expr_matches_clean_callable_storage(
                    element, typ.inner, child, clean_locals
                )
                for element in expr.elements
            )
        if (
            expected.kind == "dict_value"
            and isinstance(typ, HirDictType)
            and isinstance(expr, HirDictLiteral)
        ):
            child = self._dict_value_callable_storage_abi(None, expected)
            return all(
                self._expr_matches_clean_callable_storage(
                    value, typ.value, child, clean_locals
                )
                for _key, value in expr.entries
            )
        if (
            expected.kind == "set"
            and isinstance(typ, HirSetType)
            and isinstance(expr, HirSetLiteral)
        ):
            child = self._set_element_callable_storage_abi(None, expected)
            return all(
                self._expr_matches_clean_callable_storage(
                    element, typ.inner, child, clean_locals
                )
                for element in expr.elements
            )
        if (
            expected.kind == "array"
            and isinstance(typ, HirArrayType)
            and isinstance(expr, HirArrayConsExpr)
        ):
            child = self._array_element_callable_storage_abi(None, expected)
            return all(
                self._expr_matches_clean_callable_storage(
                    element, typ.inner, child, clean_locals
                )
                for element in expr.elements
            )
        if (
            expected.kind == "variant"
            and is_variant_family_type(typ)
            and isinstance(expr, HirVariantConsExpr)
        ):
            index = (expr).selected_index
            if index is None or index < 0 or index >= len(typ.members):
                return False
            if not self._callable_storage_has_child_coverage(
                expected, "variant", index + 1
            ):
                return False
            child = self._variant_member_callable_storage_abi(expected, index)
            if child is None:
                return True
            return self._expr_matches_clean_callable_storage(
                expr.value, typ.members[index], child, clean_locals
            )
        return False

    def _expr_is_clean_callable_tuple_element(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type((expr).resolved_type), HirFuncType):
            return False
        return self._expr_is_clean_callable_tuple_value(
            expr.obj,
            clean_locals=None,
            clean_tuple_names=clean_tuple_names,
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
        )

    def _expr_is_clean_callable_array_element(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_array_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type((expr).resolved_type), HirFuncType):
            return False
        return self._expr_is_clean_callable_array_value(
            expr.obj,
            clean_locals=None,
            clean_array_names=clean_array_names,
        )

    def _clean_callable_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in (func).captured_by_ref}
        return {
            decl.name
            for decl in [
                *(func).params,
                *(
                    captured
                    for captured in (func).captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if isinstance(decl.type_annotation or (decl).resolved_type, HirFuncType)
            and not (
                isinstance(decl, HirParam)
                and self._callable_param_has_later_legacy_redefinition(decl, func)
            )
        }

    def _legacy_callable_boundary_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        return {
            param.name
            for param in (func).params
            if isinstance(param.type_annotation or (param).resolved_type, HirFuncType)
            and self._callable_param_has_later_legacy_redefinition(param, func)
        }

    def _type_has_top_level_callable_storage_kind(
        self: FunctionLoweringHost, typ: HirType | None, kind: str
    ) -> bool:
        abi = self._callable_storage_abi_for_clean_signature(typ)
        return abi is not None and (abi).kind == kind

    def _type_has_clean_callable_storage(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        abi = self._callable_storage_abi_for_clean_signature(typ)
        return abi is not None and abi.has_clean_callable()
