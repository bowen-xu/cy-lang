"""MIR class cleanup guards and pre-overwrite cleanup."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirLiteral,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.cleanup_contract import (
    AggregateCleanupMetadata,
    ClassCleanupMetadata,
    CleanupEntry,
    CleanupLoweringContext,
    init_array_elem_guard_flags,
    init_class_field_guard_flags,
    mir_hir_type,
    required_class_cleanup_metadata,
    required_current_block,
    required_current_function,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["CleanupGuardedClassLoweringMixin"]


def _ensure_class_field_guard_state(
    host: CleanupLoweringContext,
    variable_name: str,
    class_name: str,
    *,
    initialized: bool = True,
) -> tuple[MirVar, MirVar, str] | None:
    """Allocate or reuse per-field initialization bitmaps and descriptors for local classes undergoing in-place field replacement."""

    allocation = host._alloc_for_name(variable_name)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
    if allocation is None:
        return None
    if (
        variable_name not in host._field_assigned_names  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
        and allocation.name not in host._class_field_guard_state  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
    ):
        return None
    if not host._class_fields_have_cleanup_effect(class_name):  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
        return None
    field_indexes = host._class_fields.get(class_name, {})  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
    field_count = len(field_indexes)
    if field_count <= 0:
        return None
    class_type = mir_hir_type(allocation) or HirUnresolvedType(name=class_name)
    existing = host._class_field_guard_state.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
    if existing is None:
        function = required_current_function(host._current_func)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
        entry = function.entry_block or required_current_block(host._current_block)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        flags_type = HirArrayType(
            inner=bool_type, size=HirLiteral(value=field_count, kind="int")
        )
        desc_type = HirTupleType(
            elements=[HirRefType(inner=class_type), HirRefType(inner=flags_type)]
        )
        flags_alloc = function.new_var(f"{variable_name}_field_flags")
        flags_alloc.type = flags_type
        desc_alloc = function.new_var(f"{variable_name}_field_guard_desc")
        desc_alloc.type = desc_type
        insert_idx = 0
        while insert_idx < len(entry.instructions):
            inst = entry.instructions[insert_idx]
            if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
                break
            insert_idx += 1
        entry.instructions.insert(
            insert_idx, MirInstr(opcode=Opcode.ALLOCA, dest=flags_alloc)
        )
        entry.instructions.insert(
            insert_idx + 1, MirInstr(opcode=Opcode.ALLOCA, dest=desc_alloc)
        )
        existing = (flags_alloc, desc_alloc, class_name)
        host._class_field_guard_state[allocation.name] = existing  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
    if initialized:
        flags_alloc, desc_alloc, _ = existing
        init_class_field_guard_flags(
            required_current_function(host._current_func),  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
            required_current_block(host._current_block),  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
            allocation,
            flags_alloc,
            desc_alloc,
            class_type,
            field_count,
        )
    return existing


class CleanupGuardedClassLoweringMixin:
    """Maintain class initialization guards and run cleanup before overwriting storage."""

    def _new_cleanup_owner_flag(
        self: CleanupLoweringContext, variable_name: str, *, initialized: bool = True
    ) -> MirVar:
        """Create a cross-control-flow owner initialization flag."""
        function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
        flag = function.new_var(f"{variable_name}_initialized")
        flag.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        entry = function.entry_block or required_current_block(
            self._current_block  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
        )
        index = 0
        while index < len(entry.instructions):
            instruction = entry.instructions[index]
            if (
                not isinstance(instruction, MirInstr)
                or instruction.opcode != Opcode.ALLOCA
            ):
                break
            index += 1
        entry.instructions.insert(index, MirInstr(opcode=Opcode.ALLOCA, dest=flag))
        entry.instructions.insert(
            index + 1,
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=False, type=mir_hir_type(flag)),
                rhs=MirOperand(kind="var", value=flag),
            ),
        )
        if initialized:
            self._store_class_cleanup_initialized_flag(flag, True)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
        return flag

    def _register_initialized_class_cleanup(
        self: CleanupLoweringContext,
        variable_name: str,
        class_name: str,
        *,
        initialized: bool = True,
    ) -> None:
        """Establish cross-control-flow initialization state for a local class."""
        field_guard = _ensure_class_field_guard_state(
            self, variable_name, class_name, initialized=initialized
        )
        if self._dynamic_cleanup_stack is not None:  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
            allocation = self._alloc_for_name(variable_name)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
            if allocation is not None and self._class_has_cleanup_effect(class_name):  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
                slot_var = self._dynamic_slot_var_for_alloc(allocation)  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
                if initialized:
                    self._emit_dynamic_cleanup_push(  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
                        ptr_var=field_guard[1] if field_guard is not None else allocation,
                        kind="class",
                        hir_type=mir_hir_type(allocation),
                        class_name=class_name,
                        owns_heap=False,
                        guarded_fields=field_guard is not None,
                        slot_var=slot_var,
                    )
                if variable_name.startswith("%") or not any(
                    entry.kind == "class" and entry.variable_name == variable_name
                    for entry in self._cleanup_vars  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
                ):
                    self._cleanup_vars.append(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                        CleanupEntry(
                            "class",
                            variable_name,
                            ClassCleanupMetadata(class_name, None),
                        )
                    )
            return
        flag = self._new_cleanup_owner_flag(variable_name, initialized=initialized)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
        self._cleanup_vars.append(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
            CleanupEntry("class", variable_name, ClassCleanupMetadata(class_name, flag))
        )

    def _guard_class_cleanup_for_name(
        self: CleanupLoweringContext,
        variable_name: str,
    ) -> MirVar | None:
        # Cross-responsibility host contract.
        cleanup_vars = self._cleanup_vars  # pyright: ignore[reportPrivateUsage]
        for index in range(len(cleanup_vars) - 1, -1, -1):
            entry = cleanup_vars[index]
            if entry.kind != "class" or entry.variable_name != variable_name:
                continue
            metadata = required_class_cleanup_metadata(entry)
            if metadata.initialized_flag is not None:
                return metadata.initialized_flag

            # Cross-responsibility host contract.
            flag = self._alloc_bool(  # pyright: ignore[reportPrivateUsage]
                f"{variable_name}_initialized"
            )
            # Cross-responsibility host contract.
            self._store_class_cleanup_initialized_flag(  # pyright: ignore[reportPrivateUsage]
                flag, True
            )
            cleanup_vars[index] = CleanupEntry(
                kind="class",
                variable_name=variable_name,
                metadata=ClassCleanupMetadata(
                    class_name=metadata.class_name,
                    initialized_flag=flag,
                ),
            )
            return flag
        return None

    def _emit_registered_cleanup_before_store(
        self: CleanupLoweringContext,
        variable_name: str,
    ) -> MirVar | None:
        if self._dynamic_cleanup_stack is not None:  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
            allocation = self._alloc_for_name(variable_name)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
            if allocation is not None:
                slot_var = self._dynamic_slot_vars.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                if slot_var is not None:
                    self._emit_dynamic_cleanup_destroy_slot(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                        slot_var, active_unwind=False
                    )
                    return None
        # Cross-responsibility host contract.
        cleanup_vars = self._cleanup_vars  # pyright: ignore[reportPrivateUsage]
        for entry in reversed(cleanup_vars):
            if entry.variable_name != variable_name:
                continue
            # Cross-responsibility host contract.
            allocation = self._alloc_for_name(  # pyright: ignore[reportPrivateUsage]
                variable_name
            )
            # Cross-responsibility host contract.
            if self._cleanup_owner_moved(  # pyright: ignore[reportPrivateUsage]
                entry.kind, allocation
            ):
                return None
            if entry.kind != "class":
                # Cross-responsibility host contract.
                self._emit_cleanup_entry(  # pyright: ignore[reportPrivateUsage]
                    entry
                )
                return None

            metadata = required_class_cleanup_metadata(entry)
            if metadata.initialized_flag is None:
                # Cross-responsibility host contract.
                self._emit_class_destructor(  # pyright: ignore[reportPrivateUsage]
                    variable_name, metadata.class_name
                )
                return None
            # Cross-responsibility host contract.
            self._emit_guarded_class_destructor(  # pyright: ignore[reportPrivateUsage]
                variable_name,
                metadata.class_name,
                metadata.initialized_flag,
            )
            # Cross-responsibility host contract.
            self._store_class_cleanup_initialized_flag(  # pyright: ignore[reportPrivateUsage]
                metadata.initialized_flag,
                False,
            )
            return metadata.initialized_flag
        return None

    def _mark_cleanup_owner_reinitialized(
        self: CleanupLoweringContext,
        variable_name: str,
        *,
        push_dynamic_slot: bool = True,
    ) -> None:
        # Cross-responsibility host contract.
        allocation = self._alloc_for_name(  # pyright: ignore[reportPrivateUsage]
            variable_name
        )
        if allocation is not None:
            allocation.reset_cleanup_ownership_transfers()
            guard = self._array_elem_guard_state.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
            if guard is not None:
                arr_type = self._canonical_type(mir_hir_type(allocation))  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                if isinstance(arr_type, HirArrayType):
                    flags_alloc, desc_alloc = guard
                    init_array_elem_guard_flags(
                        required_current_function(self._current_func),  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                        required_current_block(self._current_block),  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                        allocation,
                        flags_alloc,
                        desc_alloc,
                        arr_type,
                        self._array_static_size_value(arr_type),  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                    )
            field_guard = self._class_field_guard_state.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
            if field_guard is not None:
                f_flags, f_desc, f_cls = field_guard
                f_count = len(self._class_fields.get(f_cls, {}))  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                if f_count > 0:
                    init_class_field_guard_flags(
                        required_current_function(self._current_func),  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                        required_current_block(self._current_block),  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                        allocation,
                        f_flags,
                        f_desc,
                        mir_hir_type(allocation) or HirUnresolvedType(name=f_cls),
                        f_count,
                    )
        if (
            push_dynamic_slot
            and self._dynamic_cleanup_stack is not None  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
            and allocation is not None
        ):
            slot_var = self._dynamic_slot_vars.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
            if slot_var is not None:
                for entry in reversed(self._cleanup_vars):  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                    if entry.variable_name != variable_name:
                        continue
                    if entry.kind == "class":
                        class_meta = required_class_cleanup_metadata(entry)
                        f_guard = self._class_field_guard_state.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                        self._emit_dynamic_cleanup_push(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                            ptr_var=f_guard[1] if f_guard is not None else allocation,
                            kind="class",
                            hir_type=mir_hir_type(allocation),
                            class_name=class_meta.class_name,
                            owns_heap=False,
                            guarded_fields=f_guard is not None,
                            slot_var=slot_var,
                        )
                    else:
                        value_type = (
                            entry.metadata.value_type
                            if isinstance(entry.metadata, AggregateCleanupMetadata)
                            else entry.metadata
                            if not isinstance(entry.metadata, str)
                            else mir_hir_type(allocation)
                        )
                        array_guard = (
                            self._array_elem_guard_state.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                            if entry.kind == "array"
                            else None
                        )
                        push_type = (
                            mir_hir_type(allocation)
                            if isinstance(value_type, ClassCleanupMetadata)
                            else value_type
                        )
                        self._emit_dynamic_cleanup_push(  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                            ptr_var=array_guard[1] if array_guard is not None else allocation,
                            kind=entry.kind,
                            hir_type=push_type,
                            owns_heap=False,
                            guarded_elements=array_guard is not None,
                            slot_var=slot_var,
                        )
                    return
        for entry in reversed(self._cleanup_vars):  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
            if (
                entry.variable_name == variable_name
                and isinstance(
                    entry.metadata, (AggregateCleanupMetadata, ClassCleanupMetadata)
                )
            ):
                self._store_class_cleanup_initialized_flag(entry.metadata.initialized_flag, True)  # pyright: ignore[reportPrivateUsage]  # narrow cleanup host
                break

    def _store_class_cleanup_initialized_flag(
        self: CleanupLoweringContext,
        flag: MirVar | None,
        value: bool,
    ) -> None:
        if flag is None:
            return
        current_block = required_current_block(
            self._current_block  # pyright: ignore[reportPrivateUsage]  # cross-responsibility host contract
        )
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(
                    kind="const",
                    value=value,
                    type=mir_hir_type(flag),
                ),
                rhs=MirOperand(kind="var", value=flag),
            )
        )

    def _emit_guarded_class_destructor(
        self: CleanupLoweringContext,
        variable_name: str,
        class_name: str | None,
        initialized_flag: MirVar,
    ) -> None:
        if class_name is None:
            return
        current_function = required_current_function(
            self._current_func  # pyright: ignore[reportPrivateUsage]  # cross-responsibility host contract
        )
        current_block = required_current_block(
            self._current_block  # pyright: ignore[reportPrivateUsage]  # cross-responsibility host contract
        )
        flag_value = current_function.new_var(f"{variable_name}_cleanup_initialized")
        flag_value.type = mir_hir_type(initialized_flag)
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=flag_value,
                lhs=MirOperand(kind="var", value=initialized_flag),
            )
        )

        cleanup_block = current_function.new_block(f"{variable_name}_guarded_cleanup")
        next_block = current_function.new_block("guarded_cleanup_next")
        current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(
                kind="const",
                value=(cleanup_block.label, next_block.label),
            ),
        )

        self._set_current_block(  # pyright: ignore[reportPrivateUsage]  # cross-responsibility host contract
            cleanup_block
        )
        # Once destruction starts, the same storage cannot be cleaned up again on failure.
        # Cross-responsibility host contract.
        self._store_class_cleanup_initialized_flag(  # pyright: ignore[reportPrivateUsage]
            initialized_flag, False
        )
        self._emit_class_destructor(  # pyright: ignore[reportPrivateUsage]  # Narrow cleanup host
            variable_name, class_name
        )
        # Cross-responsibility host contract.
        active_block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]
        active_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_block.label),
        )
        self._set_current_block(  # pyright: ignore[reportPrivateUsage]  # Cross-responsibility host contract
            next_block
        )
