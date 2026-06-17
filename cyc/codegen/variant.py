"""LLVM lowering helpers for Cy variant values."""

import llvmlite.ir as ll

from cyc.hir.nodes import HirDictType, HirFuncType, HirListType, HirSetType, HirTupleType, HirUnionType, HirUnresolvedType, HirVariantType
from cyc.hir.type_normalization import normalize_variant_type


class VariantCodegenMixin:
    """Codegen helpers for the value ABI of ``variant[...]``.

    The current ABI is a plain value struct:
    ``{ i64 tag, [max_member_size x i8] data }``.
    """

    def _emit_variant_new(self, instr) -> None:
        value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        variant_type = meta.get("variant_type") or instr.dest.type
        selected_index = int(meta.get("selected_index") or 0)
        value_type = meta.get("value_type")

        llvm_variant_type = self._llvm_type(variant_type)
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
        llvm_value_type = self._llvm_type(value_type)
        if not isinstance(llvm_value_type, ll.VoidType):
            typed_data_ptr = self._builder.bitcast(
                data_ptr,
                ll.PointerType(llvm_value_type),
                name="variant_value_ptr",
            )
            if hasattr(value.type, "pointee") and str(value.type.pointee) == str(llvm_value_type):
                value = self._builder.load(value, name="variant_value")
            value = self._coerce_value_to_type(value, typed_data_ptr.type.pointee)
            self._builder.store(value, typed_data_ptr)
        self._bind_mir_var(instr.dest, self._builder.load(slot, name=instr.dest.name.strip("%")))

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
        member_type = meta.get("member_type") or instr.dest.type
        llvm_member_type = self._llvm_type(member_type)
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

    def _emit_variant_member_addr(self, instr) -> None:
        variant_ptr = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        member_type = meta.get("member_type") or instr.dest.type
        llvm_member_type = self._llvm_type(member_type)
        if not hasattr(variant_ptr.type, "pointee"):
            slot = self._builder.alloca(self._llvm_type(meta.get("variant_type")), name="variant_member_addr_slot")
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

    def _emit_variant_destroy(self, instr) -> None:
        variant_ptr = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        variant_type = normalize_variant_type(meta.get("variant_type"), lambda typ: typ)
        if not hasattr(variant_ptr.type, "pointee"):
            slot = self._builder.alloca(self._llvm_type(variant_type), name="variant_destroy_slot")
            self._builder.store(variant_ptr, slot)
            variant_ptr = slot
        self._emit_variant_destroy_for_ptr(variant_ptr, variant_type)

    def _emit_tuple_copy(self, instr) -> None:
        tuple_value = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        tuple_type = meta.get("type") or getattr(instr.dest, "type", None)
        if hasattr(tuple_value.type, "pointee"):
            tuple_value = self._builder.load(tuple_value, name="tuple_copy_value")
        if isinstance(tuple_type, HirTupleType):
            tuple_value = self._emit_tuple_copy_value(
                tuple_value,
                tuple_type,
                tuple_elem_callable_abis=meta.get("tuple_elem_callable_abis"),
                tuple_elem_list_elem_callable_abis=meta.get("tuple_elem_list_elem_callable_abis"),
                tuple_elem_tuple_elem_callable_abis=meta.get("tuple_elem_tuple_elem_callable_abis"),
                tuple_elem_dict_value_callable_abis=meta.get("tuple_elem_dict_value_callable_abis"),
            )
        self._bind_mir_var(instr.dest, tuple_value)
        instr.dest._tuple_env_owned = isinstance(tuple_type, HirTupleType)
        instr.dest.tuple_elem_callable_abis = meta.get("tuple_elem_callable_abis")
        instr.dest.tuple_elem_list_elem_callable_abis = meta.get("tuple_elem_list_elem_callable_abis")
        instr.dest.tuple_elem_tuple_elem_callable_abis = meta.get("tuple_elem_tuple_elem_callable_abis")
        instr.dest.tuple_elem_dict_value_callable_abis = meta.get("tuple_elem_dict_value_callable_abis")

    def _emit_tuple_destroy(self, instr) -> None:
        tuple_ptr = self._get_operand(instr.lhs)
        meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
        tuple_type = meta.get("tuple_type")
        if not isinstance(tuple_type, HirTupleType):
            return
        if not hasattr(tuple_ptr.type, "pointee"):
            slot = self._builder.alloca(
                self._llvm_tuple_type_for_abi(
                    tuple_type,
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
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> None:
        for index, element_type in reversed(list(enumerate(tuple_type.elements))):
            if callable_only:
                needs_cleanup = self._tuple_member_needs_callable_cleanup(element_type)
            else:
                needs_cleanup = self._variant_member_type_needs_cleanup(element_type)
            if not needs_cleanup:
                continue
            elem_abi = (
                tuple_elem_callable_abis[index]
                if tuple_elem_callable_abis is not None and index < len(tuple_elem_callable_abis)
                else None
            )
            elem_list_abi = (
                tuple_elem_list_elem_callable_abis[index]
                if tuple_elem_list_elem_callable_abis is not None and index < len(tuple_elem_list_elem_callable_abis)
                else None
            )
            elem_tuple_abis = (
                tuple_elem_tuple_elem_callable_abis[index]
                if tuple_elem_tuple_elem_callable_abis is not None and index < len(tuple_elem_tuple_elem_callable_abis)
                else None
            )
            elem_dict_abi = (
                tuple_elem_dict_value_callable_abis[index]
                if tuple_elem_dict_value_callable_abis is not None and index < len(tuple_elem_dict_value_callable_abis)
                else None
            )
            elem_ptr = self._builder.gep(
                tuple_ptr,
                [ll.Constant(self._int32, 0), ll.Constant(self._int32, index)],
                name="tuple_destroy_elem_ptr",
            )
            self._emit_owned_value_cleanup_from_ptr(
                elem_ptr,
                element_type,
                callable_only=callable_only,
                callable_abi=elem_abi,
                list_elem_callable_abi=elem_list_abi,
                tuple_elem_callable_abis=elem_tuple_abis,
                dict_value_callable_abi=elem_dict_abi,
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
        if isinstance(member_type, HirTupleType):
            return any(self._tuple_member_needs_owned_cleanup(element) for element in member_type.elements)
        return False

    def _emit_variant_destroy_for_ptr(self, variant_ptr, variant_type) -> None:
        variant_type = normalize_variant_type(variant_type, lambda typ: typ)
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
            self._emit_variant_owned_member_cleanup(variant_ptr, member_type)
            if not self._builder.block.is_terminated:
                self._builder.branch(end_block)
            current_block = next_block

        self._builder.position_at_end(current_block)
        if not self._builder.block.is_terminated:
            self._builder.branch(end_block)
        self._builder.position_at_end(end_block)

    def _emit_variant_member_destructor(self, variant_ptr, class_name: str) -> None:
        dtor = self._func_cache.get(f"{class_name}____del__")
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

    def _emit_variant_owned_member_cleanup(self, variant_ptr, member_type) -> None:
        data_ptr = self._builder.gep(
            variant_ptr,
            [ll.Constant(self._int32, 0), ll.Constant(self._int32, 1)],
            name="variant_destroy_owned_data_ptr",
        )
        llvm_member_type = self._llvm_type(member_type)
        typed_data_ptr = self._builder.bitcast(
            data_ptr,
            ll.PointerType(llvm_member_type),
            name="variant_destroy_owned_ptr",
        )
        self._emit_owned_value_cleanup_from_ptr(typed_data_ptr, member_type)

    def _variant_member_type_needs_cleanup(self, member_type) -> bool:
        if isinstance(member_type, HirUnresolvedType) and member_type.name in self._class_types:
            return True
        if isinstance(member_type, (HirListType, HirDictType, HirSetType, HirFuncType)):
            return True
        if isinstance(member_type, HirVariantType):
            return any(self._variant_member_type_needs_cleanup(member) for member in member_type.members)
        if isinstance(member_type, HirTupleType):
            return any(self._variant_member_type_needs_cleanup(element) for element in member_type.elements)
        return False

    def _emit_owned_value_cleanup_from_ptr(
        self,
        typed_ptr,
        member_type,
        *,
        callable_only: bool = False,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> None:
        if callable_only and not self._tuple_member_needs_callable_cleanup(member_type):
            return
        if isinstance(member_type, HirUnresolvedType) and member_type.name in self._class_types:
            dtor = self._func_cache.get(f"{member_type.name}____del__")
            if dtor is not None:
                self._builder.call(dtor, [typed_ptr])
            return
        value = self._builder.load(typed_ptr, name="variant_destroy_owned_value")
        if isinstance(member_type, HirListType):
            self._emit_container_free_value(value, "list", member_type, elem_callable_abi=list_elem_callable_abi)
        elif isinstance(member_type, HirDictType):
            dict_value_type = member_type.value
            self._emit_container_free_value(
                value,
                "dict",
                member_type,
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
            self._emit_container_free_value(value, "set", member_type)
        elif isinstance(member_type, HirFuncType):
            self._emit_callable_free_value(value, member_type, clean=callable_abi == "clean")
        elif isinstance(member_type, HirVariantType):
            self._emit_variant_destroy_for_ptr(typed_ptr, member_type)
        elif isinstance(member_type, HirTupleType):
            self._emit_tuple_destroy_for_ptr(
                typed_ptr,
                member_type,
                callable_only=callable_only,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
            )

    def _llvm_variant_type(self, hir_type) -> ll.LiteralStructType:
        if isinstance(hir_type, HirUnionType):
            hir_type = HirVariantType(members=hir_type.members)
        hir_type = normalize_variant_type(hir_type, lambda typ: typ)
        max_size = max((self._abi_sizeof(self._llvm_type(member)) for member in hir_type.members), default=1)
        return ll.LiteralStructType([self._int64, ll.ArrayType(self._int8, max_size)])
