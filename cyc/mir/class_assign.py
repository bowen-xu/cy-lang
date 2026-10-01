"""MIR helpers for class value assignment hooks."""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Protocol

from cyc.hir.class_assignment import (
    ClassAssignmentOwner,
    resolved_class_assign_function,
)
from cyc.hir.nodes import HirFunction, HirVarDecl
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirOperand, MirVar

__all__: list[str] = ["ClassAssignLoweringMixin"]

if TYPE_CHECKING:

    class _ClassAssignHost(FunctionLoweringHost, Protocol):
        """声明 class assignment hook 的 global cleanup 协作能力。"""

        _global_init_stack: list[tuple[MirVar, object | None]]

        def _module_global_cleanup_eh_region(
            self, _name: str
        ) -> AbstractContextManager[None]: ...

        def _emit_class_assign(
            self, owner: ClassAssignmentOwner, target: MirVar
        ) -> bool: ...

        def _emit_class_assign_call(
            self, assign_func: HirFunction, args: list[MirVar]
        ) -> bool: ...

        def _class_assign_callee(self, func: HirFunction) -> str: ...


class ClassAssignLoweringMixin:
    """Emit resolved ``__assign__`` calls for class value slots."""

    def _emit_class_assign_for_decl(
        self: _ClassAssignHost, decl: HirVarDecl, target: MirVar
    ) -> bool:
        if (
            self._uses_zero_cost_exceptions()
            and decl.is_global
            and self._global_init_stack
            and resolved_class_assign_function(decl) is not None
        ):
            with self._module_global_cleanup_eh_region("module_global_assign_cleanup"):
                return self._emit_class_assign(decl, target)
        return self._emit_class_assign(decl, target)

    def _emit_class_assign(
        self: _ClassAssignHost,
        owner: ClassAssignmentOwner,
        target: MirVar,
    ) -> bool:
        assign_func = resolved_class_assign_function(owner)
        if assign_func is None:
            return False

        args: list[MirVar] = [target]
        for arg in owner.class_assign_arguments:
            args.append(self._lower_expr(arg)[0])

        return self._emit_class_assign_call(assign_func, args)

    def _emit_class_assign_from_vars(
        self: _ClassAssignHost,
        owner: ClassAssignmentOwner,
        target: MirVar,
        sources: list[MirVar],
    ) -> bool:
        assign_func = resolved_class_assign_function(owner)
        if assign_func is None:
            return False
        return self._emit_class_assign_call(assign_func, [target, *sources])

    def _emit_class_assign_call(
        self: _ClassAssignHost, assign_func: HirFunction, args: list[MirVar]
    ) -> bool:
        callee = self._class_assign_callee(assign_func)
        call_var = self._current_func.new_var("assign")
        self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=callee),
            args=args,
            dest=call_var,
            return_type=None,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(assign_func),
        )
        return True

    def _class_assign_callee(self: _ClassAssignHost, func: HirFunction) -> str:
        return self._lowered_function_name(func)
