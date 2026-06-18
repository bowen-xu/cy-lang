"""Shared MIR helpers for class constructor calls."""

from __future__ import annotations

from cyc.hir.nodes import HirCall, HirClass, HirFunction, HirNameRef, HirTypeObjectType, HirUnresolvedType, HirVarDecl
from cyc.mir.ir import MirOperand, MirVar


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
        if (
            getattr(call, "_interface_type_object_constructor_cases", None)
            or getattr(call, "_variant_type_object_constructor_cases", None)
        ):
            return None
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
                return self._external_dependency_abi_function_name(ctor, ctor.name)
            return self._external_dependency_abi_function_name(ctor, f"{owner}__{ctor.name}")
        return f"{class_name}____init__"

    def _lower_constructor_arg_exprs(self, ctor: HirFunction | None, call: HirCall) -> list[MirVar]:
        args = list(call.args)
        if ctor is not None:
            args = self._complete_call_args(ctor, args, call.kwargs, skip_self=True)
        params = list(getattr(ctor, "params", [])) if ctor is not None else []
        param_offset = 1 if params and getattr(params[0], "name", None) == "self" else 0
        allow_clean_callable = (
            ctor is None
            or self._function_supports_zero_cost_fast_path(ctor)
        )
        lowered = []
        for index, arg in enumerate(args):
            param_index = index + param_offset
            expected_type = (
                params[param_index].type_annotation
                if param_index < len(params)
                else getattr(arg, "resolved_type", None)
            )
            arg_var, _ = self._lower_expr_with_callable_abi_context(
                arg,
                expected_type=expected_type,
                allow_clean_callable=allow_clean_callable,
            )
            lowered.append(arg_var)
        return lowered

    def _emit_constructor_call(
        self,
        *,
        class_name: str,
        self_var: MirVar,
        ctor: HirFunction | None,
        args: list[MirVar],
        unwind_label: str | None = None,
    ) -> None:
        if ctor is None:
            if args:
                raise TypeError(f"{class_name} has no constructor accepting arguments")
            return
        if self._constructor_call_needs_owned_arg_cleanup():
            params = list(getattr(ctor, "params", [])) if ctor is not None else []
            param_offset = 1 if params and getattr(params[0], "name", None) == "self" else 0
            args = self._materialize_owned_call_args(
                args,
                args,
                params,
                param_offset=param_offset,
                clean_callable_params=self._call_site_uses_clean_value_param_abi(ctor),
            )
        lowered_args = [self_var, *args]
        callee = self._constructor_name(class_name, ctor)
        legacy_bridge_state = self._prepare_zero_cost_legacy_call_bridge(
            ctor,
            callee,
            lowered_args,
        )
        if legacy_bridge_state is not None:
            self._emit_call_with_zero_cost_legacy_bridge(
                callee=MirOperand(kind="const", value=callee),
                args=lowered_args,
                dest=None,
                return_type=None,
                state=legacy_bridge_state,
                unwind_label=unwind_label,
            )
            return
        explicit_clean_bridge_state = getattr(
            self,
            "_prepare_explicit_state_clean_call_bridge",
            lambda _func: None,
        )(ctor)
        if explicit_clean_bridge_state is not None:
            self._emit_call_with_explicit_state_clean_bridge(
                callee=MirOperand(kind="const", value=callee),
                args=lowered_args,
                dest=None,
                return_type=None,
                state=explicit_clean_bridge_state,
            )
            return
        uses_explicit_exception_state = self._append_exception_abi_args_for_call(ctor, callee, lowered_args)
        emitted_invoke = self._emit_call_or_invoke(
            callee=MirOperand(kind="const", value=callee),
            args=lowered_args,
            dest=None,
            return_type=None,
            unwind_label=unwind_label,
            may_unwind_for_cleanup=self._call_may_unwind_for_function_cleanup(ctor, uses_explicit_exception_state),
        )
        if uses_explicit_exception_state and not emitted_invoke:
            self._emit_explicit_exception_state_check_after_call()

    def _constructor_call_needs_owned_arg_cleanup(self) -> bool:
        return (
            getattr(self, "_uses_zero_cost_exceptions", lambda: False)()
            and getattr(self, "_exc_state", None) is None
        )

    def _constructor_exception_meta(self, ctor: HirFunction | None, callee_name: str) -> dict | None:
        if not self._should_use_exception_abi_for_call(ctor, callee_name):
            return None
        if self._exc_state is None:
            return None
        return self._exc_state.as_meta()
