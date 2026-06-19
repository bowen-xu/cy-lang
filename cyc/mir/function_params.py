"""MIR helpers for function and method parameter entry handling."""

from __future__ import annotations

from cyc.hir.nodes import HirCrefType, HirFuncType, HirFunction, HirParam, HirRefType, HirTupleType, HirUnresolvedType, HirVariantType
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class FunctionParamLoweringMixin:
    """Register ABI params, then materialize local parameter slots."""

    def _append_method_self_param(self, func: HirFunction, cls_name: str) -> None:
        if not func.params:
            return
        self_param = func.params[0]
        self_var = MirVar(name=f"%{self_param.name}", type=self_param.type_annotation, type_hint=cls_name)
        self._current_func.locals.append(self_var)
        self._current_func.params.append(self_var)
        self._var_map[self_param.name] = self_var

    def _append_user_param_vars(self, params: list[HirParam]) -> list[tuple[HirParam, MirVar, str | None]]:
        pending: list[tuple[HirParam, MirVar, str | None]] = []
        for param in params:
            if getattr(param, "_captured_by_ref", False):
                param_var = MirVar(name=f"%{param.name}", type=param.type_annotation)
                self._current_func.locals.append(param_var)
                self._current_func.params.append(param_var)
                self._var_map[param.name] = param_var
                self._by_ref_capture_names.add(param.name)
                continue

            cls_name = self._class_param_name(param)
            param_var = MirVar(name=f"%{param.name}", type=param.type_annotation, type_hint=cls_name)
            if (
                isinstance(param.type_annotation, HirFuncType)
                and getattr(self._current_func, "exception_lowering_mode", None).name == "ZERO_COST"
            ):
                param_var.callable_abi = "clean"
            if (
                isinstance(param.type_annotation, (HirRefType, HirCrefType))
                and isinstance(self._canonical_type(param.type_annotation.inner), HirFuncType)
                and getattr(self._current_func, "exception_lowering_mode", None).name == "ZERO_COST"
            ):
                param_var.ref_inner_callable_abi = "clean"
            if (
                isinstance(param.type_annotation, (HirRefType, HirCrefType))
                and getattr(self._current_func, "exception_lowering_mode", None).name == "ZERO_COST"
            ):
                self._mark_ref_inner_clean_callable_storage_abi(param_var, param.type_annotation)
            if getattr(self._current_func, "exception_lowering_mode", None).name == "ZERO_COST":
                self._mark_clean_callable_storage_abi(param_var, param.type_annotation)
            self._current_func.locals.append(param_var)
            self._current_func.params.append(param_var)
            pending.append((param, param_var, cls_name))
        return pending

    def _materialize_param_slots(self, pending: list[tuple[HirParam, MirVar, str | None]]) -> None:
        for param, param_var, cls_name in pending:
            if cls_name is not None:
                self._materialize_class_param(param, param_var, cls_name)
            else:
                self._materialize_plain_param(param, param_var)

    def _materialize_plain_param(self, param: HirParam, param_var: MirVar) -> None:
        alloc_var = MirVar(name=f"%{param.name}_addr", type=param.type_annotation)
        self._copy_callable_storage_abi(alloc_var, param_var)
        force_legacy_callable_storage = (
            isinstance(param.type_annotation, HirFuncType)
            and self._callable_param_has_later_legacy_redefinition(
                param,
                getattr(self, "_current_hir_func", None),
            )
        )
        if force_legacy_callable_storage:
            alloc_var.callable_abi = None
        self._current_func.locals.append(alloc_var)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var))
        borrowed_capture = bool(getattr(param, "_captured_by_value", False))
        if isinstance(param.type_annotation, HirFuncType):
            param_var._callable_env_owned = True
        elif isinstance(param.type_annotation, HirTupleType):
            param_var._tuple_env_owned = True
        elif isinstance(param.type_annotation, HirVariantType):
            param_var._variant_owned = True
        stored_value = param_var
        if force_legacy_callable_storage:
            stored_value = self._current_func.new_var("callable_legacy_adapter")
            stored_value.type = param.type_annotation
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL,
                dest=stored_value,
                lhs=MirOperand(kind="const", value="_clean_callable_to_legacy_callable"),
                rhs=MirOperand(kind="const", value=[param_var]),
            ))
            stored_value._callable_env_owned = True
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=stored_value),
            rhs=MirOperand(kind="var", value=alloc_var),
        ))
        self._var_map[param.name] = alloc_var
        if borrowed_capture:
            return
        if isinstance(param.type_annotation, HirFuncType):
            self._register_owned_callable(param.name, param.type_annotation)
        self._register_owned_container(param.name, param.type_annotation)
        self._register_owned_tuple(param.name, param.type_annotation)
        self._register_owned_variant(param.name, param.type_annotation)

    def _materialize_class_param(self, param: HirParam, param_var: MirVar, cls_name: str) -> None:
        alloc_var = MirVar(name=f"%{param.name}_addr", type=param.type_annotation, type_hint=cls_name)
        self._current_func.locals.append(alloc_var)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var))
        self._var_map[param.name] = alloc_var
        self._cleanup_vars.append(("class", param.name, cls_name))
        if self._emit_class_assign_from_vars(param, alloc_var, [param_var]):
            return
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=param_var),
            rhs=MirOperand(kind="var", value=alloc_var),
        ))

    def _class_param_name(self, param: HirParam) -> str | None:
        typ = param.type_annotation
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return typ.name
        return None
