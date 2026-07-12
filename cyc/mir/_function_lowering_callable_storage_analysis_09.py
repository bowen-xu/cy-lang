"""Function lowering 的 callable_storage_analysis 职责分片 9。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import semantic_types_equal

from cyc.mir.functions import (
    HirArrayConsExpr,
    HirArrayType,
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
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
    is_variant_family_type,
)

class _FunctionLoweringCallableStorageAnalysis09:
    """封装 callable_storage_analysis 相关的 MIR lowering 行为。"""

    def _expr_is_clean_callable_tuple_literal(
        self,
        expr: HirTupleLiteral,
        clean_locals: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool:
        """按声明顺序证明 tuple literal 各元素的 callable storage ABI。"""

        tuple_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if not isinstance(tuple_type, HirTupleType):
            return False
        expected_storage_abi = self._callable_storage_abi_for_clean_signature(tuple_type)
        if (
            expected_storage_abi is not None
            and getattr(expected_storage_abi, "kind", None) == "tuple"
            and self._expr_matches_clean_callable_storage(
                expr,
                tuple_type,
                expected_storage_abi,
                clean_locals,
            )
        ):
            return True
        for index, element_type in enumerate(tuple_type.elements):
            element_type = self._canonical_type(element_type)
            if isinstance(element_type, HirFuncType):
                if index >= len(expr.elements) or not self._expr_is_clean_callable_value(expr.elements[index], clean_locals):
                    return False
                continue
            if (
                isinstance(element_type, HirListType)
                and isinstance(self._canonical_type(element_type.inner), HirFuncType)
            ):
                if index >= len(expr.elements) or not self._expr_is_clean_callable_list_value(
                    expr.elements[index],
                    clean_locals,
                    clean_tuple_names=clean_tuple_names,
                ):
                    return False
                continue
            if (
                isinstance(element_type, HirTupleType)
                and self._tuple_type_callable_abis_for_clean_signature(element_type) is not None
            ):
                if index >= len(expr.elements) or not self._expr_is_clean_callable_tuple_value(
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
                    self._dict_value_callable_abi_for_clean_signature(element_type) == "clean"
                    or self._dict_value_list_elem_callable_abi_for_clean_signature(element_type) is not None
                    or self._dict_value_tuple_callable_abis_for_clean_signature(element_type) is not None
                    or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(element_type) is not None
                    or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(element_type) is not None
                    or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(element_type) is not None
                )
            ):
                if index >= len(expr.elements) or not self._expr_is_clean_callable_dict_value(
                    expr.elements[index],
                    clean_locals,
                    clean_dict_names=clean_dict_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_list_names=clean_list_names,
                ):
                    return False
        return True

    def _expr_is_clean_callable_array_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_array_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_array_names or set())
        array_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if not isinstance(array_type, HirArrayType):
            return False
        expected = self._callable_storage_abi_for_clean_signature(array_type)
        if expected is None or getattr(expected, "kind", None) != "array":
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
                self._expr_matches_clean_callable_storage(element, array_type.inner, child, clean_locals)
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
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_set_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_set_names or set())
        if isinstance(expr, HirAttr):
            field_type = self._class_field_type_for_attr(expr) or getattr(expr, "resolved_type", None)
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
            return bool(targets) and all(self._function_returns_clean_callable_set_value(resolved) for resolved in targets)
        if not isinstance(expr, HirSetLiteral):
            return False
        set_type = self._canonical_type(getattr(expr, "resolved_type", None))
        expected = self._callable_storage_abi_for_clean_signature(set_type)
        if expected is None or getattr(expected, "kind", None) != "set":
            return False
        if self._set_elem_callable_abi_for_clean_signature(set_type) == "clean":
            return all(self._expr_is_clean_callable_value(element, clean_locals) for element in expr.elements)
        return self._set_literal_matches_clean_callable_storage(expr, set_type, clean_locals)

    def _set_literal_matches_clean_callable_storage(
        self,
        expr: HirSetLiteral,
        set_type: HirType,
        clean_locals: set[str] | None = None,
    ) -> bool:
        set_type = self._canonical_type(set_type)
        if not isinstance(set_type, HirSetType):
            return False
        expected_child = self._callable_storage_abi_for_clean_signature(set_type.inner)
        if expected_child is None:
            return False
        return all(
            self._expr_matches_clean_callable_storage(element, set_type.inner, expected_child, clean_locals)
            for element in expr.elements
        )

    def _expr_matches_clean_callable_storage(
        self,
        expr: HirExpression | None,
        typ: HirType,
        expected,
        clean_locals: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(typ)
        if expected is None:
            return True
        if expected.kind == "callable":
            return self._expr_is_clean_callable_value(expr, clean_locals)
        if isinstance(expr, HirAttr):
            attr_type = self._canonical_type(
                self._class_field_type_for_attr(expr) or getattr(expr, "resolved_type", None)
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
            if (
                expected.kind == "array"
                and isinstance(typ, HirArrayType)
                and self._expr_is_clean_ref_callable_storage_deref(expr, "array")
            ):
                return True
            return self._call_returns_clean_callable_storage_matching(expr, expected)
        if expected.kind == "ref" and isinstance(typ, (HirRefType, HirCrefType)) and isinstance(expr, (HirRefExpr, HirCrefExpr)):
            child = self._ref_inner_callable_storage_abi(None, expected)
            return self._expr_matches_clean_callable_storage(expr.target, typ.inner, child, clean_locals)
        if expected.kind == "tuple" and isinstance(typ, HirTupleType) and isinstance(expr, HirTupleLiteral):
            for index, child in enumerate(self._tuple_child_callable_storage_abis(expected)):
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
        if expected.kind == "list" and isinstance(typ, HirListType) and isinstance(expr, HirListLiteral):
            child = self._list_element_callable_storage_abi(None, expected)
            return all(self._expr_matches_clean_callable_storage(element, typ.inner, child, clean_locals) for element in expr.elements)
        if expected.kind == "dict_value" and isinstance(typ, HirDictType) and isinstance(expr, HirDictLiteral):
            child = self._dict_value_callable_storage_abi(None, expected)
            return all(self._expr_matches_clean_callable_storage(value, typ.value, child, clean_locals) for _key, value in expr.entries)
        if expected.kind == "set" and isinstance(typ, HirSetType) and isinstance(expr, HirSetLiteral):
            child = self._set_element_callable_storage_abi(None, expected)
            return all(self._expr_matches_clean_callable_storage(element, typ.inner, child, clean_locals) for element in expr.elements)
        if expected.kind == "array" and isinstance(typ, HirArrayType) and isinstance(expr, HirArrayConsExpr):
            child = self._array_element_callable_storage_abi(None, expected)
            return all(self._expr_matches_clean_callable_storage(element, typ.inner, child, clean_locals) for element in expr.elements)
        if expected.kind == "variant" and is_variant_family_type(typ) and isinstance(expr, HirVariantConsExpr):
            index = getattr(expr, "selected_index", None)
            if index is None or index < 0 or index >= len(typ.members):
                return False
            if not self._callable_storage_has_child_coverage(expected, "variant", index + 1):
                return False
            child = self._variant_member_callable_storage_abi(expected, index)
            if child is None:
                return True
            return self._expr_matches_clean_callable_storage(expr.value, typ.members[index], child, clean_locals)
        return False

    def _expr_is_clean_callable_tuple_element(
        self,
        expr: HirExpression | None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type(getattr(expr, "resolved_type", None)), HirFuncType):
            return False
        return self._expr_is_clean_callable_tuple_value(
            expr.obj,
            clean_locals=None,
            clean_tuple_names=clean_tuple_names,
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
        )

    def _expr_is_clean_callable_array_element(
        self,
        expr: HirExpression | None,
        clean_array_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type(getattr(expr, "resolved_type", None)), HirFuncType):
            return False
        return self._expr_is_clean_callable_array_value(
            expr.obj,
            clean_locals=None,
            clean_array_names=clean_array_names,
        )

    def _clean_callable_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if isinstance(decl.type_annotation or getattr(decl, "resolved_type", None), HirFuncType)
            and not (
                isinstance(decl, HirParam)
                and self._callable_param_has_later_legacy_redefinition(decl, func)
            )
        }

    def _legacy_callable_boundary_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        return {
            param.name
            for param in getattr(func, "params", [])
            if isinstance(param.type_annotation or getattr(param, "resolved_type", None), HirFuncType)
            and self._callable_param_has_later_legacy_redefinition(param, func)
        }

    def _type_has_top_level_callable_storage_kind(self, typ: HirType | None, kind: str) -> bool:
        abi = self._callable_storage_abi_for_clean_signature(typ)
        return abi is not None and getattr(abi, "kind", None) == kind

    def _type_has_clean_callable_storage(self, typ: HirType | None) -> bool:
        abi = self._callable_storage_abi_for_clean_signature(typ)
        return abi is not None and abi.has_clean_callable()
