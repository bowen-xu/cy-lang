"""Scoped cleanup lowering for RAII values and owned containers."""

from __future__ import annotations

from cyc.hir.nodes import HirDictType, HirFuncType, HirListType, HirSetType, HirTupleType, HirUnresolvedType, HirVariantType
from cyc.mir.ir import MirInstr, MirOperand, Opcode


class CleanupLoweringMixin:
    """Emit cleanup instructions for scope-owned values."""

    def _emit_pending_destructors(self):
        """Emit scoped cleanup calls for constructed class values and owned containers."""
        if not self._current_func or not self._current_block:
            return
        self._emit_cleanup_range(0, len(self._cleanup_vars))
        self._cleanup_vars.clear()

    def _enter_scope(self):
        """Mark the current cleanup stack length before entering a new scope."""
        self._scope_stack.append(len(self._cleanup_vars))

    def _leave_scope(self):
        """Emit cleanup calls for values created in the current scope, then pop."""
        if not self._scope_stack or not self._current_block:
            return
        saved_len = self._scope_stack.pop()
        current_len = len(self._cleanup_vars)
        if current_len <= saved_len:
            return
        cleaned_start = getattr(self._current_block, "_cleanup_emitted_start", None)
        if self._current_block.terminator is not None and cleaned_start is not None and cleaned_start <= saved_len:
            del self._cleanup_vars[saved_len:current_len]
            return
        self._emit_cleanup_range(saved_len, current_len)
        del self._cleanup_vars[saved_len:current_len]

    def _loop_info(self, merge_label: str, continue_label: str) -> dict:
        return {
            "merge": merge_label,
            "continue": continue_label,
            "cleanup_start": len(self._cleanup_vars),
        }

    def _emit_control_flow_cleanup(self, loop_info: dict) -> None:
        if not self._current_block:
            return
        start = loop_info.get("cleanup_start", len(self._cleanup_vars))
        end = len(self._cleanup_vars)
        if end <= start:
            return
        self._emit_cleanup_range(start, end)
        previous = getattr(self._current_block, "_cleanup_emitted_start", None)
        self._current_block._cleanup_emitted_start = start if previous is None else min(previous, start)

    def _emit_cleanup_range(self, start: int, end: int):
        for idx in range(end - 1, start - 1, -1):
            kind, var_name, metadata = self._cleanup_vars[idx]
            alloc = self._alloc_for_name(var_name)
            if self._cleanup_owner_moved(kind, alloc):
                continue
            if kind == "class":
                self._emit_class_destructor(var_name, metadata)
            elif kind == "variant":
                self._emit_variant_destructor(var_name, metadata)
            elif kind == "tuple":
                self._emit_tuple_destructor(var_name, metadata)
            elif kind in {"list", "dict", "set"}:
                self._emit_container_free(var_name, kind, metadata)
            elif kind == "callable":
                self._emit_callable_free(var_name, metadata)
            elif kind == "iterator":
                self._emit_iterator_free(var_name, metadata)
            elif kind == "dict_view":
                self._emit_dict_view_free(var_name, metadata)
            elif kind == "type_object_owned_result":
                self._emit_type_object_owned_result_free(var_name)

    def _cleanup_range_has_effect(self, start: int, end: int) -> bool:
        cleanup_vars = getattr(self, "_cleanup_vars", [])
        end = min(end, len(cleanup_vars))
        if end <= start:
            return False
        return any(
            self._cleanup_entry_has_effect(kind, var_name, metadata)
            for kind, var_name, metadata in cleanup_vars[start:end]
        )

    def _cleanup_entry_has_effect(self, kind: str, var_name: str, metadata) -> bool:
        alloc = self._alloc_for_name(var_name)
        if self._cleanup_owner_moved(kind, alloc):
            return False
        if kind == "class":
            cls_name = metadata
            if cls_name is None:
                return False
            return self._class_has_cleanup_effect(cls_name)
        return kind in {
            "variant",
            "tuple",
            "list",
            "dict",
            "set",
            "callable",
            "iterator",
            "dict_view",
            "type_object_owned_result",
        }

    def _cleanup_owner_moved(self, kind: str, alloc) -> bool:
        if alloc is None:
            return False
        if kind == "list":
            return bool(getattr(alloc, "_list_moved", False))
        if kind == "dict":
            return bool(getattr(alloc, "_dict_moved", False))
        if kind == "set":
            return bool(getattr(alloc, "_set_moved", False))
        if kind == "callable":
            return bool(getattr(alloc, "_callable_env_moved", False))
        if kind == "tuple":
            return bool(getattr(alloc, "_tuple_env_moved", False))
        return False

    def _emit_class_destructor(self, var_name: str, cls_name: str | None):
        if cls_name is None:
            return
        alloc = self._alloc_for_name(var_name)
        if not alloc:
            return
        self._emit_class_destructor_for_addr(alloc, cls_name)

    def _emit_class_destructor_for_addr(self, alloc, cls_name: str | None):
        if cls_name is None:
            return
        mangled_dtor = f"{cls_name}____del__"
        if mangled_dtor in self._class_methods.get(cls_name, set()):
            dtor_call = self._current_func.new_var("dtor")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL, dest=dtor_call,
                lhs=MirOperand(kind='const', value=mangled_dtor),
                rhs=MirOperand(kind='const', value=[alloc]),
            ))
        if self._class_fields_have_cleanup_effect(cls_name):
            self._emit_class_fields_cleanup_for_addr(alloc, cls_name)

    def _class_has_cleanup_effect(self, cls_name: str, visiting: set[str] | None = None) -> bool:
        if f"{cls_name}____del__" in self._class_methods.get(cls_name, set()):
            return True
        return self._class_fields_have_cleanup_effect(cls_name, visiting)

    def _class_fields_have_cleanup_effect(self, cls_name: str, visiting: set[str] | None = None) -> bool:
        if visiting is None:
            visiting = set()
        if cls_name in visiting:
            return False
        visiting.add(cls_name)
        cls = getattr(self, "_classes", {}).get(cls_name)
        fields = getattr(cls, "_field_types", {}) if cls is not None else {}
        return any(self._type_cleanup_has_effect(field_type, visiting) for field_type in fields.values())

    def _type_cleanup_has_effect(self, typ, visiting: set[str]) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, (HirListType, HirDictType, HirSetType, HirFuncType)):
            return True
        if isinstance(typ, HirTupleType):
            return any(self._type_cleanup_has_effect(element, visiting) for element in typ.elements)
        if isinstance(typ, HirVariantType):
            return any(self._type_cleanup_has_effect(member, visiting) for member in typ.members)
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_classes", {}):
            return self._class_has_cleanup_effect(typ.name, visiting)
        return False

    def _emit_container_free(self, var_name: str, kind: str, container_type):
        alloc = self._alloc_for_name(var_name)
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
                "elem_callable_abi": (
                    getattr(alloc, "list_elem_callable_abi", None)
                    if kind == "list"
                    else getattr(alloc, "set_elem_callable_abi", None)
                    if kind == "set"
                    else None
                ),
                "elem_tuple_elem_callable_abis": (
                    getattr(alloc, "list_elem_tuple_elem_callable_abis", None)
                    if kind == "list"
                    else None
                ),
                "elem_tuple_elem_list_elem_callable_abis": (
                    getattr(alloc, "list_elem_tuple_elem_list_elem_callable_abis", None)
                    if kind == "list"
                    else None
                ),
                "elem_tuple_elem_tuple_elem_callable_abis": (
                    getattr(alloc, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
                    if kind == "list"
                    else None
                ),
                "elem_tuple_elem_dict_value_callable_abis": (
                    getattr(alloc, "list_elem_tuple_elem_dict_value_callable_abis", None)
                    if kind == "list"
                    else None
                ),
                "elem_list_elem_callable_abi": (
                    getattr(alloc, "list_elem_list_elem_callable_abi", None)
                    if kind == "list"
                    else None
                ),
                "elem_dict_value_callable_abi": (
                    getattr(alloc, "list_elem_dict_value_callable_abi", None)
                    if kind == "list"
                    else None
                ),
                "elem_dict_value_list_elem_callable_abi": (
                    getattr(alloc, "list_elem_dict_value_list_elem_callable_abi", None)
                    if kind == "list"
                    else None
                ),
                "elem_dict_value_tuple_elem_callable_abis": (
                    getattr(alloc, "list_elem_dict_value_tuple_elem_callable_abis", None)
                    if kind == "list"
                    else None
                ),
                "elem_dict_value_tuple_elem_list_elem_callable_abis": (
                    getattr(alloc, "list_elem_dict_value_tuple_elem_list_elem_callable_abis", None)
                    if kind == "list"
                    else None
                ),
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis": (
                    getattr(alloc, "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis", None)
                    if kind == "list"
                    else None
                ),
                "elem_dict_value_tuple_elem_dict_value_callable_abis": (
                    getattr(alloc, "list_elem_dict_value_tuple_elem_dict_value_callable_abis", None)
                    if kind == "list"
                    else None
                ),
                "value_callable_abi": getattr(alloc, "dict_value_callable_abi", None) if kind == "dict" else None,
                "value_list_elem_callable_abi": (
                    getattr(alloc, "dict_value_list_elem_callable_abi", None)
                    if kind == "dict"
                    else None
                ),
                "value_tuple_elem_callable_abis": (
                    getattr(alloc, "dict_value_tuple_elem_callable_abis", None)
                    if kind == "dict"
                    else None
                ),
                "value_tuple_elem_list_elem_callable_abis": (
                    getattr(alloc, "dict_value_tuple_elem_list_elem_callable_abis", None)
                    if kind == "dict"
                    else None
                ),
                "value_tuple_elem_tuple_elem_callable_abis": (
                    getattr(alloc, "dict_value_tuple_elem_tuple_elem_callable_abis", None)
                    if kind == "dict"
                    else None
                ),
                "value_tuple_elem_dict_value_callable_abis": (
                    getattr(alloc, "dict_value_tuple_elem_dict_value_callable_abis", None)
                    if kind == "dict"
                    else None
                ),
            }),
        ))

    def _emit_callable_free(self, var_name: str, callable_type: HirFuncType):
        alloc = self._alloc_for_name(var_name)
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
        alloc = self._alloc_for_name(var_name)
        if not alloc:
            return
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ITERATOR_FREE,
            lhs=MirOperand(kind="var", value=alloc),
            rhs=MirOperand(kind="const", value={"type": iterator_type}),
        ))

    def _emit_dict_view_free(self, var_name: str, view_type) -> None:
        alloc = self._alloc_for_name(var_name)
        if not alloc:
            return
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.DICT_VIEW_FREE,
            lhs=MirOperand(kind="var", value=alloc),
            rhs=MirOperand(kind="const", value={"type": view_type}),
        ))

    def _emit_variant_destructor(self, var_name: str, variant_type: HirVariantType) -> None:
        alloc = self._alloc_for_name(var_name)
        if not alloc:
            return
        self._emit_variant_destructor_for_addr(alloc, variant_type)

    def _emit_variant_destructor_for_addr(self, alloc, variant_type: HirVariantType) -> None:
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VARIANT_DESTROY,
            lhs=MirOperand(kind="var", value=alloc),
            rhs=MirOperand(kind="const", value={"variant_type": variant_type}),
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
        alloc = self._alloc_for_name(var_name)
        if not alloc:
            return
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.TUPLE_DESTROY,
            lhs=MirOperand(kind="var", value=alloc),
            rhs=MirOperand(kind="const", value={
                "tuple_type": tuple_type,
                "tuple_elem_callable_abis": getattr(alloc, "tuple_elem_callable_abis", None),
                "tuple_elem_list_elem_callable_abis": getattr(alloc, "tuple_elem_list_elem_callable_abis", None),
                "tuple_elem_tuple_elem_callable_abis": getattr(alloc, "tuple_elem_tuple_elem_callable_abis", None),
                "tuple_elem_dict_value_callable_abis": getattr(alloc, "tuple_elem_dict_value_callable_abis", None),
            }),
        ))

    def _alloc_for_name(self, name: str):
        alloc = self._var_map.get(name)
        if alloc is not None:
            return alloc
        if self._current_func is None:
            return None
        for local in self._current_func.locals:
            if local.name == name:
                return local
        return None

    def _register_owned_container(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirListType):
            self._cleanup_vars.append(("list", name, typ))
        elif isinstance(typ, HirDictType):
            self._cleanup_vars.append(("dict", name, typ))
        elif isinstance(typ, HirSetType):
            self._cleanup_vars.append(("set", name, typ))

    def _register_owned_variant(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if self._variant_needs_cleanup(typ):
            self._cleanup_vars.append(("variant", name, typ))

    def _register_owned_tuple(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirTupleType) and self._tuple_needs_cleanup(typ):
            self._cleanup_vars.append(("tuple", name, typ))

    def _register_owned_callable(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirFuncType):
            self._cleanup_vars.append(("callable", name, typ))

    def _register_owned_iterator(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if (
            self._is_list_iterator_type(typ)
            or self._is_hash_iterator_type(typ)
            or self._is_dict_view_iterator_type(typ)
        ):
            self._cleanup_vars.append(("iterator", name, typ))

    def _register_owned_dict_view(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if self._is_dict_view_type(typ):
            self._cleanup_vars.append(("dict_view", name, typ))

    def _register_owned_type_object_result(self, name: str, typ) -> None:
        if self._is_type_object_owned_result_type(typ):
            self._cleanup_vars.append(("type_object_owned_result", name, None))

    def _is_type_object_owned_result_type(self, typ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirUnresolvedType) and typ.name == "__cy_type_object_owned_result"

    def _variant_has_class_value_member(self, typ) -> bool:
        typ = self._canonical_type(typ)
        if not isinstance(typ, HirVariantType):
            return False
        for member in typ.members:
            member = self._canonical_type(member)
            if isinstance(member, HirUnresolvedType) and member.name in self._class_fields:
                return True
        return False

    def _variant_needs_cleanup(self, typ) -> bool:
        typ = self._canonical_type(typ)
        if not isinstance(typ, HirVariantType):
            return False
        for member in typ.members:
            if self._type_needs_cleanup(member):
                return True
        return False

    def _type_needs_cleanup(self, typ) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return True
        if isinstance(typ, (HirListType, HirDictType, HirSetType, HirFuncType)):
            return True
        if self._is_type_object_owned_result_type(typ):
            return True
        if isinstance(typ, HirTupleType):
            return any(self._type_needs_cleanup(element) for element in typ.elements)
        if isinstance(typ, HirVariantType):
            return self._variant_needs_cleanup(typ)
        return False

    def _tuple_needs_cleanup(self, typ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirTupleType) and any(self._tuple_member_needs_cleanup(element) for element in typ.elements)

    def _tuple_member_needs_cleanup(self, typ) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, (HirFuncType, HirListType)):
            return True
        if isinstance(typ, HirTupleType):
            return self._tuple_needs_cleanup(typ)
        return False

    def _discard_class_cleanup_for_var(self, var) -> None:
        var_name = getattr(var, "name", None)
        if var_name is None:
            return
        self._discard_class_cleanup_for_name(var_name)

    def _discard_class_cleanup_for_name(self, var_name: str) -> None:
        for idx in range(len(self._cleanup_vars) - 1, -1, -1):
            kind, name, _ = self._cleanup_vars[idx]
            if kind == "class" and name == var_name:
                del self._cleanup_vars[idx]
                return
