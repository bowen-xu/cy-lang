"""MIR match case binding and narrowed storage lowering."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.match_narrowing import match_expr_key
from cyc.hir.nodes import (
    HirFuncType,
    HirMatch,
    HirMatchCase,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
)
from cyc.hir.type_identity import semantic_types_equal
from cyc.mir.assignment_value_staging import (
    DynamicSlotOwnedReplacementHost,
    OwnedAssignmentStagingHost,
    emit_conditional_retired_destructor,
    replace_dynamic_slot_throwing_owned_value,
    replace_throwing_owned_value,
    staged_owned_assignment,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_contract import mir_hir_type
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.match_control_flow_host import MatchControlFlowHost

if TYPE_CHECKING:

    class _MatchBindingHost(Protocol):
        """Declare the minimal static collaboration contract required for match binding."""

        _current_func: MirFunction

        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        @property
        def _var_map(self) -> dict[str, MirVar]: ...
        @_var_map.setter
        def _var_map(self, value: dict[str, MirVar]) -> None: ...
        @property
        def _match_narrowing_stack(self) -> list[dict[str, MirVar | None]]: ...
        @property
        def _dynamic_cleanup_stack(self) -> MirVar | None: ...
        @property
        def _dynamic_slot_vars(self) -> dict[str, MirVar]: ...

        def _module_global_for_decl(self, decl: HirVarDecl) -> MirVar | None: ...
        def _register_uninitialized_owned_local(
            self, name: str, value_type: HirType | None
        ) -> None: ...
        def _has_registered_cleanup_owner(self, name: str) -> bool: ...
        def _emit_registered_cleanup_before_store(
            self, name: str
        ) -> MirVar | None: ...
        def _mark_cleanup_owner_reinitialized(
            self, variable_name: str, *, push_dynamic_slot: bool = True
        ) -> None: ...
        def _store_class_cleanup_initialized_flag(
            self, flag_var: MirVar | None, value: bool
        ) -> None: ...
        def _emit_destructor_for_address(
            self, addr: MirVar, value_type: HirType | None
        ) -> None: ...
        def _sync_assignment_callable_storage_metadata(
            self, target: MirVar, value: MirVar
        ) -> None: ...
        def _commit_match_binding_value(
            self,
            bind_name: str,
            bind_type: HirType,
            value: MirVar,
            *,
            bind_decl: HirVarDecl | None = None,
        ) -> None: ...
        def _commit_match_binding_from_addr(
            self,
            bind_name: str,
            bind_type: HirType,
            value_addr: MirVar,
            *,
            bind_decl: HirVarDecl | None = None,
        ) -> None: ...

        def _bind_match_tuple_case_value(
            self,
            stmt: HirMatch,
            subject_slot: MirVar,
            subject_type: HirType,
            case: HirMatchCase,
        ) -> None: ...

        def _bind_match_class_case_value(
            self,
            subject_slot: MirVar,
            subject_type: HirType,
            case: HirMatchCase,
        ) -> None: ...

        def _lower_match_binding_subject_addr(
            self, subject_slot: MirVar, bind_type: HirType, case: HirMatchCase
        ) -> MirVar | None: ...

        def _lower_match_binding_addr(
            self,
            stmt: HirMatch,
            subject_slot: MirVar,
            bind_type: HirType,
            case: HirMatchCase,
        ) -> MirVar | None: ...

        def _copy_callable_storage_abi(
            self, target: MirVar, source: MirVar
        ) -> None: ...

        def _mark_match_binding_clean_callable_value(
            self, var: MirVar, bind_type: HirType
        ) -> None: ...

        def _lower_match_binding_value(
            self, stmt: HirMatch, subject_value: MirVar, bind_type: HirType
        ) -> MirVar: ...

        def _tuple_match_case_type(
            self, subject_type: HirType, case: HirMatchCase
        ) -> HirType | None: ...

        def _class_match_case_type(
            self, subject_type: HirType, case: HirMatchCase
        ) -> HirType | None: ...

        def _class_match_subject_addr(
            self, subject_slot: MirVar, subject_type: HirType, bind_type: HirType
        ) -> MirVar: ...

        def _match_case_narrowed_subject_name(
            self, case: HirMatchCase
        ) -> str | None: ...

        def _canonical_type(self, typ: HirType) -> HirType: ...
        def _type_matches(self, actual: HirType, expected: HirType) -> bool: ...
        def _mark_clean_callable_storage_abi(
            self, variable: MirVar, value_type: HirType | None
        ) -> None: ...
        def _callable_storage_abi_for_clean_signature(
            self, value_type: HirType | None
        ) -> CallableStorageAbi | None: ...

        def _variant_member_index(
            self, variant_type: HirVariantType, member_type: HirType
        ) -> int | None: ...

        def _lower_match_binding_value_for_subject_type(
            self,
            subject_type: HirType,
            subject_value: MirVar,
            bind_type: HirType,
        ) -> MirVar: ...

        def _lower_variant_subset_binding_value(
            self,
            subject_type: HirVariantType,
            subject_value: MirVar,
            bind_type: HirVariantType,
        ) -> MirVar: ...

        def _match_binding_callable_storage_metadata(
            self, bind_type: HirType
        ) -> dict[str, object]: ...

        def _class_name_from_type(self, typ: HirType) -> str | None: ...
        def _is_class_value_variant_member(self, member_type: HirType) -> bool: ...

        def _variant_method_receiver_class(
            self, member_type: HirType | None
        ) -> str | None: ...

else:

    class _MatchBindingHost:
        """Static host placeholder not instantiated at runtime."""


__all__: list[str] = ["MatchBindingLoweringMixin"]


def _collect_match_binding_decls(
    case: HirMatchCase, out: list[HirVarDecl]
) -> None:
    """Collect match pattern binding declarations in deterministic source order."""

    if isinstance(case.bind_decl, HirVarDecl):
        out.append(case.bind_decl)
    for child in (*case.pattern_elements, *case.pattern_fields):
        _collect_match_binding_decls(child, out)


def _allocate_entry_match_binding_slot(
    host: _MatchBindingHost,
    bind_name: str,
    bind_type: HirType,
    *,
    is_case_local: bool = False,
) -> MirVar:
    """Allocate a match binding slot in the entry block."""

    canonical_type = host._canonical_type(bind_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
    struct_hint = host._class_name_from_type(canonical_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
    function = host._current_func  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
    alloc = MirVar(name=f"%{bind_name}_addr", type=canonical_type, type_hint=struct_hint)
    used_names = {local.name for local in (*function.params, *function.locals)}
    if alloc.name in used_names:
        base_name = alloc.name
        suffix = len(function.locals)
        while alloc.name in used_names:
            alloc.name = f"{base_name}__cy_scope{suffix}"
            suffix += 1
    function.locals.append(alloc)
    entry = function.entry_block or host._current_block  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
    insert_at = 0
    while insert_at < len(entry.instructions):
        instruction = entry.instructions[insert_at]
        if not isinstance(instruction, MirInstr) or instruction.opcode != Opcode.ALLOCA:
            break
        insert_at += 1
    entry.instructions.insert(insert_at, MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
    host._mark_clean_callable_storage_abi(alloc, canonical_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
    host._mark_match_binding_clean_callable_value(alloc, canonical_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
    host._var_map[bind_name] = alloc  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
    cleanup_name = alloc.name if is_case_local else bind_name
    host._register_uninitialized_owned_local(cleanup_name, canonical_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
    return alloc


class MatchBindingLoweringMixin(MatchControlFlowHost):
    """Lower match bindings while consuming the shared control-flow host."""

    @override
    def _preallocate_match_binding_locals(
        self: _MatchBindingHost,
        stmt: HirMatch,
    ) -> None:
        """Preallocate entry-block storage slots for new function-scoped match bindings."""

        decls: list[HirVarDecl] = []
        for case in stmt.cases:
            _collect_match_binding_decls(case, decls)
        for decl in decls:
            if (
                decl.is_redefinition
                or decl.is_case_local_match_binding
                or decl.name in self._var_map  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            ):
                continue
            decl_type = decl.resolved_type or decl.type_annotation
            if decl_type is None:
                continue
            _ = _allocate_entry_match_binding_slot(self, decl.name, decl_type)

    @override
    def _commit_match_binding_value(
        self: _MatchBindingHost,
        bind_name: str,
        bind_type: HirType,
        value: MirVar,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None:
        """Store a match pattern value into its function-scoped slot with full ownership semantics."""

        is_case_local = bool(
            bind_decl is not None and bind_decl.is_case_local_match_binding
        )
        alloc = self._var_map.get(bind_name)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        if alloc is None and bind_decl is not None and bind_decl.is_redefinition:
            target = bind_decl.redefined_target
            if isinstance(target, HirVarDecl) and target.is_global:
                alloc = self._module_global_for_decl(target)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        if alloc is None:
            alloc = _allocate_entry_match_binding_slot(
                self,
                bind_name,
                bind_type,
                is_case_local=is_case_local,
            )

        raw_alloc_type = mir_hir_type(alloc)
        alloc_type = (
            self._canonical_type(raw_alloc_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            if raw_alloc_type is not None
            else self._canonical_type(bind_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        )
        canonical_bind = self._canonical_type(bind_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        store_value = value
        if (
            isinstance(alloc_type, HirVariantType)
            and not semantic_types_equal(alloc_type, canonical_bind)
        ):
            selected_index = self._variant_member_index(alloc_type, canonical_bind)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            if selected_index is None:
                raise TypeError(
                    f"match binding type {canonical_bind} is not a member of {alloc_type}"
                )
            boxed = self._current_func.new_var("match_bind_variant")  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            boxed.type = alloc_type
            self._copy_callable_storage_abi(boxed, value)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
                MirInstr(
                    opcode=Opcode.VARIANT_NEW,
                    dest=boxed,
                    lhs=MirOperand(kind="var", value=value),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "variant_type": alloc_type,
                            "selected_index": selected_index,
                            "value_type": canonical_bind,
                        },
                    ),
                )
            )
            store_value = boxed

        self._mark_clean_callable_storage_abi(store_value, alloc_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        self._mark_match_binding_clean_callable_value(store_value, alloc_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        cleanup_name = alloc.name if is_case_local else bind_name
        has_cleanup = self._has_registered_cleanup_owner(cleanup_name)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        uses_dynamic_slot = (
            self._dynamic_cleanup_stack is not None  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            and alloc.name in self._dynamic_slot_vars  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        )
        staged_type = alloc_type if has_cleanup else None
        staging_host = cast(OwnedAssignmentStagingHost, cast(object, self))
        dynamic_host = cast(DynamicSlotOwnedReplacementHost, cast(object, self))
        retired = None
        dynamic_retired: tuple[MirVar, MirVar] | None = None
        initialized_flag = None
        with staged_owned_assignment(
            staging_host, store_value, staged_type
        ) as staged_value:
            if has_cleanup:
                if uses_dynamic_slot:
                    dynamic_retired = replace_dynamic_slot_throwing_owned_value(
                        dynamic_host, cleanup_name, alloc, staged_value, staged_type
                    )
                else:
                    retired = replace_throwing_owned_value(
                        staging_host, alloc, staged_value, staged_type
                    )
            if dynamic_retired is None and retired is None:
                initialized_flag = self._emit_registered_cleanup_before_store(cleanup_name)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            if dynamic_retired is None:
                self._sync_assignment_callable_storage_metadata(alloc, staged_value)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            if dynamic_retired is None and retired is None:
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=staged_value),
                        rhs=MirOperand(kind="var", value=alloc),
                    )
                )
        if dynamic_retired is None:
            self._mark_cleanup_owner_reinitialized(cleanup_name)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        self._store_class_cleanup_initialized_flag(initialized_flag, True)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        if dynamic_retired is not None:
            retired_slot, was_active = dynamic_retired
            emit_conditional_retired_destructor(
                dynamic_host, retired_slot, was_active, staged_type
            )
        elif retired is not None:
            self._emit_destructor_for_address(retired, staged_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        narrowing_key = f"name:{bind_name}"
        for frame in self._match_narrowing_stack:  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            if narrowing_key in frame:
                frame[narrowing_key] = alloc

    @override
    def _commit_match_binding_from_addr(
        self: _MatchBindingHost,
        bind_name: str,
        bind_type: HirType,
        value_addr: MirVar,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None:
        """Load a matched value from an address and store an owned copy into its binding slot."""

        canonical_bind = self._canonical_type(bind_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        loaded = self._current_func.new_var("match_bind_value")  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        loaded.type = canonical_bind
        self._copy_callable_storage_abi(loaded, value_addr)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=loaded,
                lhs=MirOperand(kind="var", value=value_addr),
            )
        )
        self._commit_match_binding_value(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            bind_name,
            canonical_bind,
            loaded,
            bind_decl=bind_decl,
        )

    @override
    def _bind_match_case_value(
        self: _MatchBindingHost,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        bind_name = case.bind_name
        if bind_name is None:
            return
        if case.kind == "tuple":
            self._bind_match_tuple_case_value(stmt, subject_slot, subject_type, case)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            return
        if case.kind == "class":
            self._bind_match_class_case_value(subject_slot, subject_type, case)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            return
        bind_decl = case.bind_decl if isinstance(case.bind_decl, HirVarDecl) else None
        bind_type = (bind_decl.resolved_type if bind_decl is not None else None) or (
            subject_type
            if case.kind in ("wildcard", "literal")
            or isinstance(case.pattern_type, HirUnionType)
            else case.pattern_type
        )
        if bind_type is None:
            raise TypeError("match binding requires a resolved binding type")
        subject_alias = self._lower_match_binding_subject_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            subject_slot, bind_type, case
        )
        if subject_alias is not None:
            self._commit_match_binding_from_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
                bind_name, bind_type, subject_alias, bind_decl=bind_decl
            )
            return
        member_addr = self._lower_match_binding_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            stmt, subject_slot, bind_type, case
        )
        if member_addr is not None:
            self._commit_match_binding_from_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
                bind_name, bind_type, member_addr, bind_decl=bind_decl
            )
            return
        subject_value = self._current_func.new_var("match_bind_subject")  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        subject_value.type = subject_type
        self._copy_callable_storage_abi(subject_value, subject_slot)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=subject_slot),
            )
        )
        bind_value = self._lower_match_binding_value(stmt, subject_value, bind_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        self._commit_match_binding_value(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            bind_name, bind_type, bind_value, bind_decl=bind_decl
        )

    @override
    def _bind_match_tuple_case_value(
        self: _MatchBindingHost,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        bind_name = case.bind_name
        if bind_name is None:
            return
        bind_type = case.pattern_type or self._tuple_match_case_type(subject_type, case)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        if not isinstance(bind_type, HirTupleType):
            return
        subject_value = self._current_func.new_var("match_tuple_bind_subject")  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        subject_value.type = subject_type
        self._copy_callable_storage_abi(subject_value, subject_slot)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=subject_slot),
            )
        )
        bind_value = self._lower_match_binding_value(stmt, subject_value, bind_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        bind_decl = case.bind_decl if isinstance(case.bind_decl, HirVarDecl) else None
        self._commit_match_binding_value(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            bind_name, bind_type, bind_value, bind_decl=bind_decl
        )

    @override
    def _bind_match_class_case_value(
        self: _MatchBindingHost,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        bind_name = case.bind_name
        if bind_name is None:
            return
        bind_type = case.pattern_type or self._class_match_case_type(subject_type, case)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        if not isinstance(bind_type, HirUnresolvedType):
            return
        class_addr = self._class_match_subject_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            subject_slot, subject_type, bind_type
        )
        bind_decl = case.bind_decl if isinstance(case.bind_decl, HirVarDecl) else None
        self._commit_match_binding_from_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            bind_name, bind_type, class_addr, bind_decl=bind_decl
        )

    @override
    def _bind_match_case_narrowed_subject(
        self: _MatchBindingHost,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        narrowed_name = self._match_case_narrowed_subject_name(case)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        narrowing_key = match_expr_key(stmt.subject) if case.kind == "type" else None
        if not narrowed_name and not narrowing_key:
            return None
        narrowed_decl = case.narrowed_subject_decl
        narrowed_type = (
            narrowed_decl.resolved_type if narrowed_decl is not None else None
        ) or case.pattern_type
        if narrowed_type is None:
            raise TypeError("match case narrowing requires a resolved pattern type")
        narrowed_var = self._lower_match_binding_subject_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            subject_slot, narrowed_type, case
        )
        if narrowed_var is None:
            narrowed_var = self._lower_match_binding_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
                stmt, subject_slot, narrowed_type, case
            )
        if narrowed_var is None:
            subject_value = self._current_func.new_var("match_narrow_subject")  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            subject_value.type = subject_type
            self._copy_callable_storage_abi(subject_value, subject_slot)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=subject_value,
                    lhs=MirOperand(kind="var", value=subject_slot),
                )
            )
            narrowed_value = self._lower_match_binding_value(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
                stmt, subject_value, narrowed_type
            )
            self._mark_clean_callable_storage_abi(narrowed_value, narrowed_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            self._mark_match_binding_clean_callable_value(narrowed_value, narrowed_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            narrowed_var = self._current_func.new_var("match_narrow_subject_addr")  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            narrowed_var.type = narrowed_type
            self._mark_clean_callable_storage_abi(narrowed_var, narrowed_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            self._mark_match_binding_clean_callable_value(narrowed_var, narrowed_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
                MirInstr(opcode=Opcode.ALLOCA, dest=narrowed_var)
            )
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=narrowed_value),
                    rhs=MirOperand(kind="var", value=narrowed_var),
                )
            )
        else:
            self._mark_clean_callable_storage_abi(narrowed_var, narrowed_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
            self._mark_match_binding_clean_callable_value(narrowed_var, narrowed_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        if narrowed_name:
            self._var_map[narrowed_name] = narrowed_var  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        return narrowed_var

    @override
    def _lower_match_binding_subject_addr(
        self: _MatchBindingHost,
        subject_slot: MirVar,
        bind_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        if case.kind not in ("wildcard", "type"):
            return None
        class_name = self._class_name_from_type(bind_type)  # pyright: ignore[reportPrivateUsage]  # narrow match-binding host contract
        if class_name is None:
            return None
        slot_type = cast(object, subject_slot.type)
        subject_type = self._canonical_type(  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
            slot_type if isinstance(slot_type, HirType) else bind_type
        )
        if case.kind == "type" and not self._type_matches(subject_type, bind_type):  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
            return None
        subject_slot.type = slot_type if isinstance(slot_type, HirType) else bind_type
        subject_slot.type_hint = subject_slot.type_hint or class_name
        return subject_slot

    @override
    def _lower_match_binding_addr(
        self: _MatchBindingHost,
        stmt: HirMatch,
        subject_slot: MirVar,
        bind_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        if case.kind != "type":
            return None
        subject_type = stmt.subject_type or stmt.subject.resolved_type
        if subject_type is None:
            raise TypeError("match binding requires a resolved subject type")
        subject_type = self._canonical_type(subject_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
        if not isinstance(subject_type, HirVariantType):
            return None
        if not self._is_class_value_variant_member(bind_type):  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
            return None
        member_index = self._variant_member_index(subject_type, bind_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
        if member_index is None:
            raise TypeError(f"match binding type {bind_type} is not a variant member")
        member_addr = self._current_func.new_var("match_bind_addr")  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
        member_addr.type = bind_type
        member_addr.type_hint = self._variant_method_receiver_class(bind_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
            MirInstr(
                opcode=Opcode.VARIANT_MEMBER_ADDR,
                dest=member_addr,
                lhs=MirOperand(kind="var", value=subject_slot),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": subject_type,
                        "member_index": member_index,
                        "member_type": bind_type,
                    },
                ),
            )
        )
        return member_addr

    @override
    def _lower_match_binding_value(
        self: _MatchBindingHost,
        stmt: HirMatch,
        subject_value: MirVar,
        bind_type: HirType,
    ) -> MirVar:
        subject_type = stmt.subject_type or stmt.subject.resolved_type
        if subject_type is None:
            raise TypeError("match binding requires a resolved subject type")
        subject_type = self._canonical_type(subject_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
        return self._lower_match_binding_value_for_subject_type(  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
            subject_type, subject_value, bind_type
        )

    @override
    def _lower_match_binding_value_for_subject_type(
        self: _MatchBindingHost,
        subject_type: HirType,
        subject_value: MirVar,
        bind_type: HirType,
    ) -> MirVar:
        subject_type = self._canonical_type(subject_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
        bind_type = self._canonical_type(bind_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
        if semantic_types_equal(subject_type, bind_type):
            return subject_value
        if isinstance(subject_type, HirVariantType):
            if isinstance(bind_type, HirVariantType):
                return self._lower_variant_subset_binding_value(  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
                    subject_type, subject_value, bind_type
                )
            member_index = self._variant_member_index(subject_type, bind_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
            if member_index is None:
                raise TypeError(
                    f"match binding type {bind_type} is not a variant member"
                )
            result = self._current_func.new_var("match_bind")  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
            result.type = bind_type
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
                MirInstr(
                    opcode=Opcode.VARIANT_UNWRAP,
                    dest=result,
                    lhs=MirOperand(kind="var", value=subject_value),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "variant_type": subject_type,
                            "member_index": member_index,
                            "member_type": bind_type,
                            **self._match_binding_callable_storage_metadata(bind_type),  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
                        },
                    ),
                )
            )
            self._mark_clean_callable_storage_abi(result, bind_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
            self._mark_match_binding_clean_callable_value(result, bind_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
            return result
        return subject_value

    @override
    def _match_binding_callable_storage_metadata(
        self: _MatchBindingHost,
        bind_type: HirType,
    ) -> dict[str, object]:
        callable_storage_abi = self._callable_storage_abi_for_clean_signature(bind_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
        if callable_storage_abi is None:
            return {}
        return {"callable_storage_abi": callable_storage_abi}

    @override
    def _mark_match_binding_clean_callable_value(
        self: _MatchBindingHost,
        var: MirVar,
        bind_type: HirType,
    ) -> None:
        if isinstance(self._canonical_type(bind_type), HirFuncType):  # pyright: ignore[reportPrivateUsage]  # Narrow match-binding host contract
            var.callable_abi = "clean"
