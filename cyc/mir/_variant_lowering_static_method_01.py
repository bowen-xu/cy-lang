"""Variant lowering 的 static_method 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.symbol_identity import function_abi_symbol_name

from cyc.hir.type_identity import semantic_types_equal

from cyc.mir.variants import (
    HirCall,
    HirFuncType,
    HirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    clean_callable_storage_abi_for_type,
)

class _VariantLoweringStaticMethod01:
    """封装 static_method 相关的 MIR tag dispatch。"""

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
        method_args = self._complete_call_args(
            requirement,
            list(expr.args),
            expr.kwargs,
        )
        for index in clean_callable_param_indices:
            if index >= len(method_args):
                continue
            param_type = self._canonical_type(self._param_declared_type(requirement.params[index]))
            if isinstance(param_type, HirFuncType) and not self._expr_lowers_to_clean_callable(method_args[index]):
                return False
        for index, param in enumerate(getattr(requirement, "params", []) or []):
            if (
                index not in clean_callable_param_indices
                and self._type_contains_runtime_callable_storage(self._param_declared_type(param))
            ):
                return False
        cases_may_unwind = self._type_object_static_cases_may_unwind(cases)
        if (
            not self._current_function_can_use_clean_dynamic_dispatch()
            and cases_may_unwind
        ):
            return False
        for _actual_type, method in cases:
            if not self._type_object_static_method_has_exact_slot_abi(method, requirement):
                return False
        return True

    def _type_object_static_clean_callable_param_indices(self, requirement: HirFunction, cases) -> set[int] | None:
        clean_indices: set[int] = set()
        required_params = list(getattr(requirement, "params", []) or [])
        for index, required in enumerate(required_params):
            required_type = self._canonical_type(self._param_declared_type(required))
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
                actual_type = self._canonical_type(self._param_declared_type(actual_params[index]))
                if (
                    not self._type_object_param_type_can_use_clean_callable_storage_abi(actual_type)
                    or not semantic_types_equal(actual_type, required_type)
                ):
                    return None
            clean_indices.add(index)
        return clean_indices

    def _type_object_param_type_can_use_clean_callable_storage_abi(self, typ) -> bool:
        return clean_callable_storage_abi_for_type(
            typ,
            canonical_type=self._canonical_type,
        ) is not None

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
                self._zero_cost_function_needs_cleanup()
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
                    params=tuple(self._param_declared_type(param) for param in requirement.params),
                    return_type=result_type,
                ),
                "callable_param_abis": tuple(
                    "clean" if index in clean_callable_param_indices else None
                    for index, _ in enumerate(requirement.params)
                ),
                "callable_param_storage_abis": self._type_object_clean_callable_storage_abis_for_args(
                    tuple(self._param_declared_type(param) for param in requirement.params),
                    clean_callable_param_indices,
                ),
                "unwind_label": unwind_label,
            }),
        ))
        return result, result_type

    def _type_object_static_call_args_may_need_owned_cleanup(self, requirement: HirFunction | None) -> bool:
        return any(
            self._type_needs_cleanup(self._param_declared_type(param))
            for param in getattr(requirement, "params", []) or []
        )

    def _type_object_static_cases_may_unwind(self, cases) -> bool:
        for _actual_type, method in cases:
            if not isinstance(method, HirFunction):
                return True
            if self._function_exception_effect_summary(
                method,
                set(),
            ).may_unwind:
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
        needs_cleanup = self._type_object_constructor_call_needs_owned_arg_cleanup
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
        self._mark_callable_result_storage_abi_from_functions(
            result,
            result_type,
            methods,
        )

    def _type_object_static_method_symbol(self, method: HirFunction) -> str:
        owner_cls_name = getattr(method, "_owner_class_name", None)
        return function_abi_symbol_name(
            method,
            fallback_owner_name=owner_cls_name,
            origin_module=method.provenance.origin_module_name,
            current_module=getattr(self, "_module_name", None),
            externalize_imported=getattr(
                self,
                "_externalize_imported_dependencies",
                False,
            ),
        )

    def _type_object_static_method_has_exact_slot_abi(self, method: HirFunction, requirement: HirFunction) -> bool:
        actual_params = list(method.params)
        required_params = list(requirement.params)
        if len(actual_params) != len(required_params):
            return False
        for actual, required in zip(actual_params, required_params):
            actual_type = self._param_declared_type(actual)
            required_type = self._param_declared_type(required)
            if not semantic_types_equal(
                self._canonical_type(actual_type),
                self._canonical_type(required_type),
            ):
                return False
        return semantic_types_equal(
            self._canonical_type(method.return_type),
            self._canonical_type(requirement.return_type),
        )
