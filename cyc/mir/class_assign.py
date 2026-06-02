"""MIR helpers for class value assignment hooks."""

from __future__ import annotations

from cyc.hir.nodes import HirFunction, HirVarDecl
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class ClassAssignLoweringMixin:
    """Emit resolved ``__assign__`` calls for class value slots."""

    def _emit_class_assign_for_decl(self, decl: HirVarDecl, target: MirVar) -> bool:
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
        uses_exception_abi = self._append_exception_abi_args_for_call(assign_func, callee, args)
        call_var = self._current_func.new_var("assign")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            dest=call_var,
            lhs=MirOperand(kind="const", value=callee),
            rhs=MirOperand(kind="const", value=args),
        ))
        if uses_exception_abi:
            self._emit_exception_check_after_call()
        return True

    def _class_assign_callee(self, func: HirFunction) -> str:
        owner = getattr(func, "_owner_class_name", None)
        if owner is not None and not func.name.startswith(f"{owner}__"):
            return f"{owner}__{func.name}"
        return self._lowered_function_name(func)
