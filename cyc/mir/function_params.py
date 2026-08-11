"""MIR helpers for function and method parameter entry handling."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirCrefType,
    HirFunction,
    HirFuncType,
    HirParam,
    HirRefType,
    HirTupleType,
    HirUnresolvedType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["FunctionParamLoweringMixin"]


class FunctionParamLoweringMixin:
    """Register ABI params, then materialize local parameter slots."""

    def _append_method_self_param(self, func: HirFunction, cls_name: str) -> None:
        if not func.params:
            return
        self_param = func.params[0]
        self_var = MirVar(
            name=f"%{self_param.name}",
            type=self._param_declared_type(self_param),
            type_hint=cls_name,
        )
        self._current_func.locals.append(self_var)
        self._current_func.params.append(self_var)
        self._var_map[self_param.name] = self_var

    def _append_user_param_vars(
        self, params: list[HirParam]
    ) -> list[tuple[HirParam, MirVar, str | None]]:
        pending: list[tuple[HirParam, MirVar, str | None]] = []
        for param in params:
            current_function_uses_zero_cost = (
                self._current_function_uses_zero_cost_exception_abi()
            )
            param_declared_type = self._param_declared_type(param)
            capture_modes = self._capture_parameter_modes
            if id(param) in capture_modes.by_ref_ids:
                param_var = MirVar(name=f"%{param.name}", type=param_declared_type)
                self._current_func.locals.append(param_var)
                self._current_func.params.append(param_var)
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
            self._current_func.locals.append(param_var)
            self._current_func.params.append(param_var)
            pending.append((param, param_var, cls_name))
        return pending

    def _materialize_param_slots(
        self, pending: list[tuple[HirParam, MirVar, str | None]]
    ) -> None:
        for param, param_var, cls_name in pending:
            if cls_name is not None:
                self._materialize_class_param(param, param_var, cls_name)
            else:
                self._materialize_plain_param(param, param_var)

    def _materialize_plain_param(self, param: HirParam, param_var: MirVar) -> None:
        param_declared_type = self._param_declared_type(param)
        param_type = self._canonical_type(param_declared_type)
        alloc_var = MirVar(name=f"%{param.name}_addr", type=param_declared_type)
        self._copy_callable_storage_abi(alloc_var, param_var)
        force_legacy_callable_storage = isinstance(
            param_type, HirFuncType
        ) and self._callable_param_has_later_legacy_redefinition(
            param,
            getattr(self, "_current_hir_func", None),
        )
        if force_legacy_callable_storage:
            alloc_var.callable_abi = None
            alloc_var.legacy_callable_boundary = True
        self._current_func.locals.append(alloc_var)
        self._current_block.instructions.append(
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
            raise NotImplementedError(
                "clean callable parameter cannot be materialized into legacy callable storage; "
                "migrate the later redefinition/storage to clean callable ABI or reject this boundary before MIR lowering"
            )
        self._current_block.instructions.append(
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
        self, param: HirParam, param_var: MirVar, cls_name: str
    ) -> None:
        alloc_var = MirVar(
            name=f"%{param.name}_addr",
            type=self._param_declared_type(param),
            type_hint=cls_name,
        )
        self._current_func.locals.append(alloc_var)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var)
        )
        self._var_map[param.name] = alloc_var
        self._cleanup_vars.append(CleanupEntry("class", param.name, cls_name))
        if self._emit_class_assign_from_vars(param, alloc_var, [param_var]):
            return
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=param_var),
                rhs=MirOperand(kind="var", value=alloc_var),
            )
        )

    def _class_param_name(self, param: HirParam) -> str | None:
        typ = self._param_declared_type(param)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return typ.name
        return None

    def _param_declared_type(self, param: HirParam):
        return param.type_annotation or getattr(param, "resolved_type", None)
