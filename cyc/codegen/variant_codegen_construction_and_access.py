"""生成 variant 构造、标签查询与成员访问的 LLVM IR。"""

from __future__ import annotations

from typing import override

from cyc.codegen.container_runtime_contracts import (
    ContainerIRValueLike,
    optional_ir_pointer_pointee,
)
from cyc.codegen.variant_codegen_contracts import (
    VariantInstructionMetadata,
    bind_variant_storage_metadata,
    ir_value_type,
    mir_var_hir_type,
    mir_var_operand_value,
    required_destination,
    required_lhs,
    variant_instruction_metadata,
)
from cyc.codegen.variant_codegen_host import VariantCodegenHost
from cyc.hir.nodes import (
    HirCrefType,
    HirFuncType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
)
from cyc.mir.ir import MirInstr

__all__: list[str] = ["VariantCodegenConstructionAndAccessMixin"]


class VariantCodegenConstructionAndAccessMixin(VariantCodegenHost):
    """实现 variant value ABI 的构造、查询与解包。"""

    @override
    def _emit_variant_new(self, instr: MirInstr) -> None:
        """构造包含 tag 与 payload 的 variant value。"""

        lhs = required_lhs(instr)
        destination = required_destination(instr)
        value = self._get_operand(lhs)
        metadata = variant_instruction_metadata(instr)
        variant_type = metadata.get("variant_type") or mir_var_hir_type(destination)
        if not isinstance(variant_type, HirType):
            raise TypeError("variant.new requires variant_type metadata")
        selected_index = metadata.get("selected_index", 0)
        value_type = metadata.get("value_type")
        if value_type is None:
            raise TypeError("variant.new requires value_type metadata")
        selected_member_storage_abi = metadata.get("callable_storage_abi")
        if (
            selected_member_storage_abi is None
            and metadata.get("callable_abi") == "clean"
        ):
            selected_member_storage_abi = clean_callable_storage_abi_for_type(
                value_type
            )
        member_callable_storage_abis = (
            self._variant_member_callable_storage_abis_for_selected_member(
                variant_type,
                selected_index,
                selected_member_storage_abi,
            )
        )

        llvm_variant_type = self._llvm_variant_type(
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        name = destination.name.strip("%")
        slot = self._alloca(llvm_variant_type, name=f"{name}_slot")
        tag_ptr = self._gep(
            slot,
            [self._const_i32(0), self._const_i32(0)],
            name="variant_tag_ptr",
        )
        _ = self._store(self._const_i64(selected_index), tag_ptr)
        data_ptr = self._gep(
            slot,
            [self._const_i32(0), self._const_i32(1)],
            name="variant_data_ptr",
        )
        llvm_value_type = self._llvm_variant_member_value_type_from_meta(
            value_type,
            metadata,
        )
        if not self._is_void_type(llvm_value_type):
            typed_data_ptr = self._bitcast(
                data_ptr,
                self._ptr_to(llvm_value_type),
                name="variant_value_ptr",
            )
            if (
                isinstance(value_type, HirUnresolvedType)
                and value_type.name in self._class_types
                and self._is_pointer_type(ir_value_type(value))
            ):
                value_ptr = self._bitcast(
                    value,
                    self._ptr_to(llvm_value_type),
                    name="variant_class_value_ptr",
                )
                value = self._load(value_ptr, name="variant_value")
            elif optional_ir_pointer_pointee(ir_value_type(value)) == llvm_value_type:
                value = self._load(value, name="variant_value")
            value = self._retain_value_for_container_boundary(
                value,
                value_type,
                mir_var_operand_value(lhs),
                callable_storage_abi=selected_member_storage_abi,
                clean_callable=metadata.get("callable_abi") == "clean",
                tuple_elem_callable_abis=metadata.get("tuple_elem_callable_abis"),
                tuple_elem_tuple_elem_callable_abis=metadata.get(
                    "tuple_elem_tuple_elem_callable_abis"
                ),
            )
            value = self._coerce_value_to_type(value, llvm_value_type)
            _ = self._store(value, typed_data_ptr)
        self._bind_mir_var(destination, self._load(slot, name=name))
        if member_callable_storage_abis is not None:
            destination.callable_storage_abi = CallableStorageAbi.variant(
                member_callable_storage_abis
            )
        destination.mark_cleanup_resource_owned(
            "variant",
            self._variant_member_type_needs_cleanup(variant_type)
            and not self._variant_contains_runtime_callable_storage(variant_type),
        )

    @override
    def _llvm_variant_member_value_type(
        self,
        value_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
    ) -> object:
        """按 callable storage metadata 选择成员的 LLVM storage 类型。"""

        if isinstance(
            value_type, HirFuncType
        ) and self._callable_metadata_uses_clean_abi(
            callable_abi=callable_abi,
            callable_storage_abi=callable_storage_abi,
        ):
            return self._llvm_clean_callable_type(value_type)
        if isinstance(value_type, HirTupleType) and (
            callable_storage_abi is not None
            or tuple_elem_callable_abis is not None
            or tuple_elem_tuple_elem_callable_abis is not None
        ):
            tuple_storage_abi = (
                callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
                else None
            )
            return self._llvm_tuple_type_for_abi(
                value_type,
                callable_storage_abi=tuple_storage_abi,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            )
        if is_variant_family_type(value_type) and callable_storage_abi is not None:
            variant_storage_abi = (
                callable_storage_abi if callable_storage_abi.kind == "variant" else None
            )
            return self._llvm_variant_type(
                value_type,
                callable_storage_abi=variant_storage_abi,
            )
        if isinstance(value_type, (HirRefType, HirCrefType)) and (
            callable_storage_abi is not None
        ):
            return self._llvm_type_for_callable_storage_abi(
                value_type,
                callable_storage_abi,
            )
        return self._llvm_type(value_type)

    @override
    def _llvm_variant_member_value_type_from_meta(
        self,
        value_type: HirType,
        metadata: VariantInstructionMetadata,
    ) -> object:
        """从 MIR metadata 解析成员 LLVM storage 类型。"""

        return self._llvm_variant_member_value_type(
            value_type,
            callable_storage_abi=metadata.get("callable_storage_abi"),
            callable_abi=metadata.get("callable_abi"),
            tuple_elem_callable_abis=metadata.get("tuple_elem_callable_abis"),
            tuple_elem_tuple_elem_callable_abis=metadata.get(
                "tuple_elem_tuple_elem_callable_abis"
            ),
        )

    @override
    def _llvm_variant_member_value_type_from_storage_abi(
        self,
        value_type: HirType,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object:
        """从 recursive ABI 解析成员 LLVM storage 类型。"""

        return self._llvm_variant_member_value_type(
            value_type,
            callable_storage_abi=callable_storage_abi,
        )

    @override
    def _emit_variant_tag(self, instr: MirInstr) -> None:
        """提取 variant runtime tag。"""

        destination = required_destination(instr)
        variant_value = self._get_operand(required_lhs(instr))
        self._bind_mir_var(
            destination,
            self._extract_value(
                variant_value,
                0,
                name=destination.name.strip("%"),
            ),
        )

    @override
    def _emit_variant_type_id(self, instr: MirInstr) -> None:
        """按 runtime tag 选择成员的稳定类型标识。"""

        self._emit_variant_integer_projection(
            instr,
            variant_instruction_metadata(instr).get("type_ids", []),
        )

    @override
    def _emit_variant_hasattr(self, instr: MirInstr) -> None:
        """按 runtime tag 选择成员的属性存在标志。"""

        values = variant_instruction_metadata(instr).get("member_results", [])
        self._emit_variant_integer_projection(instr, values, boolean_result=True)

    def _emit_variant_integer_projection(
        self,
        instr: MirInstr,
        values: list[int],
        *,
        boolean_result: bool = False,
    ) -> None:
        """生成由 variant tag 选择整数或布尔常量的控制流。"""

        destination = required_destination(instr)
        variant_value = self._get_operand(required_lhs(instr))
        name = destination.name.strip("%")
        tag = self._extract_value(variant_value, 0, name=f"{name}_tag")
        first = values[0] if values else 0
        result: ContainerIRValueLike = (
            self._const_i1(bool(first)) if boolean_result else self._const_i64(first)
        )
        for index, selected_value in enumerate(values[1:], start=1):
            is_index = self._icmp_signed(
                "==",
                tag,
                self._const_i64(index),
                name=f"{name}_is_{index}",
            )
            projected = (
                self._const_i1(bool(selected_value))
                if boolean_result
                else self._const_i64(selected_value)
            )
            result = self._select(
                is_index,
                projected,
                result,
                name=f"{name}_sel_{index}",
            )
        self._bind_mir_var(destination, result)

    @override
    def _emit_variant_unwrap(self, instr: MirInstr) -> None:
        """按已解析成员类型从 variant payload 解包值。"""

        destination = required_destination(instr)
        variant_value = self._get_operand(required_lhs(instr))
        metadata = variant_instruction_metadata(instr)
        member_type = metadata.get("member_type") or mir_var_hir_type(destination)
        if not isinstance(member_type, HirType):
            raise TypeError("variant.unwrap requires member_type metadata")
        llvm_member_type = self._llvm_variant_member_value_type_from_meta(
            member_type,
            metadata,
        )
        name = destination.name.strip("%")
        data = self._extract_value(variant_value, 1, name=f"{name}_data")
        data_slot = self._alloca(ir_value_type(data), name=f"{name}_data_slot")
        _ = self._store(data, data_slot)
        typed_data_ptr = self._bitcast(
            data_slot,
            self._ptr_to(llvm_member_type),
            name=f"{name}_ptr",
        )
        value = self._load(typed_data_ptr, name=name)
        self._bind_mir_var(destination, value)
        bind_variant_storage_metadata(destination, member_type, metadata)
