"""Assignment lowering 的目标存储职责分片。"""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, cast, override

from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirDictType,
    HirExpression,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirSlice,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.mir.assignment_lowering_contract import (
    AssignmentLoweringHost,
    DictSetPayload,
    callable_storage_abi,
    resolved_sequence_setitem,
)
from cyc.mir.assignment_value_staging import (
    OwnedAssignmentStagingHost,
    replace_throwing_owned_value,
    staged_owned_assignment,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    _AssignmentTargetStorageHostBase = AssignmentLoweringHost
else:

    class _AssignmentTargetStorageHostBase:
        pass

__all__: list[str] = ["AssignmentTargetStorageMixin"]


class AssignmentTargetStorageMixin(_AssignmentTargetStorageHostBase, ABC):
    """降低 assignment 目标定址、覆盖清理与写入。"""

    @override
    def _emit_constructor_assignment_to_target(
        self: AssignmentLoweringHost,
        stmt: HirAssign,
        *,
        is_constructor_field_initializer: bool,
        target_type_hint: HirType | None = None,
    ) -> bool:
        if not isinstance(stmt.value, HirCall):
            return False
        ctor_class = self._constructor_class_for_call(stmt.value)
        if ctor_class is None:
            return False

        target_hint = target_type_hint or stmt.target.resolved_type
        if self._class_name_from_type(target_hint) is None and isinstance(
            stmt.target,
            HirAttr,
        ):
            target_hint = self._class_field_type_for_attr(stmt.target)
        target_type = self._canonical_type(target_hint)
        if not isinstance(target_type, HirUnresolvedType):
            return False
        if target_type.name != ctor_class.name:
            return False

        target_addr = self._assignment_target_addr(stmt.target)
        if target_addr is None:
            return False

        ctor = self._resolved_constructor_for_call(stmt.value)
        ctor_args = self._lower_constructor_arg_exprs(ctor, stmt.value)
        target_initialized_flag: MirVar | None = None
        dynamic_slot_var: MirVar | None = None
        if is_constructor_field_initializer or self._is_constructor_self_field_assign(
            stmt
        ):
            self._emit_constructor_self_field_overwrite_cleanup_if_needed(stmt)
        else:
            if (
                isinstance(stmt.target, HirNameRef)
                and self._dynamic_cleanup_stack is not None
                and self._class_has_cleanup_effect(ctor_class.name)
            ):
                dynamic_slot_var = self._dynamic_slot_var_for_alloc(target_addr)
                self._emit_dynamic_cleanup_destroy_slot(
                    dynamic_slot_var, active_unwind=False
                )
            else:
                if isinstance(stmt.target, HirNameRef):
                    target_initialized_flag = self._guard_class_cleanup_for_name(
                        stmt.target.name
                    )
                if (
                    isinstance(stmt.target, HirNameRef)
                    and target_initialized_flag is not None
                ):
                    self._emit_guarded_class_destructor(
                        stmt.target.name, ctor_class.name, target_initialized_flag
                    )
                else:
                    self._emit_destructor_for_address(
                        target_addr,
                        target_type
                        if target_type_hint is not None
                        else self._required_target_type(stmt.target),
                    )

        self._emit_constructor_call(
            class_name=ctor_class.name,
            self_var=target_addr,
            ctor=ctor,
            args=ctor_args,
        )
        if dynamic_slot_var is not None and self._current_block.terminator is None:
            self._emit_dynamic_cleanup_push(
                ptr_var=target_addr,
                kind="class",
                hir_type=target_type,
                class_name=ctor_class.name,
                owns_heap=False,
                slot_var=dynamic_slot_var,
            )
        self._store_class_cleanup_initialized_flag(target_initialized_flag, True)
        self._mark_constructor_self_field_runtime_initialized(stmt)
        return True

    @override
    def _assignment_target_addr(
        self, target: HirExpression
    ) -> MirVar | None:
        if isinstance(target, HirNameRef):
            return self._assign_target_alloc(target)
        if isinstance(target, HirAttr):
            return self._lower_lvalue_addr(target, use_narrowing=False)
        if isinstance(target, HirCall) and not target.args:
            ref_var, _ = self._lower_expr(target.callee)
            return ref_var
        if isinstance(target, HirSubscript) and not isinstance(
            target.index,
            HirSlice,
        ):
            return self._lower_subscript_addr(target)
        return None

    @override
    def _store_to_existing_target(
        self: AssignmentLoweringHost,
        target: HirExpression,
        val: MirVar,
        *,
        cleanup_existing: bool = True,
    ) -> None:
        if isinstance(target, HirNameRef):
            alloc = self._assign_target_alloc(target)
            if alloc is None:
                raise NameError(f"Unknown assignment target: {target.name}")
            self._sync_assignment_callable_storage_metadata(alloc, val)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=val),
                    rhs=MirOperand(kind="var", value=alloc),
                )
            )
            self._invalidate_match_narrowing_for_assignment_target(target, alloc)
            return

        if isinstance(target, HirAttr):
            addr = self._lower_lvalue_addr(target, use_narrowing=False)
            self._store_to_addr(
                addr,
                val,
                self._required_target_type(target),
                cleanup_existing=cleanup_existing,
            )
            self._invalidate_match_narrowing_for_assignment_target(target, addr)
            return

        if isinstance(target, HirCall) and not target.args:
            ref_var, _ = self._lower_expr(target.callee)
            self._store_to_addr(
                ref_var,
                val,
                self._required_target_type(target),
                cleanup_existing=cleanup_existing,
            )
            self._invalidate_match_narrowing_for_assignment_target(target, ref_var)
            return

        if isinstance(target, HirSubscript):
            self._store_to_subscript_target(
                target,
                val,
                cleanup_existing=cleanup_existing,
            )
            return

        raise TypeError(f"unsupported assignment target: {type(target).__name__}")

    @override
    def _store_to_subscript_target(
        self: AssignmentLoweringHost,
        target: HirSubscript,
        val: MirVar,
        *,
        cleanup_existing: bool,
    ) -> None:
        if resolved_sequence_setitem(target) is not None:
            self._emit_sequence_protocol_setitem(target, val)
            return
        if self._is_slice_assignment_target(target):
            if self._lower_slice_assign(target, val):
                return
            raise TypeError(
                "slice assignment requires list[T] or resolved __setitem__(slice, value)"
            )

        obj_type = self._canonical_type(self._expr_storage_type_hint(target.obj))
        if isinstance(obj_type, HirDictType):
            self._emit_dict_set(target, val, obj_type)
            return

        addr = self._lower_subscript_addr(target)
        if addr is None:
            raise TypeError("subscript assignment target is not addressable")
        self._store_to_addr(
            addr,
            val,
            self._required_target_type(target),
            cleanup_existing=cleanup_existing,
        )
        self._invalidate_match_narrowing_for_assignment_target(target, addr)

    @override
    def _emit_dict_set(
        self: AssignmentLoweringHost,
        target: HirSubscript,
        val: MirVar,
        dict_type: HirDictType,
    ) -> None:
        dict_var, _ = self._lower_expr(target.obj)
        key_var, _ = self._lower_expr(target.index)
        storage_abi = callable_storage_abi(dict_var)
        value_metadata = self._project_dict_value_callable_metadata(
            dict_var,
            storage_abi,
        )
        payload = DictSetPayload(
            key_type=dict_type.key,
            value_type=dict_type.value,
            key=key_var,
            value=val,
            callable_storage_abi=storage_abi,
            callable_metadata=value_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DICT_SET,
                lhs=MirOperand(kind="var", value=dict_var),
                rhs=MirOperand(kind="const", value=payload.as_metadata()),
            )
        )

    @override
    def _sync_assignment_callable_storage_metadata(
        self: AssignmentLoweringHost,
        alloc: MirVar,
        value: MirVar,
    ) -> None:
        self._copy_callable_storage_abi(alloc, value)

    @override
    def _is_slice_assignment_target(self: AssignmentLoweringHost, target: HirSubscript) -> bool:
        if isinstance(target.index, HirSlice):
            return True
        index_type = self._canonical_type(target.index.resolved_type)
        return isinstance(index_type, HirUnresolvedType) and index_type.name == "slice"

    @override
    def _emit_sequence_protocol_setitem(
        self: AssignmentLoweringHost,
        target: HirSubscript,
        value: MirVar,
    ) -> None:
        setitem = resolved_sequence_setitem(target)
        if setitem is None:
            raise TypeError("sequence assignment requires resolved __setitem__ metadata")
        obj_var, _ = self._lower_expr(target.obj)
        index_var, _ = self._lower_expr(target.index)
        result = self._current_func.new_var("seq_setitem")
        result.type = setitem.return_type or HirPrimitiveType(
            kind=PrimitiveKind.NONETYPE
        )
        self._emit_sequence_protocol_method_call(
            obj_var,
            setitem,
            [index_var, value],
            result,
        )

    @override
    def _store_to_addr(
        self: AssignmentLoweringHost,
        addr: MirVar,
        val: MirVar,
        target_type: HirType,
        *,
        cleanup_existing: bool = True,
    ) -> None:
        staged_type = target_type if cleanup_existing else None
        staging_host = cast(OwnedAssignmentStagingHost, cast(object, self))
        retired = None
        with staged_owned_assignment(staging_host, val, staged_type) as staged:
            retired = replace_throwing_owned_value(
                staging_host, addr, staged, staged_type
            )
            if retired is None:
                if cleanup_existing:
                    self._emit_destructor_for_address(addr, target_type)
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=staged),
                        rhs=MirOperand(kind="var", value=addr),
                    )
                )
        if retired is not None:
            self._emit_destructor_for_address(retired, target_type)

    @override
    def _assign_target_alloc(self: AssignmentLoweringHost, target: HirNameRef) -> MirVar | None:
        alloc = self._var_map.get(target.name)
        if alloc is not None:
            return alloc
        resolved = target.resolved_def
        if isinstance(resolved, HirVarDecl) and resolved.is_global:
            return self._module_global_for_decl(resolved)
        return None

    @override
    def _required_target_type(self: AssignmentLoweringHost, target: HirExpression) -> HirType:
        target_type = self._canonical_type(
            target.resolved_type or self._expr_storage_type_hint(target)
        )
        if target_type is None and isinstance(target, HirCall) and not target.args:
            callee_type = self._canonical_type(target.callee.resolved_type)
            if isinstance(callee_type, HirRefType):
                target_type = self._canonical_type(callee_type.inner)
        if target_type is None:
            raise TypeError("assignment target requires resolved HIR type metadata")
        return target_type
