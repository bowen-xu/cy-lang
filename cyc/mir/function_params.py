"""Handle ABI and local slots for function and method parameters entering MIR."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from cyc.hir.nodes import (
    HirCrefType,
    HirFunction,
    HirFuncType,
    HirParam,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)

__all__: list[str] = [
    "FunctionParamLoweringMixin",
    "FunctionParamLoweringOrchestrator",
]


_HEAP_ITERATOR_TYPE_NAMES: frozenset[str] = frozenset(
    {
        "list.iterator",
        "dict.iterator",
        "set.iterator",
        "dict.values.iterator",
        "dict.items.iterator",
    }
)


def _active_function(host: FunctionLoweringHost) -> MirFunction:
    """Return the current MIR function, rejecting parameter lowering outside a function context."""

    current = cast(MirFunction | None, host._current_func)
    if current is None:
        raise RuntimeError("parameter lowering requires an active MIR function")
    return current


def _active_block(host: FunctionLoweringHost) -> MirBasicBlock:
    """Return the current MIR block, rejecting parameter lowering outside a block."""

    current = cast(MirBasicBlock | None, host._current_block)
    if current is None:
        raise RuntimeError("parameter lowering requires an active MIR block")
    return current


def _required_param_type(host: FunctionLoweringHost, param: HirParam) -> HirType:
    """Return the resolved type of a regular parameter, rejecting parameter types omitted by the frontend."""

    resolved_type = host._param_declared_type(param)
    if resolved_type is None:
        raise TypeError(f"parameter {param.name!r} has no resolved type")
    return resolved_type


@dataclass(slots=True)
class FunctionParamLoweringOrchestrator:
    """Own function parameter ABI registration and local slot materialization."""

    host: FunctionLoweringHost

    def append_method_self_param(
        self,
        func: HirFunction,
        cls_name: str,
    ) -> None:
        """Register the method receiver parameter.

        Args:
            func: Current HIR function.
            cls_name: Class name of the receiver.
        """

        host = self.host
        if not func.params:
            return
        self_param = func.params[0]
        self_var = MirVar(
            name=f"%{self_param.name}",
            type=host._param_declared_type(self_param),
            type_hint=cls_name,
        )
        mir_function = _active_function(host)
        mir_function.locals.append(self_var)
        mir_function.params.append(self_var)
        host._var_map[self_param.name] = self_var

    def append_user_param_vars(
        self,
        params: list[HirParam],
    ) -> list[tuple[HirParam, MirVar, str | None]]:
        """Create MIR entry variables for user parameters.

        Args:
            params: HIR parameters to register.

        Returns:
            Pending parameter slots to materialize along with their class type hints.
        """

        host = self.host
        pending: list[tuple[HirParam, MirVar, str | None]] = []
        mir_function = _active_function(host)
        for param in params:
            current_function_uses_zero_cost = (
                host._current_function_uses_zero_cost_exception_abi()
            )
            param_declared_type = _required_param_type(host, param)
            capture_modes = host._capture_parameter_modes
            if id(param) in capture_modes.by_ref_ids:
                param_var = MirVar(name=f"%{param.name}", type=param_declared_type)
                mir_function.locals.append(param_var)
                mir_function.params.append(param_var)
                host._var_map[param.name] = param_var
                host._by_ref_capture_names.add(param.name)
                continue

            cls_name = self.class_param_name(param)
            param_var = MirVar(
                name=f"%{param.name}", type=param_declared_type, type_hint=cls_name
            )
            if (
                isinstance(param_declared_type, HirFuncType)
                and current_function_uses_zero_cost
            ):
                param_var.callable_abi = "clean"
            if (
                isinstance(param_declared_type, (HirRefType, HirCrefType))
                and isinstance(
                    host._canonical_type(param_declared_type.inner), HirFuncType
                )
                and current_function_uses_zero_cost
            ):
                param_var.ref_inner_callable_abi = "clean"
            if (
                isinstance(param_declared_type, (HirRefType, HirCrefType))
                and current_function_uses_zero_cost
            ):
                host._mark_ref_inner_clean_callable_storage_abi(
                    param_var, param_declared_type
                )
            if current_function_uses_zero_cost:
                host._mark_clean_callable_storage_abi(param_var, param_declared_type)
            mir_function.locals.append(param_var)
            mir_function.params.append(param_var)
            pending.append((param, param_var, cls_name))
        return pending

    def materialize_param_slots(
        self,
        pending: list[tuple[HirParam, MirVar, str | None]],
    ) -> None:
        """Materialize pending parameters into function-body local slots.

        Args:
            pending: Pending parameters returned by ``append_user_param_vars``.
        """

        for param, param_var, cls_name in pending:
            if cls_name is not None:
                self.materialize_class_param(param, param_var, cls_name)
            else:
                self.materialize_plain_param(param, param_var)

    def materialize_plain_param(
        self,
        param: HirParam,
        param_var: MirVar,
    ) -> None:
        """Materialize a regular parameter and register its cleanup ownership.

        Args:
            param: HIR parameter declaration.
            param_var: Parameter entry MIR variable.
        """

        host = self.host
        param_declared_type = _required_param_type(host, param)
        param_type = host._canonical_type(param_declared_type)
        alloc_var = MirVar(name=f"%{param.name}_addr", type=param_declared_type)
        mir_function = _active_function(host)
        current_block = _active_block(host)
        host._copy_callable_storage_abi(alloc_var, param_var)
        force_legacy_callable_storage = isinstance(
            param_type, HirFuncType
        ) and host._callable_param_has_later_legacy_redefinition(
            param,
            host._current_hir_func,
        )
        if force_legacy_callable_storage:
            alloc_var.callable_abi = None
            alloc_var.legacy_callable_boundary = True
        mir_function.locals.append(alloc_var)
        current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var)
        )
        borrowed_capture = id(param) in host._capture_parameter_modes.by_value_ids
        is_heap_iterator = (
            isinstance(param_type, HirUnresolvedType)
            and param_type.name in _HEAP_ITERATOR_TYPE_NAMES
        )
        if isinstance(param_type, HirFuncType):
            param_var.mark_callable_environment_owned(True)
        elif isinstance(param_type, HirTupleType):
            param_var.mark_tuple_environment_owned(True)
        elif is_variant_family_type(param_type):
            param_var.mark_cleanup_resource_owned("variant")
        elif is_heap_iterator:
            param_var.mark_cleanup_resource_owned("iterator")
        stored_value = param_var
        if force_legacy_callable_storage:
            message = (
                "clean callable parameter cannot be materialized into legacy callable "
                + "storage; migrate the later redefinition/storage to clean callable ABI "
                + "or reject this boundary before MIR lowering"
            )
            raise NotImplementedError(message)
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=stored_value),
                rhs=MirOperand(kind="var", value=alloc_var),
            )
        )
        host._var_map[param.name] = alloc_var
        if borrowed_capture:
            return
        if isinstance(param_type, HirFuncType):
            host._register_owned_callable(param.name, param_declared_type)
        host._register_owned_container(param.name, param_declared_type)
        host._register_owned_array(param.name, param_declared_type)
        host._register_owned_tuple(param.name, param_declared_type)
        host._register_owned_variant(param.name, param_declared_type)
        if is_heap_iterator:
            host._register_owned_iterator(param.name, param_declared_type)

    def materialize_class_param(
        self,
        param: HirParam,
        param_var: MirVar,
        cls_name: str,
    ) -> None:
        """Materialize a class parameter and set up field cleanup slots.

        Args:
            param: HIR parameter declaration.
            param_var: Parameter entry MIR variable.
            cls_name: Class type name.
        """

        host = self.host
        borrowed_capture = id(param) in host._capture_parameter_modes.by_value_ids
        if borrowed_capture:
            # Outer classes captured by value are already owned and cleaned up by the closure env (or direct outer caller);
            # the callee only borrows its slot pointer to avoid redundant copies or double destruction per call.
            host._var_map[param.name] = param_var
            return
        alloc_var = MirVar(
            name=f"%{param.name}_addr",
            type=_required_param_type(host, param),
            type_hint=cls_name,
        )
        mir_function = _active_function(host)
        current_block = _active_block(host)
        mir_function.locals.append(alloc_var)
        current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var)
        )
        host._var_map[param.name] = alloc_var
        # Regular by-value class params are snapshotted at the caller argument evaluation site with ownership transferred; take ownership directly.
        param_var.mark_cleanup_resource_owned("class")
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=param_var),
                rhs=MirOperand(kind="var", value=alloc_var),
            )
        )
        host._register_initialized_class_cleanup(param.name, cls_name)

    def class_param_name(self, param: HirParam) -> str | None:
        """Return the known class name for a parameter.

        Args:
            param: HIR parameter declaration.

        Returns:
            Resolvable class name, or ``None`` otherwise.
        """

        host = self.host
        typ = host._param_declared_type(param)
        if isinstance(typ, HirUnresolvedType) and typ.name in host._class_fields:
            return typ.name
        return None

    def param_declared_type(
        self,
        param: HirParam,
    ) -> HirType | None:
        """Return the explicit or resolved type of a parameter.

        Args:
            param: HIR parameter declaration.

        Returns:
            Parameter type, or ``None`` if not yet resolved by the frontend.
        """

        return param.type_annotation or param.resolved_type


class FunctionParamLoweringMixin:
    """Compatibility facade delegating to the function parameter ABI collaborator."""

    def _append_method_self_param(
        self: FunctionLoweringHost,
        func: HirFunction,
        cls_name: str,
    ) -> None:
        FunctionParamLoweringOrchestrator(self).append_method_self_param(func, cls_name)

    def _append_user_param_vars(
        self: FunctionLoweringHost,
        params: list[HirParam],
    ) -> list[tuple[HirParam, MirVar, str | None]]:
        return FunctionParamLoweringOrchestrator(self).append_user_param_vars(params)

    def _materialize_param_slots(
        self: FunctionLoweringHost,
        pending: list[tuple[HirParam, MirVar, str | None]],
    ) -> None:
        FunctionParamLoweringOrchestrator(self).materialize_param_slots(pending)

    def _materialize_plain_param(
        self: FunctionLoweringHost,
        param: HirParam,
        param_var: MirVar,
    ) -> None:
        FunctionParamLoweringOrchestrator(self).materialize_plain_param(param, param_var)

    def _materialize_class_param(
        self: FunctionLoweringHost,
        param: HirParam,
        param_var: MirVar,
        cls_name: str,
    ) -> None:
        FunctionParamLoweringOrchestrator(self).materialize_class_param(
            param,
            param_var,
            cls_name,
        )

    def _class_param_name(
        self: FunctionLoweringHost,
        param: HirParam,
    ) -> str | None:
        return FunctionParamLoweringOrchestrator(self).class_param_name(param)

    def _param_declared_type(
        self: FunctionLoweringHost,
        param: HirParam,
    ) -> HirType | None:
        return FunctionParamLoweringOrchestrator(self).param_declared_type(param)
