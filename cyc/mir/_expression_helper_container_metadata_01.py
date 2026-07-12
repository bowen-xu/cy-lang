"""Expression helper 的 container_metadata 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.expr_utils import (
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirRefType,
    HirTupleType,
    HirType,
    MirVar,
)

class _ExpressionHelperContainerMetadata01:
    """封装 container_metadata 相关的 MIR helper。"""

    def _apply_list_element_callable_metadata(
        self,
        target: MirVar,
        elem_type: HirType | None,
        *,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_ref_inner_callable_abi: str | None = None,
        callable_storage_abi=None,
    ) -> None:
        elem_type = self._canonical_type(elem_type)
        if callable_storage_abi is not None:
            target.callable_storage_abi = callable_storage_abi
        if elem_callable_abi is not None:
            target.callable_abi = elem_callable_abi
        target_storage_abi = getattr(target, "callable_storage_abi", None)
        if (
            isinstance(elem_type, (HirRefType, HirCrefType))
            and target_storage_abi is not None
            and getattr(target_storage_abi, "kind", None) == "ref"
        ):
            inner_storage_abi = self._ref_inner_callable_storage_abi(None, target_storage_abi)
            if inner_storage_abi is not None:
                target.ref_inner_callable_storage_abi = inner_storage_abi
        if (
            isinstance(elem_type, (HirRefType, HirCrefType))
            and isinstance(self._canonical_type(elem_type.inner), HirFuncType)
            and elem_ref_inner_callable_abi is not None
        ):
            target.ref_inner_callable_abi = elem_ref_inner_callable_abi
        if isinstance(elem_type, HirListType):
            inner = self._canonical_type(elem_type.inner)
            if isinstance(inner, HirFuncType):
                target.list_elem_callable_abi = elem_list_elem_callable_abi
            elif isinstance(inner, HirListType):
                target.list_elem_list_elem_callable_abi = elem_list_elem_callable_abi
            elif isinstance(inner, HirDictType):
                target.list_elem_dict_value_callable_abi = (
                    elem_dict_value_callable_abi
                    or self._dict_value_callable_abi_for_clean_signature(inner)
                )
                target.list_elem_dict_value_list_elem_callable_abi = (
                    elem_dict_value_list_elem_callable_abi
                    or self._dict_value_list_elem_callable_abi_for_clean_signature(inner)
                )
                target.list_elem_dict_value_tuple_elem_callable_abis = (
                    elem_dict_value_tuple_elem_callable_abis
                    or self._dict_value_tuple_callable_abis_for_clean_signature(inner)
                )
                target.list_elem_dict_value_tuple_elem_list_elem_callable_abis = (
                    elem_dict_value_tuple_elem_list_elem_callable_abis
                    or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(inner)
                )
                target.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                    elem_dict_value_tuple_elem_tuple_elem_callable_abis
                    or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(inner)
                )
                target.list_elem_dict_value_tuple_elem_dict_value_callable_abis = (
                    elem_dict_value_tuple_elem_dict_value_callable_abis
                    or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(inner)
                )
            target.list_elem_tuple_elem_callable_abis = elem_tuple_elem_callable_abis
            target.list_elem_tuple_elem_list_elem_callable_abis = elem_tuple_elem_list_elem_callable_abis
            target.list_elem_tuple_elem_tuple_elem_callable_abis = elem_tuple_elem_tuple_elem_callable_abis
            target.list_elem_tuple_elem_dict_value_callable_abis = elem_tuple_elem_dict_value_callable_abis
        elif isinstance(elem_type, HirDictType):
            target.dict_value_callable_abi = (
                elem_dict_value_callable_abi
                or self._dict_value_callable_abi_for_clean_signature(elem_type)
            )
            target.dict_value_list_elem_callable_abi = (
                elem_dict_value_list_elem_callable_abi
                or self._dict_value_list_elem_callable_abi_for_clean_signature(elem_type)
            )
            target.dict_value_tuple_elem_callable_abis = (
                elem_dict_value_tuple_elem_callable_abis
                or self._dict_value_tuple_callable_abis_for_clean_signature(elem_type)
            )
            target.dict_value_tuple_elem_list_elem_callable_abis = (
                elem_dict_value_tuple_elem_list_elem_callable_abis
                or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(elem_type)
            )
            target.dict_value_tuple_elem_tuple_elem_callable_abis = (
                elem_dict_value_tuple_elem_tuple_elem_callable_abis
                or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(elem_type)
            )
            target.dict_value_tuple_elem_dict_value_callable_abis = (
                elem_dict_value_tuple_elem_dict_value_callable_abis
                or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(elem_type)
            )
        elif isinstance(elem_type, HirTupleType):
            target.tuple_elem_callable_abis = elem_tuple_elem_callable_abis
            target.tuple_elem_list_elem_callable_abis = elem_tuple_elem_list_elem_callable_abis
            target.tuple_elem_tuple_elem_callable_abis = elem_tuple_elem_tuple_elem_callable_abis
            target.tuple_elem_dict_value_callable_abis = elem_tuple_elem_dict_value_callable_abis

    def _apply_dict_value_callable_metadata(
        self,
        target: MirVar,
        value_type: HirType | None,
        *,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        value_ref_inner_callable_abi: str | None = None,
        callable_storage_abi=None,
    ) -> None:
        value_type = self._canonical_type(value_type)
        if callable_storage_abi is not None:
            target.callable_storage_abi = callable_storage_abi
        target_storage_abi = getattr(target, "callable_storage_abi", None)
        if (
            isinstance(value_type, (HirRefType, HirCrefType))
            and target_storage_abi is not None
            and getattr(target_storage_abi, "kind", None) == "ref"
        ):
            inner_storage_abi = self._ref_inner_callable_storage_abi(None, target_storage_abi)
            if inner_storage_abi is not None:
                target.ref_inner_callable_storage_abi = inner_storage_abi
        if isinstance(value_type, HirFuncType) and value_callable_abi is not None:
            target.callable_abi = value_callable_abi
        if (
            isinstance(value_type, (HirRefType, HirCrefType))
            and isinstance(self._canonical_type(value_type.inner), HirFuncType)
            and value_ref_inner_callable_abi is not None
        ):
            target.ref_inner_callable_abi = value_ref_inner_callable_abi
        if isinstance(value_type, HirListType):
            self._apply_list_element_callable_metadata(
                target,
                value_type,
                elem_list_elem_callable_abi=(
                    value_list_elem_callable_abi
                    or self._list_elem_list_elem_callable_abi_for_clean_signature(value_type)
                ),
                elem_tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                elem_tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
            )
        elif isinstance(value_type, HirDictType):
            target.dict_value_callable_abi = (
                value_callable_abi
                or self._dict_value_callable_abi_for_clean_signature(value_type)
            )
            target.dict_value_list_elem_callable_abi = (
                value_list_elem_callable_abi
                or self._dict_value_list_elem_callable_abi_for_clean_signature(value_type)
            )
            target.dict_value_tuple_elem_callable_abis = (
                value_tuple_elem_callable_abis
                or self._dict_value_tuple_callable_abis_for_clean_signature(value_type)
            )
            target.dict_value_tuple_elem_list_elem_callable_abis = (
                value_tuple_elem_list_elem_callable_abis
                or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(value_type)
            )
            target.dict_value_tuple_elem_tuple_elem_callable_abis = (
                value_tuple_elem_tuple_elem_callable_abis
                or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(value_type)
            )
            target.dict_value_tuple_elem_dict_value_callable_abis = (
                value_tuple_elem_dict_value_callable_abis
                or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(value_type)
            )
        elif isinstance(value_type, HirTupleType):
            target.tuple_elem_callable_abis = value_tuple_elem_callable_abis
            target.tuple_elem_list_elem_callable_abis = value_tuple_elem_list_elem_callable_abis
            target.tuple_elem_tuple_elem_callable_abis = value_tuple_elem_tuple_elem_callable_abis
            target.tuple_elem_dict_value_callable_abis = value_tuple_elem_dict_value_callable_abis

    def _apply_dict_container_callable_metadata(
        self,
        target: MirVar,
        dict_type: HirType | None,
    ) -> None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return
        value_type = self._canonical_type(dict_type.value)
        if isinstance(value_type, HirFuncType):
            target.dict_value_callable_abi = self._dict_value_callable_abi_for_clean_signature(dict_type)
        elif isinstance(value_type, (HirListType, HirDictType)):
            target.dict_value_list_elem_callable_abi = (
                self._dict_value_list_elem_callable_abi_for_clean_signature(dict_type)
            )
        elif isinstance(value_type, HirTupleType):
            target.dict_value_tuple_elem_callable_abis = (
                self._dict_value_tuple_callable_abis_for_clean_signature(dict_type)
            )
            target.dict_value_tuple_elem_list_elem_callable_abis = (
                self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(dict_type)
            )
            target.dict_value_tuple_elem_tuple_elem_callable_abis = (
                self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(dict_type)
            )
            target.dict_value_tuple_elem_dict_value_callable_abis = (
                self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(dict_type)
            )

    def _list_value_matches_elem_list_callable_abi(
        self,
        value: MirVar,
        value_type: HirType | None,
    ) -> bool:
        value_type = self._canonical_type(value_type)
        if not isinstance(value_type, HirListType):
            return False
        inner = self._canonical_type(value_type.inner)
        if isinstance(inner, HirFuncType):
            return getattr(value, "list_elem_callable_abi", None) == "clean"
        if isinstance(inner, HirListType):
            return getattr(value, "list_elem_list_elem_callable_abi", None) == "clean"
        if isinstance(inner, HirDictType):
            return (
                getattr(value, "list_elem_dict_value_callable_abi", None) == "clean"
                or getattr(value, "list_elem_dict_value_list_elem_callable_abi", None) == "clean"
                or getattr(value, "list_elem_dict_value_tuple_elem_callable_abis", None) is not None
                or getattr(value, "list_elem_dict_value_tuple_elem_list_elem_callable_abis", None) is not None
                or getattr(value, "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis", None) is not None
                or getattr(value, "list_elem_dict_value_tuple_elem_dict_value_callable_abis", None) is not None
            )
        return False

    def _value_matches_dict_value_list_callable_abi(
        self,
        value: MirVar,
        value_type: HirType | None,
    ) -> bool:
        value_type = self._canonical_type(value_type)
        if isinstance(value_type, HirListType):
            return self._list_value_matches_elem_list_callable_abi(value, value_type)
        if isinstance(value_type, HirDictType):
            return getattr(value, "dict_value_list_elem_callable_abi", None) == "clean"
        return False

    def _dict_value_tuple_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = self._tuple_type_callable_abis_for_clean_signature(dict_type.value)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        value_list = self._canonical_type(dict_type.value)
        if isinstance(value_list, HirListType):
            return self._list_elem_tuple_callable_abis_for_clean_signature(value_list)
        return None

    def _dict_value_tuple_list_elem_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        dict_type = self._canonical_type(dict_type)
        if not isinstance(dict_type, HirDictType):
            return None
        direct_tuple_abis = self._tuple_type_list_elem_callable_abis_for_clean_signature(dict_type.value)
        if direct_tuple_abis is not None:
            return direct_tuple_abis
        value_list = self._canonical_type(dict_type.value)
        if isinstance(value_list, HirListType):
            return self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(value_list)
        return None
