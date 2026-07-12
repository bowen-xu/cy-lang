"""Assignment lowering 的 destructor_before_store 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.assignments import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)


class _AssignmentLoweringDestructorBeforeStore:
    """封装 assignment lowering 的 destructor_before_store 阶段。"""

    def _emit_destructor_for_address(self, addr: MirVar, typ) -> None:
        if self._variant_needs_cleanup(typ):
            self._emit_variant_destructor_for_addr(addr, self._canonical_type(typ))
            return
        if self._tuple_needs_cleanup(typ):
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.TUPLE_DESTROY,
                lhs=MirOperand(kind="var", value=addr),
                rhs=MirOperand(kind="const", value={
                    "tuple_type": self._canonical_type(typ),
                    "callable_storage_abi": getattr(addr, "callable_storage_abi", None),
                    "tuple_elem_callable_abis": getattr(addr, "tuple_elem_callable_abis", None),
                    "tuple_elem_list_elem_callable_abis": getattr(addr, "tuple_elem_list_elem_callable_abis", None),
                    "tuple_elem_tuple_elem_callable_abis": getattr(addr, "tuple_elem_tuple_elem_callable_abis", None),
                    "tuple_elem_dict_value_callable_abis": getattr(addr, "tuple_elem_dict_value_callable_abis", None),
                }),
            ))
            return
        if isinstance(self._canonical_type(typ), HirArrayType):
            array_type = self._canonical_type(typ)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ARRAY_CTOR_CLEANUP,
                lhs=MirOperand(kind="var", value=addr),
                rhs=MirOperand(kind="const", value={
                    "array_type": array_type,
                    "callable_storage_abi": (
                        getattr(addr, "callable_storage_abi", None)
                        or self._callable_storage_abi_for_clean_signature(array_type)
                    ),
                    "constructed_count": self._array_static_size_value(array_type),
                    "owns_storage": False,
                }),
            ))
            return
        if isinstance(self._canonical_type(typ), HirListType):
            value_var = self._current_func.new_var("list_cleanup")
            value_var.type = typ
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=addr),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CONTAINER_FREE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="const", value={
                    "kind": "list",
                    "type": self._canonical_type(typ),
                    **self._container_free_callable_metadata(addr, "list"),
                }),
            ))
            return
        if isinstance(self._canonical_type(typ), HirDictType):
            value_var = self._current_func.new_var("dict_cleanup")
            value_var.type = typ
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=addr),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CONTAINER_FREE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="const", value={
                    "kind": "dict",
                    "type": self._canonical_type(typ),
                    **self._container_free_callable_metadata(addr, "dict"),
                }),
            ))
            return
        if isinstance(self._canonical_type(typ), HirSetType):
            value_var = self._current_func.new_var("set_cleanup")
            value_var.type = typ
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=addr),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CONTAINER_FREE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="const", value={
                    "kind": "set",
                    "type": self._canonical_type(typ),
                    **self._container_free_callable_metadata(addr, "set"),
                }),
            ))
            return
        if isinstance(self._canonical_type(typ), HirFuncType):
            value_var = self._current_func.new_var("callable_cleanup")
            value_var.type = typ
            value_var.callable_abi = getattr(addr, "callable_abi", None)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=addr),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALLABLE_FREE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="const", value={"type": typ}),
            ))
            return
        cls_name = self._class_name_from_type(typ)
        if cls_name is None:
            return
        self._emit_class_destructor_for_addr(addr, cls_name)
