"""MIR helpers for class value assignment hooks."""

from __future__ import annotations

from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Protocol, override

from cyc.hir.class_assignment import (
    ClassAssignmentOwner,
    resolved_class_assign_function,
)
from cyc.hir.nodes import (
    HirCrefType,
    HirFunction,
    HirParam,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.mir.expression_contract import mir_hir_type
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirOperand, MirVar

__all__: list[str] = [
    "ClassAssignLoweringHost",
    "ClassAssignLoweringMixin",
    "class_assign_callee",
    "emit_class_assign",
    "emit_class_assign_call",
    "emit_class_assign_for_decl",
    "emit_class_assign_from_vars",
]

if TYPE_CHECKING:

    class ClassAssignLoweringHost(FunctionLoweringHost, Protocol):
        """Declare global cleanup collaboration capabilities for the class assignment hook."""

        @property
        @override
        def _global_init_stack(self) -> list[tuple[MirVar, HirType | None]]: ...
        @_global_init_stack.setter
        def _global_init_stack(
            self, value: list[tuple[MirVar, HirType | None]]
        ) -> None: ...

        def _module_global_cleanup_eh_region(
            self, name: str
        ) -> AbstractContextManager[None, bool | None]: ...

        def _emit_class_assign(
            self, owner: ClassAssignmentOwner, target: MirVar
        ) -> bool: ...

        def _emit_class_assign_call(
            self, assign_func: HirFunction, args: list[MirVar]
        ) -> bool: ...

        def _class_assign_callee(self, func: HirFunction) -> str: ...

        def _adjust_reference_base_addr(
            self,
            address: MirVar,
            actual_type: HirType | None,
            expected_type: HirType | None,
        ) -> MirVar: ...

        def _owner_class_name_for_resolved_method(
            self, receiver_class_name: str, method: HirFunction | None
        ) -> str | None: ...
else:

    class ClassAssignLoweringHost:
        """No-op runtime marker for the class-assignment host."""


def emit_class_assign_for_decl(
    host: ClassAssignLoweringHost,
    decl: HirVarDecl,
    target: MirVar,
) -> bool:
    """Emit a declaration assignment while preserving module-global cleanup."""

    global_init_stack = host._global_init_stack  # pyright: ignore[reportPrivateUsage] cross-host
    cleanup_region = (
        host._module_global_cleanup_eh_region  # pyright: ignore[reportPrivateUsage] cross-host
    )
    if (
        host._uses_zero_cost_exceptions()
        and decl.is_global
        and global_init_stack
        and resolved_class_assign_function(decl) is not None
    ):
        with cleanup_region("module_global_assign_cleanup"):
            return emit_class_assign(host, decl, target)
    return emit_class_assign(host, decl, target)


def emit_class_assign(
    host: ClassAssignLoweringHost,
    owner: ClassAssignmentOwner,
    target: MirVar,
) -> bool:
    """Emit a resolved ``__assign__`` call for one class value slot."""

    assign_func = resolved_class_assign_function(owner)
    if assign_func is None:
        return False
    args: list[MirVar] = [target]
    for arg in owner.class_assign_arguments:
        args.append(host._lower_expr(arg)[0])
    return emit_class_assign_call(host, assign_func, args)


def emit_class_assign_from_vars(
    host: ClassAssignLoweringHost,
    owner: HirParam,
    target: MirVar,
    sources: list[MirVar],
) -> bool:
    """Emit a class assignment call from already lowered source variables."""

    assign_func = resolved_class_assign_function(owner)
    if assign_func is None:
        return False
    source_parameter = assign_func.params[1]
    source = host._adjust_reference_base_addr(  # pyright: ignore[reportPrivateUsage]  # Narrow class-assignment host contract
        sources[0],
        mir_hir_type(sources[0]),
        source_parameter.type_annotation or source_parameter.resolved_type,
    )
    args = [target, source, *sources[1:]]
    for default in owner.class_assign_arguments:
        args.append(host._lower_expr(default)[0])
    return emit_class_assign_call(host, assign_func, args)


def emit_class_assign_call(
    host: ClassAssignLoweringHost,
    assign_func: HirFunction,
    args: list[MirVar],
) -> bool:
    """Emit the call/invoke for a resolved class assignment function."""

    callee = class_assign_callee(host, assign_func)
    receiver = args[0]
    receiver_type = mir_hir_type(receiver)
    class_type = host._canonical_type(receiver_type)
    if isinstance(class_type, (HirRefType, HirCrefType)):
        class_type = host._canonical_type(class_type.inner)
    receiver_class = host._class_name_from_type(class_type)
    if receiver_class is not None:
        owner_class = (
            assign_func.symbol_identity.owner_name
            or host._owner_class_name_for_resolved_method(receiver_class, assign_func)  # pyright: ignore[reportPrivateUsage]  # Narrow class-assignment host contract
            or receiver_class
        )
        receiver = host._adjust_reference_base_addr(  # pyright: ignore[reportPrivateUsage]  # Narrow class-assignment host contract
            receiver,
            receiver_type,
            HirCrefType(inner=HirUnresolvedType(name=owner_class)),
        )
    call_var = host._current_func.new_var("assign")
    _ = host._emit_call_or_invoke(
        callee=MirOperand(kind="const", value=callee),
        args=[receiver, *args[1:]],
        dest=call_var,
        return_type=None,
        may_unwind_for_cleanup=host._call_may_unwind_for_function_cleanup(assign_func),
    )
    return True


def class_assign_callee(host: ClassAssignLoweringHost, func: HirFunction) -> str:
    """Return the lowered symbol name for a class assignment function."""

    return host._lowered_function_name(func)


class ClassAssignLoweringMixin:
    """Compatibility mixin delegating to explicit class-assignment functions."""

    def _emit_class_assign_for_decl(
        self: ClassAssignLoweringHost, decl: HirVarDecl, target: MirVar
    ) -> bool:
        return emit_class_assign_for_decl(self, decl, target)

    def _emit_class_assign(
        self: ClassAssignLoweringHost,
        owner: ClassAssignmentOwner,
        target: MirVar,
    ) -> bool:
        return emit_class_assign(self, owner, target)

    def _emit_class_assign_from_vars(
        self: ClassAssignLoweringHost,
        owner: HirParam,
        target: MirVar,
        sources: list[MirVar],
    ) -> bool:
        return emit_class_assign_from_vars(self, owner, target, sources)

    def _emit_class_assign_call(
        self: ClassAssignLoweringHost, assign_func: HirFunction, args: list[MirVar]
    ) -> bool:
        return emit_class_assign_call(self, assign_func, args)

    def _class_assign_callee(
        self: ClassAssignLoweringHost, func: HirFunction
    ) -> str:
        return class_assign_callee(self, func)
