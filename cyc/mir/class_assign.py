"""MIR helpers for class value assignment hooks."""

from __future__ import annotations

from cyc.hir.nodes import HirFunction, HirVarDecl
from cyc.mir.ir import MirOperand, MirVar


class ClassAssignLoweringMixin:
    """Emit resolved ``__assign__`` calls for class value slots."""

    def _emit_class_assign_for_decl(self, decl: HirVarDecl, target: MirVar) -> bool:
        if (
            self._uses_zero_cost_exceptions()
            and getattr(decl, "is_global", False)
            and getattr(self, "_global_init_stack", None)
            and isinstance(getattr(decl, "_assign_func", None), HirFunction)
        ):
            with self._module_global_cleanup_eh_region("module_global_assign_cleanup"):
                return self._emit_class_assign(decl, target)
        return self._emit_class_assign(decl, target)

    def _emit_class_assign(self, owner, target: MirVar) -> bool:
        assign_func = getattr(owner, "_assign_func", None)
        if not isinstance(assign_func, HirFunction):
            return False

        args = [target]
        for arg in getattr(owner, "_assign_args", []):
            args.append(self._lower_expr(arg)[0])

        return self._emit_class_assign_call(assign_func, args)

    def _emit_class_assign_from_vars(self, owner, target: MirVar, sources: list[MirVar]) -> bool:
        assign_func = getattr(owner, "_assign_func", None)
        if not isinstance(assign_func, HirFunction):
            return False
        return self._emit_class_assign_call(assign_func, [target, *sources])

    def _emit_class_assign_call(self, assign_func: HirFunction, args: list[MirVar]) -> bool:
        callee = self._class_assign_callee(assign_func)
        legacy_bridge_state = self._prepare_zero_cost_legacy_call_bridge(
            assign_func,
            callee,
            args,
        )
        if legacy_bridge_state is not None:
            self._emit_call_with_zero_cost_legacy_bridge(
                callee=MirOperand(kind="const", value=callee),
                args=args,
                dest=None,
                return_type=None,
                state=legacy_bridge_state,
            )
            return True
        explicit_clean_bridge_state = getattr(
            self,
            "_prepare_explicit_state_clean_call_bridge",
            lambda _func: None,
        )(assign_func)
        if explicit_clean_bridge_state is not None:
            self._emit_call_with_explicit_state_clean_bridge(
                callee=MirOperand(kind="const", value=callee),
                args=args,
                dest=None,
                return_type=None,
                state=explicit_clean_bridge_state,
            )
            return True
        uses_explicit_exception_state = self._append_exception_abi_args_for_call(assign_func, callee, args)
        call_var = self._current_func.new_var("assign")
        emitted_invoke = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=callee),
            args=args,
            dest=call_var,
            return_type=None,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(assign_func, uses_explicit_exception_state),
        )
        if uses_explicit_exception_state and not emitted_invoke:
            self._emit_explicit_exception_state_check_after_call()
        return True

    def _class_assign_callee(self, func: HirFunction) -> str:
        owner = getattr(func, "_owner_class_name", None)
        if owner is not None and not func.name.startswith(f"{owner}__"):
            return f"{owner}__{func.name}"
        return self._lowered_function_name(func)
