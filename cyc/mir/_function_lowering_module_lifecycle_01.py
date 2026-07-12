"""Function lowering 的 module_lifecycle 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    ExceptionLoweringMode,
    HirAssign,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirNameRef,
    HirParam,
    HirRefType,
    HirTry,
    HirTupleLiteral,
    HirVarDecl,
    HirWhile,
    MODULE_FINI_FUNCTION_NAME,
    MODULE_INIT_FUNCTION_NAME,
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)

class _FunctionLoweringModuleLifecycle01:
    """封装 module_lifecycle 相关的 MIR lowering 行为。"""

    def _lower_nested_function(self, func: HirFunction):
        """Lower a nested function with captured variables."""
        saved_block = self._current_block
        saved_var_map = self._var_map.copy()
        saved_func = self._current_func
        saved_origin_module = self._current_function_origin_module
        saved_by_ref_capture_names = set(getattr(self, "_by_ref_capture_names", set()))
        saved_match_narrowing_stack = list(getattr(self, "_match_narrowing_stack", []))
        original_name = func.name

        lowered_name = self._nested_function_names.get(id(func))
        if lowered_name is None:
            owner_name = saved_func.name if saved_func is not None else "module"
            lowered_name = f"{owner_name}__local_{original_name}_{self._nested_function_counter}"
            self._nested_function_counter += 1
            self._nested_function_names[id(func)] = lowered_name

        try:
            func.name = lowered_name
            self._match_narrowing_stack = []
            mir_func = self._lower_function(func)
            self._nested_functions.append(mir_func)
        finally:
            func.name = original_name
            self._current_block = saved_block
            self._var_map = saved_var_map
            self._current_func = saved_func
            self._current_function_origin_module = saved_origin_module
            self._by_ref_capture_names = saved_by_ref_capture_names
            self._match_narrowing_stack = saved_match_narrowing_stack

    def _emit_function_exit_cleanups(self) -> None:
        self._emit_pending_destructors()
        if self._current_func is not None and self._current_func.name == "main":
            self._emit_module_lifecycle_call(MODULE_FINI_FUNCTION_NAME)

    def _needs_module_lifecycle_functions(self) -> bool:
        return bool(getattr(self, "_module_global_decls", []))

    def _emit_module_lifecycle_call(self, name: str) -> None:
        if not self._needs_module_lifecycle_functions():
            return
        if self._uses_zero_cost_exceptions() and self._active_zero_cost_unwind_label() is not None:
            self._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=name),
                args=[],
                dest=None,
                return_type=None,
            )
            return
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            lhs=MirOperand(kind="const", value=name),
            rhs=MirOperand(kind="const", value=[]),
        ))

    def _lower_module_init_function(self) -> MirFunction:
        mf = self._begin_internal_module_function(MODULE_INIT_FUNCTION_NAME)
        self._emit_module_global_initializers()
        self._terminate_open_function_block()
        self._end_internal_module_function()
        return mf

    def _lower_module_fini_function(self) -> MirFunction:
        mf = self._begin_internal_module_function(MODULE_FINI_FUNCTION_NAME)
        self._emit_module_global_finalizers()
        self._terminate_open_function_block()
        self._end_internal_module_function()
        return mf

    def _begin_internal_module_function(self, name: str) -> MirFunction:
        exception_lowering_mode = self._internal_module_function_exception_lowering_mode(name)
        self._saved_internal_module_state = (
            self._current_func,
            self._current_block,
            self._var_map,
            self._cleanup_vars,
            self._by_ref_capture_names,
            self._exc_state,
            self._current_function_origin_module,
        )
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        self._current_function_origin_module = None
        mf = MirFunction(
            name=name,
            return_type=None,
            exception_lowering_mode=exception_lowering_mode,
        )
        mf.explicit_exception_abi_reason = None
        self._configure_exception_lowering(mf)
        self._current_func = mf
        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry
        self._setup_function_exception_state(mf)
        return mf

    def _internal_module_function_exception_lowering_mode(self, name: str) -> ExceptionLoweringMode:
        if name not in {MODULE_INIT_FUNCTION_NAME, MODULE_FINI_FUNCTION_NAME}:
            raise ValueError(f"Unsupported internal module lifecycle function: {name}")
        if self._internal_module_function_supports_zero_cost_lifecycle(name):
            return ExceptionLoweringMode.ZERO_COST
        raise TypeError(
            f"{name}: unsupported zero-cost module lifecycle boundary "
            "(module_lifecycle_boundary); internal module lifecycle functions must use zero-cost exception lowering "
            "or be rejected at the boundary"
        )

    def _internal_module_function_supports_zero_cost_lifecycle(self, name: str) -> bool:
        return (
            name in {MODULE_INIT_FUNCTION_NAME, MODULE_FINI_FUNCTION_NAME}
            and getattr(self, "_module_lifecycle_zero_cost_enabled", False)
            and self._module_lifecycle_is_zero_cost_main_safe()
        )

    def _end_internal_module_function(self) -> None:
        (
            self._current_func,
            self._current_block,
            self._var_map,
            self._cleanup_vars,
            self._by_ref_capture_names,
            self._exc_state,
            self._current_function_origin_module,
        ) = self._saved_internal_module_state
        self._saved_internal_module_state = None

    def _terminate_open_function_block(self) -> None:
        if self._current_block is None or self._current_block.terminator is not None:
            return
        if (
            self._current_func is None
            or self._current_func.return_type is None
            or self._is_none_type(self._current_func.return_type)
        ):
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
            return
        default_value = self._zero_value(self._current_func, self._current_func.return_type)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=default_value),
        )

    def _append_capture_params(self, func: HirFunction) -> None:
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        for captured in getattr(func, "captured_vars", []):
            if any(param.name == captured.name for param in func.params):
                continue
            captured_type = captured.type_annotation or captured.resolved_type
            if id(captured) in by_ref_ids:
                captured_type = HirRefType(inner=captured_type)
            param = HirParam(name=captured.name, type_annotation=captured_type)
            if id(captured) in by_ref_ids:
                param._captured_by_ref = True
            else:
                param._captured_by_value = True
            func.params.append(param)

    def _preallocate_implicit_destructure_locals(self, func: HirFunction) -> None:
        for stmt in self._walk_statements(func.body):
            if not isinstance(stmt, HirAssign) or not isinstance(stmt.target, HirTupleLiteral):
                continue
            for target in stmt.target.elements:
                if not isinstance(target, HirNameRef) or target.name in self._var_map:
                    continue
                resolved = getattr(target, "resolved_def", None)
                if not isinstance(resolved, HirVarDecl) or not getattr(resolved, "_implicit_from_assignment", False):
                    continue
                typ = resolved.resolved_type or resolved.type_annotation
                if typ is None:
                    continue
                alloc_var = MirVar(name=f"%{target.name}_addr", type=typ)
                self._current_func.locals.append(alloc_var)
                self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var))
                self._var_map[target.name] = alloc_var

    def _walk_statements(self, body):
        for stmt in body:
            yield stmt
            if isinstance(stmt, HirIf):
                yield from self._walk_statements(stmt.then_body)
                for _, elif_body in stmt.elif_clauses:
                    yield from self._walk_statements(elif_body)
                if stmt.else_body:
                    yield from self._walk_statements(stmt.else_body)
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    yield from self._walk_statements(case.body)
            elif isinstance(stmt, HirWhile):
                yield from self._walk_statements(stmt.body)
            elif isinstance(stmt, HirFor):
                yield from self._walk_statements(stmt.body)
            elif isinstance(stmt, HirTry):
                yield from self._walk_statements(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from self._walk_statements(except_body)
                yield from self._walk_statements(stmt.finally_body)

    def _walk_reachable_statements(self, body):
        for stmt in body:
            yield from self._walk_statements([stmt])
            if not self._function_support_stmt_can_fallthrough(stmt):
                break

    def _walk_top_level_statements(self, body):
        yield from body

    def _lowered_function_name(self, func: HirFunction) -> str:
        if getattr(func, "_local_function", False):
            return self._nested_function_names.get(id(func), func.name)
        owner = getattr(func, "_owner_class_name", None)
        if owner is not None and not func.name.startswith(f"{owner}__"):
            return self._external_dependency_abi_function_name(func, f"{owner}__{func.name}")
        return self._external_dependency_abi_function_name(func, func.name)

    def _external_dependency_abi_function_name(self, func: HirFunction | None, base_name: str) -> str:
        if func is None:
            return base_name
        origin_module = getattr(func, "_origin_module_name", None)
        if (
            not getattr(self, "_externalize_imported_dependencies", False)
            or origin_module is None
            or origin_module == getattr(self, "_module_name", None)
            or base_name.startswith(f"{origin_module}__")
        ):
            return base_name
        return f"{origin_module}__{base_name}"
