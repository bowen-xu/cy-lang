"""List container codegen 的 metadata_and_types 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.container_list import (
    CallableStorageAbi,
    HirArrayType,
    HirType,
    MirOperand,
    bind_list_element_metadata_from_meta,
    bind_list_metadata_from_meta,
    list_element_callable_storage_abi,
    with_projected_callable_storage_fields,
)

class _ListContainerCodegenMetadataAndTypes01:
    """封装 metadata_and_types 相关的 list/array LLVM 生成。"""

    def _emit_array_copy(self, instr) -> None:
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        meta = with_projected_callable_storage_fields(meta)
        source = self._get_operand(instr.lhs)
        array_type = meta.get("type") or getattr(instr.dest, "type", None)
        if not isinstance(array_type, HirArrayType):
            self._bind_mir_var(instr.dest, source)
            return
        copied = self._retain_array_for_value_boundary(
            source,
            array_type,
            instr.lhs.value if instr.lhs and instr.lhs.kind == "var" else None,
            callable_storage_abi=meta.get("callable_storage_abi"),
        )
        self._bind_mir_var(instr.dest, copied)

    def _bind_list_metadata_from_meta(self, var, meta: dict) -> None:
        bind_list_metadata_from_meta(var, meta)

    def _bind_list_element_metadata_from_meta(self, var, meta: dict) -> None:
        bind_list_element_metadata_from_meta(var, meta)

    def _slice_flag_i1(self, value, name: str):
        if isinstance(value, bool):
            return self._const_i1(value)
        flag = self._get_operand(MirOperand(kind="var", value=value))
        if flag.type == self._int1:
            return flag
        return self._icmp_unsigned("!=", flag, self._const(flag.type, 0), name=name)

    def _slice_flag_i64(self, value, name: str):
        flag = self._slice_flag_i1(value, name)
        return self._zext(flag, self._int64, name=f"{name}_i64")

    def _emit_list_append(self, list_ptr, value, elem_type) -> None:
        erased = self._emit_temp_ptr(value, elem_type, "list_append_elem")
        fn = self._get_global("cy_list_append")
        self._call(fn, [list_ptr, erased])

    def _llvm_list_elem_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
    ) -> object:
        return self._llvm_container_storage_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
            clean_callable=clean_callable,
            ref_inner_callable_abi=ref_inner_callable_abi,
            tuple_elem_callable_abis=tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
        )

    def _list_element_type_metadata(self, meta: dict) -> dict[str, object]:
        return {
            "callable_storage_abi": list_element_callable_storage_abi(meta),
            "clean_callable": meta.get("elem_callable_abi") == "clean",
            "ref_inner_callable_abi": meta.get("elem_ref_inner_callable_abi"),
            "tuple_elem_callable_abis": meta.get("elem_tuple_elem_callable_abis"),
            "tuple_elem_tuple_elem_callable_abis": meta.get("elem_tuple_elem_tuple_elem_callable_abis"),
        }

    def _llvm_list_elem_type_from_meta(self, meta: dict):
        return self._llvm_list_elem_type(
            meta.get("elem_type"),
            **self._list_element_type_metadata(meta),
        )
