"""Module function lifecycle lowering."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, replace
from typing import cast

__all__: list[str] = [
    "FunctionModuleLifecycleMixin",
    "FunctionModuleLifecycleOrchestrator",
]

from cyc.cylib.forced_truncation import is_forced_dynamic_module
from cyc.hir.nodes import (
    HirAssign,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirNameRef,
    HirParam,
    HirRefType,
    HirStatement,
    HirTry,
    HirTupleLiteral,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.symbol_identity import function_abi_symbol_name
from cyc.mir.exception_abi import ExceptionLoweringMode
from cyc.mir.exception_lowering_state import NestedFunctionBoundaryHost
from cyc.mir.function_contract import (
    MODULE_FINI_FUNCTION_NAME,
    MODULE_INIT_FUNCTION_NAME,
    FunctionCaptureParameterModes,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)


@dataclass(slots=True)
class FunctionModuleLifecycleOrchestrator:
    """Owns nested function and function lifecycle boundary coordination."""

    host: FunctionLoweringHost

    def lower_nested_function(
        self,
        func: HirFunction,
    ) -> None:
        """Lower a nested function with captured variables.

        Args:
            func: The nested HIR function to lower.
        """

        host = self.host
        saved_execution_state = host.capture_function_execution_state()
        original_name = func.name

        module_state = host.capture_function_module_state()
        lowered_name = module_state.nested_function_names.get(id(func))
        if lowered_name is None:
            saved_func = saved_execution_state.current_function
            owner_name = saved_func.name if saved_func is not None else "module"
            lowered_name = (
                f"{owner_name}__local_{original_name}_"
                f"{module_state.nested_function_counter}"
            )
            nested_names = dict(module_state.nested_function_names)
            nested_names[id(func)] = lowered_name
            host.apply_function_module_state(
                replace(
                    module_state,
                    nested_function_counter=module_state.nested_function_counter + 1,
                    nested_function_names=nested_names,
                )
            )

        if any(existing.name == lowered_name for existing in host._nested_functions):
            return

        try:
            func.name = lowered_name
            boundary_host = cast(NestedFunctionBoundaryHost, cast(object, host))
            with boundary_host.isolated_nested_function_boundary():
                mir_func = host._lower_function(func)
            host._nested_functions.append(mir_func)
        finally:
            func.name = original_name
            host.apply_function_execution_state(saved_execution_state)

    def append_capture_params(self, func: HirFunction) -> None:
        """Append captured variables as explicit parameters and record their passing modes.

        Args:
            func: The HIR function to append capture parameters to.
        """

        host = self.host
        by_ref_ids = {id(captured) for captured in (func).captured_by_ref}
        by_ref_param_ids: set[int] = set()
        by_value_param_ids: set[int] = set()
        for captured in (func).captured_vars:
            if any(param.name == captured.name for param in func.params):
                continue
            captured_type = captured.type_annotation or captured.resolved_type
            if captured_type is None:
                raise TypeError(f"captured variable {captured.name!r} has no type")
            if id(captured) in by_ref_ids:
                captured_type = HirRefType(inner=captured_type)
            param = HirParam(name=captured.name, type_annotation=captured_type)
            if id(captured) in by_ref_ids:
                by_ref_param_ids.add(id(param))
            else:
                by_value_param_ids.add(id(param))
            func.params.append(param)
        current_state = host.capture_function_execution_state()
        host.apply_function_execution_state(
            replace(
                current_state,
                capture_parameter_modes=FunctionCaptureParameterModes(
                    by_ref_ids=frozenset(by_ref_param_ids),
                    by_value_ids=frozenset(by_value_param_ids),
                ),
            )
        )

    def terminate_open_function_block(self) -> None:
        """Emit a default return for any unterminated function block."""

        host = self.host
        current_block = cast(MirBasicBlock | None, host._current_block)
        current_func = cast(MirFunction | None, host._current_func)
        if current_block is None or current_block.terminator is not None:
            return
        if (
            current_func is None
            or current_func.return_type is None
            or host._is_none_type(current_func.return_type)
        ):
            current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
            return
        if host._type_contains_runtime_callable_storage(current_func.return_type):
            current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            return
        default_value = host._zero_value(current_func, current_func.return_type)
        current_block.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=default_value),
        )


class FunctionModuleLifecycleMixin:
    """Compatibility façade delegating to the function lifecycle collaborator."""

    def _lower_nested_function(
        self: FunctionLoweringHost,
        func: HirFunction,
    ) -> None:
        FunctionModuleLifecycleOrchestrator(self).lower_nested_function(func)

    def _append_capture_params(self: FunctionLoweringHost, func: HirFunction) -> None:
        FunctionModuleLifecycleOrchestrator(self).append_capture_params(func)

    def _terminate_open_function_block(self: FunctionLoweringHost) -> None:
        FunctionModuleLifecycleOrchestrator(self).terminate_open_function_block()

    def _emit_function_exit_cleanups(self: FunctionLoweringHost) -> None:
        # Function-exit cleanup runs after active finally and active end_catch;
        # if exit destructors or module fini throw, never re-enter finished catch_cleanup_landing
        # or inner try/finally regions of the current function; keep only main_uncaught if present.
        saved_catch_cleanups = self.replace_zero_cost_catch_cleanup_stack([])
        saved_eh_regions = list(self._zero_cost_eh_region_stack)
        self._zero_cost_eh_region_stack[:] = [
            region for region in saved_eh_regions if region.name == "main_uncaught"
        ]
        current_func = cast(MirFunction | None, self._current_func)
        span_ctx = (
            current_func.push_synthetic_debug_span()
            if current_func is not None
            else nullcontext()
        )
        with span_ctx:
            try:
                self._emit_pending_destructors()
                if current_func is not None and current_func.is_entrypoint:
                    # Local values are already cleaned on this path; module fini unwind must not re-clean them.
                    pending = self._cleanup_vars[:]
                    self._cleanup_vars.clear()
                    try:
                        self._emit_module_lifecycle_call(MODULE_FINI_FUNCTION_NAME)
                    finally:
                        self._cleanup_vars[:] = pending
                    self._current_block.cleanup_emitted_start = 0
            finally:
                self._zero_cost_eh_region_stack[:] = saved_eh_regions
                _ = self.replace_zero_cost_catch_cleanup_stack(saved_catch_cleanups)

    def _needs_module_lifecycle_functions(self: FunctionLoweringHost) -> bool:
        return bool((self)._module_global_decls)

    def _emit_module_lifecycle_call(self: FunctionLoweringHost, name: str) -> None:
        if not self._needs_module_lifecycle_functions():
            return
        current_block = cast(MirBasicBlock | None, self._current_block)
        if current_block is None:
            raise RuntimeError("module lifecycle call requires an active MIR block")
        if (
            self._uses_zero_cost_exceptions()
            and self._active_zero_cost_unwind_label() is not None
        ):
            _ = self._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=name),
                args=[],
                dest=None,
                return_type=None,
            )
            return
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALL,
                lhs=MirOperand(kind="const", value=name),
                rhs=MirOperand(kind="const", value=[]),
            )
        )

    def _lower_module_init_function(self: FunctionLoweringHost) -> MirFunction:
        mf = self._begin_internal_module_function(MODULE_INIT_FUNCTION_NAME)
        self._emit_module_global_initializers()
        self._terminate_open_function_block()
        self._end_internal_module_function()
        return mf

    def _lower_module_fini_function(self: FunctionLoweringHost) -> MirFunction:
        mf = self._begin_internal_module_function(MODULE_FINI_FUNCTION_NAME)
        self._emit_module_global_finalizers()
        self._terminate_open_function_block()
        self._end_internal_module_function()
        return mf

    def _begin_internal_module_function(
        self: FunctionLoweringHost, name: str
    ) -> MirFunction:
        exception_lowering_mode = (
            self._internal_module_function_exception_lowering_mode(name)
        )
        self.save_internal_module_execution_state()
        mf = MirFunction(
            name=name,
            return_type=None,
            exception_lowering_mode=exception_lowering_mode,
            is_synthetic_helper=(name != MODULE_INIT_FUNCTION_NAME),
        )
        mf.explicit_exception_abi_reason = None
        self._configure_exception_lowering(mf)
        entry = mf.new_block("entry")
        mf.entry_block = entry
        active_state = self.capture_function_execution_state()
        self.apply_function_execution_state(
            replace(
                active_state,
                current_function=mf,
                current_block=entry,
                variables={},
                cleanup_entries=[],
                cleanup_landing_pads=[],
                by_ref_capture_names=set(),
                capture_parameter_modes=FunctionCaptureParameterModes(),
                current_origin_module=None,
            )
        )
        self._setup_function_exception_state(mf)
        return mf

    def _internal_module_function_exception_lowering_mode(
        self: FunctionLoweringHost, name: str
    ) -> ExceptionLoweringMode:
        if name not in {MODULE_INIT_FUNCTION_NAME, MODULE_FINI_FUNCTION_NAME}:
            raise ValueError(f"Unsupported internal module lifecycle function: {name}")
        if self._internal_module_function_supports_zero_cost_lifecycle(name):
            return ExceptionLoweringMode.ZERO_COST
        message = (
            f"{name}: unsupported zero-cost module lifecycle boundary "
            "(module_lifecycle_boundary); internal module lifecycle functions "
            "must use zero-cost exception lowering or be rejected at the boundary"
        )
        raise TypeError(message)

    def _internal_module_function_supports_zero_cost_lifecycle(
        self: FunctionLoweringHost, name: str
    ) -> bool:
        return (
            name in {MODULE_INIT_FUNCTION_NAME, MODULE_FINI_FUNCTION_NAME}
            and (self)._module_lifecycle_zero_cost_enabled
            and self._module_lifecycle_is_zero_cost_main_safe()
        )

    def _end_internal_module_function(self: FunctionLoweringHost) -> None:
        self.restore_internal_module_execution_state()

    def _preallocate_implicit_destructure_locals(
        self: FunctionLoweringHost, func: HirFunction
    ) -> None:
        current_func = cast(MirFunction | None, self._current_func)
        current_block = cast(MirBasicBlock | None, self._current_block)
        if current_func is None or current_block is None:
            raise RuntimeError("destructure preallocation requires an active function")
        for stmt in self._walk_statements(func.body):
            if not isinstance(stmt, HirAssign) or not isinstance(
                stmt.target, HirTupleLiteral
            ):
                continue
            for target in stmt.target.elements:
                if not isinstance(target, HirNameRef) or target.name in self._var_map:
                    continue
                resolved = (target).resolved_def
                if (
                    not isinstance(resolved, HirVarDecl)
                    or not resolved.is_implicit_assignment_helper
                ):
                    continue
                typ = resolved.resolved_type or resolved.type_annotation
                if typ is None:
                    continue
                alloc_var = MirVar(name=f"%{target.name}_addr", type=typ)
                current_func.locals.append(alloc_var)
                current_block.instructions.append(
                    MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var)
                )
                self._var_map[target.name] = alloc_var

    def _walk_statements(
        self: FunctionLoweringHost,
        body: Sequence[HirStatement],
    ) -> Iterator[HirStatement]:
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
            elif isinstance(stmt, (HirWhile, HirFor)):
                yield from self._walk_statements(stmt.body)
            elif isinstance(stmt, HirTry):
                yield from self._walk_statements(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from self._walk_statements(except_body)
                yield from self._walk_statements(stmt.finally_body)

    def _walk_reachable_statements(
        self: FunctionLoweringHost,
        body: Sequence[HirStatement],
    ) -> Iterator[HirStatement]:
        for stmt in body:
            yield from self._walk_statements([stmt])
            if not self._function_support_stmt_can_fallthrough(stmt):
                break

    def _walk_top_level_statements(
        self: FunctionLoweringHost,
        body: Sequence[HirStatement],
    ) -> Iterator[HirStatement]:
        yield from body

    def _lowered_function_name(self: FunctionLoweringHost, func: HirFunction) -> str:
        if func.is_local_function:
            return self._nested_function_names.get(id(func), func.name)
        return self._function_abi_symbol_name(func)

    def _function_abi_symbol_name(
        self: FunctionLoweringHost,
        func: HirFunction,
        *,
        fallback_owner_name: str | None = None,
    ) -> str:
        """Encode an ABI symbol from HIR identity, falling back only to resolved owners from legacy call paths."""

        externalize = (self)._externalize_imported_dependencies
        if (
            func.provenance.is_std_prelude
            and not func.provenance.provider_sealed_interface
            and not is_forced_dynamic_module("std")
        ):
            externalize = False
        return function_abi_symbol_name(
            func,
            fallback_owner_name=(
                fallback_owner_name or func.symbol_identity.owner_name
            ),
            origin_module=func.provenance.origin_module_name,
            current_module=(self)._module_name,
            externalize_imported=externalize,
        )
