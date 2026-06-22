"""LLVM lowering helpers for Cy variant values."""

import llvmlite.ir as ll

from cyc.codegen.callable_storage_meta import bind_tuple_metadata_from_meta
from cyc.codegen.callable_storage_meta import bind_storage_value_metadata_from_meta
from cyc.codegen.callable_storage_meta import tuple_child_callable_storage_metadata
from cyc.codegen.callable_storage_meta import variant_member_callable_storage_abi
from cyc.codegen.callable_storage_meta import variant_member_callable_storage_abis
from cyc.codegen.callable_storage_meta import with_projected_callable_storage_fields
from cyc.hir.nodes import HirArrayType, HirCrefType, HirDictType, HirFuncType, HirListType, HirRefType, HirSetType, HirTupleType, HirUnresolvedType
from cyc.hir.type_normalization import is_variant_family_type
from cyc.hir.type_normalization import normalize_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi, clean_callable_storage_abi_for_type


class VariantCodegenMixin:
    """Codegen helpers for the value ABI of ``variant[...]``.

    The current ABI is a plain value struct:
    ``{ i64 tag, [max_member_size x i8] data }``.
    """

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
        slot = self._builder.alloca(llvm_variant_type, name=instr.dest.name.strip("%") + "_slot")
        tag_ptr = self._builder.gep(
            slot,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 0)],
            name="variant_tag_ptr",
        )
        self._builder.store(ll.Constant(self._int64, selected_index), tag_ptr)

        data_ptr = self._builder.gep(
            slot,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 1)],
            name="variant_data_ptr",
        )
        llvm_value_type = self._llvm_variant_member_value_type_from_meta(value_type, meta)
        if not isinstance(llvm_value_type, ll.VoidType):
            typed_data_ptr = self._builder.bitcast(
                data_ptr,
                ll.PointerType(llvm_value_type),
                name="variant_value_ptr",
            )
            if hasattr(value.type, "pointee") and str(value.type.pointee) == str(llvm_value_type):
                value = self._builder.load(value, name="variant_value")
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
            self._builder.store(value, typed_data_ptr)
        self._bind_mir_var(instr.dest, self._builder.load(slot, name=instr.dest.name.strip("%")))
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
    ) -> ll.Type:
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

    def _llvm_variant_member_value_type_from_meta(self, value_type, meta: dict) -> ll.Type:
        return self._llvm_variant_member_value_type(
            value_type,
            **self._variant_member_value_type_metadata(meta),
        )

    def _llvm_variant_member_value_type_from_storage_abi(
        self,
        value_type,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> ll.Type:
        return self._llvm_variant_member_value_type_from_meta(
            value_type,
            {"callable_storage_abi": callable_storage_abi},
        )

    def _emit_variant_tag(self, instr) -> None:
        variant_value = self._get_operand(instr.lhs)
        self._bind_mir_var(instr.dest, self._builder.extract_value(
            variant_value,
            0,
            name=instr.dest.name.strip("%"),
        ))

    def _emit_variant_type_id(self, instr) -> None:
        variant_value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        type_ids = [int(value) for value in meta.get("type_ids", [])]
        tag = self._builder.extract_value(
            variant_value,
            0,
            name=instr.dest.name.strip("%") + "_tag",
        )
        result = ll.Constant(self._int64, type_ids[0] if type_ids else 0)
        for index, type_id in enumerate(type_ids[1:], start=1):
            is_index = self._builder.icmp_signed(
                "==",
                tag,
                ll.Constant(self._int64, index),
                name=f"{instr.dest.name.strip('%')}_is_{index}",
            )
            result = self._builder.select(
                is_index,
                ll.Constant(self._int64, type_id),
                result,
                name=f"{instr.dest.name.strip('%')}_sel_{index}",
            )
        self._bind_mir_var(instr.dest, result)

    def _emit_variant_hasattr(self, instr) -> None:
        variant_value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        member_results = [int(value) for value in meta.get("member_results", [])]
        tag = self._builder.extract_value(
            variant_value,
            0,
            name=instr.dest.name.strip("%") + "_tag",
        )
        result = ll.Constant(self._int1, bool(member_results[0]) if member_results else False)
        for index, has_member in enumerate(member_results[1:], start=1):
            is_index = self._builder.icmp_signed(
                "==",
                tag,
                ll.Constant(self._int64, index),
                name=f"{instr.dest.name.strip('%')}_is_{index}",
            )
            result = self._builder.select(
                is_index,
                ll.Constant(self._int1, bool(has_member)),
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
        data = self._builder.extract_value(
            variant_value,
            1,
            name=instr.dest.name.strip("%") + "_data",
        )
        data_slot = self._builder.alloca(data.type, name=instr.dest.name.strip("%") + "_data_slot")
        self._builder.store(data, data_slot)
        typed_data_ptr = self._builder.bitcast(
            data_slot,
            ll.PointerType(llvm_member_type),
            name=instr.dest.name.strip("%") + "_ptr",
        )
        value = self._builder.load(typed_data_ptr, name=instr.dest.name.strip("%"))
        self._bind_mir_var(instr.dest, value)
        bind_storage_value_metadata_from_meta(instr.dest, member_type, meta)

    def _emit_variant_member_addr(self, instr) -> None:
        variant_ptr = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        meta = with_projected_callable_storage_fields(meta)
        member_type = meta.get("member_type") or instr.dest.type
        llvm_member_type = self._llvm_variant_member_value_type_from_meta(member_type, meta)
        if not hasattr(variant_ptr.type, "pointee"):
            variant_type = meta.get("variant_type")
            member_callable_storage_abis = self._variant_member_callable_storage_abis_for_selected_member(
                variant_type,
                int(meta.get("member_index") or 0),
                meta.get("callable_storage_abi"),
            )
            slot_type = (
                self._llvm_variant_type(
                    variant_type,
                    member_callable_storage_abis=member_callable_storage_abis,
                )
                if variant_type is not None
                else self._llvm_type(variant_type)
            )
            slot = self._builder.alloca(slot_type, name="variant_member_addr_slot")
            self._builder.store(variant_ptr, slot)
            variant_ptr = slot
        data_ptr = self._builder.gep(
            variant_ptr,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 1)],
            name="variant_member_addr_data_ptr",
        )
        typed_data_ptr = self._builder.bitcast(
            data_ptr,
            ll.PointerType(llvm_member_type),
            name="variant_member_addr",
        )
        self._bind_mir_var(instr.dest, typed_data_ptr)
        bind_storage_value_metadata_from_meta(instr.dest, member_type, meta)

    def _emit_variant_destroy(self, instr) -> None:
        variant_ptr = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        variant_type = meta.get("variant_type")
        member_callable_storage_abis = meta.get("member_callable_storage_abis")
        if member_callable_storage_abis is None:
            member_callable_storage_abis = self._variant_member_callable_storage_abis(
                variant_type,
                callable_storage_abi=meta.get("callable_storage_abi"),
            )
        if not hasattr(variant_ptr.type, "pointee"):
            slot = self._builder.alloca(
                self._llvm_variant_type(
                    variant_type,
                    member_callable_storage_abis=member_callable_storage_abis,
                ),
                name="variant_destroy_slot",
            )
            self._builder.store(variant_ptr, slot)
            variant_ptr = slot
        self._emit_variant_destroy_for_ptr(
            variant_ptr,
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )

    def _emit_variant_copy(self, instr) -> None:
        variant_value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        meta = with_projected_callable_storage_fields(meta)
        variant_type = meta.get("variant_type") or meta.get("type") or instr.dest.type
        member_callable_storage_abis = meta.get("member_callable_storage_abis")
        if member_callable_storage_abis is None:
            member_callable_storage_abis = self._variant_member_callable_storage_abis(
                variant_type,
                callable_storage_abi=meta.get("callable_storage_abi"),
            )
        copied = self._emit_variant_copy_value(
            variant_value,
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        self._bind_mir_var(instr.dest, copied)
        if meta.get("callable_storage_abi") is not None:
            instr.dest.callable_storage_abi = meta.get("callable_storage_abi")
        elif member_callable_storage_abis is not None:
            instr.dest.callable_storage_abi = CallableStorageAbi.variant(member_callable_storage_abis)

    def _retain_variant_for_value_boundary(
        self,
        variant_value,
        variant_type,
        source_var=None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
        if hasattr(variant_value.type, "pointee"):
            variant_value = self._builder.load(variant_value, name="variant_value")
        if bool(getattr(source_var, "_variant_owned", False)):
            source_var._variant_moved = True
            return variant_value
        member_callable_storage_abis = self._variant_member_callable_storage_abis(
            variant_type,
            callable_storage_abi=callable_storage_abi,
        )
        if self._variant_contains_runtime_callable_storage(variant_type) and member_callable_storage_abis is None:
            return variant_value
        if not self._variant_member_type_needs_cleanup(variant_type):
            return variant_value
        return self._emit_variant_copy_value(
            variant_value,
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )

    def _variant_member_callable_storage_abis(
        self,
        variant_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> tuple[CallableStorageAbi | None, ...] | None:
        if not is_variant_family_type(variant_type):
            return None
        variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_abis = variant_member_callable_storage_abis(callable_storage_abi)
        if member_abis is None:
            member_abis = tuple(clean_callable_storage_abi_for_type(member) for member in variant_type.members)
        return member_abis if any(member_abi is not None for member_abi in member_abis) else None

    def _variant_member_callable_storage_abis_for_selected_member(
        self,
        variant_type,
        selected_index: int,
        member_storage_abi: CallableStorageAbi | None,
    ) -> tuple[CallableStorageAbi | None, ...] | None:
        if variant_type is None or member_storage_abi is None:
            return None
        members = tuple(getattr(variant_type, "members", ()) or ())
        member_abis: list[CallableStorageAbi | None] = [None] * len(members)
        if selected_index < len(member_abis):
            member_abis[selected_index] = member_storage_abi
        normalized = self._normalize_variant_member_callable_storage_abis(
            members,
            tuple(member_abis),
        )
        return normalized

    def _variant_contains_runtime_callable_storage(self, variant_type) -> bool:
        if isinstance(variant_type, HirFuncType):
            return True
        if isinstance(variant_type, (HirListType, HirSetType)):
            return self._variant_contains_runtime_callable_storage(variant_type.inner)
        if isinstance(variant_type, HirDictType):
            return (
                self._variant_contains_runtime_callable_storage(variant_type.key)
                or self._variant_contains_runtime_callable_storage(variant_type.value)
            )
        if isinstance(variant_type, HirTupleType):
            return any(self._variant_contains_runtime_callable_storage(element) for element in variant_type.elements)
        if is_variant_family_type(variant_type):
            variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
            return any(self._variant_contains_runtime_callable_storage(member) for member in variant_type.members)
        return False

    def _emit_variant_copy_value(
        self,
        variant_value,
        variant_type,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None = None,
    ):
        original_members = tuple(getattr(variant_type, "members", ()) or ())
        variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_callable_storage_abis = self._normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )
        cleanup_members = [
            (index, member)
            for index, member in enumerate(variant_type.members)
            if self._variant_member_type_needs_cleanup(member)
        ]
        if not cleanup_members:
            return variant_value

        llvm_variant_type = self._llvm_variant_type(
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        slot = self._builder.alloca(llvm_variant_type, name="variant_copy_slot")
        self._builder.store(variant_value, slot)
        tag = self._builder.extract_value(variant_value, 0, name="variant_copy_tag")
        end_block = self._builder.block.function.append_basic_block("variant_copy_done")
        current_block = self._builder.block

        for member_index, member_type in cleanup_members:
            copy_block = self._builder.block.function.append_basic_block(f"variant_copy_member_{member_index}")
            next_block = self._builder.block.function.append_basic_block(f"variant_copy_next_{member_index}")
            self._builder.position_at_end(current_block)
            is_member = self._builder.icmp_signed(
                "==",
                tag,
                ll.Constant(self._int64, member_index),
                name="variant_copy_is_member",
            )
            self._builder.cbranch(is_member, copy_block, next_block)

            self._builder.position_at_end(copy_block)
            data_ptr = self._builder.gep(
                slot,
                [ll.Constant(self._int32, 0), ll.Constant(self._int32, 1)],
                name="variant_copy_data_ptr",
            )
            member_storage_abi = variant_member_callable_storage_abi(member_callable_storage_abis, member_index)
            if self._variant_contains_runtime_callable_storage(member_type) and member_storage_abi is None:
                if not self._builder.block.is_terminated:
                    self._builder.branch(end_block)
                current_block = next_block
                continue
            llvm_member_type = self._llvm_variant_member_value_type_from_storage_abi(
                member_type,
                member_storage_abi,
            )
            typed_data_ptr = self._builder.bitcast(
                data_ptr,
                ll.PointerType(llvm_member_type),
                name="variant_copy_member_ptr",
            )
            member_value = self._builder.load(typed_data_ptr, name="variant_copy_member_value")
            copied = self._retain_value_for_container_boundary(
                member_value,
                member_type,
                callable_storage_abi=member_storage_abi,
            )
            copied = self._coerce_value_to_type(copied, llvm_member_type)
            self._builder.store(copied, typed_data_ptr)
            if not self._builder.block.is_terminated:
                self._builder.branch(end_block)
            current_block = next_block

        self._builder.position_at_end(current_block)
        if not self._builder.block.is_terminated:
            self._builder.branch(end_block)
        self._builder.position_at_end(end_block)
        return self._builder.load(slot, name="variant_copy_value")

    def _emit_tuple_copy(self, instr) -> None:
        tuple_value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        meta = with_projected_callable_storage_fields(meta)
        tuple_type = meta.get("type") or getattr(instr.dest, "type", None)
        if hasattr(tuple_value.type, "pointee"):
            tuple_value = self._builder.load(tuple_value, name="tuple_copy_value")
        if isinstance(tuple_type, HirTupleType):
            tuple_value = self._emit_tuple_copy_value(
                tuple_value,
                tuple_type,
                callable_storage_abi=meta.get("callable_storage_abi"),
                tuple_elem_callable_abis=meta.get("tuple_elem_callable_abis"),
                tuple_elem_list_elem_callable_abis=meta.get("tuple_elem_list_elem_callable_abis"),
                tuple_elem_tuple_elem_callable_abis=meta.get("tuple_elem_tuple_elem_callable_abis"),
                tuple_elem_dict_value_callable_abis=meta.get("tuple_elem_dict_value_callable_abis"),
            )
        self._bind_mir_var(instr.dest, tuple_value)
        instr.dest._tuple_env_owned = isinstance(tuple_type, HirTupleType)
        bind_tuple_metadata_from_meta(instr.dest, meta)

    def _emit_tuple_destroy(self, instr) -> None:
        tuple_ptr = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        meta = with_projected_callable_storage_fields(meta)
        tuple_type = meta.get("tuple_type")
        if not isinstance(tuple_type, HirTupleType):
            return
        if not hasattr(tuple_ptr.type, "pointee"):
            slot = self._builder.alloca(
                self._llvm_tuple_type_for_abi(
                    tuple_type,
                    callable_storage_abi=meta.get("callable_storage_abi"),
                    elem_callable_abis=meta.get("tuple_elem_callable_abis"),
                    elem_tuple_elem_callable_abis=meta.get("tuple_elem_tuple_elem_callable_abis"),
                ),
                name="tuple_destroy_slot",
            )
            self._builder.store(tuple_ptr, slot)
            tuple_ptr = slot
        self._emit_tuple_destroy_for_ptr(
            tuple_ptr,
            tuple_type,
            callable_storage_abi=meta.get("callable_storage_abi"),
            tuple_elem_callable_abis=meta.get("tuple_elem_callable_abis"),
            tuple_elem_list_elem_callable_abis=meta.get("tuple_elem_list_elem_callable_abis"),
            tuple_elem_tuple_elem_callable_abis=meta.get("tuple_elem_tuple_elem_callable_abis"),
            tuple_elem_dict_value_callable_abis=meta.get("tuple_elem_dict_value_callable_abis"),
        )

    def _emit_tuple_destroy_for_ptr(
        self,
        tuple_ptr,
        tuple_type: HirTupleType,
        *,
        callable_only: bool = False,
        callable_storage_abi: CallableStorageAbi | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> None:
        for index, element_type in reversed(list(enumerate(tuple_type.elements))):
            elem_meta = tuple_child_callable_storage_metadata(
                index,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            if callable_only:
                needs_cleanup = self._tuple_member_needs_callable_cleanup(element_type)
            else:
                needs_cleanup = self._variant_member_type_needs_cleanup(element_type)
            if not needs_cleanup:
                continue
            elem_ptr = self._builder.gep(
                tuple_ptr,
                [ll.Constant(self._int32, 0), ll.Constant(self._int32, index)],
                name="tuple_destroy_elem_ptr",
            )
            self._emit_owned_value_cleanup_from_ptr_with_meta(
                elem_ptr,
                element_type,
                elem_meta,
                callable_only=callable_only,
            )

    def _tuple_member_needs_callable_cleanup(self, member_type) -> bool:
        if isinstance(member_type, HirFuncType):
            return True
        if isinstance(member_type, HirTupleType):
            return any(self._tuple_member_needs_callable_cleanup(element) for element in member_type.elements)
        return False

    def _tuple_member_needs_owned_cleanup(self, member_type) -> bool:
        if isinstance(member_type, (HirFuncType, HirListType, HirDictType, HirSetType)):
            return True
        if isinstance(member_type, HirUnresolvedType) and member_type.name in self._class_types:
            return True
        if is_variant_family_type(member_type):
            return self._variant_member_type_needs_cleanup(member_type)
        if isinstance(member_type, HirTupleType):
            return any(self._tuple_member_needs_owned_cleanup(element) for element in member_type.elements)
        return False

    def _emit_variant_destroy_for_ptr(
        self,
        variant_ptr,
        variant_type,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None = None,
    ) -> None:
        original_members = tuple(getattr(variant_type, "members", ()) or ())
        variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
        member_callable_storage_abis = self._normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )
        if self._variant_contains_runtime_callable_storage(variant_type) and member_callable_storage_abis is None:
            return
        class_members = [
            (index, member.name)
            for index, member in enumerate(variant_type.members)
            if isinstance(member, HirUnresolvedType) and member.name in self._class_types
        ]
        cleanup_members = [
            (index, member)
            for index, member in enumerate(variant_type.members)
            if not (isinstance(member, HirUnresolvedType) and member.name in self._class_types)
            and self._variant_member_type_needs_cleanup(member)
        ]
        if not class_members and not cleanup_members:
            return

        tag_ptr = self._builder.gep(
            variant_ptr,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 0)],
            name="variant_destroy_tag_ptr",
        )
        tag = self._builder.load(tag_ptr, name="variant_destroy_tag")
        end_block = self._builder.block.function.append_basic_block("variant_destroy_done")
        current_block = self._builder.block

        for member_index, class_name in class_members:
            call_block = self._builder.block.function.append_basic_block(f"variant_destroy_{class_name}")
            next_block = self._builder.block.function.append_basic_block(f"variant_destroy_next_{member_index}")
            self._builder.position_at_end(current_block)
            is_member = self._builder.icmp_signed(
                "==",
                tag,
                ll.Constant(self._int64, member_index),
                name="variant_destroy_is_member",
            )
            self._builder.cbranch(is_member, call_block, next_block)

            self._builder.position_at_end(call_block)
            self._emit_variant_member_destructor(variant_ptr, class_name)
            if not self._builder.block.is_terminated:
                self._builder.branch(end_block)
            current_block = next_block

        for member_index, member_type in cleanup_members:
            call_block = self._builder.block.function.append_basic_block(f"variant_destroy_member_{member_index}")
            next_block = self._builder.block.function.append_basic_block(f"variant_destroy_next_{member_index}")
            self._builder.position_at_end(current_block)
            is_member = self._builder.icmp_signed(
                "==",
                tag,
                ll.Constant(self._int64, member_index),
                name="variant_destroy_is_member",
            )
            self._builder.cbranch(is_member, call_block, next_block)

            self._builder.position_at_end(call_block)
            member_storage_abi = variant_member_callable_storage_abi(member_callable_storage_abis, member_index)
            if self._variant_contains_runtime_callable_storage(member_type) and member_storage_abi is None:
                if not self._builder.block.is_terminated:
                    self._builder.branch(end_block)
                current_block = next_block
                continue
            self._emit_variant_owned_member_cleanup(
                variant_ptr,
                member_type,
                callable_storage_abi=member_storage_abi,
            )
            if not self._builder.block.is_terminated:
                self._builder.branch(end_block)
            current_block = next_block

        self._builder.position_at_end(current_block)
        if not self._builder.block.is_terminated:
            self._builder.branch(end_block)
        self._builder.position_at_end(end_block)

    def _normalize_variant_member_callable_storage_abis(
        self,
        members: tuple[object, ...],
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
    ) -> tuple[CallableStorageAbi | None, ...] | None:
        if member_callable_storage_abis is None:
            return None
        pending_abis: list[CallableStorageAbi | None] = list(member_callable_storage_abis)
        normalized_abis: list[CallableStorageAbi | None] = []
        seen: set[str] = set()

        def pop_abi_for(member) -> CallableStorageAbi | None:
            abi = pending_abis.pop(0) if pending_abis else None
            while (
                abi is not None
                and abi.kind == "variant"
                and not is_variant_family_type(member)
            ):
                children = list(variant_member_callable_storage_abis(abi) or ())
                abi = variant_member_callable_storage_abi(tuple(children), 0)
                pending_abis[0:0] = children[1:]
            return abi

        def add(member, abi: CallableStorageAbi | None) -> None:
            if is_variant_family_type(member):
                nested_abis = variant_member_callable_storage_abis(abi) or ()
                for index, nested in enumerate(member.members):
                    add(
                        nested,
                        nested_abis[index] if index < len(nested_abis) else None,
                    )
                return
            key = repr(member)
            if key in seen:
                return
            seen.add(key)
            normalized_abis.append(abi)

        for index, member in enumerate(members):
            add(member, pop_abi_for(member))
        return tuple(normalized_abis) if any(abi is not None for abi in normalized_abis) else None

    def _emit_variant_member_destructor(self, variant_ptr, class_name: str) -> None:
        dtor = self._class_destructor_function(class_name)
        if dtor is None:
            return
        data_ptr = self._builder.gep(
            variant_ptr,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 1)],
            name="variant_destroy_data_ptr",
        )
        class_ptr = self._builder.bitcast(
            data_ptr,
            ll.PointerType(self._class_types[class_name]),
            name="variant_destroy_obj",
        )
        self._builder.call(dtor, [class_ptr])

    def _emit_variant_owned_member_cleanup(
        self,
        variant_ptr,
        member_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        data_ptr = self._builder.gep(
            variant_ptr,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 1)],
            name="variant_destroy_owned_data_ptr",
        )
        llvm_member_type = self._llvm_variant_member_value_type_from_storage_abi(
            member_type,
            callable_storage_abi,
        )
        typed_data_ptr = self._builder.bitcast(
            data_ptr,
            ll.PointerType(llvm_member_type),
            name="variant_destroy_owned_ptr",
        )
        self._emit_owned_value_cleanup_from_ptr_with_meta(
            typed_data_ptr,
            member_type,
            {"callable_storage_abi": callable_storage_abi},
        )

    def _variant_member_type_needs_cleanup(self, member_type) -> bool:
        if isinstance(member_type, HirUnresolvedType) and member_type.name in self._class_types:
            return True
        if (
            isinstance(member_type, HirUnresolvedType)
            and member_type.name in getattr(self, "_external_dependency_value_type_origins", {})
        ):
            return True
        if isinstance(member_type, (HirListType, HirDictType, HirSetType, HirFuncType)):
            return True
        if is_variant_family_type(member_type):
            return any(self._variant_member_type_needs_cleanup(member) for member in member_type.members)
        if isinstance(member_type, HirTupleType):
            return any(self._variant_member_type_needs_cleanup(element) for element in member_type.elements)
        if isinstance(member_type, HirArrayType):
            return self._variant_member_type_needs_cleanup(member_type.inner)
        return False

    def _emit_owned_value_cleanup_from_ptr(
        self,
        typed_ptr,
        member_type,
        *,
        callable_only: bool = False,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> None:
        if callable_only and not self._tuple_member_needs_callable_cleanup(member_type):
            return
        if isinstance(member_type, HirUnresolvedType) and member_type.name in self._class_types:
            dtor = self._class_destructor_function(member_type.name)
            if dtor is not None:
                self._builder.call(dtor, [typed_ptr])
            return
        if (
            isinstance(member_type, HirUnresolvedType)
            and member_type.name in getattr(self, "_external_dependency_value_type_origins", {})
        ):
            dtor = self._external_dependency_class_destructor_function(member_type.name, member_type)
            if dtor is not None:
                dtor_arg = typed_ptr
                if dtor_arg.type != dtor.function_type.args[0]:
                    dtor_arg = self._coerce_value_to_type(dtor_arg, dtor.function_type.args[0])
                self._builder.call(dtor, [dtor_arg])
            return
        value = self._builder.load(typed_ptr, name="variant_destroy_owned_value")
        if isinstance(member_type, HirListType):
            self._emit_container_free_value(
                value,
                "list",
                member_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "list" else None,
                elem_callable_abi=list_elem_callable_abi,
            )
        elif isinstance(member_type, HirDictType):
            dict_value_type = member_type.value
            self._emit_container_free_value(
                value,
                "dict",
                member_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "dict_value" else None,
                value_callable_abi=(
                    dict_value_callable_abi if isinstance(dict_value_type, HirFuncType) else None
                ),
                value_list_elem_callable_abi=(
                    dict_value_callable_abi if isinstance(dict_value_type, (HirListType, HirDictType)) else None
                ),
                value_tuple_elem_callable_abis=(
                    self._dict_value_tuple_callable_abis_for_clean_signature(member_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
                value_tuple_elem_list_elem_callable_abis=(
                    self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(member_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
                value_tuple_elem_tuple_elem_callable_abis=(
                    self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(member_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
                value_tuple_elem_dict_value_callable_abis=(
                    self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(member_type)
                    if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                    else None
                ),
            )
        elif isinstance(member_type, HirSetType):
            self._emit_container_free_value(
                value,
                "set",
                member_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "set" else None,
            )
        elif isinstance(member_type, HirFuncType):
            self._emit_callable_free_value(
                value,
                member_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        elif is_variant_family_type(member_type):
            self._emit_variant_destroy_for_ptr(
                typed_ptr,
                member_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    member_type,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        elif isinstance(member_type, HirTupleType):
            self._emit_tuple_destroy_for_ptr(
                typed_ptr,
                member_type,
                callable_only=callable_only,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
            )
        elif isinstance(member_type, HirArrayType):
            self._emit_array_element_dtors_prefix(
                typed_ptr,
                member_type,
                self._array_static_size(member_type),
                {"array_type": member_type, "callable_storage_abi": callable_storage_abi},
            )

    def _owned_value_cleanup_metadata(self, meta: dict) -> dict[str, object]:
        return {
            "callable_storage_abi": meta.get("callable_storage_abi"),
            "callable_abi": meta.get("callable_abi"),
            "list_elem_callable_abi": meta.get("list_elem_callable_abi"),
            "tuple_elem_callable_abis": meta.get("tuple_elem_callable_abis"),
            "dict_value_callable_abi": meta.get("dict_value_callable_abi"),
        }

    def _emit_owned_value_cleanup_from_ptr_with_meta(
        self,
        typed_ptr,
        member_type,
        meta: dict,
        *,
        callable_only: bool = False,
    ) -> None:
        self._emit_owned_value_cleanup_from_ptr(
            typed_ptr,
            member_type,
            callable_only=callable_only,
            **self._owned_value_cleanup_metadata(meta),
        )

    def _llvm_variant_type(
        self,
        hir_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None = None,
    ) -> ll.LiteralStructType:
        original_members = tuple(getattr(hir_type, "members", ()) or ())
        hir_type = normalize_variant_family_type(hir_type, lambda typ: typ)
        if member_callable_storage_abis is None:
            member_callable_storage_abis = variant_member_callable_storage_abis(callable_storage_abi)
        member_callable_storage_abis = self._normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )

        def member_llvm_type(index: int, member) -> ll.Type:
            member_storage_abi = variant_member_callable_storage_abi(member_callable_storage_abis, index)
            return self._llvm_variant_member_value_type_from_storage_abi(
                member,
                member_storage_abi,
            )

        max_size = max(
            (self._abi_sizeof(member_llvm_type(index, member)) for index, member in enumerate(hir_type.members)),
            default=1,
        )
        return ll.LiteralStructType([self._int64, ll.ArrayType(self._int8, max_size)])
