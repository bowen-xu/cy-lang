"""Expression helper 的 callable 签名 metadata 推导。"""

from __future__ import annotations

__all__: list[str] = ["ExpressionSignatureMetadataMixin"]

from cyc.hir.nodes import (
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListType,
    HirNameRef,
    HirParam,
    HirRefType,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirVarDecl,
)
from cyc.mir.expression_helper_host import ExpressionHelperHost


class ExpressionSignatureMetadataMixin:
    """封装 signature_metadata 相关的 MIR helper。"""

    def _expr_storage_type_hint(self: ExpressionHelperHost, expr: HirExpression) -> HirType | None:
        typ = expr.resolved_type
        if typ is not None:
            return typ
        if isinstance(expr, HirNameRef):
            resolved = expr.resolved_def
            if isinstance(resolved, HirExpression):
                typ = resolved.resolved_type
            elif isinstance(resolved, (HirVarDecl, HirParam)):
                typ = resolved.type_annotation
            if typ is not None:
                return typ
        if isinstance(expr, HirSubscript):
            obj_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
            if isinstance(obj_type, HirRefType):
                return obj_type.inner
        return None

    def _tuple_literal_callable_abis(
        self: ExpressionHelperHost,
        expr: HirTupleLiteral,
        tuple_type: HirTupleType,
    ) -> tuple[str | None, ...] | None:
        abis: list[str | None] = []
        for index, elem_type in enumerate(tuple_type.elements):
            elem_type = self._canonical_type(elem_type)
            element = expr.elements[index] if index < len(expr.elements) else None
            if isinstance(
                elem_type, HirFuncType
            ) and self._expr_lowers_to_clean_callable(element):
                abis.append("clean")
            else:
                abis.append(None)
        return tuple(abis) if any(abi == "clean" for abi in abis) else None

    def _tuple_type_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        tuple_type = self._canonical_type(tuple_type)
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis: list[str | None] = []
        for elem_type in tuple_type.elements:
            elem_type = self._canonical_type(elem_type)
            abis.append("clean" if isinstance(elem_type, HirFuncType) else None)
        return tuple(abis) if any(abi == "clean" for abi in abis) else None

    def _tuple_type_list_elem_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        tuple_type = self._canonical_type(tuple_type)
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis: list[str | None] = []
        for elem_type in tuple_type.elements:
            elem_type = self._canonical_type(elem_type)
            if isinstance(elem_type, HirListType) and isinstance(
                self._canonical_type(elem_type.inner), HirFuncType
            ):
                abis.append("clean")
            else:
                abis.append(None)
        return tuple(abis) if any(abi == "clean" for abi in abis) else None

    def _tuple_type_dict_value_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        tuple_type = self._canonical_type(tuple_type)
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis: list[str | None] = []
        for elem_type in tuple_type.elements:
            elem_type = self._canonical_type(elem_type)
            if isinstance(elem_type, HirDictType) and (
                self._dict_value_callable_abi_for_clean_signature(elem_type) == "clean"
                or self._dict_value_list_elem_callable_abi_for_clean_signature(
                    elem_type
                )
                is not None
                or self._dict_value_tuple_callable_abis_for_clean_signature(elem_type)
                is not None
                or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(
                    elem_type
                )
                is not None
                or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
                    elem_type
                )
                is not None
                or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(
                    elem_type
                )
                is not None
            ):
                abis.append("clean")
            else:
                abis.append(None)
        return tuple(abis) if any(abi == "clean" for abi in abis) else None

    def _tuple_type_tuple_elem_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        tuple_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        tuple_type = self._canonical_type(tuple_type)
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis: list[tuple[str | None, ...] | None] = []
        for elem_type in tuple_type.elements:
            elem_type = self._canonical_type(elem_type)
            if isinstance(elem_type, HirTupleType):
                abis.append(
                    self._tuple_type_callable_abis_for_clean_signature(elem_type)
                )
            else:
                abis.append(None)
        return tuple(abis) if any(abi is not None for abi in abis) else None

    def _dict_value_callable_abi_for_clean_signature(
        self: ExpressionHelperHost, dict_type: HirType | None
    ) -> str | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        value_type = self._canonical_type(dict_type.value)
        return "clean" if isinstance(value_type, HirFuncType) else None

    def _dict_value_list_elem_callable_abi_for_clean_signature(
        self: ExpressionHelperHost, dict_type: HirType | None
    ) -> str | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirDictType):
            if self._dict_value_callable_abi_for_clean_signature(value_type) == "clean":
                return "clean"
            return self._dict_value_list_elem_callable_abi_for_clean_signature(
                value_type
            )
        if not isinstance(value_type, HirListType):
            return None
        value_inner = self._canonical_type(value_type.inner)
        if isinstance(value_inner, HirFuncType):
            return "clean"
        if isinstance(value_inner, HirListType):
            return self._list_elem_list_elem_callable_abi_for_clean_signature(
                value_type
            )
        if isinstance(value_inner, HirDictType):
            return self._list_elem_dict_value_callable_abi_for_clean_signature(
                value_type
            )
        return None

    def _list_elem_tuple_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = self._tuple_type_callable_abis_for_clean_signature(
            list_type.inner
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        inner_list = self._canonical_type(list_type.inner)
        if isinstance(inner_list, HirListType):
            return self._list_elem_tuple_callable_abis_for_clean_signature(inner_list)
        return None

    def _list_elem_tuple_list_elem_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = (
            self._tuple_type_list_elem_callable_abis_for_clean_signature(
                list_type.inner
            )
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        inner_list = self._canonical_type(list_type.inner)
        if isinstance(inner_list, HirListType):
            return self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(
                inner_list
            )
        return None

    def _list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        list_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = (
            self._tuple_type_tuple_elem_callable_abis_for_clean_signature(
                list_type.inner
            )
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        inner_list = self._canonical_type(list_type.inner)
        if isinstance(inner_list, HirListType):
            return self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                inner_list
            )
        return None

    def _list_elem_tuple_dict_value_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = (
            self._tuple_type_dict_value_callable_abis_for_clean_signature(
                list_type.inner
            )
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        inner_list = self._canonical_type(list_type.inner)
        if isinstance(inner_list, HirListType):
            return self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                inner_list
            )
        return None

    def _list_elem_list_elem_callable_abi_for_clean_signature(
        self: ExpressionHelperHost, list_type: HirType | None
    ) -> str | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_list = self._canonical_type(list_type.inner)
        if not isinstance(inner_list, HirListType):
            return None
        inner_elem = self._canonical_type(inner_list.inner)
        if isinstance(inner_elem, HirFuncType):
            return "clean"
        if isinstance(inner_elem, HirListType):
            return self._list_elem_list_elem_callable_abi_for_clean_signature(
                inner_list
            )
        return None

    def _list_elem_dict_value_callable_abi_for_clean_signature(
        self: ExpressionHelperHost, list_type: HirType | None
    ) -> str | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = self._canonical_type(list_type.inner)
        if not isinstance(inner_dict, HirDictType):
            return None
        if self._dict_value_callable_abi_for_clean_signature(inner_dict) == "clean":
            return "clean"
        return self._dict_value_list_elem_callable_abi_for_clean_signature(inner_dict)

    def _list_elem_dict_tuple_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = self._canonical_type(list_type.inner)
        if not isinstance(inner_dict, HirDictType):
            return None
        return self._dict_value_tuple_callable_abis_for_clean_signature(inner_dict)

    def _list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        list_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = self._canonical_type(list_type.inner)
        if not isinstance(inner_dict, HirDictType):
            return None
        return self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
            inner_dict
        )

    def _list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = self._canonical_type(list_type.inner)
        if not isinstance(inner_dict, HirDictType):
            return None
        return self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(
            inner_dict
        )

    def _list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(
        self: ExpressionHelperHost,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = self._canonical_type(list_type.inner)
        if not isinstance(inner_dict, HirDictType):
            return None
        return self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(
            inner_dict
        )
