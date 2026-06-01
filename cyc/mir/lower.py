"""HIR → MIR lowering.

Transforms fully-resolved HIR into MIR (CFG + three-address code).
For the minimal subset, handles:
- Function definitions (entry/exit blocks)
- Integer/float literals
- Binary operations
- Return statements
- Variable declarations
"""

from cyc.hir.nodes import *
from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module
from cyc.mir.ir import (
    MirModule, MirFunction, MirBasicBlock, MirInstr, MirVar, MirOperand, Opcode,
)
from cyc.mir.type_helpers import MirTypeHelperMixin


CONTAINER_FREE_FUNCTIONS = {
    "list": "cy_list_free",
    "dict": "cy_dict_free",
    "set": "cy_set_free",
}


class MirLowerer(MirTypeHelperMixin):
    """Lower HIR to MIR."""
    
    def __init__(self):
        self._current_func: MirFunction | None = None
        self._current_block: MirBasicBlock | None = None
        self._var_map: dict[str, MirVar] = {}  # HIR var name → MIR var
        self._class_fields: dict[str, dict[str, int]] = {}  # class → {field: idx}
        self._class_methods: dict[str, set[str]] = {}  # class → mangled method names
        self._classes: dict[str, HirClass] = {}
        self._loop_stack: list[dict] = []  # {merge_label, continue_label}
        self._for_depth = 0
        self._nested_functions: list[MirFunction] = []  # collected nested MIR functions
        self._cleanup_vars: list[tuple[str, str, str | None]] = []  # (kind, var_name, metadata)
        self._scope_stack: list[int] = []  # lengths of _cleanup_vars at scope entry
        self._exc_flag: MirVar | None = None  # current exception flag variable
        self._grounding: GroundingSpace = grounding_for_module(None)
    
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
        # Add nested functions
        mir.functions.extend(self._nested_functions)
        return mir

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
        """Lower a method. First param (self) is a struct pointer — no alloca needed."""
        self._var_map = {}
        self._cleanup_vars = []
        mf = MirFunction(name=func.name, return_type=func.return_type)
        self._current_func = mf
        
        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry
        
        # self param: use directly as pointer (no alloca)
        if func.params:
            self_param = func.params[0]
            self_var = MirVar(name=f"%{self_param.name}", type=self_param.type_annotation, type_hint=cls.name)
            mf.locals.append(self_var)
            mf.params.append(self_var)
            self._var_map[self_param.name] = self_var
        
        # Other params: check if they have struct types
        for param in func.params[1:]:
            # Check if param type is a class (struct)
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
        
        # Lower body
        for stmt in func.body:
            self._lower_stmt(stmt)
        
        self._emit_pending_destructors()
        
        if self._current_block and self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
        
        return mf
    
    def _lower_function(self, func: HirFunction) -> MirFunction:
        prev_grounding = self._grounding
        if func.name.startswith('print__va_'):
            self._grounding = grounding_for_module(func.name)
        self._var_map = {}
        self._cleanup_vars = []
        mf = MirFunction(name=func.name, return_type=func.return_type)
        self._current_func = mf
        
        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry
        
        # Parameters → store to allocas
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
        
        # Lower body
        for stmt in func.body:
            self._lower_stmt(stmt)
        
        self._emit_pending_destructors()
        
        if self._current_block and self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
        self._grounding = prev_grounding
        return mf

    def _emit_pending_destructors(self):
        """Emit scoped cleanup calls for constructed class values and owned containers."""
        if not self._current_func or not self._current_block:
            return
        self._emit_cleanup_range(0, len(self._cleanup_vars))
        self._cleanup_vars.clear()

    def _enter_scope(self):
        """Mark the current cleanup stack length before entering a new scope."""
        self._scope_stack.append(len(self._cleanup_vars))

    def _leave_scope(self):
        """Emit cleanup calls for values created in the current scope, then pop."""
        if not self._scope_stack or not self._current_block:
            return
        saved_len = self._scope_stack.pop()
        current_len = len(self._cleanup_vars)
        if current_len <= saved_len:
            return
        self._emit_cleanup_range(saved_len, current_len)
        del self._cleanup_vars[saved_len:current_len]

    def _emit_cleanup_range(self, start: int, end: int):
        for idx in range(end - 1, start - 1, -1):
            kind, var_name, metadata = self._cleanup_vars[idx]
            if kind == "class":
                self._emit_class_destructor(var_name, metadata)
            elif kind in CONTAINER_FREE_FUNCTIONS:
                self._emit_container_free(var_name, kind)

    def _emit_class_destructor(self, var_name: str, cls_name: str | None):
        if cls_name is None:
            return
        mangled_dtor = f"{cls_name}____del__"
        if mangled_dtor not in self._class_methods.get(cls_name, set()):
            return
        alloc = self._alloc_for_name(var_name)
        if not alloc:
            return
        dtor_call = self._current_func.new_var("dtor")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL, dest=dtor_call,
            lhs=MirOperand(kind='const', value=mangled_dtor),
            rhs=MirOperand(kind='const', value=[alloc]),
        ))

    def _emit_container_free(self, var_name: str, kind: str):
        alloc = self._alloc_for_name(var_name)
        if not alloc:
            return
        value_var = self._current_func.new_var(f"{kind}_cleanup")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value_var,
            lhs=MirOperand(kind='var', value=alloc),
        ))
        free_call = self._current_func.new_var(f"{kind}_free")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            dest=free_call,
            lhs=MirOperand(kind='const', value=CONTAINER_FREE_FUNCTIONS[kind]),
            rhs=MirOperand(kind='const', value=[value_var]),
        ))

    def _alloc_for_name(self, name: str) -> MirVar | None:
        alloc = self._var_map.get(name)
        if alloc is not None:
            return alloc
        if self._current_func is None:
            return None
        for local in self._current_func.locals:
            if local.name == name:
                return local
        return None

    def _lower_stmt(self, stmt: HirStatement):
        if isinstance(stmt, HirVarDecl):
            self._lower_var_decl(stmt)
        elif isinstance(stmt, HirReturn):
            self._lower_return(stmt)
        elif isinstance(stmt, HirExprStmt):
            self._lower_expr(stmt.expr)
        elif isinstance(stmt, HirAssign):
            self._lower_assign(stmt)
        elif isinstance(stmt, HirIf):
            self._lower_if(stmt)
        elif isinstance(stmt, HirWhile):
            self._lower_while(stmt)
        elif isinstance(stmt, HirFor):
            self._lower_for(stmt)
        elif isinstance(stmt, HirTry):
            self._lower_try(stmt)
        elif isinstance(stmt, HirRaise):
            if self._is_stop_iteration_raise(stmt) and self._for_depth > 0:
                self._lower_break()
                return
            self._lower_raise(stmt)
        elif isinstance(stmt, HirDel):
            self._lower_del(stmt)
        elif isinstance(stmt, HirNonlocal):
            pass
        elif isinstance(stmt, HirGlobal):
            pass
        elif isinstance(stmt, HirFunction):
            # Nested function: register for future lowering
            self._lower_nested_function(stmt)
        elif isinstance(stmt, HirBreak):
            self._lower_break()
        elif isinstance(stmt, HirContinue):
            self._lower_continue()
        elif isinstance(stmt, HirPass):
            pass

    def _lower_del(self, stmt: HirDel):
        target_var, _ = self._lower_expr(stmt.target)
        target_type = self._canonical_type(stmt.target.resolved_type)
        if not isinstance(target_type, HirRefType):
            raise TypeError("del target must be ref[T]")
        class_name = self._class_name_from_type(target_type.inner)
        if class_name is None:
            raise TypeError("del currently supports only ref[class]")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.DELETE_OBJECT,
            lhs=MirOperand(kind='var', value=target_var),
            rhs=MirOperand(kind='const', value={"class_name": class_name}),
        ))
        if isinstance(stmt.target, HirNameRef):
            target_slot = self._var_map.get(stmt.target.name)
            if target_slot is not None:
                null_ref = self._current_func.new_var("null_ref")
                null_ref.type = target_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.ADD,
                    dest=null_ref,
                    lhs=MirOperand(kind='const', value=0, type=target_type),
                    rhs=MirOperand(kind='const', value=0, type=target_type),
                ))
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=null_ref),
                    rhs=MirOperand(kind='var', value=target_slot),
                ))
    
    def _lower_var_decl(self, decl: HirVarDecl):
        mf = self._current_func
        if getattr(decl, '_is_redefinition', False):
            if decl.initializer:
                val, _ = self._lower_expr(decl.initializer)
                alloc = self._var_map.get(decl.name)
                if alloc:
                    if hasattr(alloc, 'type_hint') and alloc.type_hint:
                        cls_name = alloc.type_hint
                        mangled = f"{cls_name}____assign__"
                        dtor_call = mf.new_var("assign")
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.CALL, dest=dtor_call,
                            lhs=MirOperand(kind='const', value=mangled),
                            rhs=MirOperand(kind='const', value=[alloc, val]),
                        ))
                    else:
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind='var', value=val),
                            rhs=MirOperand(kind='var', value=alloc),
                        ))
            return
        
        # Check if constructor call
        is_ctor = (decl.initializer and isinstance(decl.initializer, HirCall) and
                   isinstance(decl.initializer.callee, HirNameRef) and
                   decl.initializer.callee.resolved_def is not None and
                   isinstance(decl.initializer.callee.resolved_def, HirClass))
        
        if is_ctor:
            self._lower_ctor_var_decl(decl)
            return
        
        # Pre-detect struct type from operator overloading
        struct_hint = None
        if isinstance(decl.initializer, HirBinOp):
            struct_hint = self._get_binop_struct_hint(decl.initializer)
        
        decl_type = decl.resolved_type or decl.type_annotation
        alloc_var = MirVar(name=f"%{decl.name}_addr", type=decl_type, type_hint=struct_hint)
        mf.locals.append(alloc_var)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA, dest=alloc_var,
        ))
        self._var_map[decl.name] = alloc_var
        
        if decl.initializer:
            if isinstance(decl_type, HirCrefType) and isinstance(decl.initializer, HirNameRef):
                bound = self._var_map.get(decl.initializer.name)
                if bound is not None:
                    val, val_type = bound, decl_type
                else:
                    val, val_type = self._lower_expr(decl.initializer)
            else:
                val, val_type = self._lower_expr(decl.initializer)
            if hasattr(val, 'type_hint') and val.type_hint and not self._is_ref_like_type(decl_type):
                alloc_var.type_hint = val.type_hint
            if alloc_var.type is None:
                alloc_var.type = val_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=alloc_var),
            ))
            self._register_owned_container(decl.name, decl_type)

    def _is_ref_like_type(self, typ) -> bool:
        return isinstance(typ, (HirRefType, HirCrefType, HirUrefType, HirVrefType))

    def _register_owned_container(self, name: str, typ) -> None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirListType):
            self._cleanup_vars.append(("list", name, None))
        elif isinstance(typ, HirDictType):
            self._cleanup_vars.append(("dict", name, None))
        elif isinstance(typ, HirSetType):
            self._cleanup_vars.append(("set", name, None))
    
    def _lower_ctor_var_decl(self, decl: HirVarDecl):
        """Lower a constructor call: p = Point(args)."""
        mf = self._current_func
        call = decl.initializer
        class_name = call.callee.name
        mangled = f"{class_name}____init__"

        # Check for overloads: look up class init methods before emitting the call.
        target = call.callee.resolved_def
        if isinstance(target, HirClass):
            for member in target.members:
                if not isinstance(member, HirFunction):
                    continue
                is_init = member.name == '__init__' or member.name == mangled or member.name.endswith('____init__')
                if is_init and len(member.params) - 1 == len(call.args):
                    mangled = member.name if member.name.startswith(f"{class_name}__") else f"{class_name}__{member.name}"
                    break
                if hasattr(member, '_overloads'):
                    for ol in member._overloads:
                        if len(ol.params) - 1 == len(call.args):
                            mangled = ol.name if ol.name.startswith(f"{class_name}__") else f"{class_name}__{ol.name}"
                            break

        self._cleanup_vars.append(("class", decl.name, class_name))

        alloc_var = MirVar(name=f"%{decl.name}_addr", type_hint=class_name)
        mf.locals.append(alloc_var)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA, dest=alloc_var,
        ))
        self._var_map[decl.name] = alloc_var
        
        args = [alloc_var]
        for arg in call.args:
            av, _ = self._lower_expr(arg)
            args.append(av)
        
        v = mf.new_var("call")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL, dest=v,
            lhs=MirOperand(kind='const', value=mangled),
            rhs=MirOperand(kind='const', value=args),
        ))
    
    def _get_field_idx(self, attr: HirAttr) -> int:
        """Resolve field name to index from class definition."""
        field_name = attr.name
        cls_name = self._class_hint_for_expr(attr.obj)
        if cls_name:
            fields = self._class_fields.get(cls_name, {})
            if field_name in fields:
                return fields[field_name]
            raise AttributeError(f"Class {cls_name} has no field {field_name}")

        matches = [(name, fields[field_name]) for name, fields in self._class_fields.items() if field_name in fields]
        if len(matches) == 1:
            return matches[0][1]
        if len(matches) > 1:
            classes = ', '.join(name for name, _ in matches)
            raise AttributeError(f"Ambiguous field {field_name}; found in {classes}")
        raise AttributeError(f"Unknown field {field_name}")

    def _class_hint_for_expr(self, expr: HirExpression) -> str | None:
        """Best-effort class name for a HIR expression in the current lowering scope."""
        if isinstance(getattr(expr, "resolved_type", None), HirVrefType):
            inner = expr.resolved_type.inner
            if isinstance(inner, HirUnresolvedType):
                return inner.name
        if isinstance(getattr(expr, "resolved_type", None), (HirRefType, HirCrefType)):
            inner = expr.resolved_type.inner
            if isinstance(inner, HirUnresolvedType) and inner.name in self._class_fields:
                return inner.name
        if isinstance(expr, HirNameRef):
            var = self._var_map.get(expr.name)
            if var and getattr(var, 'type_hint', None):
                return var.type_hint
            if expr.resolved_type and isinstance(expr.resolved_type, HirUnresolvedType):
                return expr.resolved_type.name if expr.resolved_type.name in self._class_fields else None
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            target = expr.callee.resolved_def
            if isinstance(target, HirClass):
                return target.name
        return None

    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]:
        """Fill keyword/default arguments for a statically resolved call."""
        kwargs = kwargs or {}
        completed = list(args)
        param_offset = 1 if skip_self and func.params and func.params[0].name == 'self' else 0
        params = func.params[param_offset:]
        captured_count = len(func.captured_vars if hasattr(func, 'captured_vars') else [])
        callable_param_count = len(params) - captured_count

        for param in params[len(completed):callable_param_count]:
            if param.name in kwargs:
                completed.append(kwargs[param.name])
            elif param.default is not None:
                completed.append(param.default)
            elif kwargs:
                # Let the existing verifier/type inference own the diagnostic for
                # missing required arguments. Lowering keeps the original arity.
                break

        return completed

    def _lower_return(self, stmt: HirReturn):
        mf = self._current_func
        if stmt.value:
            val, val_type = self._lower_expr(stmt.value)
            # If returning a struct alloca, load the struct value
            if hasattr(val, 'type_hint') and val.type_hint:
                load_v = mf.new_var("retval")
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LOAD, dest=load_v,
                    lhs=MirOperand(kind='var', value=val),
                ))
                val = load_v
            elif isinstance(stmt.value, HirTupleLiteral):
                load_v = mf.new_var("retval")
                load_v.type = val_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LOAD, dest=load_v,
                    lhs=MirOperand(kind='var', value=val),
                ))
                val = load_v
            self._emit_pending_destructors()
            self._current_block.terminator = MirInstr(
                opcode=Opcode.RET,
                lhs=MirOperand(kind='var', value=val),
            )
        else:
            self._emit_pending_destructors()
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
    
    def _lower_assign(self, stmt: HirAssign):
        val, val_type = self._lower_expr(stmt.value)
        if isinstance(stmt.target, HirTupleLiteral):
            self._lower_tuple_destructure(stmt, val, val_type)
            return
        if isinstance(stmt.target, HirSubscript):
            if isinstance(stmt.target.index, HirSlice):
                if self._lower_slice_assign(stmt.target, val):
                    return
                raise NotImplementedError("slice assignment lowering not implemented for this type")
            target_obj_type = self._canonical_type(stmt.target.obj.resolved_type)
            if isinstance(target_obj_type, HirDictType):
                dict_var, _ = self._lower_expr(stmt.target.obj)
                key_var, _ = self._lower_expr(stmt.target.index)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.DICT_SET,
                    lhs=MirOperand(kind='var', value=dict_var),
                    rhs=MirOperand(kind='const', value={
                        "key_type": target_obj_type.key,
                        "value_type": target_obj_type.value,
                        "key": key_var,
                        "value": val,
                    }),
                ))
                return
            elem_addr = self._lower_subscript_addr(stmt.target)
            if elem_addr is not None:
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=val),
                    rhs=MirOperand(kind='var', value=elem_addr),
                ))
                return
            raise NotImplementedError("subscript assignment lowering not implemented for this type")
        if isinstance(stmt.target, HirAttr):
            # Field assignment: obj.field = expr → GEP + store
            obj_var, _ = self._lower_expr(stmt.target.obj)
            field_idx = self._get_field_idx(stmt.target)
            gep_var = self._current_func.new_var("gep")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP, dest=gep_var,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value=field_idx),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=gep_var),
            ))
            return
        if isinstance(stmt.target, HirCall) and len(stmt.target.args) == 0:
            # Deref assignment: x() = expr
            ref_var, _ = self._lower_expr(stmt.target.callee)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=ref_var),
            ))
            return
        if isinstance(stmt.target, HirNameRef):
            alloc = self._var_map.get(stmt.target.name)
            if alloc:
                # If lhs is ref (pointer), do pointer arithmetic for ref + int
                if isinstance(stmt.value, HirBinOp) and stmt.value.op in ('+', '-') and hasattr(alloc, 'type_hint') and alloc.type_hint == 'ref':
                    self._lower_ref_ptr_arith(stmt, alloc, val)
                    return
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=val),
                    rhs=MirOperand(kind='var', value=alloc),
                ))

    def _lower_tuple_destructure(self, stmt: HirAssign, val: MirVar, val_type):
        if not isinstance(stmt.target, HirTupleLiteral):
            return
        if not isinstance(stmt.value.resolved_type, HirTupleType):
            raise TypeError("Cannot destructure non-tuple value")

        tuple_ptr = val
        # Tuple literals already lower to an alloca pointer; tuple-valued calls/loads
        # produce an aggregate value, so spill them before GEPing elements.
        if not isinstance(stmt.value, HirTupleLiteral):
            tuple_ptr = self._current_func.new_var("tuple_tmp")
            tuple_ptr.type = val_type or stmt.value.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ALLOCA, dest=tuple_ptr,
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=tuple_ptr),
            ))

        for idx, target in enumerate(stmt.target.elements):
            elem_type = stmt.value.resolved_type.elements[idx]
            gep_var = self._current_func.new_var("tup_gep")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP, dest=gep_var,
                lhs=MirOperand(kind='var', value=tuple_ptr),
                rhs=MirOperand(kind='const', value=idx),
            ))
            elem_var = self._current_func.new_var("tup_elem")
            elem_var.type = elem_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD, dest=elem_var,
                lhs=MirOperand(kind='var', value=gep_var),
            ))
            self._store_destructured_value(target, elem_var)

    def _store_destructured_value(self, target: HirExpression, val: MirVar):
        if isinstance(target, HirNameRef):
            alloc = self._var_map.get(target.name)
            if not alloc:
                raise NameError(f"Unknown destructuring target: {target.name}")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=alloc),
            ))
            return
        if isinstance(target, HirAttr):
            obj_var, _ = self._lower_expr(target.obj)
            field_idx = self._get_field_idx(target)
            gep_var = self._current_func.new_var("gep")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP, dest=gep_var,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value=field_idx),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=gep_var),
            ))
            return
        if isinstance(target, HirCall) and len(target.args) == 0:
            ref_var, _ = self._lower_expr(target.callee)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=ref_var),
            ))
            return
        raise NotImplementedError(f"unsupported destructuring target: {type(target).__name__}")
    
    def _lower_ref_ptr_arith(self, stmt, alloc, val):
        """Lower ref pointer arithmetic: r = r + n → GEP."""
        # Emit GEP to advance the pointer
        gep_var = self._current_func.new_var("gep")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.GEP, dest=gep_var,
            lhs=MirOperand(kind='var', value=alloc),
            rhs=MirOperand(kind='const', value=1),  # simplified: advance by 1 element
        ))
        # Store the GEP result back
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=gep_var),
            rhs=MirOperand(kind='var', value=alloc),
        ))
    
    def _ensure_i1(self, val: MirVar) -> MirVar:
        """Ensure a value is i1 by comparing with 0."""
        mf = self._current_func
        cmp_v = mf.new_var("cmp")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE, dest=cmp_v,
            lhs=MirOperand(kind='var', value=val),
            rhs=MirOperand(kind='const', value=0)))
        return cmp_v

    def _lower_if(self, stmt: HirIf):
        mf = self._current_func
        cond_val, _ = self._lower_expr(stmt.cond)
        cond_i1 = self._ensure_i1(cond_val)
        
        merge_block = mf.new_block("merge")
        
        # Create blocks for each branch
        then_block = mf.new_block("then")
        elif_blocks = [(mf.new_block(f"elif{i}"), mf.new_block(f"elif{i}_body"))
                       for i in range(len(stmt.elif_clauses))]
        else_block = mf.new_block("else") if stmt.else_body else None
        
        # First condition: if → then or elif/else/merge
        next_label = elif_blocks[0][0].label if elif_blocks else (else_block.label if else_block else merge_block.label)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind='var', value=cond_i1),
            rhs=MirOperand(kind='const', value=(then_block.label, next_label)),
        )
        
        # Then body
        self._current_block = then_block
        self._enter_scope()
        for s in stmt.then_body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind='const', value=merge_block.label))
        
        # Elif chains
        for i, ((cond_ctx, body_stmts), (cond_block, body_block)) in enumerate(zip(stmt.elif_clauses, elif_blocks)):
            self._current_block = cond_block
            c_val, _ = self._lower_expr(cond_ctx)
            c_i1 = self._ensure_i1(c_val)
            next_elif = elif_blocks[i+1][0].label if i+1 < len(elif_blocks) else (else_block.label if else_block else merge_block.label)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind='var', value=c_i1),
                rhs=MirOperand(kind='const', value=(body_block.label, next_elif)),
            )
            self._current_block = body_block
            self._enter_scope()
            for s in body_stmts:
                self._lower_stmt(s)
            self._leave_scope()
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR, lhs=MirOperand(kind='const', value=merge_block.label))
        
        # Else body
        if else_block:
            self._current_block = else_block
            self._enter_scope()
            for s in stmt.else_body:
                self._lower_stmt(s)
            self._leave_scope()
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR, lhs=MirOperand(kind='const', value=merge_block.label))
        
        # Continue at merge
        self._current_block = merge_block
    
    def _lower_while(self, stmt: HirWhile):
        mf = self._current_func
        cond_block = mf.new_block("while_cond")
        body_block = mf.new_block("while_body")
        merge_block = mf.new_block("while_merge")
        
        self._loop_stack.append({'merge': merge_block.label, 'continue': cond_block.label})
        
        # Jump to condition block
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )
        
        # Condition block
        self._current_block = cond_block
        cond_val, _ = self._lower_expr(stmt.cond)
        cond_i1 = self._ensure_i1(cond_val)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind='var', value=cond_i1),
            rhs=MirOperand(kind='const', value=(body_block.label, merge_block.label)),
        )
        
        # Body block
        self._current_block = body_block
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind='const', value=cond_block.label),
            )
        
        # Continue at merge (while)
        self._current_block = merge_block
        self._loop_stack.pop()
    
    def _lower_for(self, stmt: HirFor):
        """Lower for loop. Uses range intrinsic or iterator protocol."""
        self._for_depth += 1
        try:
            is_range = (isinstance(stmt.iterable, HirCall) and
                        isinstance(stmt.iterable.callee, HirNameRef) and
                        stmt.iterable.callee.name == 'range' and
                        len(stmt.iterable.args) >= 1)
            enumerate_source_type = self._enumerate_source_type(stmt)
            iterable_type = self._canonical_type(stmt.iterable.resolved_type)

            if is_range:
                self._lower_for_range(stmt)
            elif isinstance(enumerate_source_type, HirListType):
                self._lower_for_enumerate_list(stmt, enumerate_source_type)
            elif isinstance(enumerate_source_type, HirArrayType):
                self._lower_for_enumerate_array(stmt, enumerate_source_type)
            elif isinstance(enumerate_source_type, HirTupleType):
                self._lower_for_enumerate_tuple(stmt, enumerate_source_type)
            elif isinstance(enumerate_source_type, HirDictType):
                self._lower_for_enumerate_dict(stmt, enumerate_source_type)
            elif isinstance(enumerate_source_type, HirSetType):
                self._lower_for_enumerate_set(stmt, enumerate_source_type)
            elif isinstance(iterable_type, HirListType):
                self._lower_for_list(stmt, iterable_type)
            elif isinstance(iterable_type, HirDictType):
                self._lower_for_dict(stmt, iterable_type)
            elif isinstance(iterable_type, HirSetType):
                self._lower_for_set(stmt, iterable_type)
            elif isinstance(iterable_type, HirArrayType):
                self._lower_for_array(stmt, iterable_type)
            elif isinstance(iterable_type, HirTupleType):
                self._lower_for_tuple(stmt, iterable_type)
            else:
                self._lower_for_general(stmt)
        finally:
            self._for_depth -= 1

    def _bind_loop_target(self, name: str, typ=None) -> tuple[MirVar | None, MirVar]:
        """Create a stack slot for a for-loop target and remember any shadowed binding."""
        old_binding = self._var_map.get(name)
        if old_binding is None:
            alloc = MirVar(name=f"%{name}_addr", type=typ)
            self._current_func.locals.append(alloc)
        else:
            alloc = self._current_func.new_var(f"{name}_addr")
            alloc.type = typ
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        self._var_map[name] = alloc
        return old_binding, alloc

    def _restore_loop_target(self, name: str, old_binding: MirVar | None):
        if old_binding is None:
            self._var_map.pop(name, None)
        else:
            self._var_map[name] = old_binding

    def _enumerate_source_type(self, stmt: HirFor):
        if not (
            isinstance(stmt.iterable, HirCall)
            and isinstance(stmt.iterable.callee, HirNameRef)
            and stmt.iterable.callee.name == 'enumerate'
            and len(stmt.iterable.args) == 1
            and not stmt.iterable.kwargs
        ):
            return None
        return self._canonical_type(stmt.iterable.args[0].resolved_type)

    def _lower_for_list(self, stmt: HirFor, list_type: HirListType):
        """Lower `for x in list[T]` to an index loop over the list runtime."""
        if len(stmt.targets) != 1:
            raise TypeError("for over list expects one target")
        list_var, _ = self._lower_expr(stmt.iterable)
        self._lower_list_index_loop(
            stmt,
            list_type,
            list_var,
            [(stmt.targets[0], list_type.inner, "value")],
        )

    def _lower_for_enumerate_list(self, stmt: HirFor, list_type: HirListType):
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(list) expects two targets")
        list_var, _ = self._lower_expr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_list_index_loop(
            stmt,
            list_type,
            list_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], list_type.inner, "value"),
            ],
        )

    def _lower_for_dict(self, stmt: HirFor, dict_type: HirDictType):
        """Lower `for key in dict[K, V]` to an index loop over occupied key slots."""
        if len(stmt.targets) != 1:
            raise TypeError("for over dict expects one key target")
        dict_var, _ = self._lower_expr(stmt.iterable)
        self._lower_hash_index_loop(
            stmt=stmt,
            collection_var=dict_var,
            value_type=dict_type.key,
            target_specs=[(stmt.targets[0], dict_type.key, "value")],
            len_opcode=Opcode.DICT_LEN,
            addr_opcode=Opcode.DICT_KEY_ADDR,
            addr_meta_key="key_type",
            value_prefix="dict",
        )

    def _lower_for_enumerate_dict(self, stmt: HirFor, dict_type: HirDictType):
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(dict) expects two targets")
        dict_var, _ = self._lower_expr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_hash_index_loop(
            stmt=stmt,
            collection_var=dict_var,
            value_type=dict_type.key,
            target_specs=[
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], dict_type.key, "value"),
            ],
            len_opcode=Opcode.DICT_LEN,
            addr_opcode=Opcode.DICT_KEY_ADDR,
            addr_meta_key="key_type",
            value_prefix="dict",
        )

    def _lower_for_set(self, stmt: HirFor, set_type: HirSetType):
        """Lower `for item in set[T]` to an index loop over occupied element slots."""
        if len(stmt.targets) != 1:
            raise TypeError("for over set expects one element target")
        set_var, _ = self._lower_expr(stmt.iterable)
        self._lower_hash_index_loop(
            stmt=stmt,
            collection_var=set_var,
            value_type=set_type.inner,
            target_specs=[(stmt.targets[0], set_type.inner, "value")],
            len_opcode=Opcode.SET_LEN,
            addr_opcode=Opcode.SET_ELEM_ADDR,
            addr_meta_key="elem_type",
            value_prefix="set",
        )

    def _lower_for_enumerate_set(self, stmt: HirFor, set_type: HirSetType):
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(set) expects two targets")
        set_var, _ = self._lower_expr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_hash_index_loop(
            stmt=stmt,
            collection_var=set_var,
            value_type=set_type.inner,
            target_specs=[
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], set_type.inner, "value"),
            ],
            len_opcode=Opcode.SET_LEN,
            addr_opcode=Opcode.SET_ELEM_ADDR,
            addr_meta_key="elem_type",
            value_prefix="set",
        )

    def _lower_hash_index_loop(self, stmt: HirFor, collection_var: MirVar, value_type: HirType, target_specs: list[tuple[str, HirType, str]], len_opcode: Opcode, addr_opcode: Opcode, addr_meta_key: str, value_prefix: str):
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc

        len_var = mf.new_var(f"{value_prefix}_len")
        len_var.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=len_opcode,
            dest=len_var,
            lhs=MirOperand(kind='var', value=collection_var),
        ))

        idx_alloc = mf.new_var(f"{value_prefix}_idx_addr")
        idx_alloc.type = int64_type
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc))
        zero = self._zero_value(mf, int64_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))

        cond_block = mf.new_block(f"for_{value_prefix}_cond")
        body_block = mf.new_block(f"for_{value_prefix}_body")
        step_block = mf.new_block(f"for_{value_prefix}_step")
        merge_block = mf.new_block(f"for_{value_prefix}_merge")
        self._loop_stack.append({'merge': merge_block.label, 'continue': step_block.label})

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = cond_block
        idx_val = mf.new_var(f"{value_prefix}_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=idx_val,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        cond_val = mf.new_var(f"{value_prefix}_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT,
            dest=cond_val,
            lhs=MirOperand(kind='var', value=idx_val),
            rhs=MirOperand(kind='var', value=len_var),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind='var', value=cond_val),
            rhs=MirOperand(kind='const', value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block
        for target_name, _, source in target_specs:
            if source == "index":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=idx_val),
                    rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                ))
        value_addr = mf.new_var(f"{value_prefix}_iter_addr")
        value_addr.type = value_type
        self._current_block.instructions.append(MirInstr(
            opcode=addr_opcode,
            dest=value_addr,
            lhs=MirOperand(kind='var', value=collection_var),
            rhs=MirOperand(kind='const', value={
                addr_meta_key: value_type,
                "index": idx_val,
            }),
        ))
        value_var = mf.new_var(f"{value_prefix}_iter_value")
        value_var.type = value_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value_var,
            lhs=MirOperand(kind='var', value=value_addr),
        ))
        for target_name, _, source in target_specs:
            if source == "value":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=value_var),
                    rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                ))

        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind='const', value=step_block.label),
            )

        self._current_block = step_block
        step_idx = mf.new_var(f"{value_prefix}_idx")
        step_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=step_idx,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        one = mf.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=one,
            lhs=MirOperand(kind='const', value=1, type=int64_type),
            rhs=MirOperand(kind='const', value=0, type=int64_type),
        ))
        next_idx = mf.new_var(f"{value_prefix}_next_idx")
        next_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=next_idx,
            lhs=MirOperand(kind='var', value=step_idx),
            rhs=MirOperand(kind='var', value=one),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=next_idx),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = merge_block
        self._loop_stack.pop()
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)

    def _lower_for_enumerate_array(self, stmt: HirFor, array_type: HirArrayType):
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(array) expects two targets")
        array_var = self._lower_lvalue_addr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._lower_array_index_loop(
            stmt,
            array_type,
            array_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], array_type.inner, "value"),
            ],
        )

    def _lower_for_enumerate_tuple(self, stmt: HirFor, tuple_type: HirTupleType):
        if len(stmt.targets) != 2:
            raise TypeError("enumerate(tuple) expects two targets")
        tuple_var = self._lower_lvalue_addr(stmt.iterable.args[0])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        target_decls = getattr(stmt, "_target_decls", None) or []
        value_type = target_decls[1].resolved_type if len(target_decls) >= 2 else (
            tuple_type.elements[0] if tuple_type.elements else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        )
        self._lower_tuple_static_loop(
            stmt,
            tuple_type,
            tuple_var,
            [
                (stmt.targets[0], int64_type, "index"),
                (stmt.targets[1], value_type, "value"),
            ],
        )

    def _lower_list_index_loop(self, stmt: HirFor, list_type: HirListType, list_var: MirVar, target_specs: list[tuple[str, HirType, str]]):
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        len_var = mf.new_var("list_len")
        len_var.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LIST_LEN,
            dest=len_var,
            lhs=MirOperand(kind='var', value=list_var),
        ))

        idx_alloc = mf.new_var("list_idx_addr")
        idx_alloc.type = int64_type
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc))
        zero = self._zero_value(mf, int64_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))

        cond_block = mf.new_block("for_list_cond")
        body_block = mf.new_block("for_list_body")
        step_block = mf.new_block("for_list_step")
        merge_block = mf.new_block("for_list_merge")
        self._loop_stack.append({'merge': merge_block.label, 'continue': step_block.label})

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = cond_block
        idx_val = mf.new_var("list_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=idx_val,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        cond_val = mf.new_var("list_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT,
            dest=cond_val,
            lhs=MirOperand(kind='var', value=idx_val),
            rhs=MirOperand(kind='var', value=len_var),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind='var', value=cond_val),
            rhs=MirOperand(kind='const', value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block
        for target_name, _, source in target_specs:
            if source == "index":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=idx_val),
                    rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                ))
        elem_addr = mf.new_var("list_iter_elem")
        elem_addr.type = list_type.inner
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LIST_GET_ADDR,
            dest=elem_addr,
            lhs=MirOperand(kind='var', value=list_var),
            rhs=MirOperand(kind='const', value={
                "elem_type": list_type.inner,
                "index": idx_val,
            }),
        ))
        elem_val = mf.new_var("list_iter_value")
        elem_val.type = list_type.inner
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=elem_val,
            lhs=MirOperand(kind='var', value=elem_addr),
        ))
        for target_name, _, source in target_specs:
            if source == "value":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=elem_val),
                    rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                ))

        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind='const', value=step_block.label),
            )

        self._current_block = step_block
        step_idx = mf.new_var("list_idx")
        step_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=step_idx,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        one = mf.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=one,
            lhs=MirOperand(kind='const', value=1, type=int64_type),
            rhs=MirOperand(kind='const', value=0, type=int64_type),
        ))
        next_idx = mf.new_var("list_next_idx")
        next_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=next_idx,
            lhs=MirOperand(kind='var', value=step_idx),
            rhs=MirOperand(kind='var', value=one),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=next_idx),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = merge_block
        self._loop_stack.pop()
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)

    def _lower_for_array(self, stmt: HirFor, array_type: HirArrayType):
        """Lower `for x in array[T, N]` to a fixed-size index loop."""
        if len(stmt.targets) != 1:
            raise TypeError("for over array expects one target")
        array_var = self._lower_lvalue_addr(stmt.iterable)
        self._lower_array_index_loop(
            stmt,
            array_type,
            array_var,
            [(stmt.targets[0], array_type.inner, "value")],
        )

    def _lower_array_index_loop(self, stmt: HirFor, array_type: HirArrayType, array_var: MirVar, target_specs: list[tuple[str, HirType, str]]):
        """Lower array iteration to a fixed-size index loop."""
        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        idx_alloc = mf.new_var("array_idx_addr")
        idx_alloc.type = int64_type
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=idx_alloc))
        zero = self._zero_value(mf, int64_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))

        cond_block = mf.new_block("for_array_cond")
        body_block = mf.new_block("for_array_body")
        step_block = mf.new_block("for_array_step")
        merge_block = mf.new_block("for_array_merge")
        self._loop_stack.append({'merge': merge_block.label, 'continue': step_block.label})

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = cond_block
        idx_val = mf.new_var("array_idx")
        idx_val.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=idx_val,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        cond_val = mf.new_var("array_has_next")
        cond_val.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT,
            dest=cond_val,
            lhs=MirOperand(kind='var', value=idx_val),
            rhs=MirOperand(kind='const', value=self._array_size(array_type), type=int64_type),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind='var', value=cond_val),
            rhs=MirOperand(kind='const', value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block
        for target_name, _, source in target_specs:
            if source == "index":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=idx_val),
                    rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                ))
        elem_addr = mf.new_var("array_iter_elem")
        elem_addr.type = array_type.inner
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.GEP,
            dest=elem_addr,
            lhs=MirOperand(kind='var', value=array_var),
            rhs=MirOperand(kind='var', value=idx_val),
        ))
        elem_val = mf.new_var("array_iter_value")
        elem_val.type = array_type.inner
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=elem_val,
            lhs=MirOperand(kind='var', value=elem_addr),
        ))
        for target_name, _, source in target_specs:
            if source == "value":
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=elem_val),
                    rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                ))

        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind='const', value=step_block.label),
            )

        self._current_block = step_block
        step_idx = mf.new_var("array_idx")
        step_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=step_idx,
            lhs=MirOperand(kind='var', value=idx_alloc),
        ))
        one = mf.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=one,
            lhs=MirOperand(kind='const', value=1, type=int64_type),
            rhs=MirOperand(kind='const', value=0, type=int64_type),
        ))
        next_idx = mf.new_var("array_next_idx")
        next_idx.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=next_idx,
            lhs=MirOperand(kind='var', value=step_idx),
            rhs=MirOperand(kind='var', value=one),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=next_idx),
            rhs=MirOperand(kind='var', value=idx_alloc),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = merge_block
        self._loop_stack.pop()
        for target_name, old_binding in reversed(old_bindings):
            self._restore_loop_target(target_name, old_binding)

    def _lower_for_tuple(self, stmt: HirFor, tuple_type: HirTupleType):
        """Lower tuple iteration by statically unrolling the body."""
        if len(stmt.targets) != 1:
            raise TypeError("for over tuple expects one target")
        if not tuple_type.elements:
            return

        tuple_var = self._lower_lvalue_addr(stmt.iterable)
        value_type = getattr(stmt, "_target_decls", [None])[0].resolved_type if getattr(stmt, "_target_decls", None) else tuple_type.elements[0]
        self._lower_tuple_static_loop(
            stmt,
            tuple_type,
            tuple_var,
            [(stmt.targets[0], value_type, "value")],
        )

    def _lower_tuple_static_loop(self, stmt: HirFor, tuple_type: HirTupleType, tuple_var: MirVar, target_specs: list[tuple[str, HirType, str]]):
        """Lower tuple iteration by statically replaying the body for each element."""
        if not tuple_type.elements:
            return
        mf = self._current_func
        merge_block = mf.new_block("for_tuple_merge")
        iter_blocks = [mf.new_block(f"for_tuple_body{idx}") for idx, _ in enumerate(tuple_type.elements)]
        loop_info = {'merge': merge_block.label, 'continue': merge_block.label}
        self._loop_stack.append(loop_info)

        old_bindings: list[tuple[str, MirVar | None]] = []
        target_allocs: dict[str, MirVar] = {}
        for target_name, target_type, _ in target_specs:
            old_binding, alloc = self._bind_loop_target(target_name, target_type)
            old_bindings.append((target_name, old_binding))
            target_allocs[target_name] = alloc
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=iter_blocks[0].label),
        )
        try:
            for idx, elem_type in enumerate(tuple_type.elements):
                self._current_block = iter_blocks[idx]
                next_label = iter_blocks[idx + 1].label if idx + 1 < len(iter_blocks) else merge_block.label
                loop_info['continue'] = next_label
                elem_addr = self._current_func.new_var("tuple_iter_elem")
                elem_addr.type = elem_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.GEP,
                    dest=elem_addr,
                    lhs=MirOperand(kind='var', value=tuple_var),
                    rhs=MirOperand(kind='const', value=idx),
                ))
                elem_val = self._current_func.new_var("tuple_iter_value")
                elem_val.type = elem_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LOAD,
                    dest=elem_val,
                    lhs=MirOperand(kind='var', value=elem_addr),
                ))
                for target_name, _, source in target_specs:
                    if source == "index":
                        index_val = self._current_func.new_var("tuple_iter_index")
                        index_val.type = int64_type
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.ADD,
                            dest=index_val,
                            lhs=MirOperand(kind='const', value=idx, type=int64_type),
                            rhs=MirOperand(kind='const', value=0, type=int64_type),
                        ))
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind='var', value=index_val),
                            rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                        ))
                    elif source == "value":
                        value_to_store = self._coerce_tuple_iter_value(elem_val, elem_type, target_allocs[target_name].type)
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.STORE,
                            lhs=MirOperand(kind='var', value=value_to_store),
                            rhs=MirOperand(kind='var', value=target_allocs[target_name]),
                        ))

                self._enter_scope()
                for body_stmt in stmt.body:
                    self._lower_stmt(body_stmt)
                self._leave_scope()
                if self._current_block.terminator is None:
                    self._current_block.terminator = MirInstr(
                        opcode=Opcode.BR,
                        lhs=MirOperand(kind='const', value=next_label),
                    )
        finally:
            self._loop_stack.pop()
            for target_name, old_binding in reversed(old_bindings):
                self._restore_loop_target(target_name, old_binding)
        self._current_block = merge_block

    def _coerce_tuple_iter_value(self, value_var: MirVar, value_type: HirType, target_type: HirType | None) -> MirVar:
        target_type = self._canonical_type(target_type)
        if not isinstance(target_type, HirVariantType):
            return value_var
        selected_index = self._variant_member_index(target_type, value_type)
        if selected_index is None:
            raise TypeError(f"Cannot store tuple element {value_type} in loop target {target_type}")
        variant_var = self._current_func.new_var("tuple_iter_variant")
        variant_var.type = target_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VARIANT_NEW,
            dest=variant_var,
            lhs=MirOperand(kind='var', value=value_var),
            rhs=MirOperand(kind='const', value={
                "variant_type": target_type,
                "selected_index": selected_index,
                "value_type": value_type,
            }),
        ))
        return variant_var
    
    def _lower_for_range(self, stmt: HirFor):
        """Optimized range-based for loop."""
        mf = self._current_func
        args = stmt.iterable.args
        # range(stop) or range(start, stop) or range(start, stop, step)
        if len(args) == 1:
            start_const = self._make_const_0(mf)
            end_expr = args[0]
            end_val, _ = self._lower_expr(end_expr)
            start_val = start_const
            step_val = self._make_const_1(mf)
            step_is_neg = False
        elif len(args) >= 2:
            start_expr = args[0]
            end_expr = args[1]
            start_val, _ = self._lower_expr(start_expr)
            end_val, _ = self._lower_expr(end_expr)
            if len(args) >= 3:
                step_val, _ = self._lower_expr(args[2])
                if self._is_zero_constant(args[2]):
                    raise ValueError("range() step must not be zero")
            else:
                step_val = self._make_const_1(mf)
        else:
            return

        loop_var = stmt.target
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        old_binding, alloc = self._bind_loop_target(loop_var, int64_type)
        
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=start_val),
            rhs=MirOperand(kind='var', value=alloc)))
        
        cond_block = mf.new_block("for_cond")
        body_block = mf.new_block("for_body")
        step_block = mf.new_block("for_step")
        merge_block = mf.new_block("for_merge")
        self._loop_stack.append({'merge': merge_block.label, 'continue': step_block.label})
        
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind='const', value=cond_block.label))
        
        self._current_block = cond_block
        load_v = mf.new_var("load")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD, dest=load_v, lhs=MirOperand(kind='var', value=alloc)))
        cond_i1 = self._emit_range_condition(load_v, end_val, step_val, args[2] if len(args) >= 3 else None)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind='var', value=cond_i1),
            rhs=MirOperand(kind='const', value=(body_block.label, merge_block.label)))
        
        self._current_block = body_block
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind='const', value=step_block.label))

        self._current_block = step_block
        load2 = mf.new_var("load")
        load2.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD, dest=load2, lhs=MirOperand(kind='var', value=alloc)))
        inc_v = mf.new_var("inc")
        inc_v.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD, dest=inc_v,
            lhs=MirOperand(kind='var', value=load2),
            rhs=MirOperand(kind='var', value=step_val)))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE, lhs=MirOperand(kind='var', value=inc_v),
            rhs=MirOperand(kind='var', value=alloc)))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind='const', value=cond_block.label))
        
        self._current_block = merge_block
        self._loop_stack.pop()
        self._restore_loop_target(loop_var, old_binding)
    
    def _lower_for_general(self, stmt: HirFor):
        """General iterator-based for loop using __iter__/__next__ with StopIteration."""
        mf = self._current_func
        merge_block = mf.new_block("for_merge")
        cond_block = mf.new_block("for_cond")
        body_block = mf.new_block("for_body")
        
        self._loop_stack.append({'merge': merge_block.label, 'continue': cond_block.label})
        
        # iter_var = iterable.__iter__()
        iterable_var, _ = self._lower_expr(stmt.iterable)
        loop_var = stmt.target
        old_binding, alloc = self._bind_loop_target(loop_var)
        iter_var = mf.new_var("iter")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL, dest=iter_var,
            lhs=MirOperand(kind='const', value='__iter__'),
            rhs=MirOperand(kind='const', value=[iterable_var]),
        ))
        
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind='const', value=cond_block.label))
        
        # Condition: try __next__()
        self._current_block = cond_block
        next_val = mf.new_var("nextval")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL, dest=next_val,
            lhs=MirOperand(kind='const', value='__next__'),
            rhs=MirOperand(kind='const', value=[iter_var]),
        ))
        # Store next value to loop var
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=next_val),
            rhs=MirOperand(kind='var', value=alloc),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind='const', value=body_block.label))
        
        # Body
        self._current_block = body_block
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind='const', value=cond_block.label))
        
        self._current_block = merge_block
        self._loop_stack.pop()
        self._restore_loop_target(loop_var, old_binding)
    
    def _make_const_0(self, mf):
        v = mf.new_var("zero")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD, dest=v,
            lhs=MirOperand(kind='const', value=0), rhs=MirOperand(kind='const', value=0)))
        return v
    
    def _make_const_1(self, mf):
        v = mf.new_var("one")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD, dest=v,
            lhs=MirOperand(kind='const', value=1), rhs=MirOperand(kind='const', value=0)))
        return v

    def _zero_value(self, mf, typ):
        v = mf.new_var("zero")
        v.type = typ
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD, dest=v,
            lhs=MirOperand(kind='const', value=0, type=typ),
            rhs=MirOperand(kind='const', value=0, type=typ),
        ))
        return v

    def _array_size(self, typ) -> int:
        typ = self._canonical_type(typ)
        if not isinstance(typ, HirArrayType):
            raise TypeError(f"Expected array type, got {typ}")
        size = typ.size
        if hasattr(size, "value"):
            size = size.value
        return int(size)

    def _emit_range_condition(self, cur_val: MirVar, end_val: MirVar, step_val: MirVar, step_expr: HirExpression | None) -> MirVar:
        mf = self._current_func
        if step_expr is None or self._is_positive_constant(step_expr):
            cmp_v = mf.new_var("cmp")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_LT, dest=cmp_v,
                lhs=MirOperand(kind='var', value=cur_val),
                rhs=MirOperand(kind='var', value=end_val)))
            return cmp_v
        if self._is_negative_constant(step_expr):
            cmp_v = mf.new_var("cmp")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_GT, dest=cmp_v,
                lhs=MirOperand(kind='var', value=cur_val),
                rhs=MirOperand(kind='var', value=end_val)))
            return cmp_v

        zero_v = self._make_const_0(mf)
        step_pos = mf.new_var("step_pos")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_GT, dest=step_pos,
            lhs=MirOperand(kind='var', value=step_val),
            rhs=MirOperand(kind='var', value=zero_v)))
        step_neg = mf.new_var("step_neg")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT, dest=step_neg,
            lhs=MirOperand(kind='var', value=step_val),
            rhs=MirOperand(kind='var', value=zero_v)))
        cur_lt_end = mf.new_var("cur_lt_end")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_LT, dest=cur_lt_end,
            lhs=MirOperand(kind='var', value=cur_val),
            rhs=MirOperand(kind='var', value=end_val)))
        cur_gt_end = mf.new_var("cur_gt_end")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_GT, dest=cur_gt_end,
            lhs=MirOperand(kind='var', value=cur_val),
            rhs=MirOperand(kind='var', value=end_val)))
        pos_ok = mf.new_var("range_pos_ok")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.AND, dest=pos_ok,
            lhs=MirOperand(kind='var', value=step_pos),
            rhs=MirOperand(kind='var', value=cur_lt_end)))
        neg_ok = mf.new_var("range_neg_ok")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.AND, dest=neg_ok,
            lhs=MirOperand(kind='var', value=step_neg),
            rhs=MirOperand(kind='var', value=cur_gt_end)))
        cond_v = mf.new_var("range_cond")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.OR, dest=cond_v,
            lhs=MirOperand(kind='var', value=pos_ok),
            rhs=MirOperand(kind='var', value=neg_ok)))
        return cond_v

    def _is_negative_constant(self, expr: HirExpression) -> bool:
        """Check if an expression is a compile-time negative constant."""
        if isinstance(expr, HirLiteral):
            return isinstance(expr.value, (int, float)) and expr.value < 0
        if isinstance(expr, HirUnaryOp) and expr.op == '-':
            return self._is_positive_constant(expr.operand)
        return False

    def _is_zero_constant(self, expr: HirExpression) -> bool:
        if isinstance(expr, HirLiteral):
            return expr.value == 0
        if isinstance(expr, HirUnaryOp) and expr.op in ('+', '-'):
            return self._is_zero_constant(expr.operand)
        return False

    def _is_positive_constant(self, expr: HirExpression) -> bool:
        if isinstance(expr, HirLiteral):
            return isinstance(expr.value, (int, float)) and expr.value > 0
        if isinstance(expr, HirUnaryOp) and expr.op == '+':
            return self._is_positive_constant(expr.operand)
        return False
    
    def _lower_break(self):
        if self._loop_stack:
            info = self._loop_stack[-1]
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind='const', value=info['merge']))
    
    def _is_struct_type(self, type_ann) -> bool:
        """Check if a type annotation is a class (struct) type."""
        if type_ann is None:
            return False
        if isinstance(type_ann, HirUnresolvedType):
            # Check if the name is a known class
            return type_ann.name in self._class_fields
        return False

    def _class_name_from_type(self, typ) -> str | None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._class_fields:
            return typ.name
        return None
    
    def _lower_raise(self, stmt: HirRaise):
        """Set exception flag to trigger catch block."""
        if not self._exc_flag:
            if self._is_stop_iteration_raise(stmt):
                raise NotImplementedError(
                    "raise StopIteration outside try/catch requires iterator exception propagation"
                )
            raise NotImplementedError("raise outside try/catch is not implemented yet")

        if self._exc_flag:
            one_v = self._current_func.new_var("one")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD, dest=one_v,
                lhs=MirOperand(kind='const', value=1), rhs=MirOperand(kind='const', value=0)))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=one_v),
                rhs=MirOperand(kind='var', value=self._exc_flag)))

    def _is_stop_iteration_raise(self, stmt: HirRaise) -> bool:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name == 'StopIteration'
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name == 'StopIteration'
        return False
    
    def _lower_continue(self):
        if self._loop_stack:
            info = self._loop_stack[-1]
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind='const', value=info['continue']))
    
    def _lower_try(self, stmt: HirTry):
        """Lower try/catch with simple exception flag."""
        mf = self._current_func
        prev_exc = self._exc_flag
        
        exc_flag = mf.new_var("exc_flag")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA, dest=exc_flag))
        zero_v = mf.new_var("zero")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD, dest=zero_v,
            lhs=MirOperand(kind='const', value=0), rhs=MirOperand(kind='const', value=0)))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=zero_v),
            rhs=MirOperand(kind='var', value=exc_flag)))
        
        self._exc_flag = exc_flag
        after_catch = mf.new_block("after_catch")
        catch_block = mf.new_block("catch") if stmt.catch_clauses else None
        
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        
        if catch_block:
            load_flag = mf.new_var("load_flag")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD, dest=load_flag,
                lhs=MirOperand(kind='var', value=exc_flag)))
            cmp_v = mf.new_var("cmp")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_NE, dest=cmp_v,
                lhs=MirOperand(kind='var', value=load_flag),
                rhs=MirOperand(kind='const', value=0)))
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind='var', value=cmp_v),
                rhs=MirOperand(kind='const', value=(catch_block.label, after_catch.label)))
            
            self._current_block = catch_block
            for exc_type, as_name, body in stmt.catch_clauses:
                for s in body:
                    self._lower_stmt(s)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR, lhs=MirOperand(kind='const', value=after_catch.label))
        
        self._current_block = after_catch
        self._exc_flag = prev_exc
    
    def _lower_nested_function(self, func: HirFunction):
        """Lower a nested function with captured variables."""
        saved_block = self._current_block
        saved_var_map = self._var_map.copy()
        saved_func = self._current_func
        
        # Add captured vars as implicit params
        for captured in func.captured_vars:
            # Copy the value from the outer scope into the nested function
            param = HirParam(name=captured.name, type_annotation=captured.type_annotation)
            func.params.append(param)
        
        mir_func = self._lower_function(func)
        self._nested_functions.append(mir_func)
        
        self._current_block = saved_block
        self._var_map = saved_var_map
        self._current_func = saved_func
    
    def _lower_expr(self, expr: HirExpression) -> tuple[MirVar, Any]:
        """Lower expression, return (result_var, result_type)."""
        mf = self._current_func
        
        if isinstance(expr, HirLiteral):
            if expr.kind == 'str':
                v = mf.new_var("strlit")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.CALL, dest=v,
                    lhs=MirOperand(kind='const', value='_str_literal'),
                    rhs=MirOperand(kind='const', value=[expr.value.encode('utf-8')]),
                ))
                return v, expr.resolved_type
            v = mf.new_var("lit")
            v.type = expr.resolved_type
            value = 0 if expr.kind == 'none' else expr.value
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD,  # placeholder — constant folding later
                dest=v,
                lhs=MirOperand(kind='const', value=value, type=expr.resolved_type),
                rhs=MirOperand(kind='const', value=0, type=expr.resolved_type),
            ))
            return v, expr.resolved_type
        
        elif isinstance(expr, HirNameRef):
            # Check if this is a method's self param (struct pointer — no load)
            for p in self._current_func.params:
                if p.name == f"%{expr.name}":
                    return p, None
            
            alloc = self._var_map.get(expr.name)
            if alloc:
                # For struct-type variables, return the alloca pointer directly (no LOAD)
                if hasattr(alloc, 'type_hint') and alloc.type_hint:
                    return alloc, None
                if isinstance(self._canonical_type(expr.resolved_type or alloc.type), HirArrayType):
                    return alloc, expr.resolved_type or alloc.type
                v = self._current_func.new_var("load")
                v.type = expr.resolved_type or alloc.type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LOAD, dest=v,
                    lhs=MirOperand(kind='var', value=alloc),
                ))
                return v, None
            raise NameError(f"Unknown variable during MIR lowering: {expr.name}")
        
        elif isinstance(expr, HirBinOp):
            if expr.op in ('in', 'notin', 'not in'):
                rv, _ = self._lower_expr(expr.right)
                lv, _ = self._lower_expr(expr.left)
                container_type = self._canonical_type(expr.right.resolved_type)
                v = mf.new_var("contains")
                v.type = expr.resolved_type
                if isinstance(container_type, HirDictType):
                    opcode = Opcode.DICT_CONTAINS
                    meta = {"key_type": container_type.key, "key": lv}
                elif isinstance(container_type, HirSetType):
                    opcode = Opcode.SET_CONTAINS
                    meta = {"elem_type": container_type.inner, "value": lv}
                else:
                    raise NotImplementedError(f"membership lowering not implemented for {container_type}")
                self._current_block.instructions.append(MirInstr(
                    opcode=opcode,
                    dest=v,
                    lhs=MirOperand(kind='var', value=rv),
                    rhs=MirOperand(kind='const', value=meta),
                ))
                if expr.op in ('notin', 'not in'):
                    neg = mf.new_var("not_contains")
                    neg.type = expr.resolved_type
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.CMP_EQ,
                        dest=neg,
                        lhs=MirOperand(kind='var', value=v),
                        rhs=MirOperand(kind='const', value=0),
                    ))
                    return neg, expr.resolved_type
                return v, expr.resolved_type

            # Check for operator overloading on left operand
            lv, _ = self._lower_expr(expr.left)
            rv, _ = self._lower_expr(expr.right)

            if isinstance(getattr(expr.left, "resolved_type", None), HirRefType) and isinstance(getattr(expr.right, "resolved_type", None), HirPrimitiveType) and expr.op in ('+', '-'):
                offset = rv
                if expr.op == '-':
                    zero = self._make_const_0(mf)
                    neg_offset = mf.new_var("ptr_neg")
                    neg_offset.type = expr.right.resolved_type
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.SUB, dest=neg_offset,
                        lhs=MirOperand(kind='var', value=zero),
                        rhs=MirOperand(kind='var', value=rv),
                    ))
                    offset = neg_offset
                v = mf.new_var("ptradd")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.PTR_ADD, dest=v,
                    lhs=MirOperand(kind='var', value=lv),
                    rhs=MirOperand(kind='var', value=offset),
                ))
                return v, expr.resolved_type

            if isinstance(getattr(expr.left, "resolved_type", None), HirRefType) and isinstance(getattr(expr.right, "resolved_type", None), HirRefType) and expr.op == '-':
                v = mf.new_var("ptrdiff")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.PTR_DIFF, dest=v,
                    lhs=MirOperand(kind='var', value=lv),
                    rhs=MirOperand(kind='var', value=rv),
                ))
                return v, expr.resolved_type
            
            # Only dispatch operator overloading if left operand is a struct
            lalloc = self._var_map.get(expr.left.name) if isinstance(expr.left, HirNameRef) else None
            if lalloc and hasattr(lalloc, 'type_hint') and lalloc.type_hint:
                method = self._get_operator_method(expr.op)
                if method:
                    cls_name = lalloc.type_hint
                    mangled = f"{cls_name}__{method}"
                    v = self._current_func.new_var("opcall")
                    v.type = expr.resolved_type
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.CALL, dest=v,
                        lhs=MirOperand(kind='const', value=mangled),
                        rhs=MirOperand(kind='const', value=[lalloc, rv]),
                    ))
                    return v, expr.resolved_type

            primitive_target = self._primitive_binop_target(expr)
            if primitive_target:
                v = self._current_func.new_var("popcall")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.CALL, dest=v,
                    lhs=MirOperand(kind='const', value=primitive_target.c_symbol or primitive_target.name),
                    rhs=MirOperand(kind='const', value=[lv, rv]),
                ))
                return v, expr.resolved_type
            
            opcode = self._map_binop(expr.op)
            v = mf.new_var("binop")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=opcode, dest=v,
                lhs=MirOperand(kind='var', value=lv),
                rhs=MirOperand(kind='var', value=rv),
            ))
            return v, expr.resolved_type
        
        elif isinstance(expr, HirUnaryOp):
            ov, _ = self._lower_expr(expr.operand)
            if expr.op == '-':
                v = mf.new_var("neg")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.NEG, dest=v,
                    lhs=MirOperand(kind='var', value=ov),
                ))
                return v, expr.resolved_type
            elif expr.op == 'not':
                v = mf.new_var("not")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.CMP_EQ, dest=v,
                    lhs=MirOperand(kind='var', value=ov),
                    rhs=MirOperand(kind='const', value=0),
                ))
                return v, expr.resolved_type
            return ov, expr.resolved_type
        
        elif isinstance(expr, HirCall):
            # Check for dereference: x() with no args
            if len(expr.args) == 0 and isinstance(expr.callee, HirNameRef):
                if expr.callee.resolved_def and isinstance(expr.callee.resolved_def, (HirFunction, HirClass)):
                    pass
                else:
                    ref_var, _ = self._lower_expr(expr.callee)
                    v = self._current_func.new_var("deref")
                    v.type = expr.resolved_type
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.LOAD, dest=v,
                        lhs=MirOperand(kind='var', value=ref_var),
                    ))
                    return v, None

            if isinstance(expr.callee, HirAttr):
                if getattr(expr, 'resolved_func', None) is not None and isinstance(expr.callee.obj, HirNameRef) and isinstance(expr.callee.obj.resolved_def, HirModule):
                    lowered_args = []
                    for arg in expr.args:
                        av, _ = self._lower_expr(arg)
                        lowered_args.append(av)
                    v = self._current_func.new_var("call")
                    v.type = expr.resolved_type
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.CALL, dest=v,
                        lhs=MirOperand(kind='const', value=expr.resolved_func.name),
                        rhs=MirOperand(kind='const', value=lowered_args),
                    ))
                    return v, expr.resolved_type

                obj = expr.callee.obj
                method_name = expr.callee.name
                if isinstance(getattr(obj, "resolved_type", None), HirVrefType):
                    obj_var, _ = self._lower_expr(obj)
                    resolved_method = getattr(expr, 'resolved_func', None)
                    if resolved_method is None:
                        raise NotImplementedError(f"unresolved vref method call: {method_name}")
                    method_args = self._complete_call_args(resolved_method, list(expr.args), expr.kwargs, skip_self=True)
                    lowered_args = []
                    for arg in method_args:
                        av, _ = self._lower_expr(arg)
                        lowered_args.append(av)
                    v = self._current_func.new_var("vcall")
                    v.type = expr.resolved_type
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.VREF_CALL,
                        dest=v,
                        lhs=MirOperand(kind='var', value=obj_var),
                        rhs=MirOperand(kind='const', value={
                            "method": resolved_method,
                            "args": lowered_args,
                        }),
                    ))
                    return v, expr.resolved_type

                primitive_target = self._primitive_method_target(obj.resolved_type, method_name)
                if primitive_target is not False:
                    obj_var, _ = self._lower_expr(obj)
                    if primitive_target is None:
                        return obj_var, expr.resolved_type
                    v = self._current_func.new_var("method")
                    v.type = expr.resolved_type
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.CALL, dest=v,
                        lhs=MirOperand(kind='const', value=primitive_target),
                        rhs=MirOperand(kind='const', value=[obj_var]),
                    ))
                    return v, expr.resolved_type

                if isinstance(self._canonical_type(obj.resolved_type), HirListType) and method_name == 'append':
                    obj_var, _ = self._lower_expr(obj)
                    value_var, _ = self._lower_expr(expr.args[0])
                    list_type = self._canonical_type(obj.resolved_type)
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.LIST_APPEND,
                        lhs=MirOperand(kind='var', value=obj_var),
                        rhs=MirOperand(kind='const', value={
                            "elem_type": list_type.inner,
                            "value": value_var,
                        }),
                    ))
                    v = self._current_func.new_var("list_append")
                    v.type = expr.resolved_type
                    return v, expr.resolved_type

                if isinstance(self._canonical_type(obj.resolved_type), HirSetType) and method_name == 'add':
                    obj_var, _ = self._lower_expr(obj)
                    value_var, _ = self._lower_expr(expr.args[0])
                    set_type = self._canonical_type(obj.resolved_type)
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.SET_ADD,
                        lhs=MirOperand(kind='var', value=obj_var),
                        rhs=MirOperand(kind='const', value={
                            "elem_type": set_type.inner,
                            "value": value_var,
                        }),
                    ))
                    v = self._current_func.new_var("set_add")
                    v.type = expr.resolved_type
                    return v, expr.resolved_type

                if isinstance(self._canonical_type(obj.resolved_type), (HirDictType, HirSetType)) and method_name == 'contains':
                    obj_var, _ = self._lower_expr(obj)
                    key_var, _ = self._lower_expr(expr.args[0])
                    collection_type = self._canonical_type(obj.resolved_type)
                    v = self._current_func.new_var("contains")
                    v.type = expr.resolved_type
                    if isinstance(collection_type, HirDictType):
                        opcode = Opcode.DICT_CONTAINS
                        meta = {"key_type": collection_type.key, "key": key_var}
                    else:
                        opcode = Opcode.SET_CONTAINS
                        meta = {"elem_type": collection_type.inner, "value": key_var}
                    self._current_block.instructions.append(MirInstr(
                        opcode=opcode,
                        dest=v,
                        lhs=MirOperand(kind='var', value=obj_var),
                        rhs=MirOperand(kind='const', value=meta),
                    ))
                    return v, expr.resolved_type

                if isinstance(self._canonical_type(obj.resolved_type), (HirDictType, HirSetType)) and method_name == 'remove':
                    obj_var, _ = self._lower_expr(obj)
                    key_var, _ = self._lower_expr(expr.args[0])
                    collection_type = self._canonical_type(obj.resolved_type)
                    v = self._current_func.new_var("remove")
                    v.type = expr.resolved_type
                    if isinstance(collection_type, HirDictType):
                        opcode = Opcode.DICT_REMOVE
                        meta = {"key_type": collection_type.key, "key": key_var}
                    else:
                        opcode = Opcode.SET_REMOVE
                        meta = {"elem_type": collection_type.inner, "value": key_var}
                    self._current_block.instructions.append(MirInstr(
                        opcode=opcode,
                        dest=v,
                        lhs=MirOperand(kind='var', value=obj_var),
                        rhs=MirOperand(kind='const', value=meta),
                    ))
                    return v, expr.resolved_type

                obj_var, _ = self._lower_expr(obj)
                cls_name = self._class_hint_for_expr(obj)
                if not cls_name:
                    raise NotImplementedError(f"method call on non-class object: {method_name}")
                resolved_method = getattr(expr, 'resolved_func', None)
                if resolved_method is not None:
                    owner_cls_name = getattr(resolved_method, '_owner_class_name', cls_name)
                    mangled = resolved_method.name if resolved_method.name.startswith(f"{owner_cls_name}__") else f"{owner_cls_name}__{resolved_method.name}"
                else:
                    owner_cls_name = cls_name
                    mangled = f"{cls_name}__{method_name}"
                if mangled not in self._class_methods.get(owner_cls_name, set()):
                    raise NotImplementedError(f"unknown method {cls_name}.{method_name}")
                lowered_args = [obj_var]
                method_args = list(expr.args)
                if resolved_method is not None:
                    method_args = self._complete_call_args(resolved_method, method_args, expr.kwargs, skip_self=True)
                for arg in method_args:
                    av, _ = self._lower_expr(arg)
                    lowered_args.append(av)
                v = self._current_func.new_var("call")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.CALL, dest=v,
                    lhs=MirOperand(kind='const', value=mangled),
                    rhs=MirOperand(kind='const', value=lowered_args),
                ))
                return v, expr.resolved_type
            
            callee_name = "unknown"
            resolved_func = None
            if isinstance(expr.callee, HirNameRef):
                callee_name = expr.callee.name
                
                # Grounded extern calls
                if self._grounding.is_function(callee_name):
                    return self._emit_grounded_call(callee_name, expr.args), None

                if callee_name == 'len':
                    v = self._current_func.new_var("list_len")
                    v.type = expr.resolved_type
                    arg_type = self._canonical_type(expr.args[0].resolved_type)
                    if isinstance(arg_type, HirArrayType):
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.ADD,
                            dest=v,
                            lhs=MirOperand(kind='const', value=self._array_size(arg_type), type=expr.resolved_type),
                            rhs=MirOperand(kind='const', value=0, type=expr.resolved_type),
                        ))
                        return v, expr.resolved_type
                    if isinstance(arg_type, HirTupleType):
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.ADD,
                            dest=v,
                            lhs=MirOperand(kind='const', value=len(arg_type.elements), type=expr.resolved_type),
                            rhs=MirOperand(kind='const', value=0, type=expr.resolved_type),
                        ))
                        return v, expr.resolved_type
                    obj_var, _ = self._lower_expr(expr.args[0])
                    if isinstance(arg_type, HirDictType):
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.DICT_LEN,
                            dest=v,
                            lhs=MirOperand(kind='var', value=obj_var),
                        ))
                        return v, expr.resolved_type
                    if isinstance(arg_type, HirSetType):
                        self._current_block.instructions.append(MirInstr(
                            opcode=Opcode.SET_LEN,
                            dest=v,
                            lhs=MirOperand(kind='var', value=obj_var),
                        ))
                        return v, expr.resolved_type
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.LIST_LEN,
                        dest=v,
                        lhs=MirOperand(kind='var', value=obj_var),
                    ))
                    return v, expr.resolved_type

                # Constructor call in expression context: Vec(args)
                if expr.callee.resolved_def and isinstance(expr.callee.resolved_def, HirClass):
                    class_name = callee_name
                    struct_var = self._current_func.new_var(f"{class_name}_ctor")
                    struct_var.type = expr.resolved_type
                    struct_var.type_hint = class_name
                    self._cleanup_vars.append(("class", struct_var.name, class_name))
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.ALLOCA, dest=struct_var,
                    ))
                    mangled = f"{class_name}____init__"
                    ctor_args = [struct_var]
                    for arg in expr.args:
                        av, _ = self._lower_expr(arg)
                        ctor_args.append(av)
                    call_v = self._current_func.new_var("ctorcall")
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.CALL, dest=call_v,
                        lhs=MirOperand(kind='const', value=mangled),
                        rhs=MirOperand(kind='const', value=ctor_args),
                    ))
                    return struct_var, None
                
                if expr.callee.resolved_def and isinstance(expr.callee.resolved_def, HirVarDecl):
                    var_decl = expr.callee.resolved_def
                    if var_decl.initializer and isinstance(var_decl.initializer, HirNameRef):
                        callee_name = var_decl.initializer.name
                        if var_decl.initializer.resolved_def and isinstance(var_decl.initializer.resolved_def, HirFunction):
                            resolved_func = var_decl.initializer.resolved_def
                elif expr.callee.resolved_def and isinstance(expr.callee.resolved_def, HirFunction):
                    resolved_func = expr.callee.resolved_def
            if getattr(expr, 'resolved_func', None) is not None:
                resolved_func = expr.resolved_func
                callee_name = resolved_func.name
            
            # Build args with captured variables
            args = list(expr.args)
            if resolved_func and expr.kwargs:
                args = self._complete_call_args(resolved_func, args, expr.kwargs)
            if resolved_func and hasattr(resolved_func, 'captured_vars'):
                for captured in resolved_func.captured_vars:
                    # Add the captured variable's value from the current scope
                    args.append(HirNameRef(name=captured.name))
            
            if resolved_func and len(args) < len(resolved_func.params):
                args = self._complete_call_args(resolved_func, args, {})
            
            lowered_args = []
            for arg in args:
                av, _ = self._lower_expr(arg)
                lowered_args.append(av)
            
            v = self._current_func.new_var("call")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL, dest=v,
                lhs=MirOperand(kind='const', value=callee_name),
                rhs=MirOperand(kind='const', value=lowered_args),
            ))
            return v, expr.resolved_type
        
        elif isinstance(expr, HirAttr):
            # Field access: obj.field → GEP + load
            obj_var, _ = self._lower_expr(expr.obj)
            field_idx = self._get_field_idx(expr)
            v = self._current_func.new_var("field")
            v.type = expr.resolved_type
            gep_var = self._current_func.new_var("gep")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP, dest=gep_var,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value=field_idx),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD, dest=v,
                lhs=MirOperand(kind='var', value=gep_var),
            ))
            return v, None
        
        elif isinstance(expr, HirIsinstance):
            expr_type = self._canonical_type(expr.expr.resolved_type)
            if isinstance(expr_type, HirVariantType):
                obj_var, _ = self._lower_expr(expr.expr)
                target_index = self._variant_member_index(expr_type, expr.type)
                if target_index is None:
                    result_var = self._current_func.new_var("is_inst")
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.ADD, dest=result_var,
                        lhs=MirOperand(kind='const', value=0), rhs=MirOperand(kind='const', value=0)))
                    return result_var, None
                tag_var = self._current_func.new_var("variant_tag")
                tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.VARIANT_TAG,
                    dest=tag_var,
                    lhs=MirOperand(kind='var', value=obj_var),
                    rhs=MirOperand(kind='const', value={"variant_type": expr_type}),
                ))
                result_var = self._current_func.new_var("is_inst")
                result_var.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.CMP_EQ, dest=result_var,
                    lhs=MirOperand(kind='var', value=tag_var),
                    rhs=MirOperand(kind='const', value=target_index),
                ))
                return result_var, None
            # Static isinstance for currently supported primitive/class types.
            self._lower_expr(expr.expr)
            result = 1 if self._type_matches(expr.expr.resolved_type, expr.type) else 0
            v = self._current_func.new_var("is_inst")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD, dest=v,
                lhs=MirOperand(kind='const', value=result), rhs=MirOperand(kind='const', value=0)))
            return v, None
        
        elif isinstance(expr, HirTypeExpr):
            expr_type = self._canonical_type(expr.expr.resolved_type)
            if isinstance(expr_type, HirVariantType):
                obj_var, _ = self._lower_expr(expr.expr)
                type_id_var = self._current_func.new_var("variant_type_id")
                type_id_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.VARIANT_TYPE_ID,
                    dest=type_id_var,
                    lhs=MirOperand(kind='var', value=obj_var),
                    rhs=MirOperand(kind='const', value={
                        "variant_type": expr_type,
                        "type_ids": [self._type_id(member) for member in expr_type.members],
                    }),
                ))
                return type_id_var, None
            self._lower_expr(expr.expr)
            type_id = self._type_id(expr.expr.resolved_type)
            v = self._current_func.new_var("type_id")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD, dest=v,
                lhs=MirOperand(kind='const', value=type_id), rhs=MirOperand(kind='const', value=0)))
            return v, None
        
        elif isinstance(expr, HirHasattr):
            self._lower_expr(expr.obj)
            cls_name = self._class_hint_for_expr(expr.obj)
            result = 1 if cls_name and self._class_has_member(cls_name, expr.name) else 0
            # Primitives always have __str__
            if expr.name == '__str__':
                result = 1
            v = self._current_func.new_var("hasattr")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD, dest=v,
                lhs=MirOperand(kind='const', value=result), rhs=MirOperand(kind='const', value=0)))
            return v, None
        
        elif isinstance(expr, HirTernary):
            # Ternary: cond if true_val else false_val
            mf = self._current_func
            cond_val, _ = self._lower_expr(expr.cond)
            cond_i1 = self._ensure_i1(cond_val)
            
            # Alloca for result (simulates phi)
            tmp_var = mf.new_var("tern_tmp")
            tmp_var.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ALLOCA, dest=tmp_var,
            ))
            
            true_block = mf.new_block("tern_true")
            false_block = mf.new_block("tern_false")
            merge_block = mf.new_block("tern_merge")
            
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind='var', value=cond_i1),
                rhs=MirOperand(kind='const', value=(true_block.label, false_block.label)),
            )
            
            # True branch
            self._current_block = true_block
            true_val, _ = self._lower_expr(expr.true_val)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=true_val),
                rhs=MirOperand(kind='var', value=tmp_var),
            ))
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR, lhs=MirOperand(kind='const', value=merge_block.label))
            
            # False branch
            self._current_block = false_block
            false_val, _ = self._lower_expr(expr.false_val)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=false_val),
                rhs=MirOperand(kind='var', value=tmp_var),
            ))
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR, lhs=MirOperand(kind='const', value=merge_block.label))
            
            # Merge: load from temp
            self._current_block = merge_block
            v = self._current_func.new_var("tern")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD, dest=v,
                lhs=MirOperand(kind='var', value=tmp_var),
            ))
            return v, expr.resolved_type

        elif isinstance(expr, HirSubscript):
            if isinstance(expr.index, HirSlice):
                return self._lower_slice_subscript(expr)
            elem_addr = self._lower_subscript_addr(expr)
            if elem_addr is not None:
                v = self._current_func.new_var("subscript")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LOAD, dest=v,
                    lhs=MirOperand(kind='var', value=elem_addr),
                ))
                return v, expr.resolved_type
            obj_var, _ = self._lower_expr(expr.obj)
            idx_var, _ = self._lower_expr(expr.index)
            if hasattr(obj_var, 'type_hint') and obj_var.type_hint:
                cls_name = obj_var.type_hint
                mangled = f"{cls_name}____getitem__"
                if mangled in self._class_methods.get(cls_name, set()):
                    v = self._current_func.new_var("getitem")
                    v.type = expr.resolved_type
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.CALL, dest=v,
                        lhs=MirOperand(kind='const', value=mangled),
                        rhs=MirOperand(kind='const', value=[obj_var, idx_var]),
                    ))
                    return v, expr.resolved_type
            raise NotImplementedError("subscript lowering not implemented for this type")

        elif isinstance(expr, HirTupleLiteral):
            # Lower tuple literal to an alloca + stores; return pointer for now.
            tmp_var = mf.new_var("tuple")
            tmp_var.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ALLOCA, dest=tmp_var,
            ))
            elem_types = []
            if isinstance(expr.resolved_type, HirTupleType):
                elem_types = expr.resolved_type.elements
            for idx, element in enumerate(expr.elements):
                elem_val, elem_type = self._lower_expr(element)
                elem_t = elem_types[idx] if idx < len(elem_types) else elem_type
                gep_var = self._current_func.new_var("tup_gep")
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.GEP, dest=gep_var,
                    lhs=MirOperand(kind='var', value=tmp_var),
                    rhs=MirOperand(kind='const', value=idx),
                ))
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=elem_val),
                    rhs=MirOperand(kind='var', value=gep_var),
                ))
            return tmp_var, expr.resolved_type

        elif isinstance(expr, HirListLiteral):
            list_type = self._canonical_type(expr.resolved_type)
            if not isinstance(list_type, HirListType):
                raise TypeError(f"Expected list type, got {list_type}")
            values = []
            for element in expr.elements:
                elem_val, _ = self._lower_expr(element)
                values.append(elem_val)
            v = self._current_func.new_var("list")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LIST_NEW,
                dest=v,
                rhs=MirOperand(kind='const', value={
                    "elem_type": list_type.inner,
                    "values": values,
                }),
            ))
            return v, expr.resolved_type

        elif isinstance(expr, HirDictLiteral):
            dict_type = self._canonical_type(expr.resolved_type)
            if not isinstance(dict_type, HirDictType):
                raise TypeError(f"Expected dict type, got {dict_type}")
            entries = []
            for key, value in expr.entries:
                key_val, _ = self._lower_expr(key)
                value_val, _ = self._lower_expr(value)
                entries.append((key_val, value_val))
            v = self._current_func.new_var("dict")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.DICT_NEW,
                dest=v,
                rhs=MirOperand(kind='const', value={
                    "key_type": dict_type.key,
                    "value_type": dict_type.value,
                    "entries": entries,
                }),
            ))
            return v, expr.resolved_type

        elif isinstance(expr, HirSetLiteral):
            set_type = self._canonical_type(expr.resolved_type)
            if not isinstance(set_type, HirSetType):
                raise TypeError(f"Expected set type, got {set_type}")
            values = []
            for element in expr.elements:
                elem_val, _ = self._lower_expr(element)
                values.append(elem_val)
            v = self._current_func.new_var("set")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.SET_NEW,
                dest=v,
                rhs=MirOperand(kind='const', value={
                    "elem_type": set_type.inner,
                    "values": values,
                }),
            ))
            return v, expr.resolved_type

        elif isinstance(expr, HirArrayConsExpr):
            tmp_var = mf.new_var("array")
            tmp_var.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ALLOCA, dest=tmp_var,
            ))
            for idx, element in enumerate(expr.elements):
                elem_val, _ = self._lower_expr(element)
                elem_addr = self._current_func.new_var("arr_gep")
                elem_addr.type = expr.element_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.GEP, dest=elem_addr,
                    lhs=MirOperand(kind='var', value=tmp_var),
                    rhs=MirOperand(kind='const', value=idx),
                ))
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=elem_val),
                    rhs=MirOperand(kind='var', value=elem_addr),
                ))
            if expr.default_initialized:
                size = self._array_size(expr.resolved_type)
                for idx in range(size):
                    elem_val = self._zero_value(mf, expr.element_type)
                    elem_addr = self._current_func.new_var("arr_gep")
                    elem_addr.type = expr.element_type
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.GEP, dest=elem_addr,
                        lhs=MirOperand(kind='var', value=tmp_var),
                        rhs=MirOperand(kind='const', value=idx),
                    ))
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind='var', value=elem_val),
                        rhs=MirOperand(kind='var', value=elem_addr),
                    ))
            return tmp_var, expr.resolved_type

        elif isinstance(expr, HirVariantConsExpr):
            value_var, _ = self._lower_expr(expr.value)
            v = self._current_func.new_var("variant")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VARIANT_NEW,
                dest=v,
                lhs=MirOperand(kind='var', value=value_var),
                rhs=MirOperand(kind='const', value={
                    "variant_type": expr.variant_type,
                    "selected_index": expr.selected_index,
                    "value_type": expr.value.resolved_type,
                }),
            ))
            return v, expr.resolved_type
        
        elif isinstance(expr, HirRefExpr):
            return self._lower_lvalue_addr(expr.target), expr.resolved_type
        
        elif isinstance(expr, HirCrefExpr):
            return self._lower_lvalue_addr(expr.target), expr.resolved_type

        elif isinstance(expr, HirCrefLoadExpr):
            ref_var, _ = self._lower_expr(expr.source)
            v = self._current_func.new_var("cref_load")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=v,
                lhs=MirOperand(kind='var', value=ref_var),
            ))
            return v, expr.resolved_type

        elif isinstance(expr, HirVrefExpr):
            target_expr = expr.target
            if isinstance(target_expr, HirNameRef):
                alloc = self._var_map.get(target_expr.name)
                if alloc:
                    obj_var = alloc
                    actual_type = target_expr.resolved_type
                    if isinstance(actual_type, HirRefType):
                        actual_type = actual_type.inner
                    v = self._current_func.new_var("vref")
                    v.type = expr.resolved_type
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.VREF_CONSTRUCT,
                        dest=v,
                        lhs=MirOperand(kind='var', value=obj_var),
                        rhs=MirOperand(kind='const', value={
                            "target_type": expr.target_type,
                            "actual_type": actual_type,
                        }),
                    ))
                    return v, expr.resolved_type
            obj_var, _ = self._lower_expr(target_expr)
            v = self._current_func.new_var("vref")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VREF_CONSTRUCT,
                dest=v,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "target_type": expr.target_type,
                    "actual_type": target_expr.resolved_type,
                }),
            ))
            return v, expr.resolved_type

        elif isinstance(expr, HirUnsafeCastExpr):
            src_var, _ = self._lower_expr(expr.value)
            if isinstance(getattr(expr.value, "resolved_type", None), HirVrefType):
                v = self._current_func.new_var("vref_obj")
                v.type = expr.resolved_type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.VREF_CALL,
                    dest=v,
                    lhs=MirOperand(kind='var', value=src_var),
                    rhs=MirOperand(kind='const', value={
                        "extract_object": True,
                    }),
                ))
                return v, expr.resolved_type
            src_var.type = expr.resolved_type
            return src_var, expr.resolved_type

        elif isinstance(expr, HirNewExpr):
            class_name = self._class_name_from_type(expr.target_type)
            if class_name is None:
                raise TypeError("new currently supports only class types")
            ctor = getattr(expr, "resolved_ctor", None)
            ctor_args = list(expr.args)
            if ctor is not None:
                ctor_args = self._complete_call_args(ctor, ctor_args, expr.kwargs, skip_self=True)
            lowered_args = []
            for arg in ctor_args:
                av, _ = self._lower_expr(arg)
                lowered_args.append(av)
            v = self._current_func.new_var("newobj")
            v.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.NEW_OBJECT,
                dest=v,
                rhs=MirOperand(kind='const', value={
                    "class_name": class_name,
                    "args": lowered_args,
                    "ctor": ctor,
                }),
            ))
            return v, expr.resolved_type
        
        raise NotImplementedError(f"Unsupported expression during MIR lowering: {type(expr).__name__}")

    def _lower_slice_subscript(self, expr: HirSubscript) -> tuple[MirVar, Any]:
        obj_type = self._canonical_type(expr.obj.resolved_type)
        if not isinstance(obj_type, HirListType):
            raise NotImplementedError("slice subscript lowering is currently implemented only for list[T]")
        idx = expr.index
        if not isinstance(idx, HirSlice):
            raise TypeError("expected HirSlice")
        list_var, _ = self._lower_expr(expr.obj)
        start_var = self._lower_slice_part(idx.start, 0)
        stop_var = self._lower_slice_part(idx.stop, 0)
        step_var = self._lower_slice_part(idx.step, 1)
        v = self._current_func.new_var("list_slice")
        v.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LIST_SLICE,
            dest=v,
            lhs=MirOperand(kind='var', value=list_var),
            rhs=MirOperand(kind='const', value={
                "start": start_var,
                "stop": stop_var,
                "step": step_var,
                "has_start": idx.start is not None,
                "has_stop": idx.stop is not None,
            }),
        ))
        return v, expr.resolved_type

    def _lower_slice_part(self, expr: HirExpression | None, default_value: int) -> MirVar:
        if expr is not None:
            value, _ = self._lower_expr(expr)
            return value
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        v = self._current_func.new_var("slice_default")
        v.type = int64_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=v,
            lhs=MirOperand(kind='const', value=default_value, type=int64_type),
            rhs=MirOperand(kind='const', value=0, type=int64_type),
        ))
        return v

    def _lower_slice_assign(self, target: HirSubscript, value: MirVar) -> bool:
        obj_type = self._canonical_type(target.obj.resolved_type)
        if not isinstance(obj_type, HirListType):
            return False
        idx = target.index
        if not isinstance(idx, HirSlice):
            return False
        list_var, _ = self._lower_expr(target.obj)
        start_var = self._lower_slice_part(idx.start, 0)
        stop_var = self._lower_slice_part(idx.stop, 0)
        step_var = self._lower_slice_part(idx.step, 1)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LIST_SET_SLICE,
            lhs=MirOperand(kind='var', value=list_var),
            rhs=MirOperand(kind='const', value={
                "start": start_var,
                "stop": stop_var,
                "step": step_var,
                "has_start": idx.start is not None,
                "has_stop": idx.stop is not None,
                "replacement": value,
            }),
        ))
        return True

    def _lower_lvalue_addr(self, expr: HirExpression) -> MirVar:
        if isinstance(expr, HirCrefLoadExpr):
            ref_var, _ = self._lower_expr(expr.source)
            return ref_var

        if isinstance(expr, HirNameRef):
            alloc = self._var_map.get(expr.name)
            if alloc:
                return alloc
            for p in self._current_func.params:
                if p.name == f"%{expr.name}":
                    return p
            raise NameError(f"Unknown lvalue during MIR lowering: {expr.name}")

        if isinstance(expr, HirAttr):
            obj_var, _ = self._lower_expr(expr.obj)
            field_idx = self._get_field_idx(expr)
            gep_var = self._current_func.new_var("lvalue_gep")
            gep_var.type = expr.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP, dest=gep_var,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value=field_idx),
            ))
            return gep_var

        if isinstance(expr, HirCall) and len(expr.args) == 0:
            ref_var, _ = self._lower_expr(expr.callee)
            return ref_var

        if isinstance(expr, HirSubscript):
            elem_addr = self._lower_subscript_addr(expr)
            if elem_addr is not None:
                return elem_addr
            raise NotImplementedError("ref/cref subscript lvalue lowering is not implemented for this type")

        raise NotImplementedError(f"unsupported lvalue target: {type(expr).__name__}")

    def _lower_subscript_addr(self, expr: HirSubscript) -> MirVar | None:
        if isinstance(expr.index, HirSlice):
            raise NotImplementedError("slice subscript lowering not implemented yet")
        obj_type = self._canonical_type(expr.obj.resolved_type)
        if isinstance(obj_type, HirArrayType):
            obj_var = self._lower_lvalue_addr(expr.obj)
            idx_var, _ = self._lower_expr(expr.index)
            elem_addr = self._current_func.new_var("arr_elem")
            elem_addr.type = obj_type.inner
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP,
                dest=elem_addr,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='var', value=idx_var),
            ))
            return elem_addr

        if isinstance(obj_type, HirTupleType):
            if not isinstance(expr.index, HirLiteral) or expr.index.kind != 'int':
                raise NotImplementedError("tuple subscript lowering requires a compile-time integer index")
            idx = int(expr.index.value)
            if idx < 0 or idx >= len(obj_type.elements):
                raise IndexError(f"tuple index {idx} out of bounds")
            obj_var = self._lower_lvalue_addr(expr.obj)
            elem_addr = self._current_func.new_var("tuple_elem")
            elem_addr.type = obj_type.elements[idx]
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP,
                dest=elem_addr,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value=idx),
            ))
            return elem_addr

        if isinstance(obj_type, HirListType):
            obj_var, _ = self._lower_expr(expr.obj)
            idx_var, _ = self._lower_expr(expr.index)
            elem_addr = self._current_func.new_var("list_elem")
            elem_addr.type = obj_type.inner
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LIST_GET_ADDR,
                dest=elem_addr,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "elem_type": obj_type.inner,
                    "index": idx_var,
                }),
            ))
            return elem_addr

        if isinstance(obj_type, HirDictType):
            obj_var, _ = self._lower_expr(expr.obj)
            key_var, _ = self._lower_expr(expr.index)
            value_addr = self._current_func.new_var("dict_value")
            value_addr.type = obj_type.value
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.DICT_GET_ADDR,
                dest=value_addr,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value={
                    "key_type": obj_type.key,
                    "value_type": obj_type.value,
                    "key": key_var,
                }),
            ))
            return value_addr

        obj_var, _ = self._lower_expr(expr.obj)
        idx_var, _ = self._lower_expr(expr.index)
        if hasattr(obj_var, 'type_hint') and obj_var.type_hint:
            cls_name = obj_var.type_hint
            mangled = f"{cls_name}____setitem__"
            if mangled in self._class_methods.get(cls_name, set()):
                return None
        return None
    
    def _map_binop(self, op: str) -> Opcode:
        mapping = {
            '+': Opcode.ADD, '-': Opcode.SUB,
            '*': Opcode.MUL, '/': Opcode.DIV,
            '//': Opcode.IDIV, '%': Opcode.MOD,
            '==': Opcode.CMP_EQ, '!=': Opcode.CMP_NE,
            '<': Opcode.CMP_LT, '<=': Opcode.CMP_LE,
            '>': Opcode.CMP_GT, '>=': Opcode.CMP_GE,
            'and': Opcode.AND, 'or': Opcode.OR,
            '&': Opcode.AND, '|': Opcode.OR, '^': Opcode.XOR,
            '<<': Opcode.SHL, '>>': Opcode.SHR,
        }
        return mapping.get(op, Opcode.ADD)

    def _get_binop_struct_hint(self, expr: HirBinOp) -> str | None:
        """Pre-detect if a binop will dispatch to operator overloading."""
        method_name = self._get_operator_method(expr.op)
        if not method_name:
            return None
        if isinstance(expr.left, HirNameRef):
            lalloc = self._var_map.get(expr.left.name)
            if lalloc and hasattr(lalloc, 'type_hint') and lalloc.type_hint:
                return lalloc.type_hint
        return None
    
    def _get_operator_method(self, op: str) -> str | None:
        """Map operator to __method__ name."""
        op_methods = {
            '+': '__add__', '-': '__sub__', '*': '__mul__', '/': '__div__',
            '//': '__truncdiv__', '%': '__mod__',
            '==': '__eq__', '!=': '__ne__', '<': '__lt__', '<=': '__le__',
            '>': '__gt__', '>=': '__ge__',
            '[': '__getitem__',
        }
        return op_methods.get(op)

    def _emit_grounded_call(self, name: str, args: list[HirExpression]) -> MirVar:
        """Emit a MIR CALL to a grounded extern function."""
        lowered_args = [self._lower_expr(a)[0] for a in args]
        v = self._current_func.new_var("gcall")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL, dest=v,
            lhs=MirOperand(kind='const', value=name),
            rhs=MirOperand(kind='const', value=lowered_args),
        ))
        return v
