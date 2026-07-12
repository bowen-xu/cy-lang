"""Variant codegen 的 construction_and_access 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.variant import (
    CallableStorageAbi,
    HirCrefType,
    HirFuncType,
    HirRefType,
    HirTupleType,
    HirUnresolvedType,
    bind_storage_value_metadata_from_meta,
    clean_callable_storage_abi_for_type,
    is_variant_family_type,
    with_projected_callable_storage_fields,
)


class _VariantCodegenConstructionAndAccess:
    """封装 variant value ABI 的 construction_and_access 阶段。"""

    def _emit_variant_new(self, instr) -> None:
            value = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            meta = with_projected_callable_storage_fields(meta)
            variant_type = meta.get("variant_type") or instr.dest.type
            selected_index = int(meta.get("selected_index") or 0)
            value_type = meta.get("value_type")
            selected_member_storage_abi = meta.get("callable_storage_abi")
            if selected_member_storage_abi is None and meta.get("callable_abi") == "clean":
                selected_member_storage_abi = clean_callable_storage_abi_for_type(value_type)
            member_callable_storage_abis = self._variant_member_callable_storage_abis_for_selected_member(
                variant_type,
                selected_index,
                selected_member_storage_abi,
            )

            llvm_variant_type = self._llvm_variant_type(
                variant_type,
                member_callable_storage_abis=member_callable_storage_abis,
            )
            slot = self._alloca(llvm_variant_type, name=instr.dest.name.strip("%") + "_slot")
            tag_ptr = self._gep(
                slot,
                [self._const_i32(0), self._const_i32(0)],
                name="variant_tag_ptr",
            )
            self._store(self._const_i64(selected_index), tag_ptr)

            data_ptr = self._gep(
                slot,
                [self._const_i32(0), self._const_i32(1)],
                name="variant_data_ptr",
            )
            llvm_value_type = self._llvm_variant_member_value_type_from_meta(value_type, meta)
            if not self._is_void_type(llvm_value_type):
                typed_data_ptr = self._bitcast(
                    data_ptr,
                    self._ptr_to(llvm_value_type),
                    name="variant_value_ptr",
                )
                if (
                    isinstance(value_type, HirUnresolvedType)
                    and value_type.name in self._class_types
                    and hasattr(value.type, "pointee")
                ):
                    value_ptr = self._bitcast(value, self._ptr_to(llvm_value_type), name="variant_class_value_ptr")
                    value = self._load(value_ptr, name="variant_value")
                elif (
                    hasattr(value.type, "pointee")
                    and value.type.pointee == llvm_value_type
                ):
                    value = self._load(value, name="variant_value")
                value = self._retain_value_for_container_boundary(
                    value,
                    value_type,
                    instr.lhs.value if instr.lhs and instr.lhs.kind == "var" else None,
                    callable_storage_abi=selected_member_storage_abi,
                    clean_callable=meta.get("callable_abi") == "clean",
                    tuple_elem_callable_abis=meta.get("tuple_elem_callable_abis"),
                    tuple_elem_tuple_elem_callable_abis=meta.get("tuple_elem_tuple_elem_callable_abis"),
                )
                value = self._coerce_value_to_type(value, typed_data_ptr.type.pointee)
                self._store(value, typed_data_ptr)
            self._bind_mir_var(instr.dest, self._load(slot, name=instr.dest.name.strip("%")))
            if member_callable_storage_abis is not None:
                instr.dest.callable_storage_abi = CallableStorageAbi.variant(member_callable_storage_abis)
            instr.dest._variant_owned = (
                self._variant_member_type_needs_cleanup(variant_type)
                and not self._variant_contains_runtime_callable_storage(variant_type)
            )

    def _llvm_variant_member_value_type(
            self,
            value_type,
            *,
            callable_storage_abi: CallableStorageAbi | None = None,
            callable_abi: str | None = None,
            tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
            tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        ):
            if isinstance(value_type, HirFuncType) and self._callable_metadata_uses_clean_abi(
                callable_abi=callable_abi,
                callable_storage_abi=callable_storage_abi,
            ):
                return self._llvm_clean_callable_type(value_type)
            if isinstance(value_type, HirTupleType) and (
                callable_storage_abi is not None
                or tuple_elem_callable_abis is not None
                or tuple_elem_tuple_elem_callable_abis is not None
            ):
                return self._llvm_tuple_type_for_abi(
                    value_type,
                    callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                    elem_callable_abis=tuple_elem_callable_abis,
                    elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                )
            if is_variant_family_type(value_type) and callable_storage_abi is not None:
                return self._llvm_variant_type(
                    value_type,
                    callable_storage_abi=callable_storage_abi if callable_storage_abi.kind == "variant" else None,
                )
            if isinstance(value_type, (HirRefType, HirCrefType)) and callable_storage_abi is not None:
                return self._llvm_type_for_callable_storage_abi(value_type, callable_storage_abi)
            return self._llvm_type(value_type)

    def _variant_member_value_type_metadata(self, meta: dict) -> dict[str, object]:
            return {
                "callable_storage_abi": meta.get("callable_storage_abi"),
                "callable_abi": meta.get("callable_abi"),
                "tuple_elem_callable_abis": meta.get("tuple_elem_callable_abis"),
                "tuple_elem_tuple_elem_callable_abis": meta.get("tuple_elem_tuple_elem_callable_abis"),
            }

    def _llvm_variant_member_value_type_from_meta(self, value_type, meta: dict):
            return self._llvm_variant_member_value_type(
                value_type,
                **self._variant_member_value_type_metadata(meta),
            )

    def _llvm_variant_member_value_type_from_storage_abi(
            self,
            value_type,
            callable_storage_abi: CallableStorageAbi | None,
        ):
            return self._llvm_variant_member_value_type_from_meta(
                value_type,
                {"callable_storage_abi": callable_storage_abi},
            )

    def _emit_variant_tag(self, instr) -> None:
            variant_value = self._get_operand(instr.lhs)
            self._bind_mir_var(instr.dest, self._extract_value(
                variant_value,
                0,
                name=instr.dest.name.strip("%"),
            ))

    def _emit_variant_type_id(self, instr) -> None:
            variant_value = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            type_ids = [int(value) for value in meta.get("type_ids", [])]
            tag = self._extract_value(
                variant_value,
                0,
                name=instr.dest.name.strip("%") + "_tag",
            )
            result = self._const_i64(type_ids[0] if type_ids else 0)
            for index, type_id in enumerate(type_ids[1:], start=1):
                is_index = self._icmp_signed(
                    "==",
                    tag,
                    self._const_i64(index),
                    name=f"{instr.dest.name.strip('%')}_is_{index}",
                )
                result = self._select(
                    is_index,
                    self._const_i64(type_id),
                    result,
                    name=f"{instr.dest.name.strip('%')}_sel_{index}",
                )
            self._bind_mir_var(instr.dest, result)

    def _emit_variant_hasattr(self, instr) -> None:
            variant_value = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            member_results = [int(value) for value in meta.get("member_results", [])]
            tag = self._extract_value(
                variant_value,
                0,
                name=instr.dest.name.strip("%") + "_tag",
            )
            result = self._const_i1(bool(member_results[0]) if member_results else False)
            for index, has_member in enumerate(member_results[1:], start=1):
                is_index = self._icmp_signed(
                    "==",
                    tag,
                    self._const_i64(index),
                    name=f"{instr.dest.name.strip('%')}_is_{index}",
                )
                result = self._select(
                    is_index,
                    self._const_i1(bool(has_member)),
                    result,
                    name=f"{instr.dest.name.strip('%')}_sel_{index}",
                )
            self._bind_mir_var(instr.dest, result)

    def _emit_variant_unwrap(self, instr) -> None:
            variant_value = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            meta = with_projected_callable_storage_fields(meta)
            member_type = meta.get("member_type") or instr.dest.type
            llvm_member_type = self._llvm_variant_member_value_type_from_meta(member_type, meta)
            data = self._extract_value(
                variant_value,
                1,
                name=instr.dest.name.strip("%") + "_data",
            )
            data_slot = self._alloca(data.type, name=instr.dest.name.strip("%") + "_data_slot")
            self._store(data, data_slot)
            typed_data_ptr = self._bitcast(
                data_slot,
                self._ptr_to(llvm_member_type),
                name=instr.dest.name.strip("%") + "_ptr",
            )
            value = self._load(typed_data_ptr, name=instr.dest.name.strip("%"))
            self._bind_mir_var(instr.dest, value)
            bind_storage_value_metadata_from_meta(instr.dest, member_type, meta)
