"""Shared MIR helpers for class constructor calls."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericClassConsExpr,
    HirNameRef,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.mir.call_ordered_args import (
    OrderedCallLoweringHost,
    lower_ordered_call_arguments,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirOperand, MirVar

__all__: list[str] = [
    "ConstructorCallLoweringHost",
    "ConstructorCallLoweringMixin",
    "constructor_call_needs_owned_arg_cleanup",
    "constructor_class_for_call",
    "constructor_name",
    "direct_constructor_call",
    "emit_constructor_call",
    "lower_constructor_arg_exprs",
    "resolved_constructor_for_call",
]


if TYPE_CHECKING:

    class ConstructorCallLoweringHost(FunctionLoweringHost, Protocol):
        """Declare host capabilities for the constructor-call collaborator."""

else:

    class ConstructorCallLoweringHost:
        """Runtime empty host marker for the constructor-call collaborator."""


def direct_constructor_call(
    _host: ConstructorCallLoweringHost, expr: HirExpression | None
) -> HirCall | None:
    """Return a constructor call that can execute directly on the target storage."""

    if isinstance(expr, HirCall):
        return expr
    if not isinstance(expr, HirGenericClassConsExpr):
        return None
    call = expr.call_metadata.fallback or expr.resolved_call
    return call if isinstance(call, HirCall) else None


def resolved_constructor_for_call(
    _host: ConstructorCallLoweringHost, call: HirCall
) -> HirFunction | None:
    """Resolve the ``__init__`` method actually used by the constructor call."""

    ctor = call.resolved_ctor
    if isinstance(ctor, HirFunction):
        return ctor
    if not isinstance(call.callee, HirNameRef):
        return None
    target = call.callee.resolved_def
    if isinstance(target, HirVarDecl) and isinstance(target.class_alias_target, HirClass):
        target = target.class_alias_target
    if not isinstance(target, HirClass):
        return None
    return target.method_definitions.get("__init__")


def constructor_class_for_call(
    host: ConstructorCallLoweringHost, call: HirCall
) -> HirClass | None:
    """Resolve the class for a non-dynamically dispatched constructor call."""

    # When HIR resolves to primitive/type-object zero-value construction, the callee's lexical name
    # may shadow a dynamic class type-object variable in the caller; do not re-infer it as a class.
    if (
        call.ptr_intrinsic_kind is not None
        or call.is_type_object_zero_call
        or call.runtime_dispatch.interface_type_object_constructor_cases
        or call.runtime_dispatch.variant_type_object_constructor_cases
    ):
        return None
    target_class = call.type_object_constructor_class
    if isinstance(target_class, HirClass):
        return target_class
    target_class = call.type_alias_constructor_class
    if isinstance(target_class, HirClass):
        return target_class
    if not isinstance(call.callee, HirNameRef):
        return None
    target = call.callee.resolved_def
    if isinstance(target, HirVarDecl) and isinstance(target.class_alias_target, HirClass):
        target = target.class_alias_target
    if isinstance(target, HirVarDecl):
        target_type = target.resolved_type
        if isinstance(target_type, HirTypeObjectType):
            inner = target_type.inner
            if isinstance(inner, HirUnresolvedType):
                return host._classes.get(inner.name)
    return target if isinstance(target, HirClass) else None


def constructor_name(
    host: ConstructorCallLoweringHost, class_name: str, ctor: HirFunction | None
) -> str:
    """Return the ABI symbol name of the constructor."""

    if ctor is not None:
        owner = ctor.symbol_identity.owner_name or class_name
        return host._function_abi_symbol_name(ctor, fallback_owner_name=owner)
    return f"{class_name}____init__"


def lower_constructor_arg_exprs(
    host: ConstructorCallLoweringHost, ctor: HirFunction | None, call: HirCall
) -> list[MirVar]:
    """Lower argument expressions in source order using constructor parameter metadata."""

    args = list(call.args)
    if ctor is not None:
        args = host._complete_call_args(ctor, args, call.kwargs, skip_self=True)
    params = list(ctor.params) if ctor is not None else []
    param_offset = 1 if params and params[0].name == "self" else 0
    allow_clean_callable = ctor is None or host._function_supports_zero_cost_fast_path(ctor)
    return lower_ordered_call_arguments(
        cast(OrderedCallLoweringHost, cast(object, host)),
        call,
        args,
        resolved_func=ctor,
        param_offset=param_offset,
        allow_clean_callable_arg=allow_clean_callable,
    )


def emit_constructor_call(
    host: ConstructorCallLoweringHost,
    *,
    class_name: str,
    self_var: MirVar,
    ctor: HirFunction | None,
    args: list[MirVar],
    unwind_label: str | None = None,
) -> None:
    """Emit constructor call/invoke and preserve owned-argument cleanup."""

    if ctor is None:
        if args:
            raise TypeError(f"{class_name} has no constructor accepting arguments")
        return
    if constructor_call_needs_owned_arg_cleanup(host):
        params = list(ctor.params)
        param_offset = 1 if params and params[0].name == "self" else 0
        args = host._materialize_owned_call_args(
            args,
            args,
            params,
            param_offset=param_offset,
            clean_callable_params=host._call_site_uses_clean_value_param_abi(ctor),
        )
    lowered_args = [self_var, *args]
    callee = constructor_name(host, class_name, ctor)
    _ = host._emit_call_or_invoke(
        callee=MirOperand(kind="const", value=callee),
        args=lowered_args,
        dest=None,
        return_type=None,
        unwind_label=unwind_label,
        may_unwind_for_cleanup=host._call_may_unwind_for_function_cleanup(ctor),
    )


def constructor_call_needs_owned_arg_cleanup(host: ConstructorCallLoweringHost) -> bool:
    """Determine whether the current function enables zero-cost owned argument cleanup."""

    return host._current_function_uses_zero_cost_call_cleanup()


class ConstructorCallLoweringMixin:
    """Resolve and emit ``__init__`` calls from value and heap construction."""

    def _direct_constructor_call(
        self: ConstructorCallLoweringHost, expr: HirExpression | None
    ) -> HirCall | None:
        return direct_constructor_call(self, expr)

    def _resolved_constructor_for_call(
        self: ConstructorCallLoweringHost, call: HirCall
    ) -> HirFunction | None:
        return resolved_constructor_for_call(self, call)

    def _constructor_class_for_call(
        self: ConstructorCallLoweringHost, call: HirCall
    ) -> HirClass | None:
        return constructor_class_for_call(self, call)

    def _constructor_name(
        self: ConstructorCallLoweringHost, class_name: str, ctor: HirFunction | None
    ) -> str:
        return constructor_name(self, class_name, ctor)

    def _lower_constructor_arg_exprs(
        self: ConstructorCallLoweringHost, ctor: HirFunction | None, call: HirCall
    ) -> list[MirVar]:
        return lower_constructor_arg_exprs(self, ctor, call)

    def _emit_constructor_call(
        self: ConstructorCallLoweringHost,
        *,
        class_name: str,
        self_var: MirVar,
        ctor: HirFunction | None,
        args: list[MirVar],
        unwind_label: str | None = None,
    ) -> None:
        emit_constructor_call(
            self,
            class_name=class_name,
            self_var=self_var,
            ctor=ctor,
            args=args,
            unwind_label=unwind_label,
        )

    def _constructor_call_needs_owned_arg_cleanup(
        self: ConstructorCallLoweringHost,
    ) -> bool:
        return constructor_call_needs_owned_arg_cleanup(self)
