"""Scoped cleanup lowering for RAII values and owned containers."""

from __future__ import annotations

from cyc.hir.nodes import HirArrayType, HirDictType, HirFuncType, HirListType, HirSetType, HirTupleType, HirUnionType, HirUnresolvedType, HirVariantType
from cyc.hir.type_normalization import is_variant_family_type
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
            previous_cleanup_context = getattr(self, "_active_cleanup_range_context", None)
            self._active_cleanup_range_context = (start, idx)
            try:
                self._emit_cleanup_entry(kind, var_name, metadata)
            finally:
                self._active_cleanup_range_context = previous_cleanup_context

    def _emit_cleanup_entry(self, kind: str, var_name: str, metadata) -> None:
        if kind == "class":
            if isinstance(metadata, dict) and metadata.get("initialized_flag") is not None:
                self._emit_guarded_class_destructor(var_name, metadata.get("class_name"), metadata["initialized_flag"])
            else:
                self._emit_class_destructor(var_name, metadata)
        elif kind == "variant":
            self._emit_variant_destructor(var_name, metadata)
        elif kind == "tuple":
            self._emit_tuple_destructor(var_name, metadata)
        elif kind in {"list", "dict", "set"}:
            self._emit_container_free(var_name, kind, metadata)
        elif kind == "array":
            self._emit_array_destructor(var_name, metadata)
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
            cls_name = metadata.get("class_name") if isinstance(metadata, dict) else metadata
            if cls_name is None:
                return False
            return self._class_has_cleanup_effect(cls_name)
        return kind in {
            "variant",
            "tuple",
            "list",
            "dict",
            "set",
            "array",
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
        if kind == "array":
            return bool(getattr(alloc, "_array_moved", False))
        if kind == "callable":
            return bool(getattr(alloc, "_callable_env_moved", False))
        if kind == "tuple":
            return bool(getattr(alloc, "_tuple_env_moved", False))
        if kind == "variant":
            return bool(getattr(alloc, "_variant_moved", False))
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
        dtor_func = self._class_destructor_function(cls_name)
        if dtor_func is not None:
            self._emit_class_destructor_call(dtor_func, alloc, cls_name)
        if self._class_fields_have_cleanup_effect(cls_name):
            self._emit_class_fields_cleanup_for_addr(alloc, cls_name)

    def _emit_class_destructor_call(self, dtor_func, alloc, cls_name: str) -> None:
        mangled_dtor = self._class_destructor_callee_name(dtor_func, cls_name)
        dtor_call = self._current_func.new_var("dtor")
        if self._class_destructor_may_unwind(dtor_func):
            unwind_label = self._class_destructor_cleanup_range_unwind_label()
            self._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=mangled_dtor),
                args=[alloc],
                dest=dtor_call,
                return_type=None,
                unwind_label=unwind_label,
                may_unwind_for_cleanup=unwind_label is None,
            )
        else:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL, dest=dtor_call,
                lhs=MirOperand(kind='const', value=mangled_dtor),
                rhs=MirOperand(kind='const', value=[alloc]),
            ))

    def _class_destructor_may_unwind(self, dtor_func) -> bool:
        if not self._uses_zero_cost_exceptions():
            return False
        if getattr(self, "_emitting_zero_cost_cleanup_landing", False):
            return False
        may_unwind = getattr(self, "_function_may_unwind_in_zero_cost_context", None)
        if not callable(may_unwind):
            return False
        return bool(may_unwind(dtor_func, set()))

    def _class_destructor_cleanup_range_unwind_label(self) -> str | None:
        context = getattr(self, "_active_cleanup_range_context", None)
        if context is None or getattr(self, "_emitting_zero_cost_cleanup_landing", False):
            return None
        cleanup_label = getattr(self, "_zero_cost_remaining_cleanup_unwind_label", None)
        if not callable(cleanup_label):
            return None
        start, current_index = context
        return cleanup_label(start, current_index)

    def _class_has_cleanup_effect(self, cls_name: str, visiting: set[str] | None = None) -> bool:
        if self._class_destructor_function_name(cls_name) is not None:
            return True
        return self._class_fields_have_cleanup_effect(cls_name, visiting)

    def _class_destructor_function_name(self, cls_name: str) -> str | None:
        dtor_func = self._class_destructor_function(cls_name)
        if dtor_func is None:
            return None
        return self._class_destructor_callee_name(dtor_func, cls_name)

    def _class_destructor_function(self, cls_name: str):
        cls = getattr(self, "_classes", {}).get(cls_name)
        if cls is None:
            return None
        for member in getattr(cls, "members", ()):
            if getattr(member, "name", None) == "__del__" or getattr(member, "source_name", None) == "__del__":
                return member
        return None

    def _class_destructor_callee_name(self, dtor_func, cls_name: str) -> str:
        lowered_name = getattr(self, "_lowered_function_name", None)
        if lowered_name is not None:
            return lowered_name(dtor_func)
        owner = getattr(dtor_func, "_owner_class_name", cls_name)
        return f"{owner}____del__"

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
        if isinstance(typ, HirArrayType):
            return self._type_cleanup_has_effect(typ.inner, visiting)
        if isinstance(typ, HirTupleType):
            return any(self._type_cleanup_has_effect(element, visiting) for element in typ.elements)
        if is_variant_family_type(typ):
            return any(self._type_cleanup_has_effect(member, visiting) for member in typ.members)
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_classes", {}):
            return self._class_has_cleanup_effect(typ.name, visiting)
        return False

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

    def _alloc_for_cleanup_name(self, name: str, expected_type):
        alloc = self._alloc_for_name(name)
        if self._cleanup_alloc_matches_type(alloc, expected_type):
            return alloc
        if self._current_func is None or name.startswith("%"):
            return alloc
        for local_name in (f"%{name}_addr", f"%{name}"):
            for local in self._current_func.locals:
                if local.name == local_name and self._cleanup_alloc_matches_type(local, expected_type):
                    return local
        return alloc

    def _cleanup_alloc_matches_type(self, alloc, expected_type) -> bool:
        if alloc is None or expected_type is None:
            return True
        alloc_type = getattr(alloc, "type", None)
        if alloc_type is None:
            return True
        return repr(self._canonical_type(alloc_type)) == repr(self._canonical_type(expected_type))

    def _register_owned_container(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirListType):
            self._cleanup_vars.append(("list", name, typ))
        elif isinstance(typ, HirDictType):
            self._cleanup_vars.append(("dict", name, typ))
        elif isinstance(typ, HirSetType):
            self._cleanup_vars.append(("set", name, typ))

    def _register_owned_array(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirArrayType) and self._type_needs_cleanup(typ):
            self._cleanup_vars.append(("array", name, typ))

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
        if not is_variant_family_type(typ):
            return False
        for member in typ.members:
            member = self._canonical_type(member)
            if isinstance(member, HirUnresolvedType) and member.name in self._class_fields:
                return True
        return False

    def _variant_needs_cleanup(self, typ) -> bool:
        typ = self._canonical_type(typ)
        if not is_variant_family_type(typ):
            return False
        for member in typ.members:
            if self._type_needs_cleanup(member):
                return True
        return False

    def _type_needs_cleanup(self, typ) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return True
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_external_dependency_value_type_names", set()):
            return True
        if isinstance(typ, (HirListType, HirDictType, HirSetType, HirFuncType)):
            return True
        if self._is_type_object_owned_result_type(typ):
            return True
        if isinstance(typ, HirArrayType):
            return self._type_needs_cleanup(typ.inner)
        if isinstance(typ, HirTupleType):
            return any(self._type_needs_cleanup(element) for element in typ.elements)
        if is_variant_family_type(typ):
            return self._variant_needs_cleanup(typ)
        return False

    def _tuple_needs_cleanup(self, typ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirTupleType) and any(self._type_needs_cleanup(element) for element in typ.elements)

    def _tuple_member_needs_cleanup(self, typ) -> bool:
        return self._type_needs_cleanup(typ)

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

    def _guard_class_cleanup_for_name(self, var_name: str):
        for idx in range(len(self._cleanup_vars) - 1, -1, -1):
            kind, name, metadata = self._cleanup_vars[idx]
            if kind != "class" or name != var_name:
                continue
            if isinstance(metadata, dict) and metadata.get("initialized_flag") is not None:
                return metadata["initialized_flag"]
            flag = self._alloc_bool(f"{var_name}_initialized")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=True, type=flag.type),
                rhs=MirOperand(kind="var", value=flag),
            ))
            self._cleanup_vars[idx] = (
                kind,
                name,
                {
                    "class_name": metadata,
                    "initialized_flag": flag,
                },
            )
            return flag
        return None

    def _emit_registered_cleanup_before_store(self, var_name: str):
        for idx in range(len(self._cleanup_vars) - 1, -1, -1):
            kind, name, metadata = self._cleanup_vars[idx]
            if name != var_name:
                continue
            alloc = self._alloc_for_name(var_name)
            if self._cleanup_owner_moved(kind, alloc):
                return None
            if kind == "class":
                if isinstance(metadata, dict) and metadata.get("initialized_flag") is not None:
                    flag = metadata["initialized_flag"]
                    self._emit_guarded_class_destructor(var_name, metadata.get("class_name"), flag)
                    self._store_class_cleanup_initialized_flag(flag, False)
                    return flag
                self._emit_class_destructor(var_name, metadata)
                return None
            if kind == "variant":
                self._emit_variant_destructor(var_name, metadata)
            elif kind == "tuple":
                self._emit_tuple_destructor(var_name, metadata)
            elif kind in {"list", "dict", "set"}:
                self._emit_container_free(var_name, kind, metadata)
            elif kind == "array":
                self._emit_array_destructor(var_name, metadata)
            elif kind == "callable":
                self._emit_callable_free(var_name, metadata)
            elif kind == "iterator":
                self._emit_iterator_free(var_name, metadata)
            elif kind == "dict_view":
                self._emit_dict_view_free(var_name, metadata)
            elif kind == "type_object_owned_result":
                self._emit_type_object_owned_result_free(var_name)
            return None
        return None

    def _mark_cleanup_owner_reinitialized(self, var_name: str) -> None:
        alloc = self._alloc_for_name(var_name)
        if alloc is None:
            return
        for attr in (
            "_list_moved",
            "_dict_moved",
            "_set_moved",
            "_array_moved",
            "_callable_env_moved",
            "_tuple_env_moved",
            "_variant_moved",
        ):
            if hasattr(alloc, attr):
                setattr(alloc, attr, False)

    def _store_class_cleanup_initialized_flag(self, flag, value: bool) -> None:
        if flag is None:
            return
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="const", value=value, type=flag.type),
            rhs=MirOperand(kind="var", value=flag),
        ))

    def _emit_guarded_class_destructor(self, var_name: str, class_name: str | None, initialized_flag) -> None:
        if class_name is None:
            return
        flag_value = self._current_func.new_var(f"{var_name}_cleanup_initialized")
        flag_value.type = initialized_flag.type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=flag_value,
            lhs=MirOperand(kind="var", value=initialized_flag),
        ))
        cleanup_block = self._current_func.new_block(f"{var_name}_guarded_cleanup")
        next_block = self._current_func.new_block("guarded_cleanup_next")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=(cleanup_block.label, next_block.label)),
        )
        self._current_block = cleanup_block
        self._emit_class_destructor(var_name, class_name)
        cleanup_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_block.label),
        )
        self._current_block = next_block
