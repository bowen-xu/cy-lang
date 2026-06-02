"""MIR lowering for modules, functions, methods, and nested functions."""

from __future__ import annotations

from cyc.grounding.grounding_space import grounding_for_module
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirClass,
    HirFunction,
    HirModule,
    HirNameRef,
    HirParam,
    HirUnresolvedType,
)
from cyc.mir.exception_abi import (
    ExceptionStateSlots,
    function_uses_exception_abi,
    hidden_exception_param_vars,
    method_uses_exception_abi,
    patch_exception_abi_calls,
)
from cyc.mir.ir import MirFunction, MirInstr, MirModule, MirOperand, MirVar, Opcode


class FunctionLoweringMixin:
    """Lower function-shaped HIR declarations into MIR functions."""

    def _build_class_fields(self, hir_module: HirModule):
        """Pre-scan classes to build field index maps."""
        self._classes = {
            decl.name: decl
            for decl in hir_module.declarations
            if isinstance(decl, HirClass)
        }
        for decl in hir_module.declarations:
            if isinstance(decl, HirClass):
                fields: dict[str, int] = {}
                methods: set[str] = set()
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        member._owner_class_name = decl.name
                        methods.add(member.name)
                        methods.add(f"{decl.name}__{member.name}")
                    if isinstance(member, HirFunction) and (member.name == '__init__' or member.name.endswith('____init__')):
                        idx = 0
                        for stmt in member.body:
                            if isinstance(stmt, HirAssign):
                                target = stmt.target
                                if isinstance(target, HirAttr) and isinstance(target.obj, HirNameRef) and target.obj.name == 'self':
                                    fields[target.name] = idx
                                    idx += 1
                self._class_fields[decl.name] = fields
                self._class_methods[decl.name] = methods

    def lower_module(self, hir_module: HirModule) -> MirModule:
        self._grounding = grounding_for_module(hir_module.name)
        self._build_class_fields(hir_module)
        self._nested_functions = []
        self._exception_abi_function_names = self._collect_exception_abi_function_names(hir_module)
        mir = MirModule(name=hir_module.name)
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                if getattr(decl, '_owner_class_name', None) or self._is_class_member_alias(decl):
                    continue
                if self._is_varargs_template(decl):
                    continue
                mir_func = self._lower_function(decl)
                mir.functions.append(mir_func)
            elif isinstance(decl, HirClass):
                self._lower_class(decl, mir)
        mir.functions.extend(self._nested_functions)
        self._patch_exception_abi_calls(mir)
        return mir

    def _collect_exception_abi_function_names(self, hir_module: HirModule) -> set[str]:
        names: set[str] = set()
        for decl in hir_module.declarations:
            if not isinstance(decl, HirFunction):
                if isinstance(decl, HirClass):
                    for member in decl.members:
                        if not isinstance(member, HirFunction):
                            continue
                        if method_uses_exception_abi(member):
                            names.add(f"{decl.name}__{member.name}")
                continue
            if not function_uses_exception_abi(decl):
                continue
            if getattr(decl, '_owner_class_name', None) or self._is_class_member_alias(decl):
                continue
            if self._is_varargs_template(decl):
                continue
            names.add(decl.name)
        return names

    def _is_varargs_template(self, func: HirFunction) -> bool:
        """Static *args calls are lowered through generated fixed-arity instances."""
        return any(param.is_args for param in func.params)

    def _is_class_member_alias(self, func: HirFunction) -> bool:
        if not func.params or func.params[0].name != 'self':
            return False
        source = func.source_name or func.name
        for cls in self._classes.values():
            for member in cls.members:
                if isinstance(member, HirFunction) and (member is func or (member.source_name or member.name) == source):
                    return True
        return False

    def _lower_class(self, cls: HirClass, mir: MirModule):
        """Lower class methods as functions with mangled names."""
        for member in cls.members:
            if isinstance(member, HirFunction):
                member.name = f"{cls.name}__{member.name}"
                mir_func = self._lower_method(member, cls)
                mir.functions.append(mir_func)

    def _lower_method(self, func: HirFunction, cls: HirClass) -> MirFunction:
        """Lower a method. First param (self) is a struct pointer with no alloca."""
        prev_exc_state = self._exc_state
        self._var_map = {}
        self._cleanup_vars = []
        mf = MirFunction(name=func.name, return_type=func.return_type)
        mf.uses_exception_abi = method_uses_exception_abi(func)
        self._current_func = mf

        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry

        if func.params:
            self_param = func.params[0]
            self_var = MirVar(name=f"%{self_param.name}", type=self_param.type_annotation, type_hint=cls.name)
            mf.locals.append(self_var)
            mf.params.append(self_var)
            self._var_map[self_param.name] = self_var

        for param in func.params[1:]:
            is_struct = self._is_struct_type(param.type_annotation)
            if is_struct:
                cls_name = param.type_annotation.name if isinstance(param.type_annotation, HirUnresolvedType) else None
                param_var = MirVar(name=f"%{param.name}", type=param.type_annotation, type_hint=cls_name)
                mf.locals.append(param_var)
                mf.params.append(param_var)
                self._var_map[param.name] = param_var
            else:
                alloc_var = MirVar(name=f"%{param.name}_addr", type=param.type_annotation)
                mf.locals.append(alloc_var)
                entry.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var))
                param_var = MirVar(name=f"%{param.name}", type=param.type_annotation)
                mf.locals.append(param_var)
                mf.params.append(param_var)
                entry.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=param_var),
                    rhs=MirOperand(kind='var', value=alloc_var),
                ))
                self._var_map[param.name] = alloc_var

        self._setup_function_exception_state(mf)

        for stmt in func.body:
            if self._current_block.terminator is not None:
                break
            self._lower_stmt(stmt)

        self._emit_pending_destructors()

        if self._current_block and self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)

        self._exc_state = prev_exc_state
        return mf

    def _lower_function(self, func: HirFunction) -> MirFunction:
        prev_grounding = self._grounding
        prev_exc_state = self._exc_state
        if func.name.startswith('print__va_'):
            self._grounding = grounding_for_module(func.name)
        self._var_map = {}
        self._cleanup_vars = []
        mf = MirFunction(name=func.name, return_type=func.return_type)
        mf.uses_exception_abi = function_uses_exception_abi(func)
        self._current_func = mf

        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry

        for param in func.params:
            is_struct = self._is_struct_type(param.type_annotation)
            if is_struct:
                cls_name = param.type_annotation.name if isinstance(param.type_annotation, HirUnresolvedType) else None
                param_var = MirVar(name=f"%{param.name}", type=param.type_annotation, type_hint=cls_name)
                mf.locals.append(param_var)
                mf.params.append(param_var)
                self._var_map[param.name] = param_var
                continue
            alloc_var = MirVar(name=f"%{param.name}_addr", type=param.type_annotation)
            mf.locals.append(alloc_var)
            entry.instructions.append(MirInstr(
                opcode=Opcode.ALLOCA, dest=alloc_var
            ))
            param_var = MirVar(name=f"%{param.name}", type=param.type_annotation)
            mf.locals.append(param_var)
            mf.params.append(param_var)
            entry.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=param_var),
                rhs=MirOperand(kind='var', value=alloc_var),
            ))
            self._var_map[param.name] = alloc_var

        self._setup_function_exception_state(mf)

        for stmt in func.body:
            if self._current_block.terminator is not None:
                break
            self._lower_stmt(stmt)

        self._emit_pending_destructors()

        if self._current_block and self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
        self._grounding = prev_grounding
        self._exc_state = prev_exc_state
        return mf

    def _setup_function_exception_state(self, mf: MirFunction) -> None:
        if mf.uses_exception_abi:
            state = hidden_exception_param_vars()
            mf.params.append(state.flag)
            mf.params.append(state.type_id)
            self._exc_state = state
            return

        exc_flag = self._alloc_int64("entry_exc_flag")
        exc_type = self._alloc_int64("entry_exc_type")
        self._store_int64(exc_flag, 0, "entry_exc_off")
        self._store_int64(exc_type, 0, "entry_exc_type_none")
        self._exc_state = ExceptionStateSlots(flag=exc_flag, type_id=exc_type)

    def _patch_exception_abi_calls(self, mir: MirModule) -> None:
        patch_exception_abi_calls(mir.functions)

    def _lower_nested_function(self, func: HirFunction):
        """Lower a nested function with captured variables."""
        saved_block = self._current_block
        saved_var_map = self._var_map.copy()
        saved_func = self._current_func

        for captured in func.captured_vars:
            param = HirParam(name=captured.name, type_annotation=captured.type_annotation)
            func.params.append(param)

        mir_func = self._lower_function(func)
        self._nested_functions.append(mir_func)

        self._current_block = saved_block
        self._var_map = saved_var_map
        self._current_func = saved_func
