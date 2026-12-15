"""MIR lowering for function and method call expressions."""

from __future__ import annotations

from abc import ABC
from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirClass,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListType,
    HirNameRef,
    HirParam,
    HirPtrType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.call_attr import AttributeCallLoweringMixin
from cyc.mir.call_builtins import BuiltinCallLoweringMixin
from cyc.mir.call_class_snapshots import (
    CallClassSnapshotHost,
    release_call_class_arg_snapshots,
    snapshot_by_value_class_arg,
)
from cyc.mir.call_ordered_args import (
    OrderedCallLoweringHost,
    ensure_remaining_call_unpack_temps,
    lower_ordered_call_arguments,
    scheduled_unpack_temp_ids,
)
from cyc.mir.callable_storage_abi import project_callable_storage_fields_for_abi
from cyc.mir.cleanup_contract import ClassCleanupMetadata, CleanupEntry
from cyc.mir.eh import (
    MirInvokeTerminator,
)
from cyc.mir.expression_contract import ExpressionLoweringResult, mir_hir_type
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.ptr_primitives import lower_ptr_intrinsic_call

__all__: list[str] = ["CallExpressionLoweringMixin"]


if TYPE_CHECKING:
    from cyc.mir.attribute_call_host import AttributeCallLoweringContext
    from cyc.mir.expression_host import ExpressionLoweringContext

    class _CallExpressionLoweringHost(
        ExpressionLoweringContext,
        AttributeCallLoweringContext,
        Protocol,
    ):
        """Declare that the call fragment consumes both expression and attribute-call capabilities."""

        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...

        def _new_cleanup_owner_flag(
            self, variable_name: str, *, initialized: bool = True
        ) -> MirVar: ...

else:

    class _CallExpressionLoweringHost:
        """Runtime empty base class; replaced by the function lowering contract during static checking."""


class CallExpressionLoweringMixin(
    AttributeCallLoweringMixin,
    BuiltinCallLoweringMixin,
    _CallExpressionLoweringHost,
    ABC,
):
    """Lower direct calls, method calls, constructors, and call-like deref."""

    if TYPE_CHECKING:

        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...

        @override
        def _lower_builtin_call_expr(
            self,
            expr: HirCall,
            callee_name: str,
        ) -> tuple[MirVar, HirType | None] | None: ...

    @override
    def _lower_call_expr(self, expr: HirCall) -> ExpressionLoweringResult:
        """Lower a call after dispatching special forms and direct calls."""
        self._lower_call_unpack_temps(expr)
        special = self._lower_call_special_cases(expr)
        if special is not None:
            return special
        return self._lower_direct_call_expr(expr)

    @override
    def _lower_call_special_cases(
        self,
        expr: HirCall,
    ) -> ExpressionLoweringResult | None:
        # HIR already resolved zero-value constructor dispatch; do not let a same-named dynamic type-object or
        # stale dispatch metadata override the resolved call target.
        if expr.is_type_object_zero_call:
            return self._zero_value(
                self._current_func, expr.resolved_type
            ), expr.resolved_type

        ptr_intrinsic = lower_ptr_intrinsic_call(
            cast(FunctionLoweringHost, cast(object, self)),
            expr,
        )
        if ptr_intrinsic is not None:
            return ptr_intrinsic

        deref_call = self._lower_explicit_deref_call(expr)
        if deref_call is not None:
            return deref_call

        attr_callable_value_call = (
            isinstance(expr.callee, HirAttr)
            and expr.resolved_func is None
            and isinstance(
                self._canonical_type(expr.callee.resolved_type),
                HirFuncType,
            )
        )
        if isinstance(expr.callee, HirAttr) and not attr_callable_value_call:
            return self._lower_attr_call_expr(expr)

        interface_ctor = self._lower_interface_type_object_constructor_call(expr)
        if interface_ctor is not None:
            return interface_ctor

        variant_ctor = self._lower_variant_type_object_constructor_call(expr)
        if variant_ctor is not None:
            return variant_ctor

        # Constructor call through a statically-known type object: T(args).
        ctor_class = self._constructor_class_for_call(expr)
        if ctor_class is not None:
            class_name = ctor_class.name
            ctor = self._resolved_constructor_for_call(expr)
            if (
                self._dynamic_cleanup_stack is not None
                and self._dynamic_temp_region_depth > 0
                and self._class_has_cleanup_effect(class_name)
                and expr.resolved_type is not None
            ):
                # Temporaries in loop conditions or short-circuit RHS may be evaluated repeatedly or conditionally: evaluate args first,
                # then heap-allocate raw storage and construct with free-on-failure rollback, pushing to the dynamic stack only on success.
                ctor_args = self._lower_constructor_arg_exprs(ctor, expr)
                struct_var = self._current_func.new_var(f"{class_name}_heap_ctor")
                struct_var.type = expr.resolved_type
                struct_var.type_hint = class_name
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.HEAP_ALLOC_TEMP,
                        dest=struct_var,
                        rhs=MirOperand(kind="const", value=expr.resolved_type),
                    )
                )
                rollback_label = (
                    self._build_heap_temp_ctor_rollback_landing(struct_var)
                    if self._uses_zero_cost_exceptions()
                    else None
                )
                self._emit_constructor_call(
                    class_name=class_name,
                    self_var=struct_var,
                    ctor=ctor,
                    args=ctor_args,
                    unwind_label=rollback_label,
                )
                if self._current_block.terminator is None:
                    self._emit_dynamic_cleanup_push(
                        ptr_var=struct_var,
                        kind="class",
                        hir_type=expr.resolved_type,
                        class_name=class_name,
                        owns_heap=True,
                        slot_var=None,
                    )
                return struct_var, None
            ctor_args = self._lower_constructor_arg_exprs(ctor, expr)
            struct_var = self._current_func.new_var(f"{class_name}_ctor")
            struct_var.type = expr.resolved_type
            struct_var.type_hint = class_name
            entry = self._current_func.entry_block or self._current_block
            insert_idx = 0
            while insert_idx < len(entry.instructions):
                existing_instr = entry.instructions[insert_idx]
                if (
                    not isinstance(existing_instr, MirInstr)
                    or existing_instr.opcode != Opcode.ALLOCA
                ):
                    break
                insert_idx += 1
            entry.instructions.insert(
                insert_idx,
                MirInstr(
                    opcode=Opcode.ALLOCA,
                    dest=struct_var,
                ),
            )
            self._emit_constructor_call(
                class_name=class_name,
                self_var=struct_var,
                ctor=ctor,
                args=ctor_args,
            )
            if self._current_block.terminator is None:
                if self._class_has_cleanup_effect(class_name):
                    if self._dynamic_cleanup_stack is not None:
                        slot_var = self._dynamic_slot_var_for_alloc(struct_var)
                        _ = self._emit_dynamic_cleanup_push(
                            ptr_var=struct_var,
                            kind="class",
                            hir_type=expr.resolved_type,
                            class_name=class_name,
                            owns_heap=False,
                            slot_var=slot_var,
                        )
                        self._cleanup_vars.append(
                            CleanupEntry(
                                "class",
                                struct_var.name,
                                ClassCleanupMetadata(class_name, None),
                            )
                        )
                    else:
                        flag_var = self._new_cleanup_owner_flag(
                            struct_var.name, initialized=True
                        )
                        self._cleanup_vars.append(
                            CleanupEntry(
                                "class",
                                struct_var.name,
                                ClassCleanupMetadata(class_name, flag_var),
                            )
                        )
                else:
                    self._cleanup_vars.append(
                        CleanupEntry("class", struct_var.name, class_name)
                    )
            return struct_var, None

        if isinstance(expr.callee, HirNameRef):
            callee_name = expr.callee.name
            grounded = self._grounding.function(callee_name)
            if grounded is not None:
                ensure_remaining_call_unpack_temps(
                    cast(OrderedCallLoweringHost, cast(object, self)), expr
                )
                target_name = grounded.c_symbol or callee_name
                dest = self._emit_grounded_call(target_name, expr.args)
                if expr.resolved_type is not None:
                    dest.type = expr.resolved_type
                return dest, expr.resolved_type
            builtin_call = self._lower_builtin_call_expr(expr, callee_name)
            if builtin_call is not None:
                return builtin_call

        return None

    @override
    def _resolve_direct_call_target(
        self,
        expr: HirCall,
    ) -> tuple[
        str,
        HirFunction | None,
        MirVar | None,
        HirType | None,
        list[HirExpression],
        set[int],
    ]:
        callee_name = "unknown"
        resolved_func = None
        if isinstance(expr.callee, HirNameRef):
            callee_name = expr.callee.name

            if expr.callee.resolved_def and isinstance(
                expr.callee.resolved_def, HirVarDecl
            ):
                var_decl = expr.callee.resolved_def
                if (
                    var_decl.initializer
                    and isinstance(var_decl.initializer, HirNameRef)
                    and not (
                        var_decl.type_annotation is not None
                        and isinstance(
                            self._canonical_type(var_decl.type_annotation), HirFuncType
                        )
                    )
                ):
                    callee_name = var_decl.initializer.name
                    if var_decl.initializer.resolved_def and isinstance(
                        var_decl.initializer.resolved_def, HirFunction
                    ):
                        resolved_func = var_decl.initializer.resolved_def
            elif expr.callee.resolved_def and isinstance(
                expr.callee.resolved_def, HirFunction
            ):
                resolved_func = expr.callee.resolved_def
        if isinstance(expr.resolved_func, HirFunction):
            resolved_func = expr.resolved_func
            callee_name = self._lowered_function_name(resolved_func)

        callee_value = None
        callee_func_type = self._canonical_type(expr.callee.resolved_type)
        if resolved_func is None and isinstance(callee_func_type, HirFuncType):
            callee_value, _ = self._lower_expr(expr.callee)

        # Build args with captured variables
        args = list(expr.args)
        lvalue_argument_ids: set[int] = set()
        if resolved_func and expr.kwargs:
            args = self._complete_call_args(resolved_func, args, expr.kwargs)
        if resolved_func is not None:
            by_ref_ids = {id(captured) for captured in resolved_func.captured_by_ref}
            for captured in resolved_func.captured_vars:
                captured_expr = HirNameRef(name=captured.name, resolved_def=captured)
                if id(captured) in by_ref_ids:
                    lvalue_argument_ids.add(id(captured_expr))
                args.append(captured_expr)

        if resolved_func and len(args) < len(resolved_func.params):
            args = self._complete_call_args(resolved_func, args, {})

        return (
            callee_name,
            resolved_func,
            callee_value,
            callee_func_type,
            args,
            lvalue_argument_ids,
        )

    @override
    def _lower_call_arguments(
        self,
        args: list[HirExpression],
        lvalue_argument_ids: set[int],
        resolved_func: HirFunction | None,
        callee_value: MirVar | None,
        call_expr: HirCall | None = None,
        callee_param_types: Sequence[HirType] | None = None,
    ) -> tuple[list[MirVar], bool]:
        callee_params = list(resolved_func.params) if resolved_func is not None else []
        allow_clean_callable_arg = self._call_site_uses_clean_value_param_abi(
            resolved_func
        )
        if call_expr is not None:
            lowered_args = lower_ordered_call_arguments(
                cast(OrderedCallLoweringHost, cast(object, self)),
                call_expr,
                args,
                resolved_func=resolved_func,
                callee_param_types=callee_param_types,
                param_offset=0,
                lvalue_argument_ids=lvalue_argument_ids,
                allow_clean_callable_arg=allow_clean_callable_arg,
            )
        else:
            non_captured_limit = (
                max(0, len(callee_params) - len(resolved_func.captured_vars))
                if resolved_func is not None
                else len(callee_params)
            )
            lowered_args = []
            for index, arg in enumerate(args):
                if id(arg) in lvalue_argument_ids:
                    av = self._lower_lvalue_addr(arg)
                else:
                    param_node = (
                        callee_params[index] if index < len(callee_params) else None
                    )
                    if index < len(callee_params):
                        expected_type = (
                            callee_params[index].type_annotation
                            or callee_params[index].resolved_type
                        )
                    elif callee_param_types is not None and index < len(
                        callee_param_types
                    ):
                        expected_type = callee_param_types[index]
                    else:
                        expected_type = arg.resolved_type
                    av, _ = self._lower_expr_with_callable_abi_context(
                        arg,
                        expected_type=expected_type,
                        allow_clean_callable=allow_clean_callable_arg,
                    )
                    av = snapshot_by_value_class_arg(
                        cast(CallClassSnapshotHost, cast(object, self)),
                        av,
                        expected_type,
                        param=param_node,
                        is_captured_param=(
                            param_node is not None and index >= non_captured_limit
                        ),
                        is_lvalue_arg=False,
                    )
                lowered_args.append(av)
        clean_callable_call = False
        if callee_value is not None:
            clean_callable_call = callee_value.callable_abi == "clean"
            if clean_callable_call:
                lowered_args = self._materialize_owned_call_args(
                    lowered_args,
                    args,
                    callee_params,
                    clean_callable_params=True,
                )
            else:
                raise TypeError(
                    "unsupported runtime callable value without clean callable ABI"
                )
        else:
            direct_call_uses_clean_params = self._call_site_uses_clean_value_param_abi(
                resolved_func
            )
            if self._current_function_uses_zero_cost_call_cleanup():
                lowered_args = self._materialize_owned_call_args(
                    lowered_args,
                    args,
                    callee_params,
                    clean_callable_params=direct_call_uses_clean_params,
                )

        return lowered_args, clean_callable_call

    @override
    def _lower_direct_call_expr(
        self,
        expr: HirCall,
    ) -> ExpressionLoweringResult:
        (
            callee_name,
            resolved_func,
            callee_value,
            callee_func_type,
            args,
            lvalue_argument_ids,
        ) = self._resolve_direct_call_target(expr)
        lowered_args, clean_callable_call = self._lower_call_arguments(
            args,
            lvalue_argument_ids,
            resolved_func,
            callee_value,
            call_expr=expr,
            callee_param_types=(
                callee_func_type.params
                if isinstance(callee_func_type, HirFuncType)
                else None
            ),
        )
        v = self._current_func.new_var("call")
        v.type = expr.resolved_type
        result_targets = self._call_result_static_targets(expr, resolved_func)
        self._mark_callable_result_storage_abi_from_functions(
            v,
            expr.resolved_type,
            result_targets,
        )
        if self._runtime_callable_expr_is_legacy_boundary_source(expr):
            v.legacy_callable_boundary = True
        call_callee = (
            MirOperand(kind="var", value=callee_value, type=callee_func_type)
            if callee_value is not None
            else MirOperand(kind="const", value=callee_name)
        )
        _ = self._emit_call_or_invoke(
            callee=call_callee,
            args=lowered_args,
            dest=v,
            return_type=expr.resolved_type,
            may_unwind_for_cleanup=(
                self._call_may_unwind_for_function_cleanup(resolved_func)
                or self._clean_callable_call_may_unwind_for_function_cleanup(
                    clean_callable_call
                )
            ),
        )
        return v, expr.resolved_type

    def _runtime_callable_expr_is_legacy_boundary_source(
        self,
        expr: HirExpression,
    ) -> bool:
        return self._expr_is_legacy_callable_boundary_source(expr)

    @override
    def _materialize_owned_call_args(
        self,
        lowered_args: list[MirVar],
        arg_exprs: Sequence[HirExpression | MirVar],
        params: Sequence[HirParam | HirType],
        *,
        param_offset: int = 0,
        clean_callable_params: bool = True,
        clean_callable_param_indices: set[int] | None = None,
    ) -> list[MirVar]:
        materialized_args: list[MirVar] = []
        for index, (arg_var, arg_expr) in enumerate(zip(lowered_args, arg_exprs)):
            param_index = index + param_offset
            param_type = self._call_param_type_at(params, param_index)
            if clean_callable_param_indices is not None:
                param_uses_clean_callable = param_index in clean_callable_param_indices
            else:
                param_uses_clean_callable = clean_callable_params
            transfer_callable_ownership = isinstance(param_type, HirFuncType) and (
                not param_uses_clean_callable or arg_var.callable_abi == "clean"
            )
            if (
                isinstance(param_type, HirTupleType)
                and self._tuple_needs_cleanup(param_type)
                and not arg_var.owns_tuple_environment
            ):
                copy_v = self._current_func.new_var("tuple_arg")
                copy_v.type = param_type
                self._copy_callable_storage_abi_preserving_existing(copy_v, arg_var)
                tuple_storage_abi = arg_var.callable_storage_abi
                tuple_metadata = project_callable_storage_fields_for_abi(
                    tuple_storage_abi
                )
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.TUPLE_COPY,
                        dest=copy_v,
                        lhs=MirOperand(kind="var", value=arg_var),
                        rhs=MirOperand(
                            kind="const",
                            value={
                                "type": param_type,
                                "callable_storage_abi": tuple_storage_abi,
                                **tuple_metadata,
                            },
                        ),
                    )
                )
                arg_var = copy_v
            materialized_args.append(
                self._materialize_owned_subscript_source(
                    arg_var,
                    (
                        arg_expr.resolved_type
                        if isinstance(arg_expr, HirExpression)
                        else mir_hir_type(arg_expr)
                    ),
                    transfer_callable_ownership=transfer_callable_ownership,
                    transfer_container_ownership=isinstance(
                        param_type, (HirListType, HirDictType, HirSetType)
                    ),
                    transfer_tuple_ownership=isinstance(param_type, HirTupleType),
                    transfer_variant_ownership=is_variant_family_type(param_type),
                )
            )
        return materialized_args

    def _call_param_type_at(
        self,
        params: Sequence[HirParam | HirType],
        param_index: int,
    ) -> HirType | None:
        if param_index < 0 or param_index >= len(params):
            return None
        param = params[param_index]
        if isinstance(param, HirParam):
            return self._canonical_type(param.type_annotation or param.resolved_type)
        return self._canonical_type(param)

    def _call_has_runtime_kwargs_unpack(self, call: HirCall) -> bool:
        return bool(call.runtime_kwarg_sources or call.kw_unpack_args)

    def _call_result_static_targets(
        self, expr: HirCall, resolved_func: HirFunction | None
    ) -> list[HirFunction]:
        if self._call_has_runtime_kwargs_unpack(expr):
            return []
        targets = self._call_target_functions(expr)
        if targets:
            return targets
        if isinstance(resolved_func, HirFunction):
            return [resolved_func]
        return []

    def _lower_call_unpack_temps(self, expr: HirCall) -> None:
        scheduled_ids = scheduled_unpack_temp_ids(expr)
        for temp in expr.unpack_temporaries:
            if id(temp) in scheduled_ids:
                continue
            self._lower_var_decl(cast(HirVarDecl, temp))

    def _lower_explicit_deref_call(
        self,
        expr: HirCall,
    ) -> ExpressionLoweringResult | None:
        if (
            expr.args
            or expr.kwargs
            or expr.kw_unpack_args
            or expr.runtime_kw_unpack_dicts
        ):
            return None
        if isinstance(expr.callee, HirNameRef) and isinstance(
            expr.callee.resolved_def, (HirFunction, HirClass)
        ):
            return None
        ref_type = self._canonical_type(expr.callee.resolved_type)
        if not isinstance(ref_type, (HirRefType, HirCrefType)):
            return None
        ref_var, _ = self._lower_expr(expr.callee)
        inner_type = self._canonical_type(ref_type.inner)
        if (
            isinstance(inner_type, HirUnresolvedType)
            and inner_type.name in self._class_fields
        ):
            ref_var.type = inner_type
            ref_var.type_hint = inner_type.name
            return ref_var, expr.resolved_type
        v = self._current_func.new_var("deref")
        v.type = expr.resolved_type
        if isinstance(ref_type, HirPtrType):
            self._mark_clean_callable_storage_abi(v, expr.resolved_type)
            if isinstance(inner_type, HirFuncType):
                v.callable_abi = "clean"
        elif (
            isinstance(inner_type, HirFuncType)
            and ref_var.ref_inner_callable_abi == "clean"
        ):
            v.callable_abi = "clean"
        self._apply_ref_inner_callable_storage_abi(v, expr.resolved_type, ref_var)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=v,
                lhs=MirOperand(kind="var", value=ref_var),
            )
        )
        return v, expr.resolved_type

    @override
    def _emit_zero_cost_invoke_call(
        self,
        *,
        callee: MirOperand,
        args: list[MirVar],
        dest: MirVar | None,
        return_type: HirType | None,
        unwind_label: str,
        normal_label_prefix: str = "invoke_normal",
    ) -> MirBasicBlock:
        """Emit a zero-cost EH invoke and continue lowering in its normal block."""

        current_func = cast(MirFunction | None, self._current_func)
        current_block = cast(MirBasicBlock | None, self._current_block)
        if current_func is None or current_block is None:
            raise RuntimeError("Cannot emit invoke outside an active MIR function")
        if current_block.terminator is not None:
            raise RuntimeError("Cannot emit invoke from an already terminated block")

        normal_block = current_func.new_block(normal_label_prefix)
        current_block.terminator = MirInvokeTerminator(
            callee=callee,
            args=tuple(args),
            normal_label=normal_block.label,
            unwind_label=unwind_label,
            dest=dest,
            return_type=return_type,
        )
        self._current_block = normal_block
        return normal_block

    @override
    def _emit_call_or_invoke(
        self,
        *,
        callee: MirOperand,
        args: list[MirVar],
        dest: MirVar | None,
        return_type: HirType | None,
        unwind_label: str | None = None,
        may_unwind_for_cleanup: bool = False,
    ) -> bool:
        release_call_class_arg_snapshots(
            cast(CallClassSnapshotHost, cast(object, self)),
            args,
        )
        if unwind_label is None:
            unwind_label = self._active_zero_cost_call_unwind_label()
        if unwind_label is None and may_unwind_for_cleanup:
            unwind_label = self._zero_cost_function_cleanup_unwind_label()
        if unwind_label is None:
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CALL,
                    dest=dest,
                    lhs=callee,
                    rhs=MirOperand(kind="const", value=args),
                )
            )
            return False
        _ = self._emit_zero_cost_invoke_call(
            callee=callee,
            args=args,
            dest=dest,
            return_type=return_type,
            unwind_label=unwind_label,
        )
        return True

    @override
    def _active_zero_cost_call_unwind_label(self) -> str | None:
        catch_cleanup_label = self._active_zero_cost_catch_cleanup_label()
        if catch_cleanup_label is not None:
            return self._zero_cost_scope_cleanup_rethrow_unwind_label(
                catch_cleanup_label
            )
        active_unwind_label = self._active_zero_cost_unwind_label()
        if active_unwind_label is None:
            return None
        if self._active_zero_cost_region_handles_scope_cleanup():
            return active_unwind_label
        return self._zero_cost_scope_cleanup_rethrow_unwind_label(active_unwind_label)

    @override
    def _call_may_unwind_for_function_cleanup(
        self,
        function: HirFunction | None,
    ) -> bool:
        if not isinstance(function, HirFunction):
            return False
        if self._active_zero_cost_unwind_label() is not None:
            return False
        if self._active_zero_cost_catch_cleanup_label() is not None:
            return False
        if not self._zero_cost_function_needs_cleanup():
            return False
        return self._function_exception_effect_summary(
            function,
            set(),
        ).may_unwind

    def _clean_callable_call_may_unwind_for_function_cleanup(
        self, clean_callable_call: bool
    ) -> bool:
        if not clean_callable_call:
            return False
        if self._active_zero_cost_unwind_label() is not None:
            return False
        if self._active_zero_cost_catch_cleanup_label() is not None:
            return False
        return self._zero_cost_function_needs_cleanup()
