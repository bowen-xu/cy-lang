"""LLVM lowering helpers for Cy variant values."""

import llvmlite.ir as ll

from cyc.hir.nodes import HirUnionType, HirVariantType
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
            value = self._coerce_value_to_type(value, typed_data_ptr.type.pointee)
            self._builder.store(value, typed_data_ptr)
        self._var_cache[instr.dest.name] = self._builder.load(slot, name=instr.dest.name.strip("%"))

    def _emit_variant_tag(self, instr) -> None:
        variant_value = self._get_operand(instr.lhs)
        self._var_cache[instr.dest.name] = self._builder.extract_value(
            variant_value,
            0,
            name=instr.dest.name.strip("%"),
        )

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
        self._var_cache[instr.dest.name] = result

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
        self._var_cache[instr.dest.name] = result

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
        self._var_cache[instr.dest.name] = value

    def _llvm_variant_type(self, hir_type) -> ll.LiteralStructType:
        if isinstance(hir_type, HirUnionType):
            hir_type = HirVariantType(members=hir_type.members)
        hir_type = normalize_variant_type(hir_type, lambda typ: typ)
        max_size = max((self._abi_sizeof(self._llvm_type(member)) for member in hir_type.members), default=1)
        return ll.LiteralStructType([self._int64, ll.ArrayType(self._int8, max_size)])
