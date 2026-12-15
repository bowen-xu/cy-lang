"""MIR lowering helpers for variable declarations and constructors."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast, override

from cyc.hir.class_assignment import resolved_class_assign_function
from cyc.hir.nodes import (
    HirAssign,
    HirCall,
    HirCrefType,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListLiteral,
    HirNameRef,
    HirParam,
    HirRefType,
    HirSetLiteral,
    HirStatement,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUrefType,
    HirVarDecl,
    HirVrefType,
)
from cyc.mir.assignment_value_staging import (
    DynamicSlotOwnedReplacementHost,
    emit_conditional_retired_destructor,
    replace_dynamic_slot_throwing_owned_value,
    replace_throwing_owned_value,
    staged_owned_assignment,
)
from cyc.mir.expression_contract import mir_hir_type
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.ref_owner_tracking import RefOwnerTrackingHost, sync_ref_var_owner
from cyc.mir.std_container_literals import (
    lower_std_container_literal_into_slot,
    std_container_class_for_literal,
)

__all__: list[str] = [
    "VariableLoweringMixin",
    "VariableLoweringOrchestrator",
    "callable_decl_has_later_legacy_redefinition_kernel",
    "callable_name_has_later_legacy_assignment_kernel",
    "callable_param_has_later_legacy_redefinition_kernel",
    "function_alias_has_duck_params_kernel",
    "function_alias_is_runtime_value_kernel",
    "invalidate_match_narrowing_for_var_redefinition_kernel",
    "is_ref_like_type_kernel",
    "lower_ctor_var_decl_kernel",
    "lower_runtime_function_alias_decl_kernel",
    "lower_var_initializer_kernel",
    "lower_var_redefinition_kernel",
    "tuple_initializer_source_callable_abis_kernel",
    "tuple_iterator_decl_callable_abis_kernel",
]


def _reusable_local_storage(
    host: FunctionLoweringHost,
    name: str,
) -> MirVar | None:
    """Reuse the entry slot when already allocated for the same non-redefined declaration (e.g., cloned finally paths)."""

    existing = host._var_map.get(name)
    if existing is not None and existing in host._current_func.locals:
        return existing
    return None


def _destroy_prior_loop_slot_if_active(
    host: FunctionLoweringHost,
    alloc_var: MirVar,
) -> None:
    """Destroy any active dynamic object from the previous iteration on loop-body first-declaration reentry (no-op if uninitialized)."""

    if not host._loop_stack or host._dynamic_cleanup_stack is None:
        return
    slot_var = host._dynamic_slot_var_for_alloc(alloc_var)
    host._emit_dynamic_cleanup_destroy_slot(slot_var, active_unwind=False)


def _allocate_local_storage(host: FunctionLoweringHost, allocation: MirVar) -> None:
    """Allocate the local slot at function entry while keeping initialization and cleanup at their original control-flow positions."""
    function = host._current_func
    used_names = {local.name for local in (*function.params, *function.locals)}
    if allocation.name in used_names:
        base_name = allocation.name
        suffix = len(function.locals)
        while allocation.name in used_names:
            allocation.name = f"{base_name}__cy_scope{suffix}"
            suffix += 1
    function.locals.append(allocation)
    entry = function.entry_block or host._current_block
    insert_at = 0
    while insert_at < len(entry.instructions):
        instruction = entry.instructions[insert_at]
        if not isinstance(instruction, MirInstr) or instruction.opcode != Opcode.ALLOCA:
            break
        insert_at += 1
    entry.instructions.insert(insert_at, MirInstr(opcode=Opcode.ALLOCA, dest=allocation))


class VariableLoweringMixin(FunctionLoweringHost):
    """Lower variable declarations and constructor-backed locals."""

    def lower_var_decl(self, decl: HirVarDecl) -> None:
        """Lower variable declarations through the public responsibility entry point."""

        host: FunctionLoweringHost = cast(FunctionLoweringHost, cast(object, self))
        VariableLoweringMixin._lower_var_decl(host, decl)

    def _lower_var_decl(self: FunctionLoweringHost, decl: HirVarDecl) -> None:
        if self._lower_var_redefinition(decl):
            return

        # Check if constructor call
        direct_ctor_call = self._direct_constructor_call(decl.initializer)
        is_ctor = (
            direct_ctor_call is not None
            and self._constructor_class_for_call(direct_ctor_call) is not None
        )

        if is_ctor:
            self._lower_ctor_var_decl(decl, cast(HirCall, direct_ctor_call))
            return

        decl_type = decl.resolved_type or decl.type_annotation
        if (
            decl.function_alias_target is not None
            and self._function_alias_is_runtime_value(decl)
        ):
            self._lower_runtime_function_alias_decl(decl)
            return
        if decl.function_alias_target is not None:
            return
        if decl.class_alias_target is not None:
            return
        if decl.type_alias_target is not None:
            return

        storage_type = self._dict_view_storage_type(decl_type)
        struct_hint = self._class_name_from_type(storage_type)
        reused_alloc = _reusable_local_storage(self, decl.name)
        alloc_var = (
            reused_alloc
            if reused_alloc is not None
            else MirVar(
                name=f"%{decl.name}_addr", type=storage_type, type_hint=struct_hint
            )
        )
        declared_storage_abi = self._callable_storage_abi_for_clean_signature(
            storage_type
        )
        if declared_storage_abi is not None:
            self._apply_projected_callable_storage_metadata(
                alloc_var,
                storage_type,
                {"callable_storage_abi": declared_storage_abi},
            )
        if isinstance(self._canonical_type(decl_type), HirTupleType) and isinstance(
            decl.initializer, HirTupleLiteral
        ):
            alloc_var.tuple_elem_callable_abis = self._tuple_literal_callable_abis(
                decl.initializer,
                cast(HirTupleType, self._canonical_type(decl_type)),
            )
            alloc_var.tuple_elem_list_elem_callable_abis = (
                self._tuple_type_list_elem_callable_abis_for_clean_signature(
                    self._canonical_type(decl_type)
                )
            )
            alloc_var.tuple_elem_tuple_elem_callable_abis = (
                self._tuple_type_tuple_elem_callable_abis_for_clean_signature(
                    self._canonical_type(decl_type)
                )
            )
            if (
                alloc_var.tuple_elem_list_elem_callable_abis is not None
                and not self._tuple_literal_supports_clean_list_elem_callable_abis(
                    decl.initializer,
                    self._canonical_type(decl_type),
                    alloc_var.tuple_elem_list_elem_callable_abis,
                )
            ):
                alloc_var.tuple_elem_list_elem_callable_abis = None
        if isinstance(self._canonical_type(decl_type), HirTupleType):
            alloc_var.tuple_elem_callable_abis = (
                alloc_var.tuple_elem_callable_abis
                or self._tuple_initializer_source_callable_abis(decl.initializer)
            )
        tuple_iter_callable_abis = self._tuple_iterator_decl_callable_abis(
            decl, decl_type
        )
        if tuple_iter_callable_abis is not None:
            alloc_var.tuple_elem_callable_abis = tuple_iter_callable_abis
        force_legacy_callable_storage = isinstance(
            self._canonical_type(decl_type), HirFuncType
        ) and self._callable_decl_has_later_legacy_redefinition(decl)
        if isinstance(self._canonical_type(decl_type), HirFuncType):
            if (
                force_legacy_callable_storage
                or self._expr_is_legacy_callable_boundary_source(decl.initializer)
            ):
                alloc_var.legacy_callable_boundary = True
            initializer_target = (
                decl.initializer.resolved_def if decl.initializer is not None else None
            )
            callable_target = (
                initializer_target
                if isinstance(initializer_target, HirFunction)
                else None
            )
            if (
                not force_legacy_callable_storage
                and self._callable_target_can_use_clean_abi(callable_target)
            ):
                alloc_var.callable_abi = "clean"
        if reused_alloc is None:
            _allocate_local_storage(self, alloc_var)
        self._var_map[decl.name] = alloc_var

        if decl.initializer and self._is_dict_view_type(
            self._canonical_type(decl_type)
        ):
            _destroy_prior_loop_slot_if_active(self, alloc_var)
            self._init_dict_view_storage(
                cast(HirCall, decl.initializer),
                alloc_var,
                self._canonical_type(decl_type),
            )
            self._register_owned_dict_view(decl.name, decl_type)
            return

        if decl.initializer:
            self._lower_var_initializer(
                decl=decl,
                alloc_var=alloc_var,
                decl_type=decl_type,
                force_legacy_callable_storage=force_legacy_callable_storage,
                struct_hint=struct_hint,
            )
        else:
            self._register_owned_container(decl.name, decl_type, initialized=False)
            self._register_owned_array(decl.name, decl_type, initialized=False)
            self._register_owned_variant(decl.name, decl_type, initialized=False)
            self._register_owned_tuple(decl.name, decl_type, initialized=False)
            self._register_owned_callable(decl.name, decl_type, initialized=False)
            if struct_hint and not self._is_ref_like_type(decl_type):
                self._register_initialized_class_cleanup(
                    decl.name, struct_hint, initialized=False
                )

    @override
    def _lower_var_initializer(
        self: FunctionLoweringHost,
        *,
        decl: HirVarDecl,
        alloc_var: MirVar,
        decl_type: HirType | None,
        force_legacy_callable_storage: bool,
        struct_hint: str | None,
    ) -> None:
        """Lower a declaration initializer and register its ownership effects."""

        initializer = decl.initializer
        if initializer is None:
            return
        if resolved_class_assign_function(decl) is not None:
            if (
                struct_hint
                and not self._is_ref_like_type(decl_type)
                and self._class_has_cleanup_effect(struct_hint)
            ):
                _destroy_prior_loop_slot_if_active(self, alloc_var)
            zero_type = self._canonical_type(decl_type or mir_hir_type(alloc_var))
            if zero_type is not None:
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.PTR_ZERO_SLOT,
                        lhs=MirOperand(kind="var", value=alloc_var),
                        rhs=MirOperand(kind="const", value=zero_type),
                    )
                )
            if self._emit_class_assign_for_decl(decl, alloc_var):
                if struct_hint:
                    self._register_initialized_class_cleanup(decl.name, struct_hint)
                return
        if (
            isinstance(initializer, (HirListLiteral, HirDictLiteral, HirSetLiteral))
            and struct_hint is not None
            and not self._is_ref_like_type(decl_type)
        ):
            std_cls = std_container_class_for_literal(
                self._classes,
                self._canonical_type(decl_type or initializer.resolved_type),
                initializer,
            )
            if std_cls is not None:
                if self._class_has_cleanup_effect(std_cls.name):
                    _destroy_prior_loop_slot_if_active(self, alloc_var)
                lower_std_container_literal_into_slot(
                    self,
                    initializer,
                    alloc_var,
                    std_cls,
                    register_cleanup=True,
                    target_cleanup_name=decl.name,
                )
                return
        if isinstance(decl_type, HirCrefType) and isinstance(initializer, HirNameRef):
            bound = self._var_map.get(initializer.name)
            if bound is not None:
                val, val_type = bound, decl_type
            else:
                val, val_type = self._lower_expr(initializer)
        elif force_legacy_callable_storage:
            val, val_type = self._lower_expr_with_callable_abi_context(
                initializer,
                expected_type=decl_type,
                allow_clean_callable=False,
            )
        elif (
            alloc_var.tuple_elem_callable_abis is not None
            or self._type_can_use_clean_callable_storage_context(decl_type)
            or self._type_is_top_level_callable_list(decl_type)
            or self._type_is_top_level_callable_dict_value(decl_type)
            or self._type_is_top_level_callable_set(decl_type)
            or self._type_is_top_level_callable_tuple(decl_type)
        ):
            val, val_type = self._lower_expr_with_callable_abi_context(
                initializer,
                expected_type=decl_type,
                allow_clean_callable=True,
            )
        else:
            val, val_type = self._lower_expr(initializer)
        if (
            val.type_hint
            and not self._is_ref_like_type(decl_type)
            and self._class_name_from_type(decl_type) is not None
        ):
            alloc_var.type_hint = val.type_hint
        if alloc_var.type is None:
            alloc_var.type = val_type
        if (
            isinstance(
                self._canonical_type(cast(HirType | None, decl_type or alloc_var.type)),
                HirFuncType,
            )
            and val.callable_abi == "clean"
            and not force_legacy_callable_storage
        ):
            alloc_var.callable_abi = "clean"
        val = self._reject_clean_callable_to_legacy_slot_if_needed(
            alloc_var,
            val,
            initializer,
            force_legacy_slot=force_legacy_callable_storage,
        )
        self._copy_callable_storage_abi_preserving_existing(alloc_var, val)
        needs_loop_overwrite = (
            bool(self._loop_stack)
            and self._dynamic_cleanup_stack is not None
            and self._type_needs_cleanup(decl_type or mir_hir_type(alloc_var))
        )
        if needs_loop_overwrite:
            overwrite_type = self._canonical_type(
                cast(HirType | None, decl_type or mir_hir_type(alloc_var))
            )
            with staged_owned_assignment(self, val, overwrite_type) as staged_val:
                _destroy_prior_loop_slot_if_active(self, alloc_var)
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=staged_val),
                        rhs=MirOperand(kind="var", value=alloc_var),
                    )
                )
        else:
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=val),
                    rhs=MirOperand(kind="var", value=alloc_var),
                )
            )
        sync_ref_var_owner(
            cast(RefOwnerTrackingHost, cast(object, self)),
            alloc_var,
            initializer,
            val,
        )
        self._register_owned_container(decl.name, decl_type)
        self._register_owned_array(decl.name, decl_type)
        self._register_owned_variant(decl.name, decl_type)
        self._register_owned_tuple(decl.name, decl_type)
        self._register_owned_callable(decl.name, decl_type)
        self._register_owned_iterator(decl.name, decl_type)
        self._register_owned_dict_view(decl.name, decl_type)
        self._register_owned_type_object_result(decl.name, decl_type)
        if struct_hint and not self._is_ref_like_type(decl_type):
            self._register_initialized_class_cleanup(decl.name, struct_hint)

    @override
    def _lower_var_redefinition(self: FunctionLoweringHost, decl: HirVarDecl) -> bool:
        """Lower an initialized variable redefinition and report whether it was handled."""

        if not decl.is_redefinition:
            return False
        if not decl.initializer:
            return True
        alloc = self._var_map.get(decl.name)
        if alloc is None:
            target = decl.redefined_target
            if isinstance(target, HirVarDecl) and target.is_global:
                alloc = self._module_global_for_decl(target)
        if alloc is None:
            return True
        if self._emit_class_assign_for_decl(decl, alloc):
            self._invalidate_match_narrowing_for_var_redefinition(decl, alloc)
            return True
        if self._direct_constructor_call(decl.initializer) is not None and (
            self._has_registered_cleanup_owner(decl.name)
            or self._class_name_from_type(mir_hir_type(alloc)) is not None
        ):
            target = HirNameRef(name=decl.name, resolved_def=decl.redefined_target)
            assignment = HirAssign(target=target, value=decl.initializer)
            if self._emit_constructor_assignment_to_target(
                assignment,
                is_constructor_field_initializer=False,
                target_type_hint=mir_hir_type(alloc),
            ):
                self._invalidate_match_narrowing_for_var_redefinition(decl, alloc)
                return True
        alloc_type = self._canonical_type(mir_hir_type(alloc))
        if isinstance(alloc_type, HirFuncType) and alloc.callable_abi != "clean":
            val, _ = self._lower_expr_with_callable_abi_context(
                decl.initializer,
                expected_type=alloc_type,
                allow_clean_callable=False,
            )
        else:
            val, _ = self._lower_expr(decl.initializer)
        val = self._reject_clean_callable_to_legacy_slot_if_needed(
            alloc,
            val,
            decl.initializer,
            force_legacy_slot=self._has_registered_cleanup_owner(decl.name),
        )
        uses_dynamic_slot = (
            self._dynamic_cleanup_stack is not None
            and alloc.name in self._dynamic_slot_vars
        )
        staged_type = (
            alloc_type
            if uses_dynamic_slot or not decl.is_variant_union_initial_write
            else None
        )
        retired = None
        dynamic_retired: tuple[MirVar, MirVar] | None = None
        target_initialized_flag = None
        prior_class_initialized = None
        class_initialized_flag = self._guard_class_cleanup_for_name(decl.name)
        if class_initialized_flag is not None:
            prior_class_initialized = self._current_func.new_var("class_before_store")
            prior_class_initialized.type = class_initialized_flag.type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=prior_class_initialized,
                    lhs=MirOperand(kind="var", value=class_initialized_flag),
                )
            )
        with staged_owned_assignment(self, val, staged_type) as val:
            if self._has_registered_cleanup_owner(decl.name):
                if uses_dynamic_slot:
                    dynamic_retired = replace_dynamic_slot_throwing_owned_value(
                        cast(DynamicSlotOwnedReplacementHost, cast(object, self)),
                        decl.name,
                        alloc,
                        val,
                        staged_type,
                    )
                else:
                    retired = replace_throwing_owned_value(self, alloc, val, staged_type)
            if (
                dynamic_retired is None
                and retired is None
                and (uses_dynamic_slot or not decl.is_variant_union_initial_write)
            ):
                target_initialized_flag = self._emit_registered_cleanup_before_store(
                    decl.name
                )
            if dynamic_retired is None:
                self._sync_assignment_callable_storage_metadata(alloc, val)
            if dynamic_retired is None and retired is None:
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=val),
                        rhs=MirOperand(kind="var", value=alloc),
                    )
                )
        if dynamic_retired is None:
            self._mark_cleanup_owner_reinitialized(decl.name)
        redefined_class_name = self._class_name_from_type(alloc_type)
        has_owned_class_fields = (
            redefined_class_name is not None
            and self._class_needs_owned_value_copy(redefined_class_name)
        )
        if (
            target_initialized_flag is not None
            and prior_class_initialized is not None
            and not has_owned_class_fields
        ):
            # Shallow value copy of a POD class leaves construction state unchanged; classes with managed fields are already deep-copied,
            # so the target must take ownership of the new copy's lifetime.
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=prior_class_initialized),
                    rhs=MirOperand(kind="var", value=target_initialized_flag),
                )
            )
        else:
            self._store_class_cleanup_initialized_flag(target_initialized_flag, True)
        if dynamic_retired is not None:
            retired_slot, was_active = dynamic_retired
            emit_conditional_retired_destructor(
                cast(DynamicSlotOwnedReplacementHost, cast(object, self)),
                retired_slot,
                was_active,
                staged_type,
            )
        elif retired is not None:
            self._emit_destructor_for_address(retired, staged_type)
        sync_ref_var_owner(
            cast(RefOwnerTrackingHost, cast(object, self)),
            alloc,
            decl.initializer,
            val,
        )
        self._invalidate_match_narrowing_for_var_redefinition(decl, alloc)
        return True

    @override
    def _callable_decl_has_later_legacy_redefinition(
        self: FunctionLoweringHost,
        decl: HirVarDecl,
        current_func: HirFunction | None = None,
    ) -> bool:
        if decl.is_redefinition:
            return False
        return self._callable_name_has_later_legacy_assignment(
            decl.name,
            current_func=current_func,
            start_after=decl,
            redefinition_only=True,
        )

    @override
    def _callable_name_has_later_legacy_assignment(
        self: FunctionLoweringHost,
        name: str,
        *,
        current_func: HirFunction | None = None,
        start_after: HirStatement | None = None,
        redefinition_only: bool = False,
    ) -> bool:
        current_func = current_func or self._current_hir_func
        if not isinstance(current_func, HirFunction):
            return False
        seen_start = start_after is None
        for stmt in self._walk_statements(current_func.body):
            if stmt is start_after:
                seen_start = True
                continue
            if not seen_start:
                continue
            if (
                isinstance(stmt, HirVarDecl)
                and (not redefinition_only or stmt.is_redefinition)
                and stmt.name == name
                and self._expr_is_legacy_callable_boundary_source(stmt.initializer)
            ):
                return True
            if (
                isinstance(stmt, HirAssign)
                and isinstance(stmt.target, HirNameRef)
                and stmt.target.name == name
                and self._expr_is_legacy_callable_boundary_source(stmt.value)
            ):
                return True
        return False

    @override
    def _callable_param_has_later_legacy_redefinition(
        self: FunctionLoweringHost,
        param: HirParam,
        current_func: HirFunction | None = None,
    ) -> bool:
        return self._callable_name_has_later_legacy_assignment(
            param.name,
            current_func=current_func,
            redefinition_only=True,
        )

    @override
    def _tuple_iterator_decl_callable_abis(
        self: FunctionLoweringHost,
        decl: HirVarDecl,
        decl_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        iterator_type = self._canonical_type(decl_type)
        if not self._is_tuple_iterator_type(iterator_type):
            return None
        initializer = decl.initializer
        if not (
            isinstance(initializer, HirCall)
            and isinstance(initializer.callee, HirNameRef)
            and initializer.callee.name == "iter"
            and len(initializer.args) == 1
            and not initializer.kwargs
        ):
            return None
        source = initializer.args[0]
        if isinstance(source, HirNameRef):
            source_alloc = self._var_map.get(source.name)
            return (
                source_alloc.tuple_elem_callable_abis
                if source_alloc is not None
                else None
            )
        if isinstance(source, HirTupleLiteral):
            return self._tuple_literal_callable_abis(
                source,
                self._tuple_iterator_tuple_type(iterator_type),
            )
        return None

    @override
    def _tuple_initializer_source_callable_abis(
        self: FunctionLoweringHost,
        initializer: HirExpression | None,
    ) -> tuple[str | None, ...] | None:
        if isinstance(initializer, HirNameRef):
            source_alloc = self._var_map.get(initializer.name)
            return (
                source_alloc.tuple_elem_callable_abis
                if source_alloc is not None
                else None
            )
        if isinstance(initializer, HirSubscript):
            obj = initializer.obj
            if isinstance(obj, HirNameRef):
                source_alloc = self._var_map.get(obj.name)
                if source_alloc is not None:
                    list_abis = source_alloc.list_elem_tuple_elem_callable_abis
                    if list_abis is not None:
                        return list_abis
                    dict_abis = source_alloc.dict_value_tuple_elem_callable_abis
                    if dict_abis is not None:
                        return dict_abis
        return None

    @override
    def _function_alias_is_runtime_value(
        self: FunctionLoweringHost, decl: HirVarDecl
    ) -> bool:
        target = decl.function_alias_target
        if not isinstance(target, HirFunction):
            return False
        if target.captured_vars:
            return True
        if decl.type_annotation is None:
            return False
        return isinstance(self._canonical_type(decl.type_annotation), HirFuncType)

    @override
    def _function_alias_has_duck_params(
        self: FunctionLoweringHost, target: HirFunction
    ) -> bool:
        return any(
            param.type_annotation is None
            for param in target.params
            if not param.is_args and not param.is_kwargs
        )

    @override
    def _lower_runtime_function_alias_decl(
        self: FunctionLoweringHost, decl: HirVarDecl
    ) -> None:
        decl_type = decl.resolved_type
        reused_alloc = _reusable_local_storage(self, decl.name)
        alloc_var = (
            reused_alloc
            if reused_alloc is not None
            else MirVar(name=f"%{decl.name}_addr", type=decl_type)
        )
        force_legacy_callable_storage = (
            self._callable_decl_has_later_legacy_redefinition(decl)
        )
        target = decl.function_alias_target
        if not isinstance(target, HirFunction):
            raise TypeError("function alias declaration requires a resolved function")
        if force_legacy_callable_storage or not self._callable_target_can_use_clean_abi(
            target
        ):
            alloc_var.legacy_callable_boundary = True
        if (
            not force_legacy_callable_storage
            and self._callable_target_can_use_clean_abi(target)
        ):
            alloc_var.callable_abi = "clean"
        if reused_alloc is None:
            _allocate_local_storage(self, alloc_var)
        self._var_map[decl.name] = alloc_var

        value = self._current_func.new_var("function_ptr")
        value.type = decl_type
        if (
            not force_legacy_callable_storage
            and self._callable_target_can_use_clean_abi(target)
        ):
            value.callable_abi = "clean"
        elif alloc_var.legacy_callable_boundary:
            value.legacy_callable_boundary = True
        captured_args: list[MirVar] = []
        if target.captured_vars:
            by_ref_ids = {id(captured) for captured in target.captured_by_ref}
            for captured in target.captured_vars:
                captured_expr = HirNameRef(name=captured.name, resolved_def=captured)
                if id(captured) in by_ref_ids:
                    captured_var = self._lower_lvalue_addr(captured_expr)
                else:
                    captured_var, _ = self._lower_expr(captured_expr)
                captured_args.append(captured_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALL,
                dest=value,
                lhs=MirOperand(
                    kind="const",
                    value="_closure_value" if captured_args else "_function_ptr",
                ),
                rhs=MirOperand(
                    kind="const",
                    value=[
                        self._lowered_function_name(target),
                        target,
                        *captured_args,
                    ]
                    if captured_args
                    else [self._lowered_function_name(target), target],
                ),
            )
        )
        value.mark_callable_environment_owned(bool(captured_args))
        if self._loop_stack and self._dynamic_cleanup_stack is not None:
            with staged_owned_assignment(
                self, value, self._canonical_type(decl_type)
            ) as staged_value:
                _destroy_prior_loop_slot_if_active(self, alloc_var)
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=staged_value),
                        rhs=MirOperand(kind="var", value=alloc_var),
                    )
                )
        else:
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=value),
                    rhs=MirOperand(kind="var", value=alloc_var),
                )
            )
        self._register_owned_callable(decl.name, decl_type)

    @override
    def _is_ref_like_type(self: FunctionLoweringHost, typ: HirType | None) -> bool:
        return isinstance(typ, (HirRefType, HirCrefType, HirUrefType, HirVrefType))

    @override
    def _invalidate_match_narrowing_for_var_redefinition(
        self: FunctionLoweringHost, decl: HirVarDecl, alloc: MirVar
    ) -> None:
        self._match_narrowing_stack.append({f"name:{decl.name}": alloc})

    @override
    def _lower_ctor_var_decl(
        self: FunctionLoweringHost, decl: HirVarDecl, call: HirCall
    ) -> None:
        """Lower a constructor call: p = Point(args)."""
        ctor_class = self._constructor_class_for_call(call)
        class_name = (
            ctor_class.name
            if ctor_class is not None
            else cast(HirNameRef, call.callee).name
        )

        reused_alloc = _reusable_local_storage(self, decl.name)
        alloc_var = (
            reused_alloc
            if reused_alloc is not None
            else MirVar(
                name=f"%{decl.name}_addr",
                type=call.resolved_type,
                type_hint=class_name,
            )
        )
        if reused_alloc is None:
            _allocate_local_storage(self, alloc_var)
        self._var_map[decl.name] = alloc_var

        ctor = self._resolved_constructor_for_call(call)
        ctor_args = self._lower_constructor_arg_exprs(ctor, call)
        if self._class_has_cleanup_effect(class_name):
            _destroy_prior_loop_slot_if_active(self, alloc_var)
        self._emit_constructor_call(
            class_name=class_name,
            self_var=alloc_var,
            ctor=ctor,
            args=ctor_args,
        )
        if self._current_block.terminator is None:
            self._register_initialized_class_cleanup(decl.name, class_name)


def lower_var_initializer_kernel(
    host: FunctionLoweringHost,
    *,
    decl: HirVarDecl,
    alloc_var: MirVar,
    decl_type: HirType | None,
    force_legacy_callable_storage: bool,
    struct_hint: str | None,
) -> None:
    """Invoke the variable initialization kernel via an explicit host contract."""

    VariableLoweringMixin._lower_var_initializer(  # pyright: ignore[reportPrivateUsage]  # Module facade invoking compatibility kernel
        host,
        decl=decl,
        alloc_var=alloc_var,
        decl_type=decl_type,
        force_legacy_callable_storage=force_legacy_callable_storage,
        struct_hint=struct_hint,
    )


def lower_var_redefinition_kernel(
    host: FunctionLoweringHost, decl: HirVarDecl
) -> bool:
    """Invoke the variable redefinition kernel via an explicit host contract."""

    return VariableLoweringMixin._lower_var_redefinition(  # pyright: ignore[reportPrivateUsage]  # Module facade invoking compatibility kernel
        host, decl
    )


def callable_decl_has_later_legacy_redefinition_kernel(
    host: FunctionLoweringHost,
    decl: HirVarDecl,
    current_func: HirFunction | None = None,
) -> bool:
    """Query subsequent legacy redefinitions of a callable declaration via an explicit host contract."""

    return VariableLoweringMixin._callable_decl_has_later_legacy_redefinition(  # pyright: ignore[reportPrivateUsage]  # Module facade invoking compatibility kernel
        host, decl, current_func
    )


def callable_param_has_later_legacy_redefinition_kernel(
    host: FunctionLoweringHost,
    param: HirParam,
    current_func: HirFunction | None = None,
) -> bool:
    """Query subsequent legacy redefinitions of a callable parameter via an explicit host contract."""

    return VariableLoweringMixin._callable_param_has_later_legacy_redefinition(  # pyright: ignore[reportPrivateUsage]  # Module facade invoking compatibility kernel
        host, param, current_func
    )


def callable_name_has_later_legacy_assignment_kernel(
    host: FunctionLoweringHost,
    name: str,
    *,
    current_func: HirFunction | None = None,
    start_after: HirStatement | None = None,
    redefinition_only: bool = False,
) -> bool:
    """Query subsequent legacy callable assignments via an explicit host contract."""

    return VariableLoweringMixin._callable_name_has_later_legacy_assignment(  # pyright: ignore[reportPrivateUsage]  # Module facade invoking compatibility kernel
        host,
        name,
        current_func=current_func,
        start_after=start_after,
        redefinition_only=redefinition_only,
    )


def tuple_iterator_decl_callable_abis_kernel(
    host: FunctionLoweringHost,
    decl: HirVarDecl,
    decl_type: HirType | None,
) -> tuple[str | None, ...] | None:
    """Query the tuple iterator ABI via an explicit host contract."""

    return VariableLoweringMixin._tuple_iterator_decl_callable_abis(  # pyright: ignore[reportPrivateUsage]  # Module facade invoking compatibility kernel
        host, decl, decl_type
    )


def tuple_initializer_source_callable_abis_kernel(
    host: FunctionLoweringHost,
    initializer: HirExpression | None,
) -> tuple[str | None, ...] | None:
    """Query the tuple initializer ABI through an explicit host contract."""

    return VariableLoweringMixin._tuple_initializer_source_callable_abis(  # pyright: ignore[reportPrivateUsage]  # Module facade invokes compatibility kernel
        host, initializer
    )


def function_alias_is_runtime_value_kernel(
    host: FunctionLoweringHost, decl: HirVarDecl
) -> bool:
    """Determine whether a function alias is a runtime value through an explicit host contract."""

    return VariableLoweringMixin._function_alias_is_runtime_value(  # pyright: ignore[reportPrivateUsage]  # Module facade invokes compatibility kernel
        host, decl
    )


def function_alias_has_duck_params_kernel(
    host: FunctionLoweringHost, target: HirFunction
) -> bool:
    """Determine whether an alias has duck parameters through an explicit host contract."""

    return VariableLoweringMixin._function_alias_has_duck_params(  # pyright: ignore[reportPrivateUsage]  # Module facade invokes compatibility kernel
        host, target
    )


def lower_runtime_function_alias_decl_kernel(
    host: FunctionLoweringHost, decl: HirVarDecl
) -> None:
    """Lower a runtime function alias through an explicit host contract."""

    VariableLoweringMixin._lower_runtime_function_alias_decl(  # pyright: ignore[reportPrivateUsage]  # Module facade invokes compatibility kernel
        host, decl
    )


def is_ref_like_type_kernel(host: FunctionLoweringHost, typ: HirType | None) -> bool:
    """Determine reference-class types through an explicit host contract."""

    return VariableLoweringMixin._is_ref_like_type(host, typ)  # pyright: ignore[reportPrivateUsage]  # Module facade invokes compatibility kernel


def invalidate_match_narrowing_for_var_redefinition_kernel(
    host: FunctionLoweringHost, decl: HirVarDecl, alloc: MirVar
) -> None:
    """Invalidate match narrowing after redefinition through an explicit host contract."""

    VariableLoweringMixin._invalidate_match_narrowing_for_var_redefinition(  # pyright: ignore[reportPrivateUsage]  # Module facade invokes compatibility kernel
        host, decl, alloc
    )


def lower_ctor_var_decl_kernel(
    host: FunctionLoweringHost, decl: HirVarDecl, call: HirCall
) -> None:
    """Lower a constructor-backed local through an explicit host contract."""

    VariableLoweringMixin._lower_ctor_var_decl(  # pyright: ignore[reportPrivateUsage]  # Module facade invokes compatibility kernel
        host, decl, call
    )


@dataclass(slots=True)
class VariableLoweringOrchestrator:
    """Explicit dispatch collaborator owning variable declaration lowering entry points."""

    host: FunctionLoweringHost

    def lower_var_decl(self, decl: HirVarDecl) -> None:
        """Lower variable declarations while retaining the legacy variable mixin as a compatibility kernel."""

        VariableLoweringMixin._lower_var_decl(  # pyright: ignore[reportPrivateUsage]  # Orchestrator invokes compatibility kernel
            self.host, decl
        )
