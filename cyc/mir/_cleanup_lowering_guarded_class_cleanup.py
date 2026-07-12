"""Cleanup lowering 的 guarded_class_cleanup 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.cleanup import (
    MirInstr,
    MirOperand,
    Opcode,
)


class _CleanupLoweringGuardedClassCleanup:
    """封装 MIR cleanup 的 guarded_class_cleanup 阶段。"""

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
