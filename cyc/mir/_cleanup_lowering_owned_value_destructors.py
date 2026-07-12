"""Cleanup lowering 的 owned_value_destructors 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.cleanup import (
    HirArrayType,
    HirFuncType,
    HirTupleType,
    HirUnionType,
    HirVariantType,
    MirInstr,
    MirOperand,
    Opcode,
)


class _CleanupLoweringOwnedValueDestructors:
    """封装 MIR cleanup 的 owned_value_destructors 阶段。"""

    def _emit_container_free(self, var_name: str, kind: str, container_type):
        alloc = self._alloc_for_cleanup_name(var_name, container_type)
        if not alloc:
            return
        value_var = self._current_func.new_var(f"{kind}_cleanup")
        value_var.type = container_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value_var,
            lhs=MirOperand(kind='var', value=alloc),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CONTAINER_FREE,
            lhs=MirOperand(kind='var', value=value_var),
            rhs=MirOperand(kind='const', value={
                "kind": kind,
                "type": container_type,
                **self._container_free_callable_metadata(alloc, kind),
            }),
        ))

    def _emit_callable_free(self, var_name: str, callable_type: HirFuncType):
        alloc = self._alloc_for_cleanup_name(var_name, callable_type)
        if not alloc:
            return
        value_var = self._current_func.new_var("callable_cleanup")
        value_var.type = callable_type
        value_var.callable_abi = getattr(alloc, "callable_abi", None)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value_var,
            lhs=MirOperand(kind="var", value=alloc),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALLABLE_FREE,
            lhs=MirOperand(kind="var", value=value_var),
            rhs=MirOperand(kind="const", value={"type": callable_type}),
        ))

    def _emit_iterator_free(self, var_name: str, iterator_type) -> None:
        alloc = self._alloc_for_cleanup_name(var_name, iterator_type)
        if not alloc:
            return
        meta = {
            "type": iterator_type,
            **self._iterator_container_free_callable_metadata(alloc, iterator_type),
        }
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ITERATOR_FREE,
            lhs=MirOperand(kind="var", value=alloc),
            rhs=MirOperand(kind="const", value=meta),
        ))

    def _emit_dict_view_free(self, var_name: str, view_type) -> None:
        alloc = self._alloc_for_cleanup_name(var_name, view_type)
        if not alloc:
            return
        meta = {
            "type": view_type,
            **self._container_free_callable_metadata(alloc, "dict"),
        }
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.DICT_VIEW_FREE,
            lhs=MirOperand(kind="var", value=alloc),
            rhs=MirOperand(kind="const", value=meta),
        ))

    def _iterator_container_free_callable_metadata(self, iterator_var, iterator_type) -> dict[str, object]:
        kind = self._iterator_container_cleanup_kind(iterator_type)
        if kind is None:
            return {}
        return self._container_free_callable_metadata(iterator_var, kind)

    def _iterator_container_cleanup_kind(self, iterator_type) -> str | None:
        if self._is_list_iterator_type(iterator_type):
            return "list"
        if self._is_dict_iterator_type(iterator_type) or self._is_dict_view_iterator_type(iterator_type):
            return "dict"
        if self._is_set_iterator_type(iterator_type):
            return "set"
        return None

    def _emit_variant_destructor(self, var_name: str, variant_type: HirVariantType | HirUnionType) -> None:
        alloc = self._alloc_for_cleanup_name(var_name, variant_type)
        if not alloc:
            return
        self._emit_variant_destructor_for_addr(alloc, variant_type)

    def _emit_variant_destructor_for_addr(self, alloc, variant_type: HirVariantType | HirUnionType) -> None:
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VARIANT_DESTROY,
            lhs=MirOperand(kind="var", value=alloc),
            rhs=MirOperand(kind="const", value={
                "variant_type": variant_type,
                "member_callable_storage_abis": tuple(
                    self._callable_storage_abi_for_clean_signature(member)
                    for member in getattr(variant_type, "members", ())
                ),
            }),
        ))

    def _emit_array_destructor(self, var_name: str, array_type: HirArrayType) -> None:
        alloc = self._alloc_for_cleanup_name(var_name, array_type)
        if not alloc:
            return
        callable_storage_abi = (
            getattr(alloc, "callable_storage_abi", None)
            or self._callable_storage_abi_for_clean_signature(array_type)
        )
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ARRAY_CTOR_CLEANUP,
            lhs=MirOperand(kind="var", value=alloc),
            rhs=MirOperand(kind="const", value={
                "array_type": array_type,
                "callable_storage_abi": callable_storage_abi,
                "constructed_count": self._array_static_size_value(array_type),
                "owns_storage": False,
            }),
        ))

    def _emit_type_object_owned_result_free(self, var_name: str) -> None:
        alloc = self._alloc_for_name(var_name)
        if not alloc:
            return
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.TYPE_OBJECT_OWNED_RESULT_DESTROY,
            lhs=MirOperand(kind="var", value=alloc),
        ))

    def _emit_tuple_destructor(self, var_name: str, tuple_type: HirTupleType) -> None:
        alloc = self._alloc_for_cleanup_name(var_name, tuple_type)
        if not alloc:
            return
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.TUPLE_DESTROY,
            lhs=MirOperand(kind="var", value=alloc),
            rhs=MirOperand(kind="const", value={
                "tuple_type": tuple_type,
                "callable_storage_abi": getattr(alloc, "callable_storage_abi", None),
                "tuple_elem_callable_abis": getattr(alloc, "tuple_elem_callable_abis", None),
                "tuple_elem_list_elem_callable_abis": getattr(alloc, "tuple_elem_list_elem_callable_abis", None),
                "tuple_elem_tuple_elem_callable_abis": getattr(alloc, "tuple_elem_tuple_elem_callable_abis", None),
                "tuple_elem_dict_value_callable_abis": getattr(alloc, "tuple_elem_dict_value_callable_abis", None),
            }),
        ))
