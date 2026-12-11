"""Dispatch dict MIR instructions and maintain target value metadata."""

from __future__ import annotations

from typing import ClassVar, cast

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.dict_container_contracts import (
    DictContainerMetadata,
    dict_value_storage_abi,
    mir_variable_operand,
    projected_dict_container_metadata,
    required_destination,
    required_dict_type,
    required_key_type,
    required_lhs,
    required_value_type,
)
from cyc.codegen.dict_container_host import DictContainerHost
from cyc.codegen.target_layout import target_storage_size
from cyc.hir.nodes import HirType
from cyc.mir.ir import MirInstr, MirVar, Opcode

__all__: list[str] = ["DictContainerInstructionDispatchMixin"]


class DictContainerInstructionDispatchMixin:
    """Map dict MIR opcodes to runtime create/copy/query operations."""

    _DICT_CONTAINER_OPS: ClassVar[set[Opcode]] = {
        Opcode.DICT_NEW,
        Opcode.DICT_COPY,
        Opcode.DICT_SET,
        Opcode.DICT_GET_ADDR,
        Opcode.DICT_KEY_ADDR,
        Opcode.DICT_VALUE_ADDR,
        Opcode.DICT_CONTAINS,
        Opcode.DICT_REMOVE,
        Opcode.DICT_LEN,
    }

    def _emit_dict_container_instr(
        self: DictContainerHost,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> bool:
        """Emit the corresponding IR if the instruction belongs to the dict family."""

        if instr.opcode not in self._DICT_CONTAINER_OPS:
            return False

        metadata = projected_dict_container_metadata(metadata)
        if instr.opcode == Opcode.DICT_NEW:
            self._emit_dict_new(instr, metadata)
            return True
        if instr.opcode == Opcode.DICT_COPY:
            self._emit_dict_copy_instruction(instr, metadata)
            return True
        if instr.opcode == Opcode.DICT_SET:
            self._emit_dict_set_instruction(instr, metadata)
            return True
        if instr.opcode == Opcode.DICT_GET_ADDR:
            self._emit_dict_lookup_address(instr, metadata)
            return True
        if instr.opcode == Opcode.DICT_KEY_ADDR:
            self._emit_dict_index_address(instr, metadata, is_key=True)
            return True
        if instr.opcode == Opcode.DICT_VALUE_ADDR:
            self._emit_dict_index_address(instr, metadata, is_key=False)
            return True
        if instr.opcode in {Opcode.DICT_CONTAINS, Opcode.DICT_REMOVE}:
            self._emit_dict_membership_mutation(instr, metadata)
            return True
        if instr.opcode == Opcode.DICT_LEN:
            destination = required_destination(instr)
            dict_pointer = self._get_operand(required_lhs(instr))
            result = self._call(
                self._get_global("cy_dict_len"),
                [dict_pointer],
                name=destination.name.strip("%"),
            )
            _ = self._bind_mir_var(destination, result)
            return True
        return False

    def _emit_dict_new(
        self: DictContainerHost,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> None:
        """Create dict storage and retain initial key/value entries."""

        destination = required_destination(instr)
        key_hir_type = required_key_type(metadata)
        value_hir_type = required_value_type(metadata)
        key_type = self._llvm_type(key_hir_type)
        value_type = self._llvm_dict_value_type_from_meta(metadata)

        def lifecycle_callbacks() -> tuple[
            ContainerIRFunctionLike, ContainerIRFunctionLike, ContainerIRFunctionLike
        ]:
            return (
                self._hash_lifecycle_callbacks_for_type(key_hir_type)
            )

        hash_function, equality_function, destructor_function = (
            lifecycle_callbacks()
        )
        # Active exception cleanup uses the destructor variant that skips sibling cleanup, selected by the runtime at free.
        active_destructor_function = cast(
            ContainerCleanupHost, cast(object, self)
        )._active_cleanup_variant(lambda: lifecycle_callbacks()[2])
        dict_pointer = self._call(
            self._get_global("cy_dict_create_ex"),
            [
                target_storage_size(self, key_type),
                target_storage_size(self, value_type),
                self._const_i64(self._hash_key_kind(key_hir_type)),
                hash_function,
                equality_function,
                destructor_function,
                active_destructor_function,
            ],
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(destination, dict_pointer)
        destination.mark_cleanup_resource_owned("dict")
        self._bind_dict_metadata_from_meta(destination, metadata)
        for key_var, value_var in metadata.get("entries", []):
            key = self._retain_value_for_container_boundary(
                self._get_operand(mir_variable_operand(key_var, "key")),
                key_hir_type,
                key_var,
            )
            value = self._retain_dict_value(
                self._get_operand(mir_variable_operand(value_var, "value")),
                value_hir_type,
                value_var,
                metadata,
            )
            self._emit_dict_set(
                dict_pointer,
                key,
                value,
                key_type,
                value_type,
            )

    def _emit_dict_copy_instruction(
        self: DictContainerHost,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> None:
        """Copy a dict value and bind target ownership and ABI metadata."""

        destination = required_destination(instr)
        copied = self._emit_dict_copy_value(
            self._get_operand(required_lhs(instr)),
            required_dict_type(metadata),
            "dict_copy",
            callable_storage_abi=dict_value_storage_abi(metadata),
            value_callable_abi=metadata.get("value_callable_abi"),
            value_list_elem_callable_abi=metadata.get("value_list_elem_callable_abi"),
            value_tuple_elem_callable_abis=metadata.get(
                "value_tuple_elem_callable_abis"
            ),
            value_tuple_elem_list_elem_callable_abis=metadata.get(
                "value_tuple_elem_list_elem_callable_abis"
            ),
            value_tuple_elem_tuple_elem_callable_abis=metadata.get(
                "value_tuple_elem_tuple_elem_callable_abis"
            ),
            value_tuple_elem_dict_value_callable_abis=metadata.get(
                "value_tuple_elem_dict_value_callable_abis"
            ),
        )
        _ = self._bind_mir_var(destination, copied)
        destination.mark_cleanup_resource_owned("dict")
        self._bind_dict_metadata_from_meta(destination, metadata)

    def _emit_dict_set_instruction(
        self: DictContainerHost,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> None:
        """Retain the key/value for DICT_SET and clean up the replaced old value."""

        dict_pointer = self._get_operand(required_lhs(instr))
        key_var = metadata.get("key")
        value_var = metadata.get("value")
        key_hir_type = required_key_type(metadata)
        value_hir_type = required_value_type(metadata)
        key_type = self._llvm_type(key_hir_type)
        value_type = self._llvm_dict_value_type_from_meta(metadata)
        key = self._retain_value_for_container_boundary(
            self._get_operand(mir_variable_operand(key_var, "key")),
            key_hir_type,
            key_var,
        )
        value = self._retain_dict_value(
            self._get_operand(mir_variable_operand(value_var, "value")),
            value_hir_type,
            value_var,
            metadata,
        )
        key_pointer = self._emit_temp_ptr(key, key_type, "dict_set_key")
        self._emit_dict_value_destructor(
            dict_pointer,
            key_pointer,
            value_hir_type,
            "dict_set_replace",
            metadata,
        )
        self._emit_dict_set_with_key_ptr(
            dict_pointer,
            key_pointer,
            value,
            value_type,
        )

    def _retain_dict_value(
        self: DictContainerHost,
        value: ContainerIRValueLike,
        value_type: HirType,
        value_var: MirVar | None,
        metadata: DictContainerMetadata,
    ) -> ContainerIRValueLike:
        """Retain a value to be written according to dict value metadata."""

        return self._retain_value_for_container_boundary(
            value,
            value_type,
            value_var,
            callable_storage_abi=dict_value_storage_abi(metadata),
            clean_callable=metadata.get("value_callable_abi") == "clean",
            list_elem_callable_abi=metadata.get("value_list_elem_callable_abi"),
            tuple_elem_callable_abis=metadata.get("value_tuple_elem_callable_abis"),
            tuple_elem_list_elem_callable_abis=metadata.get(
                "value_tuple_elem_list_elem_callable_abis"
            ),
            tuple_elem_tuple_elem_callable_abis=metadata.get(
                "value_tuple_elem_tuple_elem_callable_abis"
            ),
            tuple_elem_dict_value_callable_abis=metadata.get(
                "value_tuple_elem_dict_value_callable_abis"
            ),
        )

    def _emit_dict_lookup_address(
        self: DictContainerHost,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> None:
        """Look up the dict value address by key and bind value metadata."""

        destination = required_destination(instr)
        dict_pointer = self._get_operand(required_lhs(instr))
        key = self._get_operand(mir_variable_operand(metadata.get("key"), "key"))
        key_pointer = self._emit_temp_ptr(
            key,
            self._llvm_type(required_key_type(metadata)),
            "dict_get_key",
        )
        raw = self._call(
            self._get_global("cy_dict_get_ref"),
            [dict_pointer, key_pointer],
            name="dict_value_raw",
        )
        self._bind_dict_value_metadata_from_meta(destination, metadata)
        value = self._bitcast(
            raw,
            self._ptr_to(self._llvm_dict_value_type_from_meta(metadata)),
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(destination, value)

    def _emit_dict_index_address(
        self: DictContainerHost,
        instr: MirInstr,
        metadata: DictContainerMetadata,
        *,
        is_key: bool,
    ) -> None:
        """Project a dict key or value address by stable iteration index."""

        destination = required_destination(instr)
        dict_pointer = self._get_operand(required_lhs(instr))
        index = self._coerce_index_to_i64(
            self._get_operand(mir_variable_operand(metadata.get("index"), "index"))
        )
        raw = self._call(
            self._get_global("cy_dict_key_ref" if is_key else "cy_dict_value_ref"),
            [dict_pointer, index],
            name="dict_key_raw" if is_key else "dict_value_raw",
        )
        if is_key:
            pointer_type = self._ptr_to(self._llvm_type(required_key_type(metadata)))
        else:
            pointer_type = self._ptr_to(self._llvm_dict_value_type_from_meta(metadata))
            self._bind_dict_value_metadata_from_meta(destination, metadata)
        value = self._bitcast(
            raw,
            pointer_type,
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(destination, value)

    def _emit_dict_membership_mutation(
        self: DictContainerHost,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> None:
        """Emit the shared temporary key pointer call for contains/remove."""

        destination = required_destination(instr)
        dict_pointer = self._get_operand(required_lhs(instr))
        key = self._get_operand(mir_variable_operand(metadata.get("key"), "key"))
        key_pointer = self._emit_temp_ptr(
            key,
            self._llvm_type(required_key_type(metadata)),
            "dict_remove_key"
            if instr.opcode == Opcode.DICT_REMOVE
            else "dict_contains_key",
        )
        if instr.opcode == Opcode.DICT_REMOVE:
            self._emit_dict_value_destructor(
                dict_pointer,
                key_pointer,
                required_value_type(metadata),
                "dict_remove",
                metadata,
            )
        function_name = (
            "cy_dict_remove"
            if instr.opcode == Opcode.DICT_REMOVE
            else "cy_dict_contains"
        )
        result = self._call(
            self._get_global(function_name),
            [dict_pointer, key_pointer],
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(
            destination,
            self._bool_from_i64(result, destination.name),
        )

    def _emit_dict_value_destructor(
        self: DictContainerHost,
        dict_pointer: ContainerIRValueLike,
        key_pointer: ContainerIRValueLike,
        value_type: HirType,
        name: str,
        metadata: DictContainerMetadata,
    ) -> None:
        """Clean up a value to be replaced or removed according to recursive/fixed metadata."""

        self._emit_dict_value_dtor_if_present(
            dict_pointer,
            key_pointer,
            value_type,
            name,
            value_callable_abi=metadata.get("value_callable_abi"),
            value_list_elem_callable_abi=metadata.get("value_list_elem_callable_abi"),
            value_tuple_elem_callable_abis=metadata.get(
                "value_tuple_elem_callable_abis"
            ),
            value_tuple_elem_list_elem_callable_abis=metadata.get(
                "value_tuple_elem_list_elem_callable_abis"
            ),
            value_tuple_elem_tuple_elem_callable_abis=metadata.get(
                "value_tuple_elem_tuple_elem_callable_abis"
            ),
            value_tuple_elem_dict_value_callable_abis=metadata.get(
                "value_tuple_elem_dict_value_callable_abis"
            ),
            callable_storage_abi=dict_value_storage_abi(metadata),
        )
