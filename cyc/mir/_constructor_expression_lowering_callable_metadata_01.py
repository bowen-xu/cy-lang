"""Constructor expression lowering 的 callable_metadata 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.expression_constructors import (
    CallableStorageAbi,
    HirCrefExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirTupleLiteral,
    HirTupleType,
    HirType,
)

class _ConstructorExpressionLoweringCallableMetadata01:
    """封装 callable_metadata value 的构造与 metadata 传播。"""

    def _literal_callable_storage_abi(
        self,
        expr: HirExpression,
        typ: HirType | None,
    ) -> CallableStorageAbi | None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirFuncType):
            return (
                CallableStorageAbi.callable()
                if self._expr_lowers_to_clean_callable(expr)
                else None
            )
        if isinstance(expr, HirNameRef):
            source = self._var_map.get(expr.name)
            source_abi = getattr(source, "callable_storage_abi", None)
            expected = self._callable_storage_abi_for_clean_signature(typ)
            if (
                source_abi is not None
                and expected is not None
                and source_abi.describe() == expected.describe()
            ):
                return source_abi
            return None
        if isinstance(typ, (HirRefType, HirCrefType)):
            expected_child = self._callable_storage_abi_for_clean_signature(typ.inner)
            if expected_child is None or not isinstance(expr, (HirRefExpr, HirCrefExpr)):
                return None
            child = self._literal_callable_storage_abi(expr.target, typ.inner)
            if child is None or child.describe() != expected_child.describe():
                return None
            return CallableStorageAbi.ref(child)
        if isinstance(typ, HirTupleType):
            if not isinstance(expr, HirTupleLiteral):
                return None
            children: list[CallableStorageAbi | None] = []
            for index, elem_type in enumerate(typ.elements):
                expected_child = self._callable_storage_abi_for_clean_signature(elem_type)
                if expected_child is None:
                    children.append(None)
                    continue
                if index >= len(expr.elements):
                    return None
                child = self._literal_callable_storage_abi(expr.elements[index], elem_type)
                if child is None:
                    return None
                children.append(child)
            return (
                CallableStorageAbi.tuple(tuple(children))
                if any(child is not None for child in children)
                else None
            )
        if isinstance(typ, HirListType):
            expected_child = self._callable_storage_abi_for_clean_signature(typ.inner)
            if expected_child is None:
                return None
            if not isinstance(expr, HirListLiteral):
                return None
            for element in expr.elements:
                child = self._literal_callable_storage_abi(element, typ.inner)
                if child is None or child.describe() != expected_child.describe():
                    return None
            return CallableStorageAbi.list(expected_child)
        if isinstance(typ, HirDictType):
            expected_value = self._callable_storage_abi_for_clean_signature(typ.value)
            if expected_value is None:
                return None
            if not isinstance(expr, HirDictLiteral):
                return None
            for _key, value in expr.entries:
                child = self._literal_callable_storage_abi(value, typ.value)
                if child is None or child.describe() != expected_value.describe():
                    return None
            return CallableStorageAbi.dict_value(expected_value)
        if isinstance(typ, HirSetType):
            expected_child = self._callable_storage_abi_for_clean_signature(typ.inner)
            if expected_child is None:
                return None
            if not isinstance(expr, HirSetLiteral):
                return None
            for element in expr.elements:
                child = self._literal_callable_storage_abi(element, typ.inner)
                if child is None or child.describe() != expected_child.describe():
                    return None
            return CallableStorageAbi.set(expected_child)
        return None

    def _tuple_literal_supports_clean_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type,
        tuple_elem_callable_abis: tuple[str | None, ...] | None,
    ) -> bool:
        tuple_type = self._canonical_type(tuple_type)
        if tuple_elem_callable_abis is None or not isinstance(tuple_type, HirTupleType):
            return False
        for index, abi in enumerate(tuple_elem_callable_abis):
            if abi != "clean":
                continue
            if index >= len(expr.elements):
                return False
            elem_type = tuple_type.elements[index] if index < len(tuple_type.elements) else None
            if not isinstance(self._canonical_type(elem_type), HirFuncType):
                return False
            if not self._expr_lowers_to_clean_callable(expr.elements[index]):
                return False
        return True

    def _tuple_literal_supports_clean_list_elem_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None,
    ) -> bool:
        tuple_type = self._canonical_type(tuple_type)
        if tuple_elem_list_elem_callable_abis is None or not isinstance(tuple_type, HirTupleType):
            return False
        for index, abi in enumerate(tuple_elem_list_elem_callable_abis):
            if abi != "clean":
                continue
            if index >= len(expr.elements):
                return False
            elem_type = self._canonical_type(tuple_type.elements[index] if index < len(tuple_type.elements) else None)
            if not (
                isinstance(elem_type, HirListType)
                and isinstance(self._canonical_type(elem_type.inner), HirFuncType)
            ):
                return False
            element = expr.elements[index]
            if isinstance(element, HirListLiteral):
                if not all(self._expr_lowers_to_clean_callable(item) for item in element.elements):
                    return False
                continue
            if isinstance(element, HirNameRef):
                source = self._var_map.get(element.name)
                if getattr(source, "list_elem_callable_abi", None) == "clean":
                    continue
            return False
        return True

    def _tuple_literal_supports_clean_tuple_elem_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None,
    ) -> bool:
        tuple_type = self._canonical_type(tuple_type)
        if tuple_elem_tuple_elem_callable_abis is None or not isinstance(tuple_type, HirTupleType):
            return False
        for index, inner_abis in enumerate(tuple_elem_tuple_elem_callable_abis):
            if inner_abis is None:
                continue
            if index >= len(expr.elements):
                return False
            elem_type = self._canonical_type(tuple_type.elements[index] if index < len(tuple_type.elements) else None)
            if not isinstance(elem_type, HirTupleType):
                return False
            element = expr.elements[index]
            if isinstance(element, HirTupleLiteral):
                if self._tuple_literal_supports_clean_callable_abis(element, elem_type, inner_abis):
                    continue
                return False
            if isinstance(element, HirNameRef):
                source = self._var_map.get(element.name)
                if getattr(source, "tuple_elem_callable_abis", None) == inner_abis:
                    continue
            return False
        return True

    def _tuple_literal_supports_clean_dict_value_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None,
    ) -> bool:
        tuple_type = self._canonical_type(tuple_type)
        if tuple_elem_dict_value_callable_abis is None or not isinstance(tuple_type, HirTupleType):
            return False
        for index, abi in enumerate(tuple_elem_dict_value_callable_abis):
            if abi != "clean":
                continue
            if index >= len(expr.elements):
                return False
            elem_type = self._canonical_type(tuple_type.elements[index] if index < len(tuple_type.elements) else None)
            if not (
                isinstance(elem_type, HirDictType)
                and (
                    self._dict_value_callable_abi_for_clean_signature(elem_type) == "clean"
                    or self._dict_value_list_elem_callable_abi_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(elem_type) is not None
                    or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(elem_type) is not None
                )
            ):
                return False
            element = expr.elements[index]
            if isinstance(element, HirDictLiteral):
                if self._dict_value_callable_abi_for_clean_signature(elem_type) == "clean":
                    clean_values = all(self._expr_lowers_to_clean_callable(value) for _, value in element.entries)
                else:
                    clean_values = self._expr_is_clean_callable_dict_value(element)
                if not clean_values:
                    return False
                continue
            if isinstance(element, HirNameRef):
                source = self._var_map.get(element.name)
                if (
                    getattr(source, "dict_value_callable_abi", None) == "clean"
                    or getattr(source, "dict_value_list_elem_callable_abi", None) == "clean"
                    or getattr(source, "dict_value_tuple_elem_callable_abis", None) is not None
                    or getattr(source, "dict_value_tuple_elem_list_elem_callable_abis", None) is not None
                    or getattr(source, "dict_value_tuple_elem_tuple_elem_callable_abis", None) is not None
                    or getattr(source, "dict_value_tuple_elem_dict_value_callable_abis", None) is not None
                ):
                    continue
            return False
        return True

    def _list_literal_elements_support_clean_tuple_callable_abis(
        self,
        expr: HirListLiteral,
        list_type,
    ) -> bool:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return False
        inner_type = self._canonical_type(list_type.inner)
        if isinstance(inner_type, HirTupleType):
            return all(
                isinstance(element, HirTupleLiteral)
                and self._tuple_literal_supports_clean_callable_abis(
                    element,
                    inner_type,
                    self._tuple_type_callable_abis_for_clean_signature(inner_type),
                )
                for element in expr.elements
            )
        if isinstance(inner_type, HirListType):
            return all(
                isinstance(element, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_callable_abis(
                    element,
                    inner_type,
                )
                for element in expr.elements
            )
        return False

    def _list_literal_elements_support_clean_tuple_list_elem_callable_abis(
        self,
        expr: HirListLiteral,
        list_type,
    ) -> bool:
        list_type = self._canonical_type(list_type)
        if not isinstance(list_type, HirListType):
            return False
        inner_type = self._canonical_type(list_type.inner)
        if isinstance(inner_type, HirTupleType):
            return all(
                isinstance(element, HirTupleLiteral)
                and self._tuple_literal_supports_clean_list_elem_callable_abis(
                    element,
                    inner_type,
                    self._tuple_type_list_elem_callable_abis_for_clean_signature(inner_type),
                )
                for element in expr.elements
            )
        if isinstance(inner_type, HirListType):
            return all(
                isinstance(element, HirListLiteral)
                and self._list_literal_elements_support_clean_tuple_list_elem_callable_abis(
                    element,
                    inner_type,
                )
                for element in expr.elements
            )
        return False
