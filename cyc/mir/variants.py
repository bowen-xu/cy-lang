"""MIR lowering helpers for variant-specific operations."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirCall,
    HirDictType,
    HirFuncType,
    HirFunction,
    HirClass,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.mir.exception_abi import uses_explicit_exception_state_abi
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class VariantLoweringMixin:
    """Lower variant operations that require tag-based control flow."""

    def _lower_interface_type_object_constructor_call(self, expr: HirCall):
        cases = getattr(expr, "_interface_type_object_constructor_cases", None) or []
        if not cases:
            return None

        type_object_value, _ = self._lower_expr(expr.callee)
        result_type = expr.resolved_type
        target_name = getattr(expr, "_interface_type_object_constructor_target_name", None)
        table_symbol = None
        if target_name is not None:
            table_symbol = self._register_type_object_constructor_table(target_name=target_name, cases=cases)
            expr._interface_type_object_constructor_table_symbol = table_symbol
        if self._can_emit_interface_type_object_constructor_table_call(expr, cases, table_symbol):
            return self._emit_interface_type_object_constructor_table_call(expr, type_object_value, cases, table_symbol, result_type)

        result_slot = self._current_func.new_var("interface_type_ctor_result_addr")
        result_slot.type = result_type
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=result_slot))

        merge_block = self._current_func.new_block("interface_type_ctor_merge")
        case_blocks = [self._current_func.new_block(f"interface_type_ctor_case{index}") for index, _ in enumerate(cases)]
        trap_block = self._current_func.new_block("interface_type_ctor_bad_type")
        self._emit_interface_type_object_constructor_dispatch(type_object_value, cases, case_blocks, trap_block, table_symbol)

        for case_block, case in zip(case_blocks, cases):
            self._current_block = case_block
            case_cleanup_start = len(getattr(self, "_cleanup_vars", []))
            class_obj = case["class"]
            class_name = class_obj.name if isinstance(class_obj, HirClass) else str(class_obj)
            class_type = HirUnresolvedType(name=class_name)
            struct_var = self._current_func.new_var(f"{class_name}_ctor")
            struct_var.type = class_type
            struct_var.type_hint = class_name
            self._cleanup_vars.append(("class", struct_var.name, class_name))
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=struct_var))

            ctor = case.get("ctor")
            case_call = HirCall(
                callee=HirNameRef(name=class_name, resolved_def=class_obj),
                args=list(case.get("args") or []),
                kwargs=dict(case.get("kwargs") or {}),
            )
            self._emit_constructor_call(
                class_name=class_name,
                self_var=struct_var,
                ctor=ctor,
                args=self._lower_constructor_arg_exprs(ctor, case_call),
            )
            if self._current_block.terminator is not None:
                self._discard_variant_case_cleanup(case_cleanup_start)
                continue
            boxed = self._current_func.new_var("interface_type_ctor_boxed")
            boxed.type = result_type
            self._discard_class_cleanup_for_var(struct_var)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VARIANT_NEW,
                dest=boxed,
                lhs=MirOperand(kind="var", value=struct_var),
                rhs=MirOperand(kind="const", value={
                    "variant_type": result_type,
                    "selected_index": case["result_index"],
                    "value_type": class_type,
                }),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=boxed),
                rhs=MirOperand(kind="var", value=result_slot),
            ))
            self._emit_and_discard_variant_case_cleanup(case_cleanup_start)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=merge_block.label),
                )

        self._current_block = trap_block
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))

        self._current_block = merge_block
        result_var = self._current_func.new_var("interface_type_ctor_result")
        result_var.type = result_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=result_var,
            lhs=MirOperand(kind="var", value=result_slot),
        ))
        return result_var, result_type

    def _can_emit_interface_type_object_constructor_table_call(
        self,
        expr: HirCall,
        cases,
        table_symbol: str | None,
        *,
        owned_result: bool | None = None,
    ) -> bool:
        if table_symbol is None:
            return False
        table_args = self._interface_type_object_constructor_table_args(expr, cases)
        if table_args is None:
            return False
        constructor_may_unwind = self._interface_type_object_constructor_cases_may_unwind(cases)
        if owned_result is None:
            owned_result = self._interface_type_object_constructor_uses_owned_result(expr, getattr(expr, "resolved_type", None))
        current_func = getattr(self, "_current_func", None)
        if (
            current_func is not None
            and uses_explicit_exception_state_abi(current_func)
            and constructor_may_unwind
        ):
            return False
        if constructor_may_unwind and not self._uses_zero_cost_exceptions():
            return False
        arg_exprs, expected_arg_types = table_args
        clean_callable_arg_indices = self._interface_type_object_constructor_clean_callable_arg_indices(cases, expected_arg_types)
        if clean_callable_arg_indices is None:
            return False
        for index in clean_callable_arg_indices:
            if index >= len(arg_exprs) or index >= len(expected_arg_types or ()):
                continue
            expected_type = self._canonical_type(expected_arg_types[index])
            expr_lowers_to_clean_callable = getattr(self, "_expr_lowers_to_clean_callable", None)
            if (
                isinstance(expected_type, HirFuncType)
                and callable(expr_lowers_to_clean_callable)
                and not expr_lowers_to_clean_callable(arg_exprs[index])
            ):
                return False
        for index, arg_type in enumerate(expected_arg_types or ()):
            if (
                index not in clean_callable_arg_indices
                and self._type_contains_runtime_callable_storage(arg_type)
            ):
                return False
        for case in cases:
            ctor = case.get("ctor")
            class_obj = case.get("class")
            if not isinstance(class_obj, HirClass):
                return False
            if ctor is None:
                continue
            if not isinstance(ctor, HirFunction):
                return False
            class_name = class_obj.name
            if not self._function_supports_zero_cost_fast_path(ctor):
                return False
        return expected_arg_types is not None

    def _interface_type_object_constructor_clean_callable_arg_indices(self, cases, expected_arg_types) -> set[int] | None:
        clean_indices: set[int] = set()
        for index, expected_type in enumerate(expected_arg_types or ()):
            expected_type = self._canonical_type(expected_type)
            if not self._type_object_param_type_can_use_clean_callable_storage_abi(expected_type):
                continue
            for case in cases:
                ctor = case.get("ctor")
                if not isinstance(ctor, HirFunction):
                    return None
                if not self._function_supports_zero_cost_fast_path(ctor):
                    return None
                params = list(getattr(ctor, "params", []) or [])
                param_offset = 1 if params and getattr(params[0], "name", None) == "self" else 0
                param_index = param_offset + index
                if param_index >= len(params):
                    return None
                actual_type = self._canonical_type(getattr(params[param_index], "type_annotation", None))
                if (
                    not self._type_object_param_type_can_use_clean_callable_storage_abi(actual_type)
                    or repr(actual_type) != repr(expected_type)
                ):
                    return None
            clean_indices.add(index)
        return clean_indices

    def _interface_type_object_constructor_table_args(self, expr: HirCall, cases):
        """Return the single positional ABI argument list usable by a table call.

        The boxed constructor helper ABI is shared by all entries in a dispatch
        table.  It is safe to lower the fast path for multiple cases only when
        every case consumes the same user-provided expressions in the same
        constructor-parameter order and with the same closed parameter types.
        Defaults are accepted only when there is no runtime choice between
        actual-specific defaults, or when every actual contributes the same
        side-effect-free literal default at the same ABI position.
        """
        allow_defaults = len(cases) == 1
        expected_args = None
        expected_arg_keys = None
        expected_arg_types = None
        for case in cases:
            ctor = case.get("ctor")
            case_args = list(case.get("args") or [])
            case_kwargs = dict(case.get("kwargs") or {})
            if ctor is None:
                completed_args = []
                arg_keys = ()
                arg_types = ()
                if case_args or case_kwargs:
                    return None
            elif isinstance(ctor, HirFunction):
                completed_args = self._complete_call_args(ctor, case_args, case_kwargs, skip_self=True)
                params = list(getattr(ctor, "params", []) or [])
                param_offset = 1 if params and getattr(params[0], "name", None) == "self" else 0
                params = params[param_offset:param_offset + len(completed_args)]
                if len(params) != len(completed_args):
                    return None
                arg_types = tuple(getattr(param, "type_annotation", None) for param in params)
                arg_keys = []
                for index, (arg, param) in enumerate(zip(completed_args, params)):
                    if index < len(case_args):
                        arg_keys.append(("provided", id(arg)))
                    elif getattr(param, "name", None) in case_kwargs:
                        arg_keys.append(("provided", id(arg)))
                    elif allow_defaults:
                        arg_keys.append(("default", id(arg)))
                    else:
                        default_key = self._interface_type_object_constructor_default_arg_key(arg)
                        if default_key is None:
                            return None
                        arg_keys.append(("default", default_key))
                for arg, param_type in zip(completed_args, arg_types):
                    arg_type = getattr(arg, "resolved_type", None)
                    if repr(self._canonical_type(arg_type)) != repr(self._canonical_type(param_type)):
                        return None
            else:
                return None
            if expected_args is None:
                expected_args = completed_args
                expected_arg_keys = tuple(arg_keys)
                expected_arg_types = arg_types
                continue
            if len(completed_args) != len(expected_args):
                return None
            if tuple(arg_keys) != expected_arg_keys:
                return None
            if len(arg_types) != len(expected_arg_types):
                return None
            for left_type, right_type in zip(arg_types, expected_arg_types):
                if repr(self._canonical_type(left_type)) != repr(self._canonical_type(right_type)):
                    return None
        if expected_args is None:
            return None
        return list(expected_args), tuple(expected_arg_types or ())

    def _interface_type_object_constructor_default_arg_key(self, arg):
        if isinstance(arg, HirLiteral):
            return ("literal", arg.kind, arg.value)
        return None

    def _interface_type_object_constructor_cases_may_unwind(self, cases) -> bool:
        may_unwind = getattr(self, "_function_may_unwind_in_zero_cost_context", None)
        for case in cases:
            ctor = case.get("ctor")
            if ctor is None:
                continue
            if not isinstance(ctor, HirFunction):
                return True
            if may_unwind is None or may_unwind(ctor, set()):
                return True
        return False

    def _emit_interface_type_object_constructor_table_call(
        self,
        expr: HirCall,
        type_object_value: MirVar,
        cases,
        table_symbol: str | None,
        result_type,
        *,
        result_address: MirVar | None = None,
    ):
        table_args = self._interface_type_object_constructor_table_args(expr, cases)
        if table_args is None:
            raise ValueError("interface type-object constructor table call has no shared ABI argument list")
        arg_exprs, constructor_arg_types = table_args
        clean_callable_arg_indices = self._interface_type_object_constructor_clean_callable_arg_indices(
            cases,
            constructor_arg_types,
        ) or set()
        lowered_args = []
        for index, arg in enumerate(arg_exprs):
            expected_type = constructor_arg_types[index] if index < len(constructor_arg_types) else getattr(arg, "resolved_type", None)
            av, _ = self._lower_expr_with_callable_abi_context(
                arg,
                expected_type=expected_type,
                allow_clean_callable=index in clean_callable_arg_indices,
            )
            lowered_args.append(av)
        if self._type_object_constructor_call_needs_owned_arg_cleanup():
            lowered_args = self._materialize_owned_call_args(
                lowered_args,
                arg_exprs,
                constructor_arg_types,
                clean_callable_params=False,
                clean_callable_param_indices=clean_callable_arg_indices,
            )
        result = self._current_func.new_var("interface_type_ctor_table_call")
        owned_result = self._interface_type_object_constructor_uses_owned_result(expr, result_type)
        if owned_result:
            result_type = HirUnresolvedType(name="__cy_type_object_owned_result")
        result.type = result_type
        if table_symbol is not None:
            self._enable_type_object_constructor_table_helpers(
                table_symbol=table_symbol,
                cases=cases,
                arg_types=tuple(constructor_arg_types),
                arg_callable_abis=tuple(
                    "clean" if index in clean_callable_arg_indices else None
                    for index, _ in enumerate(constructor_arg_types)
                ),
            )
        unwind_label = None
        if owned_result and result_address is not None:
            if not any(kind == "type_object_owned_result" and name == result_address.name for kind, name, _ in self._cleanup_vars):
                self._cleanup_vars.append(("type_object_owned_result", result_address.name, None))
        if self._interface_type_object_constructor_cases_may_unwind(cases):
            unwind_label = self._active_zero_cost_call_unwind_label()
            if unwind_label is None and (
                (owned_result and result_address is not None)
                or getattr(self, "_zero_cost_function_needs_cleanup", lambda: False)()
                or self._type_object_constructor_args_may_need_owned_cleanup(constructor_arg_types)
            ):
                unwind_label = self._zero_cost_function_cleanup_unwind_label(force=True)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.TYPE_OBJECT_CONSTRUCTOR_CALL,
            dest=result,
            lhs=MirOperand(kind="var", value=type_object_value),
            rhs=MirOperand(kind="const", value={
                "table_symbol": table_symbol,
                "case_count": len(cases),
                "args": lowered_args,
                "arg_types": constructor_arg_types,
                "arg_callable_abis": tuple(
                    "clean" if index in clean_callable_arg_indices else None
                    for index, _ in enumerate(constructor_arg_types)
                ),
                "variant_type": result_type,
                "result_kind": "owned" if owned_result else "variant",
                "result_address": result_address,
                "unwind_label": unwind_label,
            }),
        ))
        return result, result_type

    def _emit_interface_type_object_owned_constructor_local(
        self,
        expr: HirCall,
        type_object_value: MirVar,
        cases,
        table_symbol: str | None,
        result_type,
    ) -> tuple[MirVar, HirType]:
        """Emit an owned-erased constructor result into a cleanup-owned local slot.

        The owned result is a storage carrier, not a user-visible value.  Keeping it
        addressable lets later lowering build non-owning views from it while the
        cleanup stack still owns the erased object lifetime.
        """
        owned_type = HirUnresolvedType(name="__cy_type_object_owned_result")
        result_slot = self._current_func.new_var("type_object_owned_result_addr")
        result_slot.type = owned_type
        self._current_func.locals.append(result_slot)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=result_slot))

        old_result_kind = getattr(expr, "_interface_type_object_constructor_result_kind", None)
        expr._interface_type_object_constructor_result_kind = "owned"
        try:
            value, value_type = self._emit_interface_type_object_constructor_table_call(
                expr,
                type_object_value,
                cases,
                table_symbol,
                result_type,
                result_address=result_slot,
            )
        finally:
            if old_result_kind is None:
                try:
                    delattr(expr, "_interface_type_object_constructor_result_kind")
                except AttributeError:
                    pass
            else:
                expr._interface_type_object_constructor_result_kind = old_result_kind

        return result_slot, value_type

    def _interface_type_object_constructor_uses_owned_result(self, expr: HirCall, result_type) -> bool:
        if getattr(expr, "_interface_type_object_constructor_result_kind", None) == "owned":
            return True
        result_type = self._canonical_type(result_type)
        return isinstance(result_type, HirUnresolvedType) and result_type.name == "__cy_type_object_owned_result"

    def _type_object_constructor_call_needs_owned_arg_cleanup(self) -> bool:
        return (
            getattr(self, "_uses_zero_cost_exceptions", lambda: False)()
            and getattr(self, "_exc_state", None) is None
        )

    def _type_object_constructor_args_may_need_owned_cleanup(self, arg_types) -> bool:
        type_needs_cleanup = getattr(self, "_type_needs_cleanup", None)
        if type_needs_cleanup is None:
            return False
        return any(type_needs_cleanup(arg_type) for arg_type in arg_types or ())

    def _emit_interface_type_object_constructor_dispatch(self, type_object_value: MirVar, cases, case_blocks, trap_block, table_symbol: str | None = None) -> None:
        if table_symbol is not None:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.TYPE_OBJECT_TABLE_DISPATCH,
                lhs=MirOperand(kind="var", value=type_object_value),
                rhs=MirOperand(kind="const", value={
                    "table_symbol": table_symbol,
                    "entry_kind": "constructor",
                    "case_labels": [case_block.label for case_block in case_blocks],
                    "trap_label": trap_block.label,
                }),
            ))
            return
        for idx, (case, case_block) in enumerate(zip(cases, case_blocks)):
            next_block = self._current_func.new_block(f"interface_type_ctor_check{idx + 1}") if idx + 1 < len(cases) else trap_block
            is_match = self._current_func.new_var("interface_type_ctor_is_type")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=is_match,
                lhs=MirOperand(kind="var", value=type_object_value),
                rhs=MirOperand(kind="const", value=self._runtime_type_id(case["actual_type"])),
            ))
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(case_block.label, next_block.label)),
            )
            if idx + 1 < len(cases):
                self._current_block = next_block

    def _lower_variant_type_object_constructor_call(self, expr: HirCall):
        cases = getattr(expr, "_variant_type_object_constructor_cases", None) or []
        if not cases:
            return None

        type_object_value, _ = self._lower_expr(expr.callee)
        result_type = expr.resolved_type
        result_slot = self._current_func.new_var("variant_type_ctor_result_addr")
        result_slot.type = result_type
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=result_slot))

        merge_block = self._current_func.new_block("variant_type_ctor_merge")
        case_blocks = [self._current_func.new_block(f"variant_type_ctor_case{case['type_object_index']}") for case in cases]
        trap_block = self._current_func.new_block("variant_type_ctor_bad_tag")

        tag_var = self._current_func.new_var("variant_type_ctor_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VARIANT_TAG,
            dest=tag_var,
            lhs=MirOperand(kind="var", value=type_object_value),
            rhs=MirOperand(kind="const", value={"variant_type": expr.callee.resolved_type}),
        ))
        self._emit_variant_type_object_constructor_dispatch(tag_var, cases, case_blocks, trap_block)

        for case_block, case in zip(case_blocks, cases):
            self._current_block = case_block
            case_cleanup_start = len(getattr(self, "_cleanup_vars", []))
            class_obj = case["class"]
            class_name = class_obj.name if isinstance(class_obj, HirClass) else str(class_obj)
            class_type = HirUnresolvedType(name=class_name)
            struct_var = self._current_func.new_var(f"{class_name}_ctor")
            struct_var.type = class_type
            struct_var.type_hint = class_name
            self._cleanup_vars.append(("class", struct_var.name, class_name))
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=struct_var))

            ctor = case.get("ctor")
            case_call = HirCall(
                callee=HirNameRef(name=class_name, resolved_def=class_obj),
                args=list(case.get("args") or []),
                kwargs=dict(case.get("kwargs") or {}),
            )
            self._emit_constructor_call(
                class_name=class_name,
                self_var=struct_var,
                ctor=ctor,
                args=self._lower_constructor_arg_exprs(ctor, case_call),
            )
            if self._current_block.terminator is not None:
                self._discard_variant_case_cleanup(case_cleanup_start)
                continue
            boxed = self._current_func.new_var("variant_type_ctor_boxed")
            boxed.type = result_type
            self._discard_class_cleanup_for_var(struct_var)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VARIANT_NEW,
                dest=boxed,
                lhs=MirOperand(kind="var", value=struct_var),
                rhs=MirOperand(kind="const", value={
                    "variant_type": result_type,
                    "selected_index": case["result_index"],
                    "value_type": class_type,
                }),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=boxed),
                rhs=MirOperand(kind="var", value=result_slot),
            ))
            self._emit_and_discard_variant_case_cleanup(case_cleanup_start)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=merge_block.label),
                )

        self._current_block = trap_block
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))

        self._current_block = merge_block
        result_var = self._current_func.new_var("variant_type_ctor_result")
        result_var.type = result_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=result_var,
            lhs=MirOperand(kind="var", value=result_slot),
        ))
        return result_var, result_type

    def _emit_variant_type_object_constructor_dispatch(self, tag_var: MirVar, cases, case_blocks, trap_block) -> None:
        for idx, (case, case_block) in enumerate(zip(cases, case_blocks)):
            next_block = self._current_func.new_block(f"variant_type_ctor_check{idx + 1}") if idx + 1 < len(cases) else trap_block
            is_match = self._current_func.new_var("variant_type_ctor_is_tag")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=is_match,
                lhs=MirOperand(kind="var", value=tag_var),
                rhs=MirOperand(kind="const", value=case["type_object_index"]),
            ))
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(case_block.label, next_block.label)),
            )
            if idx + 1 < len(cases):
                self._current_block = next_block

    def _lower_variant_method_call(self, expr: HirCall):
        cases = getattr(expr, "_variant_method_cases", None) or []
        if not cases:
            raise NotImplementedError("variant method call has no resolved cases")
        variant_addr = self._variant_method_object_addr(expr.callee.obj)
        if variant_addr is not None:
            variant_value = self._current_func.new_var("variant_method_value")
            variant_value.type = expr.callee.obj.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=variant_value,
                lhs=MirOperand(kind="var", value=variant_addr),
            ))
        else:
            variant_value, _ = self._lower_expr(expr.callee.obj)
            if self._variant_method_needs_member_addr(cases):
                variant_addr = self._current_func.new_var("variant_method_value_addr")
                variant_addr.type = expr.callee.obj.resolved_type
                self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=variant_addr))
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=variant_value),
                    rhs=MirOperand(kind="var", value=variant_addr),
                ))
        result_type = expr.resolved_type
        needs_result_slot = result_type is not None and not self._is_none_type(result_type)
        result_slot = None
        if needs_result_slot:
            result_slot = self._current_func.new_var("variant_method_result_addr")
            result_slot.type = result_type
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=result_slot))

        merge_block = self._current_func.new_block("variant_method_merge")
        case_blocks = [self._current_func.new_block(f"variant_method_case{index}") for index, _, _ in cases]
        trap_block = self._current_func.new_block("variant_method_bad_tag")

        tag_var = self._current_func.new_var("variant_method_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VARIANT_TAG,
            dest=tag_var,
            lhs=MirOperand(kind="var", value=variant_value),
        ))
        self._emit_variant_method_dispatch(tag_var, cases, case_blocks, trap_block)

        for case_block, (member_index, member_type, method) in zip(case_blocks, cases):
            self._current_block = case_block
            case_cleanup_start = len(getattr(self, "_cleanup_vars", []))
            if decorators_mark_staticmethod(getattr(method, "decorator_calls", [])):
                call_result = self._emit_variant_member_staticmethod_call(expr, method, result_type)
            else:
                receiver = self._emit_variant_method_receiver(
                    expr,
                    variant_addr,
                    variant_value,
                    member_index,
                    member_type,
                )
                call_result = self._emit_variant_member_method_call(expr, receiver, method, result_type, member_type)
            if self._current_block.terminator is not None:
                self._discard_variant_case_cleanup(case_cleanup_start)
                continue
            if needs_result_slot:
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=call_result),
                    rhs=MirOperand(kind="var", value=result_slot),
                ))
            self._emit_and_discard_variant_case_cleanup(case_cleanup_start)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=merge_block.label),
                )

        self._current_block = trap_block
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))

        self._current_block = merge_block
        if not needs_result_slot:
            result_var = self._current_func.new_var("variant_method_void")
            result_var.type = result_type
            return result_var, result_type
        result_var = self._current_func.new_var("variant_method_result")
        result_var.type = result_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=result_var,
            lhs=MirOperand(kind="var", value=result_slot),
        ))
        self._mark_dispatch_call_result_abi(
            result_var,
            result_type,
            [method for _, _, method in cases],
        )
        return result_var, result_type

    def _discard_variant_case_cleanup(self, start: int) -> None:
        cleanup_vars = getattr(self, "_cleanup_vars", [])
        if len(cleanup_vars) > start:
            del cleanup_vars[start:]

    def _emit_and_discard_variant_case_cleanup(self, start: int) -> None:
        cleanup_vars = getattr(self, "_cleanup_vars", [])
        end = len(cleanup_vars)
        if end <= start:
            return
        self._emit_cleanup_range(start, end)
        del cleanup_vars[start:end]

    def _lower_type_object_static_method_call(self, expr: HirCall):
        cases = getattr(expr, "_type_object_static_method_cases", None) or []
        if not cases:
            raise NotImplementedError("type object static method call has no resolved cases")
        type_object_value, _ = self._lower_expr(expr.callee.obj)
        result_type = expr.resolved_type
        target_name = getattr(expr, "_type_object_static_target_name", None)
        requirement = getattr(expr, "_type_object_static_requirement", None)
        method_name = getattr(requirement, "source_name", None) or getattr(requirement, "name", None)
        table_symbol = None
        if target_name is not None and method_name is not None:
            table_symbol = self._register_type_object_static_witness_table(
                target_name=target_name,
                method_name=method_name,
                cases=cases,
            )
            expr._type_object_static_witness_table_symbol = table_symbol
        if self._can_emit_type_object_static_table_call(expr, cases, table_symbol):
            return self._emit_type_object_static_table_call(expr, type_object_value, cases, table_symbol, result_type)

        needs_result_slot = result_type is not None and not self._is_none_type(result_type)
        result_slot = None
        if needs_result_slot:
            result_slot = self._current_func.new_var("type_object_static_result_addr")
            result_slot.type = result_type
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=result_slot))

        merge_block = self._current_func.new_block("type_object_static_merge")
        case_blocks = [self._current_func.new_block(f"type_object_static_case{index}") for index, _ in cases]
        trap_block = self._current_func.new_block("type_object_static_bad_type")
        self._emit_type_object_static_dispatch(type_object_value, cases, case_blocks, trap_block, table_symbol)

        for case_block, (_actual_type, method) in zip(case_blocks, cases):
            self._current_block = case_block
            case_cleanup_start = len(getattr(self, "_cleanup_vars", []))
            call_result = self._emit_variant_member_staticmethod_call(expr, method, result_type)
            if self._current_block.terminator is not None:
                self._discard_variant_case_cleanup(case_cleanup_start)
                continue
            if needs_result_slot:
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=call_result),
                    rhs=MirOperand(kind="var", value=result_slot),
                ))
            self._emit_and_discard_variant_case_cleanup(case_cleanup_start)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=merge_block.label),
                )

        self._current_block = trap_block
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))

        self._current_block = merge_block
        if not needs_result_slot:
            result_var = self._current_func.new_var("type_object_static_void")
            result_var.type = result_type
            return result_var, result_type
        result_var = self._current_func.new_var("type_object_static_result")
        result_var.type = result_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=result_var,
            lhs=MirOperand(kind="var", value=result_slot),
        ))
        self._mark_dispatch_call_result_abi(
            result_var,
            result_type,
            [method for _, method in cases],
        )
        return result_var, result_type

    def _can_emit_type_object_static_table_call(self, expr: HirCall, cases, table_symbol: str | None) -> bool:
        if table_symbol is None:
            return False
        requirement = getattr(expr, "_type_object_static_requirement", None)
        if not isinstance(requirement, HirFunction):
            return False
        clean_callable_param_indices = self._type_object_static_clean_callable_param_indices(requirement, cases)
        if clean_callable_param_indices is None:
            return False
        complete_call_args = getattr(self, "_complete_call_args", None)
        method_args = (
            complete_call_args(requirement, list(expr.args), expr.kwargs)
            if callable(complete_call_args)
            else list(expr.args)
        )
        for index in clean_callable_param_indices:
            if index >= len(method_args):
                continue
            param_type = self._canonical_type(getattr(requirement.params[index], "type_annotation", None))
            if isinstance(param_type, HirFuncType) and not self._expr_lowers_to_clean_callable(method_args[index]):
                return False
        for index, param in enumerate(getattr(requirement, "params", []) or []):
            if (
                index not in clean_callable_param_indices
                and self._type_contains_runtime_callable_storage(getattr(param, "type_annotation", None))
            ):
                return False
        cases_may_unwind = self._type_object_static_cases_may_unwind(cases)
        current_func = getattr(self, "_current_func", None)
        if (
            current_func is not None
            and uses_explicit_exception_state_abi(current_func)
            and cases_may_unwind
        ):
            return False
        for _actual_type, method in cases:
            mangled = self._type_object_static_method_symbol(method)
            if self._call_site_should_use_explicit_exception_abi(method, mangled):
                return False
            if not self._type_object_static_method_has_exact_slot_abi(method, requirement):
                return False
        return True

    def _type_object_static_clean_callable_param_indices(self, requirement: HirFunction, cases) -> set[int] | None:
        clean_indices: set[int] = set()
        required_params = list(getattr(requirement, "params", []) or [])
        for index, required in enumerate(required_params):
            required_type = self._canonical_type(getattr(required, "type_annotation", None))
            if not self._type_object_param_type_can_use_clean_callable_storage_abi(required_type):
                continue
            for _actual_type, method in cases:
                if not isinstance(method, HirFunction):
                    return None
                if not self._function_supports_zero_cost_fast_path(method):
                    return None
                actual_params = list(getattr(method, "params", []) or [])
                if index >= len(actual_params):
                    return None
                actual_type = self._canonical_type(getattr(actual_params[index], "type_annotation", None))
                if (
                    not self._type_object_param_type_can_use_clean_callable_storage_abi(actual_type)
                    or repr(actual_type) != repr(required_type)
                ):
                    return None
            clean_indices.add(index)
        return clean_indices

    def _type_object_param_type_can_use_clean_callable_storage_abi(self, typ) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirFuncType):
            return True
        if isinstance(typ, HirTupleType):
            return self._tuple_type_callable_abis_for_clean_signature(typ) is not None
        if isinstance(typ, HirListType):
            inner = self._canonical_type(typ.inner)
            return isinstance(inner, HirFuncType) or self._list_elem_tuple_callable_abis_for_clean_signature(typ) is not None
        if isinstance(typ, HirDictType):
            value = self._canonical_type(typ.value)
            return isinstance(value, HirFuncType) or self._dict_value_tuple_callable_abis_for_clean_signature(typ) is not None
        return False

    def _emit_type_object_static_table_call(
        self,
        expr: HirCall,
        type_object_value: MirVar,
        cases,
        table_symbol: str | None,
        result_type,
    ):
        requirement = getattr(expr, "_type_object_static_requirement", None)
        method_args = self._complete_call_args(requirement, list(expr.args), expr.kwargs)
        clean_callable_param_indices = self._type_object_static_clean_callable_param_indices(requirement, cases) or set()
        lowered_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            requirement,
            clean_callable_param_indices=clean_callable_param_indices,
        )
        lowered_args = self._materialize_owned_type_object_static_args(
            lowered_args,
            method_args,
            requirement,
            clean_callable_param_indices=clean_callable_param_indices,
        )
        cases_may_unwind = self._type_object_static_cases_may_unwind(cases)
        unwind_label = None
        if cases_may_unwind:
            unwind_label = self._active_zero_cost_call_unwind_label()
            if unwind_label is None and (
                getattr(self, "_zero_cost_function_needs_cleanup", lambda: False)()
                or self._type_object_static_call_args_may_need_owned_cleanup(requirement)
            ):
                unwind_label = self._zero_cost_function_cleanup_unwind_label(force=True)
        result = self._current_func.new_var("type_object_static_table_call")
        result.type = result_type
        self._mark_dispatch_call_result_abi(
            result,
            result_type,
            [method for _, method in cases],
        )
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.TYPE_OBJECT_STATIC_CALL,
            dest=result,
            lhs=MirOperand(kind="var", value=type_object_value),
            rhs=MirOperand(kind="const", value={
                "table_symbol": table_symbol,
                "case_count": len(cases),
                "args": lowered_args,
                "function_type": HirFuncType(
                    params=tuple(getattr(param, "type_annotation", None) for param in requirement.params),
                    return_type=result_type,
                ),
                "callable_param_abis": tuple(
                    "clean" if index in clean_callable_param_indices else None
                    for index, _ in enumerate(requirement.params)
                ),
                "unwind_label": unwind_label,
            }),
        ))
        return result, result_type

    def _type_object_static_call_args_may_need_owned_cleanup(self, requirement: HirFunction | None) -> bool:
        type_needs_cleanup = getattr(self, "_type_needs_cleanup", None)
        if type_needs_cleanup is None:
            return False
        return any(
            type_needs_cleanup(getattr(param, "type_annotation", None))
            for param in getattr(requirement, "params", []) or []
        )

    def _type_object_static_cases_may_unwind(self, cases) -> bool:
        may_unwind = getattr(self, "_function_may_unwind_in_zero_cost_context", None)
        for _actual_type, method in cases:
            if not isinstance(method, HirFunction):
                return True
            if may_unwind is None or may_unwind(method, set()):
                return True
        return False

    def _materialize_owned_type_object_static_args(
        self,
        lowered_args: list,
        arg_exprs: list,
        requirement: HirFunction | None,
        *,
        clean_callable_param_indices: set[int] | None = None,
    ) -> list:
        if not self._type_object_constructor_call_needs_owned_arg_cleanup():
            return lowered_args
        return self._materialize_owned_call_args(
            lowered_args,
            arg_exprs,
            list(getattr(requirement, "params", [])) if requirement is not None else [],
            clean_callable_params=False,
            clean_callable_param_indices=clean_callable_param_indices,
        )

    def _materialize_owned_variant_call_args(
        self,
        lowered_args: list,
        arg_exprs: list,
        method: HirFunction | None,
        *,
        param_offset: int = 0,
    ) -> list:
        needs_cleanup = getattr(self, "_type_object_constructor_call_needs_owned_arg_cleanup", lambda: False)
        if not needs_cleanup():
            return lowered_args
        return self._materialize_owned_call_args(
            lowered_args,
            arg_exprs,
            list(getattr(method, "params", [])) if method is not None else [],
            param_offset=param_offset,
            clean_callable_params=self._call_site_uses_clean_value_param_abi(method),
        )

    def _mark_dispatch_call_result_abi(self, result: MirVar, result_type, methods: list[HirFunction]) -> None:
        result_type = self._canonical_type(result_type)
        if isinstance(result_type, HirFuncType):
            result._callable_env_owned = True
            if methods and all(self._function_returns_clean_callable_value(method) for method in methods):
                result.callable_abi = "clean"
            return
        if isinstance(result_type, HirListType):
            result._list_owned = True
            if methods and all(self._function_returns_clean_callable_list_value(method) for method in methods):
                if isinstance(self._canonical_type(result_type.inner), HirFuncType):
                    result.list_elem_callable_abi = "clean"
                result.list_elem_list_elem_callable_abi = self._list_elem_list_elem_callable_abi_for_clean_signature(
                    result_type
                )
                result.list_elem_tuple_elem_callable_abis = self._list_elem_tuple_callable_abis_for_clean_signature(
                    result_type
                )
            return
        if isinstance(result_type, HirDictType):
            result._dict_owned = True
            if methods and all(self._function_returns_clean_callable_dict_value(method) for method in methods):
                result.dict_value_callable_abi = self._dict_value_callable_abi_for_clean_signature(result_type)
                result.dict_value_list_elem_callable_abi = self._dict_value_list_elem_callable_abi_for_clean_signature(
                    result_type
                )
                result.dict_value_tuple_elem_callable_abis = self._dict_value_tuple_callable_abis_for_clean_signature(
                    result_type
                )
            return
        if isinstance(result_type, HirSetType):
            result._set_owned = True
            if methods and all(self._function_returns_clean_callable_set_value(method) for method in methods):
                result.set_elem_callable_abi = "clean"
            return
        if isinstance(result_type, HirTupleType):
            if methods and all(self._function_returns_clean_callable_tuple_value(method) for method in methods):
                result.tuple_elem_callable_abis = self._tuple_type_callable_abis_for_clean_signature(result_type)
            if self._tuple_needs_cleanup(result_type):
                result._tuple_env_owned = True

    def _type_object_static_method_symbol(self, method: HirFunction) -> str:
        owner_cls_name = getattr(method, "_owner_class_name", None)
        if owner_cls_name is None or method.name.startswith(f"{owner_cls_name}__"):
            return method.name
        return f"{owner_cls_name}__{method.name}"

    def _type_object_static_method_has_exact_slot_abi(self, method: HirFunction, requirement: HirFunction) -> bool:
        actual_params = list(method.params)
        required_params = list(requirement.params)
        if len(actual_params) != len(required_params):
            return False
        for actual, required in zip(actual_params, required_params):
            actual_type = getattr(actual, "type_annotation", None)
            required_type = getattr(required, "type_annotation", None)
            if repr(self._canonical_type(actual_type)) != repr(self._canonical_type(required_type)):
                return False
        return repr(self._canonical_type(method.return_type)) == repr(self._canonical_type(requirement.return_type))

    def _emit_type_object_static_dispatch(self, type_object_value: MirVar, cases, case_blocks, trap_block, table_symbol: str | None = None) -> None:
        if table_symbol is not None:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.TYPE_OBJECT_TABLE_DISPATCH,
                lhs=MirOperand(kind="var", value=type_object_value),
                rhs=MirOperand(kind="const", value={
                    "table_symbol": table_symbol,
                    "entry_kind": "static",
                    "case_labels": [case_block.label for case_block in case_blocks],
                    "trap_label": trap_block.label,
                }),
            ))
            return
        for idx, ((actual_type, _), case_block) in enumerate(zip(cases, case_blocks)):
            next_block = self._current_func.new_block(f"type_object_static_check{idx + 1}") if idx + 1 < len(cases) else trap_block
            is_match = self._current_func.new_var("type_object_static_is_type")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=is_match,
                lhs=MirOperand(kind="var", value=type_object_value),
                rhs=MirOperand(kind="const", value=self._runtime_type_id(actual_type)),
            ))
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(case_block.label, next_block.label)),
            )
            if idx + 1 < len(cases):
                self._current_block = next_block

    def _emit_variant_method_dispatch(self, tag_var: MirVar, cases, case_blocks, trap_block) -> None:
        for idx, ((member_index, _, _), case_block) in enumerate(zip(cases, case_blocks)):
            next_block = self._current_func.new_block(f"variant_method_check{idx + 1}") if idx + 1 < len(cases) else trap_block
            is_match = self._current_func.new_var("variant_method_is_tag")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=is_match,
                lhs=MirOperand(kind="var", value=tag_var),
                rhs=MirOperand(kind="const", value=member_index),
            ))
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(case_block.label, next_block.label)),
            )
            if idx + 1 < len(cases):
                self._current_block = next_block

    def _emit_variant_member_method_call(
        self,
        expr: HirCall,
        receiver: MirVar,
        method: HirFunction,
        result_type,
        member_type: HirType | None = None,
    ) -> MirVar:
        lowered_args = [receiver]
        method_args = self._complete_call_args(method, list(expr.args), expr.kwargs, skip_self=True)
        lowered_method_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            method,
            param_offset=1,
        )
        lowered_method_args = self._materialize_owned_variant_call_args(
            lowered_method_args,
            method_args,
            method,
            param_offset=1,
        )
        lowered_args.extend(lowered_method_args)
        result = self._current_func.new_var("variant_method_call")
        result.type = result_type
        owner_cls_name = getattr(method, "_owner_class_name", None) or self._variant_method_receiver_class(member_type)
        mangled = method.name if owner_cls_name is None or method.name.startswith(f"{owner_cls_name}__") else f"{owner_cls_name}__{method.name}"
        legacy_bridge_state = self._prepare_zero_cost_legacy_call_bridge(
            method,
            mangled,
            lowered_args,
        )
        if legacy_bridge_state is not None:
            self._emit_call_with_zero_cost_legacy_bridge(
                callee=MirOperand(kind="const", value=mangled),
                args=lowered_args,
                dest=result,
                return_type=result_type,
                state=legacy_bridge_state,
            )
            return result
        explicit_clean_bridge_state = getattr(
            self,
            "_prepare_explicit_state_clean_call_bridge",
            lambda _func: None,
        )(method)
        if explicit_clean_bridge_state is not None:
            self._emit_call_with_explicit_state_clean_bridge(
                callee=MirOperand(kind="const", value=mangled),
                args=lowered_args,
                dest=result,
                return_type=result_type,
                state=explicit_clean_bridge_state,
            )
            return result
        uses_exception_abi = self._append_exception_abi_args_for_call(method, mangled, lowered_args)
        emitted_invoke = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=result,
            return_type=result_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(method, uses_exception_abi),
        )
        if uses_exception_abi and not emitted_invoke:
            self._emit_exception_check_after_call()
        return result

    def _emit_variant_member_staticmethod_call(self, expr: HirCall, method: HirFunction, result_type) -> MirVar:
        method_args = self._complete_call_args(method, list(expr.args), expr.kwargs)
        lowered_args = self._lower_attr_call_args_with_callable_abi(
            method_args,
            method,
        )
        lowered_args = self._materialize_owned_variant_call_args(lowered_args, method_args, method)
        result = self._current_func.new_var("variant_static_call")
        result.type = result_type
        owner_cls_name = getattr(method, "_owner_class_name", None)
        mangled = method.name if owner_cls_name is None or method.name.startswith(f"{owner_cls_name}__") else f"{owner_cls_name}__{method.name}"
        legacy_bridge_state = self._prepare_zero_cost_legacy_call_bridge(
            method,
            mangled,
            lowered_args,
        )
        if legacy_bridge_state is not None:
            self._emit_call_with_zero_cost_legacy_bridge(
                callee=MirOperand(kind="const", value=mangled),
                args=lowered_args,
                dest=result,
                return_type=result_type,
                state=legacy_bridge_state,
            )
            return result
        explicit_clean_bridge_state = getattr(
            self,
            "_prepare_explicit_state_clean_call_bridge",
            lambda _func: None,
        )(method)
        if explicit_clean_bridge_state is not None:
            self._emit_call_with_explicit_state_clean_bridge(
                callee=MirOperand(kind="const", value=mangled),
                args=lowered_args,
                dest=result,
                return_type=result_type,
                state=explicit_clean_bridge_state,
            )
            return result
        uses_exception_abi = self._append_exception_abi_args_for_call(method, mangled, lowered_args)
        emitted_invoke = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=mangled),
            args=lowered_args,
            dest=result,
            return_type=result_type,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(method, uses_exception_abi),
        )
        if uses_exception_abi and not emitted_invoke:
            self._emit_exception_check_after_call()
        return result

    def _variant_method_object_addr(self, obj) -> MirVar | None:
        if self._is_lowerable_lvalue_expr(obj):
            return self._lower_lvalue_addr(obj)
        return None

    def _variant_method_needs_member_addr(self, cases) -> bool:
        return any(
            not decorators_mark_staticmethod(getattr(method, "decorator_calls", []))
            and self._is_class_value_variant_member(member_type)
            for _, member_type, method in cases
        )

    def _emit_variant_method_receiver(
        self,
        expr: HirCall,
        variant_addr: MirVar | None,
        variant_value: MirVar,
        member_index: int,
        member_type: HirType,
    ) -> MirVar:
        receiver = self._current_func.new_var("variant_method_receiver")
        receiver.type = member_type
        receiver_class = self._variant_method_receiver_class(member_type)
        if receiver_class:
            receiver.type_hint = receiver_class
        opcode = Opcode.VARIANT_MEMBER_ADDR if self._is_class_value_variant_member(member_type) and variant_addr is not None else Opcode.VARIANT_UNWRAP
        lhs = variant_addr if opcode == Opcode.VARIANT_MEMBER_ADDR else variant_value
        self._current_block.instructions.append(MirInstr(
            opcode=opcode,
            dest=receiver,
            lhs=MirOperand(kind="var", value=lhs),
            rhs=MirOperand(kind="const", value={
                "variant_type": expr.callee.obj.resolved_type,
                "member_index": member_index,
                "member_type": member_type,
            }),
        ))
        return receiver

    def _is_class_value_variant_member(self, member_type: HirType) -> bool:
        member_type = self._canonical_type(member_type)
        return isinstance(member_type, HirUnresolvedType) and member_type.name in self._class_fields

    def _variant_method_receiver_class(self, member_type: HirType) -> str | None:
        member_type = self._canonical_type(member_type)
        if isinstance(member_type, HirTypeObjectType):
            inner = self._canonical_type(member_type.inner)
            if isinstance(inner, HirUnresolvedType):
                return inner.name
        if isinstance(member_type, HirRefType):
            inner = self._canonical_type(member_type.inner)
            if isinstance(inner, HirUnresolvedType):
                return inner.name
        if isinstance(member_type, HirUnresolvedType):
            return member_type.name
        return None

    def _is_none_type(self, typ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirPrimitiveType) and typ.kind == PrimitiveKind.NONETYPE
