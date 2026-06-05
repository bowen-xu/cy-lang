"""Shared MIR helpers for class constructor calls."""

from __future__ import annotations

from cyc.hir.nodes import HirCall, HirClass, HirFunction, HirNameRef, HirTypeObjectType, HirUnresolvedType, HirVarDecl
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class ConstructorCallLoweringMixin:
    """Resolve and emit ``__init__`` calls from value and heap construction."""

    def _resolved_constructor_for_call(self, call: HirCall) -> HirFunction | None:
        ctor = getattr(call, "resolved_ctor", None)
        if isinstance(ctor, HirFunction):
            return ctor
        if not isinstance(call.callee, HirNameRef):
            return None
        target = call.callee.resolved_def
        if isinstance(target, HirVarDecl) and isinstance(getattr(target, "_class_alias", None), HirClass):
            target = target._class_alias
        if not isinstance(target, HirClass):
            return None
        return getattr(target, "_method_defs", {}).get("__init__")

    def _constructor_class_for_call(self, call: HirCall) -> HirClass | None:
        target_class = getattr(call, "_type_object_constructor_class", None)
        if isinstance(target_class, HirClass):
            return target_class
        target_class = getattr(call, "_type_alias_constructor_class", None)
        if isinstance(target_class, HirClass):
            return target_class
        if not isinstance(call.callee, HirNameRef):
            return None
        target = call.callee.resolved_def
        if isinstance(target, HirVarDecl) and isinstance(getattr(target, "_class_alias", None), HirClass):
            target = target._class_alias
        if isinstance(target, HirVarDecl):
            target_type = getattr(target, "resolved_type", None)
            if isinstance(target_type, HirTypeObjectType):
                inner = target_type.inner
                if isinstance(inner, HirUnresolvedType):
                    return self._classes.get(inner.name)
        return target if isinstance(target, HirClass) else None

    def _constructor_name(self, class_name: str, ctor: HirFunction | None) -> str:
        if ctor is not None:
            owner = getattr(ctor, "_owner_class_name", None) or class_name
            if ctor.name.startswith(f"{owner}__"):
                return ctor.name
            return f"{owner}__{ctor.name}"
        return f"{class_name}____init__"

    def _lower_constructor_arg_exprs(self, ctor: HirFunction | None, call: HirCall) -> list[MirVar]:
        args = list(call.args)
        if ctor is not None:
            args = self._complete_call_args(ctor, args, call.kwargs, skip_self=True)
        lowered = []
        for arg in args:
            arg_var, _ = self._lower_expr(arg)
            lowered.append(arg_var)
        return lowered

    def _emit_constructor_call(
        self,
        *,
        class_name: str,
        self_var: MirVar,
        ctor: HirFunction | None,
        args: list[MirVar],
    ) -> None:
        if ctor is None:
            if args:
                raise TypeError(f"{class_name} has no constructor accepting arguments")
            return
        lowered_args = [self_var, *args]
        callee = self._constructor_name(class_name, ctor)
        uses_exception_abi = self._append_exception_abi_args_for_call(ctor, callee, lowered_args)
        call_var = self._current_func.new_var("ctorcall")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            dest=call_var,
            lhs=MirOperand(kind="const", value=callee),
            rhs=MirOperand(kind="const", value=lowered_args),
        ))
        if uses_exception_abi:
            self._emit_exception_check_after_call()

    def _constructor_exception_meta(self, ctor: HirFunction | None, callee_name: str) -> dict | None:
        if not self._should_use_exception_abi_for_call(ctor, callee_name):
            return None
        if self._exc_state is None:
            return None
        return self._exc_state.as_meta()
