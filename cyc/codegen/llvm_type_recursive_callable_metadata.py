"""Infer fixed-depth compatibility metadata for clean callables in nested containers."""

from __future__ import annotations

from cyc.codegen.llvm_type_host import LLVMTypeCodegenHost
from cyc.hir.nodes import (
    HirDictType,
    HirFuncType,
    HirListType,
    HirTupleType,
    HirType,
)

__all__: list[str] = ["LLVMTypeCodegenRecursiveCallableMetadataMixin"]


class LLVMTypeCodegenRecursiveCallableMetadataMixin:
    """Derive nested callable positions that legacy metadata fields still need to represent."""

    def _dict_value_callable_abi_for_clean_signature(
        self: LLVMTypeCodegenHost,
        dict_type: HirType | None,
    ) -> str | None:
        return (
            "clean"
            if isinstance(dict_type, HirDictType)
            and isinstance(dict_type.value, HirFuncType)
            else None
        )

    def _dict_value_list_elem_callable_abi_for_clean_signature(
        self: LLVMTypeCodegenHost,
        dict_type: HirType | None,
    ) -> str | None:
        if not isinstance(dict_type, HirDictType):
            return None
        value_type = dict_type.value
        if isinstance(value_type, HirDictType):
            if self._dict_value_callable_abi_for_clean_signature(value_type) == "clean":
                return "clean"
            return self._dict_value_list_elem_callable_abi_for_clean_signature(
                value_type
            )
        if not isinstance(value_type, HirListType):
            return None
        value_inner = value_type.inner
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

    def _list_elem_list_elem_callable_abi_for_clean_signature(
        self: LLVMTypeCodegenHost,
        list_type: HirType | None,
    ) -> str | None:
        if not isinstance(list_type, HirListType):
            return None
        inner_list = list_type.inner
        if not isinstance(inner_list, HirListType):
            return None
        inner_elem = inner_list.inner
        if isinstance(inner_elem, HirFuncType):
            return "clean"
        if isinstance(inner_elem, HirListType):
            return self._list_elem_list_elem_callable_abi_for_clean_signature(
                inner_list
            )
        return None

    def _list_elem_dict_value_callable_abi_for_clean_signature(
        self: LLVMTypeCodegenHost,
        list_type: HirType | None,
    ) -> str | None:
        if not isinstance(list_type, HirListType):
            return None
        inner_dict = list_type.inner
        if not isinstance(inner_dict, HirDictType):
            return None
        if self._dict_value_callable_abi_for_clean_signature(inner_dict) == "clean":
            return "clean"
        return self._dict_value_list_elem_callable_abi_for_clean_signature(inner_dict)

    def _tuple_type_callable_abis_for_clean_signature(
        self: LLVMTypeCodegenHost,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis = tuple(
            "clean" if isinstance(elem_type, HirFuncType) else None
            for elem_type in tuple_type.elements
        )
        return abis if any(abi == "clean" for abi in abis) else None

    def _tuple_type_list_elem_callable_abis_for_clean_signature(
        self: LLVMTypeCodegenHost,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis = tuple(
            "clean"
            if isinstance(elem_type, HirListType)
            and isinstance(elem_type.inner, HirFuncType)
            else None
            for elem_type in tuple_type.elements
        )
        return abis if any(abi == "clean" for abi in abis) else None

    def _tuple_type_dict_value_callable_abis_for_clean_signature(
        self: LLVMTypeCodegenHost,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis: list[str | None] = []
        for elem_type in tuple_type.elements:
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
        self: LLVMTypeCodegenHost,
        tuple_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        if not isinstance(tuple_type, HirTupleType):
            return None
        abis = tuple(
            self._tuple_type_callable_abis_for_clean_signature(elem_type)
            if isinstance(elem_type, HirTupleType)
            else None
            for elem_type in tuple_type.elements
        )
        return abis if any(abi is not None for abi in abis) else None

    def _list_elem_tuple_callable_abis_for_clean_signature(
        self: LLVMTypeCodegenHost,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = self._tuple_type_callable_abis_for_clean_signature(
            list_type.inner
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(list_type.inner, HirListType):
            return self._list_elem_tuple_callable_abis_for_clean_signature(
                list_type.inner
            )
        return None

    def _list_elem_tuple_list_elem_callable_abis_for_clean_signature(
        self: LLVMTypeCodegenHost,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = (
            self._tuple_type_list_elem_callable_abis_for_clean_signature(
                list_type.inner
            )
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(list_type.inner, HirListType):
            return self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(
                list_type.inner
            )
        return None

    def _list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
        self: LLVMTypeCodegenHost,
        list_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = (
            self._tuple_type_tuple_elem_callable_abis_for_clean_signature(
                list_type.inner
            )
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(list_type.inner, HirListType):
            return self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                list_type.inner
            )
        return None

    def _list_elem_tuple_dict_value_callable_abis_for_clean_signature(
        self: LLVMTypeCodegenHost,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(list_type, HirListType):
            return None
        direct_tuple_abis = (
            self._tuple_type_dict_value_callable_abis_for_clean_signature(
                list_type.inner
            )
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(list_type.inner, HirListType):
            return self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                list_type.inner
            )
        return None

    def _dict_value_tuple_callable_abis_for_clean_signature(
        self: LLVMTypeCodegenHost,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = self._tuple_type_callable_abis_for_clean_signature(
            dict_type.value
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(dict_type.value, HirListType):
            return self._list_elem_tuple_callable_abis_for_clean_signature(
                dict_type.value
            )
        return None

    def _dict_value_tuple_list_elem_callable_abis_for_clean_signature(
        self: LLVMTypeCodegenHost,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = (
            self._tuple_type_list_elem_callable_abis_for_clean_signature(
                dict_type.value
            )
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(dict_type.value, HirListType):
            return self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(
                dict_type.value
            )
        return None

    def _dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
        self: LLVMTypeCodegenHost,
        dict_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = (
            self._tuple_type_tuple_elem_callable_abis_for_clean_signature(
                dict_type.value
            )
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(dict_type.value, HirListType):
            return self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                dict_type.value
            )
        return None

    def _dict_value_tuple_dict_value_callable_abis_for_clean_signature(
        self: LLVMTypeCodegenHost,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = (
            self._tuple_type_dict_value_callable_abis_for_clean_signature(
                dict_type.value
            )
        )
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        if isinstance(dict_type.value, HirListType):
            return self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                dict_type.value
            )
        return None
