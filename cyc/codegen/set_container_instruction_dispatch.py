"""Dispatch set MIR instructions and maintain target value metadata."""

from __future__ import annotations

from typing import ClassVar, cast

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.set_container_contracts import (
    SetContainerMetadata,
    projected_set_container_metadata,
    required_destination,
    required_element_type,
    required_lhs,
    set_element_storage_abi,
)
from cyc.codegen.set_container_host import SetContainerHost
from cyc.codegen.target_layout import target_storage_size
from cyc.hir.nodes import HirSetType
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["SetContainerInstructionDispatchMixin"]


def _variable_operand(variable: MirVar | None, role: str) -> MirOperand:
    """Build the operand for a required MIR variable in a set payload."""

    if variable is None:
        raise TypeError(f"set instruction requires {role} variable metadata")
    return MirOperand(kind="var", value=variable)


class SetContainerInstructionDispatchMixin:
    """Map set MIR opcodes to runtime create/copy/query operations."""

    _SET_CONTAINER_OPS: ClassVar[set[Opcode]] = {
        Opcode.SET_NEW,
        Opcode.SET_COPY,
        Opcode.SET_ADD,
        Opcode.SET_ELEM_ADDR,
        Opcode.SET_CONTAINS,
        Opcode.SET_REMOVE,
        Opcode.SET_LEN,
    }

    def _emit_set_container_instr(
        self: SetContainerHost,
        instr: MirInstr,
        metadata: SetContainerMetadata,
    ) -> bool:
        """Emit IR if the instruction belongs to the set family."""

        if instr.opcode not in self._SET_CONTAINER_OPS:
            return False

        metadata = projected_set_container_metadata(metadata)
        if instr.opcode == Opcode.SET_NEW:
            self._emit_set_new(instr, metadata)
            return True
        if instr.opcode == Opcode.SET_COPY:
            self._emit_set_copy(instr, metadata)
            return True
        if instr.opcode == Opcode.SET_ADD:
            self._emit_set_add_instruction(instr, metadata)
            return True
        if instr.opcode == Opcode.SET_ELEM_ADDR:
            self._emit_set_element_address(instr, metadata)
            return True
        if instr.opcode in {Opcode.SET_CONTAINS, Opcode.SET_REMOVE}:
            self._emit_set_membership_mutation(instr, metadata)
            return True
        if instr.opcode == Opcode.SET_LEN:
            destination = required_destination(instr)
            set_pointer = self._get_operand(required_lhs(instr))
            result = self._call(
                self._get_global("cy_set_len"),
                [set_pointer],
                name=destination.name.strip("%"),
            )
            _ = self._bind_mir_var(destination, result)
            return True
        return False

    def _emit_set_new(
        self: SetContainerHost,
        instr: MirInstr,
        metadata: SetContainerMetadata,
    ) -> None:
        """Create set storage and retain initial elements."""

        destination = required_destination(instr)
        element_type = required_element_type(metadata)
        element_storage_abi = set_element_storage_abi(metadata)
        llvm_element_type = self._llvm_set_elem_type_from_meta(metadata)
        def lifecycle_callbacks() -> tuple[
            ContainerIRFunctionLike, ContainerIRFunctionLike, ContainerIRFunctionLike
        ]:
            return (
                self._hash_lifecycle_callbacks_for_type(
                    element_type,
                    callable_storage_abi=element_storage_abi,
                    callable_abi=metadata.get("elem_callable_abi"),
                    tuple_elem_callable_abis=metadata.get("elem_tuple_elem_callable_abis"),
                    tuple_elem_list_elem_callable_abis=metadata.get(
                        "elem_tuple_elem_list_elem_callable_abis"
                    ),
                    tuple_elem_tuple_elem_callable_abis=metadata.get(
                        "elem_tuple_elem_tuple_elem_callable_abis"
                    ),
                    tuple_elem_dict_value_callable_abis=metadata.get(
                        "elem_tuple_elem_dict_value_callable_abis"
                    ),
                )
            )

        hash_function, equality_function, destructor_function = (
            lifecycle_callbacks()
        )
        # Active EH cleanup uses a dtor variant without sibling resume cleanup, selected by runtime on free.
        active_destructor_function = cast(
            ContainerCleanupHost, cast(object, self)
        )._active_cleanup_variant(lambda: lifecycle_callbacks()[2])
        set_pointer = self._call(
            self._get_global("cy_set_create_ex"),
            [
                target_storage_size(self, llvm_element_type),
                self._const_i64(self._hash_key_kind(element_type)),
                hash_function,
                equality_function,
                destructor_function,
                active_destructor_function,
            ],
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(destination, set_pointer)
        destination.mark_cleanup_resource_owned("set")
        self._bind_set_metadata_from_meta(destination, metadata)
        for value_var in metadata.get("values", []):
            value = self._get_operand(_variable_operand(value_var, "value"))
            retained = self._retain_element_for_set(value, value_var, metadata)
            self._emit_set_add(set_pointer, retained, llvm_element_type)

    def _emit_set_copy(
        self: SetContainerHost,
        instr: MirInstr,
        metadata: SetContainerMetadata,
    ) -> None:
        """Copy a set value and bind target ownership and ABI metadata."""

        destination = required_destination(instr)
        source = self._get_operand(required_lhs(instr))
        set_type = metadata.get("type")
        if not isinstance(set_type, HirSetType):
            raise TypeError("SET_COPY requires HirSetType metadata")
        copied = self._emit_set_copy_value(
            source,
            set_type,
            "set_copy",
            callable_storage_abi=set_element_storage_abi(metadata),
            elem_callable_abi=metadata.get("elem_callable_abi"),
            elem_list_elem_callable_abi=metadata.get("elem_list_elem_callable_abi"),
            elem_tuple_elem_callable_abis=metadata.get("elem_tuple_elem_callable_abis"),
            elem_tuple_elem_list_elem_callable_abis=metadata.get(
                "elem_tuple_elem_list_elem_callable_abis"
            ),
            elem_tuple_elem_tuple_elem_callable_abis=metadata.get(
                "elem_tuple_elem_tuple_elem_callable_abis"
            ),
            elem_tuple_elem_dict_value_callable_abis=metadata.get(
                "elem_tuple_elem_dict_value_callable_abis"
            ),
            elem_dict_value_callable_abi=metadata.get("elem_dict_value_callable_abi"),
            elem_dict_value_list_elem_callable_abi=metadata.get(
                "elem_dict_value_list_elem_callable_abi"
            ),
            elem_dict_value_tuple_elem_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_callable_abis"
            ),
            elem_dict_value_tuple_elem_list_elem_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_list_elem_callable_abis"
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_dict_value_callable_abis"
            ),
        )
        _ = self._bind_mir_var(destination, copied)
        destination.mark_cleanup_resource_owned("set")
        self._bind_set_metadata_from_meta(destination, metadata)

    def _emit_set_add_instruction(
        self: SetContainerHost,
        instr: MirInstr,
        metadata: SetContainerMetadata,
    ) -> None:
        """Retain the element for SET_ADD and invoke runtime add."""

        set_pointer = self._get_operand(required_lhs(instr))
        value_var = metadata.get("value")
        value = self._get_operand(_variable_operand(value_var, "value"))
        retained = self._retain_element_for_set(value, value_var, metadata)
        self._emit_set_add(
            set_pointer,
            retained,
            self._llvm_set_elem_type_from_meta(metadata),
        )

    def _retain_element_for_set(
        self: SetContainerHost,
        value: ContainerIRValueLike,
        value_var: MirVar | None,
        metadata: SetContainerMetadata,
    ) -> ContainerIRValueLike:
        """Retain a value to be inserted according to set element metadata."""

        return self._retain_value_for_container_boundary(
            value,
            required_element_type(metadata),
            value_var,
            callable_storage_abi=set_element_storage_abi(metadata),
            clean_callable=metadata.get("elem_callable_abi") == "clean",
            tuple_elem_callable_abis=metadata.get("elem_tuple_elem_callable_abis"),
            tuple_elem_list_elem_callable_abis=metadata.get(
                "elem_tuple_elem_list_elem_callable_abis"
            ),
            tuple_elem_tuple_elem_callable_abis=metadata.get(
                "elem_tuple_elem_tuple_elem_callable_abis"
            ),
            tuple_elem_dict_value_callable_abis=metadata.get(
                "elem_tuple_elem_dict_value_callable_abis"
            ),
            list_elem_callable_abi=metadata.get("elem_list_elem_callable_abi"),
            dict_value_callable_abi=metadata.get("elem_dict_value_callable_abi"),
            dict_value_list_elem_callable_abi=metadata.get(
                "elem_dict_value_list_elem_callable_abi"
            ),
            dict_value_tuple_elem_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_callable_abis"
            ),
            dict_value_tuple_elem_list_elem_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_list_elem_callable_abis"
            ),
            dict_value_tuple_elem_tuple_elem_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
            ),
            dict_value_tuple_elem_dict_value_callable_abis=metadata.get(
                "elem_dict_value_tuple_elem_dict_value_callable_abis"
            ),
        )

    def _emit_set_element_address(
        self: SetContainerHost,
        instr: MirInstr,
        metadata: SetContainerMetadata,
    ) -> None:
        """Project the set element address by stable iteration index."""

        destination = required_destination(instr)
        set_pointer = self._get_operand(required_lhs(instr))
        index = self._coerce_index_to_i64(
            self._get_operand(_variable_operand(metadata.get("index"), "index"))
        )
        raw = self._call(
            self._get_global("cy_set_elem_ref"),
            [set_pointer, index],
            name="set_elem_raw",
        )
        element_storage_abi = set_element_storage_abi(metadata)
        element_pointer_type = self._ptr_to(
            self._llvm_set_elem_type_from_meta(metadata)
        )
        self._bind_set_element_metadata_from_meta(
            destination,
            metadata,
            element_storage_abi,
        )
        value = self._bitcast(
            raw,
            element_pointer_type,
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(destination, value)

    def _emit_set_membership_mutation(
        self: SetContainerHost,
        instr: MirInstr,
        metadata: SetContainerMetadata,
    ) -> None:
        """Emit the temporary element pointer call shared by contains and remove."""

        destination = required_destination(instr)
        set_pointer = self._get_operand(required_lhs(instr))
        value = self._get_operand(_variable_operand(metadata.get("value"), "value"))
        value_pointer = self._emit_temp_ptr(
            value,
            self._llvm_set_elem_type_from_meta(metadata),
            "set_contains_value"
            if instr.opcode == Opcode.SET_CONTAINS
            else "set_remove_value",
        )
        function_name = (
            "cy_set_contains"
            if instr.opcode == Opcode.SET_CONTAINS
            else "cy_set_remove"
        )
        result = self._call(
            self._get_global(function_name),
            [set_pointer, value_pointer],
            name=destination.name.strip("%"),
        )
        _ = self._bind_mir_var(
            destination,
            self._bool_from_i64(result, destination.name),
        )
