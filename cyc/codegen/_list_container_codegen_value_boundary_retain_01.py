"""List container codegen 的 value_boundary_retain 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.container_list import (
    CallableStorageAbi,
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    array_element_callable_storage_abi,
    dict_value_callable_storage_abi,
    is_variant_family_type,
    list_element_callable_storage_abi,
    with_projected_callable_storage_fields,
)

class _ListContainerCodegenValueBoundaryRetain01:
    """封装 value_boundary_retain 相关的 list/array LLVM 生成。"""

    def _retain_value_for_container_boundary(
        self,
        value,
        hir_type,
        source_var=None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
        dict_value_list_elem_callable_abi: str | None = None,
        dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ):
        callable_storage_abi = callable_storage_abi or getattr(source_var, "callable_storage_abi", None)
        projected = with_projected_callable_storage_fields(
            {"callable_storage_abi": callable_storage_abi}
        ) if callable_storage_abi is not None else {}
        if isinstance(hir_type, HirFuncType):
            clean = clean_callable or self._callable_metadata_uses_clean_abi(
                callable_abi=projected.get("callable_abi"),
                callable_storage_abi=callable_storage_abi,
            )
            if not clean:
                self._reject_legacy_callable_value_generation("list callable element retain")
            if (
                source_var is not None
                and source_var.consume_callable_environment_ownership()
            ):
                return value
            return self._emit_callable_copy_value(
                value,
                hir_type,
                clean=True,
            )
        if isinstance(hir_type, HirListType):
            nested_elem_callable_abi = None
            nested_elem_list_elem_callable_abi = None
            if isinstance(hir_type.inner, HirFuncType):
                nested_elem_callable_abi = projected.get("elem_callable_abi") or list_elem_callable_abi
            elif isinstance(hir_type.inner, HirListType):
                nested_elem_list_elem_callable_abi = (
                    projected.get("elem_list_elem_callable_abi")
                    or list_elem_callable_abi
                )
            nested_elem_dict_value_callable_abi = None
            nested_elem_dict_value_list_elem_callable_abi = None
            nested_elem_dict_value_tuple_elem_callable_abis = None
            nested_elem_dict_value_tuple_elem_list_elem_callable_abis = None
            nested_elem_dict_value_tuple_elem_tuple_elem_callable_abis = None
            nested_elem_dict_value_tuple_elem_dict_value_callable_abis = None
            if isinstance(hir_type.inner, HirDictType):
                dict_value_type = hir_type.inner.value
                nested_elem_dict_value_callable_abi = (
                    projected.get("elem_dict_value_callable_abi")
                    or dict_value_callable_abi
                    or (list_elem_callable_abi if isinstance(dict_value_type, HirFuncType) else None)
                )
                nested_elem_dict_value_list_elem_callable_abi = (
                    projected.get("elem_dict_value_list_elem_callable_abi")
                    or dict_value_list_elem_callable_abi
                    or (list_elem_callable_abi if isinstance(dict_value_type, (HirListType, HirDictType)) else None)
                )
                nested_elem_dict_value_tuple_elem_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_callable_abis
                )
                nested_elem_dict_value_tuple_elem_list_elem_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
                    or dict_value_tuple_elem_list_elem_callable_abis
                )
                nested_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_tuple_elem_callable_abis
                )
                nested_elem_dict_value_tuple_elem_dict_value_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
                    or dict_value_tuple_elem_dict_value_callable_abis
                )
            return self._retain_list_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=list_element_callable_storage_abi(callable_storage_abi),
                elem_callable_abi=nested_elem_callable_abi,
                elem_list_elem_callable_abi=nested_elem_list_elem_callable_abi,
                elem_tuple_elem_callable_abis=projected.get("elem_tuple_elem_callable_abis") or tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=(
                    projected.get("elem_tuple_elem_list_elem_callable_abis")
                    or tuple_elem_list_elem_callable_abis
                ),
                elem_tuple_elem_tuple_elem_callable_abis=(
                    projected.get("elem_tuple_elem_tuple_elem_callable_abis")
                    or tuple_elem_tuple_elem_callable_abis
                ),
                elem_tuple_elem_dict_value_callable_abis=(
                    projected.get("elem_tuple_elem_dict_value_callable_abis")
                    or tuple_elem_dict_value_callable_abis
                ),
                elem_dict_value_callable_abi=nested_elem_dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=nested_elem_dict_value_list_elem_callable_abi,
                elem_dict_value_tuple_elem_callable_abis=nested_elem_dict_value_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=nested_elem_dict_value_tuple_elem_list_elem_callable_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=nested_elem_dict_value_tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=nested_elem_dict_value_tuple_elem_dict_value_callable_abis,
            )
        if isinstance(hir_type, HirDictType):
            value_type = hir_type.value
            return self._retain_dict_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=dict_value_callable_storage_abi(callable_storage_abi),
                value_callable_abi=(
                    projected.get("value_callable_abi")
                    or dict_value_callable_abi
                    or (list_elem_callable_abi if isinstance(value_type, HirFuncType) else None)
                    or getattr(source_var, "dict_value_callable_abi", None)
                ),
                value_list_elem_callable_abi=(
                    projected.get("value_list_elem_callable_abi")
                    or dict_value_list_elem_callable_abi
                    or (list_elem_callable_abi if isinstance(value_type, (HirListType, HirDictType)) else None)
                    or getattr(source_var, "dict_value_list_elem_callable_abi", None)
                ),
                value_tuple_elem_callable_abis=(
                    projected.get("value_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_callable_abis
                    or tuple_elem_callable_abis
                ),
                value_tuple_elem_list_elem_callable_abis=(
                    projected.get("value_tuple_elem_list_elem_callable_abis")
                    or dict_value_tuple_elem_list_elem_callable_abis
                    or tuple_elem_list_elem_callable_abis
                ),
                value_tuple_elem_tuple_elem_callable_abis=(
                    projected.get("value_tuple_elem_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_tuple_elem_callable_abis
                    or tuple_elem_tuple_elem_callable_abis
                ),
                value_tuple_elem_dict_value_callable_abis=(
                    projected.get("value_tuple_elem_dict_value_callable_abis")
                    or dict_value_tuple_elem_dict_value_callable_abis
                    or tuple_elem_dict_value_callable_abis
                ),
            )
        if isinstance(hir_type, HirSetType):
            return self._retain_set_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None and callable_storage_abi.kind == "set"
                    else None
                ),
            )
        if isinstance(hir_type, HirArrayType):
            return self._retain_array_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None and callable_storage_abi.kind == "array"
                    else None
                ),
            )
        if is_variant_family_type(hir_type):
            return self._retain_variant_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "variant" else None,
            )
        if isinstance(hir_type, HirTupleType) and self._tuple_member_needs_owned_cleanup(hir_type):
            return self._retain_tuple_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                tuple_elem_callable_abis=projected.get("tuple_elem_callable_abis") or tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=(
                    projected.get("tuple_elem_list_elem_callable_abis")
                    or tuple_elem_list_elem_callable_abis
                ),
                tuple_elem_tuple_elem_callable_abis=(
                    projected.get("tuple_elem_tuple_elem_callable_abis")
                    or tuple_elem_tuple_elem_callable_abis
                ),
                tuple_elem_dict_value_callable_abis=(
                    projected.get("tuple_elem_dict_value_callable_abis")
                    or tuple_elem_dict_value_callable_abis
                ),
            )
        return value

    def _retain_array_for_value_boundary(
        self,
        value,
        array_type: HirArrayType,
        source_var=None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        size = getattr(array_type, "size", None)
        if size == "..." or size is None:
            raise TypeError(f"Cannot copy array value without concrete size: {array_type}")
        if hasattr(size, "value"):
            size = size.value
        child_abi = array_element_callable_storage_abi(array_type, callable_storage_abi)
        llvm_array_type = self._llvm_type_for_callable_storage_abi(array_type, callable_storage_abi) if callable_storage_abi is not None else self._llvm_type(array_type)
        if self._is_pointer_type(getattr(value, "type", None)):
            value_pointee = getattr(value.type, "pointee", None)
            if value_pointee is None or value_pointee != llvm_array_type:
                value = self._bitcast(value, self._ptr_to(llvm_array_type), name="array_retain_typed")
            value = self._load(value, name="array_retain_load")
        result = self._null(llvm_array_type)
        for index in range(int(size)):
            element = self._extract_value(value, index, name=f"array_retain_elem_{index}")
            retained = self._retain_value_for_container_boundary(
                element,
                array_type.inner,
                source_var,
                callable_storage_abi=child_abi,
            )
            retained = self._coerce_value_to_type(retained, llvm_array_type.element)
            result = self._insert_value(result, retained, index, name=f"array_retain_value_{index}")
        return result

    def _list_element_needs_value_retain(self, hir_type) -> bool:
        return (
            isinstance(hir_type, HirFuncType)
            or isinstance(hir_type, HirListType)
            or isinstance(hir_type, HirDictType)
            or isinstance(hir_type, HirSetType)
            or (isinstance(hir_type, HirTupleType) and self._tuple_member_needs_owned_cleanup(hir_type))
        )
