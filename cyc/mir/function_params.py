"""处理函数与方法参数进入 MIR 时的 ABI 和局部槽。"""

from __future__ import annotations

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
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)

__all__: list[str] = ["FunctionParamLoweringMixin"]


def _active_function(host: FunctionLoweringHost) -> MirFunction:
    """返回当前 MIR 函数，并拒绝脱离函数上下文的参数 lowering。"""

    current = host._current_func
    if current is None:
        raise RuntimeError("parameter lowering requires an active MIR function")
    return current


def _active_block(host: FunctionLoweringHost) -> MirBasicBlock:
    """返回当前 MIR block，并拒绝脱离 block 的参数 lowering。"""

    current = host._current_block
    if current is None:
        raise RuntimeError("parameter lowering requires an active MIR block")
    return current


def _required_param_type(host: FunctionLoweringHost, param: HirParam) -> HirType:
    """返回普通参数的解析类型，并拒绝前端遗漏的参数类型。"""

    resolved_type = host._param_declared_type(param)
    if resolved_type is None:
        raise TypeError(f"parameter {param.name!r} has no resolved type")
    return resolved_type


class FunctionParamLoweringMixin:
    """登记 ABI 参数并物化函数体使用的局部参数槽。"""

    def _append_method_self_param(
        self: FunctionLoweringHost, func: HirFunction, cls_name: str
    ) -> None:
        if not func.params:
            return
        self_param = func.params[0]
        self_var = MirVar(
            name=f"%{self_param.name}",
            type=self._param_declared_type(self_param),
            type_hint=cls_name,
        )
        mir_function = _active_function(self)
        mir_function.locals.append(self_var)
        mir_function.params.append(self_var)
        self._var_map[self_param.name] = self_var

    def _append_user_param_vars(
        self: FunctionLoweringHost, params: list[HirParam]
    ) -> list[tuple[HirParam, MirVar, str | None]]:
        pending: list[tuple[HirParam, MirVar, str | None]] = []
        mir_function = _active_function(self)
        for param in params:
            current_function_uses_zero_cost = (
                self._current_function_uses_zero_cost_exception_abi()
            )
            param_declared_type = _required_param_type(self, param)
            capture_modes = self._capture_parameter_modes
            if id(param) in capture_modes.by_ref_ids:
                param_var = MirVar(name=f"%{param.name}", type=param_declared_type)
                mir_function.locals.append(param_var)
                mir_function.params.append(param_var)
                self._var_map[param.name] = param_var
                self._by_ref_capture_names.add(param.name)
                continue

            cls_name = self._class_param_name(param)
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
                    self._canonical_type(param_declared_type.inner), HirFuncType
                )
                and current_function_uses_zero_cost
            ):
                param_var.ref_inner_callable_abi = "clean"
            if (
                isinstance(param_declared_type, (HirRefType, HirCrefType))
                and current_function_uses_zero_cost
            ):
                self._mark_ref_inner_clean_callable_storage_abi(
                    param_var, param_declared_type
                )
            if current_function_uses_zero_cost:
                self._mark_clean_callable_storage_abi(param_var, param_declared_type)
            mir_function.locals.append(param_var)
            mir_function.params.append(param_var)
            pending.append((param, param_var, cls_name))
        return pending

    def _materialize_param_slots(
        self: FunctionLoweringHost,
        pending: list[tuple[HirParam, MirVar, str | None]],
    ) -> None:
        for param, param_var, cls_name in pending:
            if cls_name is not None:
                self._materialize_class_param(param, param_var, cls_name)
            else:
                self._materialize_plain_param(param, param_var)

    def _materialize_plain_param(
        self: FunctionLoweringHost, param: HirParam, param_var: MirVar
    ) -> None:
        param_declared_type = _required_param_type(self, param)
        param_type = self._canonical_type(param_declared_type)
        alloc_var = MirVar(name=f"%{param.name}_addr", type=param_declared_type)
        mir_function = _active_function(self)
        current_block = _active_block(self)
        self._copy_callable_storage_abi(alloc_var, param_var)
        force_legacy_callable_storage = isinstance(
            param_type, HirFuncType
        ) and self._callable_param_has_later_legacy_redefinition(
            param,
            self._current_hir_func,
        )
        if force_legacy_callable_storage:
            alloc_var.callable_abi = None
            alloc_var.legacy_callable_boundary = True
        mir_function.locals.append(alloc_var)
        current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var)
        )
        borrowed_capture = id(param) in self._capture_parameter_modes.by_value_ids
        if isinstance(param_type, HirFuncType):
            param_var.mark_callable_environment_owned(True)
        elif isinstance(param_type, HirTupleType):
            param_var.mark_tuple_environment_owned(True)
        elif is_variant_family_type(param_type):
            param_var.mark_cleanup_resource_owned("variant")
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
        self._var_map[param.name] = alloc_var
        if borrowed_capture:
            return
        if isinstance(param_type, HirFuncType):
            self._register_owned_callable(param.name, param_declared_type)
        self._register_owned_container(param.name, param_declared_type)
        self._register_owned_array(param.name, param_declared_type)
        self._register_owned_tuple(param.name, param_declared_type)
        self._register_owned_variant(param.name, param_declared_type)

    def _materialize_class_param(
        self: FunctionLoweringHost,
        param: HirParam,
        param_var: MirVar,
        cls_name: str,
    ) -> None:
        alloc_var = MirVar(
            name=f"%{param.name}_addr",
            type=_required_param_type(self, param),
            type_hint=cls_name,
        )
        mir_function = _active_function(self)
        current_block = _active_block(self)
        mir_function.locals.append(alloc_var)
        current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var)
        )
        self._var_map[param.name] = alloc_var
        self._cleanup_vars.append(CleanupEntry("class", param.name, cls_name))
        if self._emit_class_assign_from_vars(param, alloc_var, [param_var]):
            return
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=param_var),
                rhs=MirOperand(kind="var", value=alloc_var),
            )
        )

    def _class_param_name(self: FunctionLoweringHost, param: HirParam) -> str | None:
        typ = self._param_declared_type(param)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return typ.name
        return None

    def _param_declared_type(
        self: FunctionLoweringHost, param: HirParam
    ) -> HirType | None:
        return param.type_annotation or param.resolved_type
