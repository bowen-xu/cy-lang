"""MIR lowering for modules, functions, methods, and nested functions."""

from __future__ import annotations

from cyc.grounding.grounding_space import grounding_for_module
from cyc.hir.class_layout import ordered_class_field_names
from cyc.hir.nodes import (
    HirAssign,
    HirClass,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirModule,
    HirNameRef,
    HirParam,
    HirProtocol,
    HirRefType,
    HirTry,
    HirTupleLiteral,
    HirUnresolvedType,
    HirUrefType,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.protocol_defaults import protocol_default_function
from cyc.mir.exception_abi import (
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_STATE_FIELDS,
    ExceptionStateSlots,
    HiddenExceptionStateParam,
    append_hidden_exception_params,
    exception_state_slots,
    exception_state_value_type,
    function_uses_exception_abi,
    hidden_exception_param_vars,
    method_uses_exception_abi,
    patch_exception_abi_calls,
)
from cyc.mir.ir import MirFunction, MirInstr, MirModule, MirOperand, MirVar, Opcode


MODULE_INIT_FUNCTION_NAME = "__cy_module_init"
MODULE_FINI_FUNCTION_NAME = "__cy_module_fini"


class FunctionLoweringMixin:
    """Lower function-shaped HIR declarations into MIR functions."""

    def _build_class_fields(self, hir_module: HirModule):
        """Pre-scan classes to build field index maps."""
        self._classes = {
            decl.name: decl
            for decl in hir_module.declarations
            if isinstance(decl, HirClass)
            and not self._is_generic_class_template(decl)
        }
        self._protocols = {
            decl.name: decl
            for decl in hir_module.declarations
            if isinstance(decl, HirProtocol)
        }
        for decl in hir_module.declarations:
            if isinstance(decl, HirClass):
                if self._is_generic_class_template(decl):
                    continue
                methods: set[str] = set()
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        member._owner_class_name = decl.name
                        methods.add(member.name)
                        methods.add(f"{decl.name}__{member.name}")
                field_names = ordered_class_field_names(decl, self._classes)
                fields = {name: idx for idx, name in enumerate(field_names)}
                self._class_fields[decl.name] = fields
                self._class_methods[decl.name] = methods

    def lower_module(self, hir_module: HirModule) -> MirModule:
        self._grounding = grounding_for_module(hir_module.name)
        self._build_class_fields(hir_module)
        self._nested_functions = []
        self._lowered_protocol_default_names = set()
        self._module_global_decls = self._collect_module_global_decls(hir_module)
        self._exception_abi_function_names = self._collect_exception_abi_function_names(hir_module)
        mir = MirModule(name=hir_module.name)
        mir.global_vars.extend(self._collect_module_globals(hir_module))
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                if getattr(decl, '_owner_class_name', None) or self._is_class_member_alias(decl):
                    continue
                if self._is_varargs_template(decl):
                    continue
                if self._is_kwargs_template(decl):
                    continue
                if self._is_generic_function_template(decl):
                    continue
                if self._is_union_param_template(decl):
                    continue
                if self._is_duck_param_template(decl):
                    continue
                mir_func = self._lower_function(decl)
                mir.functions.append(mir_func)
            elif isinstance(decl, HirClass):
                if self._is_generic_class_template(decl):
                    continue
                self._lower_class(decl, mir)
            elif isinstance(decl, HirProtocol):
                self._lower_protocol_defaults(decl, mir)
        if self._needs_module_lifecycle_functions():
            mir.functions.append(self._lower_module_init_function())
            mir.functions.append(self._lower_module_fini_function())
        mir.functions.extend(self._nested_functions)
        self._patch_exception_abi_calls(mir)
        return mir

    def _lower_protocol_defaults(self, protocol: HirProtocol, mir: MirModule) -> None:
        for method in getattr(protocol, "_all_methods", protocol.methods):
            default_func = protocol_default_function(protocol, method)
            if default_func is not None:
                if default_func.name in self._lowered_protocol_default_names:
                    continue
                self._lowered_protocol_default_names.add(default_func.name)
                mir.functions.append(self._lower_function(default_func))

    def _collect_exception_abi_function_names(self, hir_module: HirModule) -> set[str]:
        names: set[str] = set()
        for decl in hir_module.declarations:
            if not isinstance(decl, HirFunction):
                if isinstance(decl, HirClass):
                    if self._is_generic_class_template(decl):
                        continue
                    for member in decl.members:
                        if not isinstance(member, HirFunction):
                            continue
                        if self._is_generic_function_template(member):
                            continue
                        if self._is_kwargs_template(member):
                            continue
                        if self._is_union_param_template(member):
                            continue
                        if self._is_duck_param_template(member):
                            continue
                        if method_uses_exception_abi(member):
                            names.add(f"{decl.name}__{member.name}")
                elif isinstance(decl, HirProtocol):
                    for method in getattr(decl, "_all_methods", decl.methods):
                        default_func = protocol_default_function(decl, method)
                        if default_func is not None and function_uses_exception_abi(default_func):
                            names.add(default_func.name)
                continue
            if not function_uses_exception_abi(decl):
                continue
            if getattr(decl, '_owner_class_name', None) or self._is_class_member_alias(decl):
                continue
            if self._is_varargs_template(decl):
                continue
            if self._is_kwargs_template(decl):
                continue
            if self._is_generic_function_template(decl):
                continue
            if self._is_union_param_template(decl):
                continue
            if self._is_duck_param_template(decl):
                continue
            names.add(decl.name)
        return names

    def _is_varargs_template(self, func: HirFunction) -> bool:
        """Static *args calls are lowered through generated fixed-arity instances."""
        return any(param.is_args for param in func.params)

    def _is_kwargs_template(self, func: HirFunction) -> bool:
        """Static **kwargs calls are lowered through generated fixed-key instances."""
        return any(param.is_kwargs for param in func.params)

    def _is_generic_function_template(self, func: HirFunction) -> bool:
        """Generic function templates are lowered through monomorphized instances."""
        return bool(func.generic_params) and not getattr(func, "_monomorphized", False)

    def _is_union_param_template(self, func: HirFunction) -> bool:
        """Static union-constraint calls are lowered through concrete instances."""
        return (
            getattr(func, "_union_param_template", False)
            and not getattr(func, "_union_param_instance", False)
        )

    def _is_duck_param_template(self, func: HirFunction) -> bool:
        """Unannotated-parameter calls are lowered through concrete instances."""
        return (
            getattr(func, "_duck_param_template", False)
            and not getattr(func, "_duck_param_instance", False)
        )

    def _is_generic_class_template(self, cls: HirClass) -> bool:
        return bool(cls.generic_params) and not getattr(cls, "_generic_class_instance", False)

    def _is_class_member_alias(self, func: HirFunction) -> bool:
        for cls in self._classes.values():
            for member in cls.members:
                if isinstance(member, HirFunction) and member is func:
                    return True
        return False

    def _lower_class(self, cls: HirClass, mir: MirModule):
        """Lower class methods as functions with mangled names."""
        for member in cls.members:
            if isinstance(member, HirFunction):
                if self._is_generic_function_template(member):
                    continue
                if self._is_kwargs_template(member):
                    continue
                if self._is_union_param_template(member):
                    continue
                if self._is_duck_param_template(member):
                    continue
                member.name = f"{cls.name}__{member.name}"
                mir_func = self._lower_method(member, cls)
                mir.functions.append(mir_func)

    def _lower_method(self, func: HirFunction, cls: HirClass) -> MirFunction:
        """Lower a method. First param (self) is a struct pointer with no alloca."""
        prev_exc_state = self._exc_state
        prev_origin_module = self._current_function_origin_module
        self._current_function_origin_module = getattr(func, "_origin_module_name", None)
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        mf = MirFunction(name=func.name, return_type=func.return_type)
        mf.is_method = True
        mf.binds_receiver = self._method_binds_receiver(func)
        mf.uses_exception_abi = method_uses_exception_abi(func)
        self._current_func = mf

        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry

        if mf.binds_receiver:
            self._append_method_self_param(func, cls.name)
            user_params = func.params[1:]
        else:
            user_params = func.params
        pending_params = self._append_user_param_vars(user_params)
        self._setup_function_exception_state(mf)
        self._materialize_param_slots(pending_params)
        self._preallocate_implicit_destructure_locals(func)

        for stmt in func.body:
            if self._current_block.terminator is not None:
                break
            self._lower_stmt(stmt)

        if self._current_block.terminator is None:
            self._emit_function_exit_cleanups()

        self._terminate_open_function_block()

        self._exc_state = prev_exc_state
        self._current_function_origin_module = prev_origin_module
        return mf

    def _lower_function(self, func: HirFunction) -> MirFunction:
        prev_grounding = self._grounding
        prev_exc_state = self._exc_state
        prev_origin_module = self._current_function_origin_module
        self._current_function_origin_module = getattr(func, "_origin_module_name", None)
        if func.name.startswith('print__va_'):
            self._grounding = grounding_for_module(func.name)
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        mf = MirFunction(name=func.name, return_type=func.return_type)
        mf.uses_exception_abi = function_uses_exception_abi(func)
        self._current_func = mf

        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry
        self._append_capture_params(func)

        pending_params = self._append_user_param_vars(func.params)
        self._setup_function_exception_state(mf)
        self._materialize_param_slots(pending_params)
        if func.name == "main":
            self._emit_module_lifecycle_call(MODULE_INIT_FUNCTION_NAME)
        self._preallocate_implicit_destructure_locals(func)

        for stmt in func.body:
            if self._current_block.terminator is not None:
                break
            self._lower_stmt(stmt)

        if self._current_block.terminator is None:
            self._emit_function_exit_cleanups()

        self._terminate_open_function_block()
        self._grounding = prev_grounding
        self._exc_state = prev_exc_state
        self._current_function_origin_module = prev_origin_module
        return mf

    def _setup_function_exception_state(self, mf: MirFunction) -> None:
        if mf.uses_exception_abi:
            hidden = hidden_exception_param_vars()
            append_hidden_exception_params(mf.params, hidden)
            self._bind_exception_state_param_slots(hidden)
            return

        self._exc_state = self._alloc_exception_state("entry_exc_state")

    def _bind_exception_state_param_slots(self, hidden: HiddenExceptionStateParam) -> None:
        self._bind_exception_state_field_slots(hidden.param, hidden.slots)
        self._exc_state = hidden.slots

    def _alloc_exception_state(self, name: str) -> ExceptionStateSlots:
        state_var = MirVar(name=f"%{name}", type=exception_state_value_type())
        self._current_func.locals.append(state_var)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=state_var))
        slots = exception_state_slots(name, abi_arg=state_var)
        self._bind_exception_state_field_slots(state_var, slots)
        self._store_inactive_exception_state(
            slots,
            flag_name=f"{name}_off",
            type_name=f"{name}_type_none",
            message_name=f"{name}_message_empty",
        )
        return slots

    def _store_null_payload(self, payload_slot: MirVar) -> None:
        null_payload = self._current_func.new_var("exc_payload_null")
        null_payload.type = HirUrefType()
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ZERO, dest=null_payload))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=null_payload),
            rhs=MirOperand(kind="var", value=payload_slot),
        ))

    def _bind_exception_state_field_slots(self, state_addr: MirVar, slots: ExceptionStateSlots) -> None:
        slot_by_name = slots.as_meta()
        for field in EXCEPTION_STATE_FIELDS:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP,
                dest=slot_by_name[field.name],
                lhs=MirOperand(kind="var", value=state_addr),
                rhs=MirOperand(kind="const", value=field.index),
            ))
        for field in EXCEPTION_OBJECT_FIELDS:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP,
                dest=slot_by_name[field.name],
                lhs=MirOperand(kind="var", value=slots.object),
                rhs=MirOperand(kind="const", value=field.index),
            ))

    def _patch_exception_abi_calls(self, mir: MirModule) -> None:
        patch_exception_abi_calls(mir.functions)

    def _lower_nested_function(self, func: HirFunction):
        """Lower a nested function with captured variables."""
        saved_block = self._current_block
        saved_var_map = self._var_map.copy()
        saved_func = self._current_func
        saved_origin_module = self._current_function_origin_module
        saved_by_ref_capture_names = set(getattr(self, "_by_ref_capture_names", set()))
        original_name = func.name

        lowered_name = self._nested_function_names.get(id(func))
        if lowered_name is None:
            owner_name = saved_func.name if saved_func is not None else "module"
            lowered_name = f"{owner_name}__local_{original_name}_{self._nested_function_counter}"
            self._nested_function_counter += 1
            self._nested_function_names[id(func)] = lowered_name

        func.name = lowered_name
        mir_func = self._lower_function(func)
        func.name = original_name
        self._nested_functions.append(mir_func)

        self._current_block = saved_block
        self._var_map = saved_var_map
        self._current_func = saved_func
        self._current_function_origin_module = saved_origin_module
        self._by_ref_capture_names = saved_by_ref_capture_names

    def _emit_function_exit_cleanups(self) -> None:
        self._emit_pending_destructors()
        if self._current_func is not None and self._current_func.name == "main":
            self._emit_module_lifecycle_call(MODULE_FINI_FUNCTION_NAME)

    def _needs_module_lifecycle_functions(self) -> bool:
        return bool(getattr(self, "_module_global_decls", []))

    def _emit_module_lifecycle_call(self, name: str) -> None:
        if not self._needs_module_lifecycle_functions():
            return
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            lhs=MirOperand(kind="const", value=name),
            rhs=MirOperand(kind="const", value=[]),
        ))

    def _lower_module_init_function(self) -> MirFunction:
        mf = self._begin_internal_module_function(MODULE_INIT_FUNCTION_NAME)
        self._emit_module_global_initializers()
        self._terminate_open_function_block()
        self._end_internal_module_function()
        return mf

    def _lower_module_fini_function(self) -> MirFunction:
        mf = self._begin_internal_module_function(MODULE_FINI_FUNCTION_NAME)
        self._emit_module_global_finalizers()
        self._terminate_open_function_block()
        self._end_internal_module_function()
        return mf

    def _begin_internal_module_function(self, name: str) -> MirFunction:
        self._saved_internal_module_state = (
            self._current_func,
            self._current_block,
            self._var_map,
            self._cleanup_vars,
            self._by_ref_capture_names,
            self._exc_state,
            self._current_function_origin_module,
        )
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        self._current_function_origin_module = None
        mf = MirFunction(name=name, return_type=None, uses_exception_abi=False)
        self._current_func = mf
        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry
        self._setup_function_exception_state(mf)
        return mf

    def _end_internal_module_function(self) -> None:
        (
            self._current_func,
            self._current_block,
            self._var_map,
            self._cleanup_vars,
            self._by_ref_capture_names,
            self._exc_state,
            self._current_function_origin_module,
        ) = self._saved_internal_module_state
        self._saved_internal_module_state = None

    def _terminate_open_function_block(self) -> None:
        if self._current_block is None or self._current_block.terminator is not None:
            return
        if (
            self._current_func is None
            or self._current_func.return_type is None
            or self._is_none_type(self._current_func.return_type)
        ):
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
            return
        default_value = self._zero_value(self._current_func, self._current_func.return_type)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=default_value),
        )

    def _append_capture_params(self, func: HirFunction) -> None:
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        for captured in getattr(func, "captured_vars", []):
            if any(param.name == captured.name for param in func.params):
                continue
            captured_type = captured.type_annotation or captured.resolved_type
            if id(captured) in by_ref_ids:
                captured_type = HirRefType(inner=captured_type)
            param = HirParam(name=captured.name, type_annotation=captured_type)
            if id(captured) in by_ref_ids:
                param._captured_by_ref = True
            else:
                param._captured_by_value = True
            func.params.append(param)

    def _preallocate_implicit_destructure_locals(self, func: HirFunction) -> None:
        for stmt in self._walk_statements(func.body):
            if not isinstance(stmt, HirAssign) or not isinstance(stmt.target, HirTupleLiteral):
                continue
            for target in stmt.target.elements:
                if not isinstance(target, HirNameRef) or target.name in self._var_map:
                    continue
                resolved = getattr(target, "resolved_def", None)
                if not isinstance(resolved, HirVarDecl) or not getattr(resolved, "_implicit_from_assignment", False):
                    continue
                typ = resolved.resolved_type or resolved.type_annotation
                if typ is None:
                    continue
                alloc_var = MirVar(name=f"%{target.name}_addr", type=typ)
                self._current_func.locals.append(alloc_var)
                self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var))
                self._var_map[target.name] = alloc_var

    def _walk_statements(self, body):
        for stmt in body:
            yield stmt
            if isinstance(stmt, HirIf):
                yield from self._walk_statements(stmt.then_body)
                for _, elif_body in stmt.elif_clauses:
                    yield from self._walk_statements(elif_body)
                if stmt.else_body:
                    yield from self._walk_statements(stmt.else_body)
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    yield from self._walk_statements(case.body)
            elif isinstance(stmt, HirWhile):
                yield from self._walk_statements(stmt.body)
            elif isinstance(stmt, HirFor):
                yield from self._walk_statements(stmt.body)
            elif isinstance(stmt, HirTry):
                yield from self._walk_statements(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from self._walk_statements(except_body)
                yield from self._walk_statements(stmt.finally_body)

    def _lowered_function_name(self, func: HirFunction) -> str:
        if getattr(func, "_local_function", False):
            return self._nested_function_names.get(id(func), func.name)
        return func.name
