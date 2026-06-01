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


class MirLowerer:
    """Lower HIR to MIR."""
    
    def __init__(self):
        self._current_func: MirFunction | None = None
        self._current_block: MirBasicBlock | None = None
        self._var_map: dict[str, MirVar] = {}  # HIR var name → MIR var
        self._class_fields: dict[str, dict[str, int]] = {}  # class → {field: idx}
        self._class_methods: dict[str, set[str]] = {}  # class → mangled method names
        self._classes: dict[str, HirClass] = {}
        self._loop_stack: list[dict] = []  # {merge_label, continue_label}
        self._nested_functions: list[MirFunction] = []  # collected nested MIR functions
        self._struct_vars: list[tuple[str, str]] = []  # (var_name, class_name) for RAII cleanup
        self._scope_stack: list[int] = []  # lengths of _struct_vars at scope entry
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
        self._struct_vars = []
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
        self._struct_vars = []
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
        """Emit RAII destructor calls for constructed values that define __del__."""
        if not self._current_func or not self._current_block:
            return
        for var_name, cls_name in reversed(self._struct_vars):
            mangled_dtor = f"{cls_name}____del__"
            if mangled_dtor not in self._class_methods.get(cls_name, set()):
                continue
            alloc = self._var_map.get(var_name)
            if not alloc:
                continue
            dtor_call = self._current_func.new_var("dtor")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL, dest=dtor_call,
                lhs=MirOperand(kind='const', value=mangled_dtor),
                rhs=MirOperand(kind='const', value=[alloc]),
            ))

    def _enter_scope(self):
        """Mark the current _struct_vars length before entering a new scope."""
        self._scope_stack.append(len(self._struct_vars))

    def _leave_scope(self):
        """Emit destructors for struct vars created in the current scope, then pop."""
        if not self._scope_stack or not self._current_block:
            return
        saved_len = self._scope_stack.pop()
        current_len = len(self._struct_vars)
        if current_len <= saved_len:
            return
        # Emit destructors in reverse construction order for this scope
        for idx in range(current_len - 1, saved_len - 1, -1):
            var_name, cls_name = self._struct_vars[idx]
            mangled_dtor = f"{cls_name}____del__"
            if mangled_dtor not in self._class_methods.get(cls_name, set()):
                continue
            alloc = self._var_map.get(var_name)
            if not alloc:
                continue
            dtor_call = self._current_func.new_var("dtor")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALL, dest=dtor_call,
                lhs=MirOperand(kind='const', value=mangled_dtor),
                rhs=MirOperand(kind='const', value=[alloc]),
            ))
        # Remove the vars that went out of scope
        del self._struct_vars[saved_len:current_len]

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
            self._lower_raise(stmt)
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

    def _is_ref_like_type(self, typ) -> bool:
        return isinstance(typ, (HirRefType, HirCrefType, HirUrefType, HirVrefType))
    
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

        self._struct_vars.append((decl.name, class_name))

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
            self._current_block.terminator = MirInstr(
                opcode=Opcode.RET,
                lhs=MirOperand(kind='var', value=val),
            )
        else:
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
    
    def _lower_assign(self, stmt: HirAssign):
        val, val_type = self._lower_expr(stmt.value)
        if isinstance(stmt.target, HirTupleLiteral):
            self._lower_tuple_destructure(stmt, val, val_type)
            return
        if isinstance(stmt.target, HirSubscript):
            if isinstance(stmt.target.index, HirSlice):
                raise NotImplementedError("slice assignment lowering not implemented yet")
            obj_var, _ = self._lower_expr(stmt.target.obj)
            idx_var, _ = self._lower_expr(stmt.target.index)
            if hasattr(obj_var, 'type_hint') and obj_var.type_hint:
                cls_name = obj_var.type_hint
                mangled = f"{cls_name}____setitem__"
                if mangled in self._class_methods.get(cls_name, set()):
                    call_v = self._current_func.new_var("setitem")
                    self._current_block.instructions.append(MirInstr(
                        opcode=Opcode.CALL, dest=call_v,
                        lhs=MirOperand(kind='const', value=mangled),
                        rhs=MirOperand(kind='const', value=[obj_var, idx_var, val]),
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
        mf = self._current_func
        
        is_range = (isinstance(stmt.iterable, HirCall) and
                    isinstance(stmt.iterable.callee, HirNameRef) and
                    stmt.iterable.callee.name == 'range' and
                    len(stmt.iterable.args) >= 1)
        
        if is_range:
            self._lower_for_range(stmt)
        else:
            self._lower_for_general(stmt)
    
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
        alloc = MirVar(name=f"%{loop_var}_addr")
        mf.locals.append(alloc)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        self._var_map[loop_var] = alloc
        
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=start_val),
            rhs=MirOperand(kind='var', value=alloc)))
        
        cond_block = mf.new_block("for_cond")
        body_block = mf.new_block("for_body")
        merge_block = mf.new_block("for_merge")
        self._loop_stack.append({'merge': merge_block.label, 'continue': cond_block.label})
        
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
            load2 = mf.new_var("load")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD, dest=load2, lhs=MirOperand(kind='var', value=alloc)))
            inc_v = mf.new_var("inc")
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
    
    def _lower_for_general(self, stmt: HirFor):
        """General iterator-based for loop using __iter__/__next__ with StopIteration."""
        mf = self._current_func
        merge_block = mf.new_block("for_merge")
        cond_block = mf.new_block("for_cond")
        body_block = mf.new_block("for_body")
        
        self._loop_stack.append({'merge': merge_block.label, 'continue': cond_block.label})
        
        # Alloca for loop variable
        loop_var = stmt.target
        alloc = MirVar(name=f"%{loop_var}_addr")
        mf.locals.append(alloc)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        self._var_map[loop_var] = alloc
        
        # iter_var = iterable.__iter__()
        iterable_var, _ = self._lower_expr(stmt.iterable)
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
                v = self._current_func.new_var("load")
                v.type = expr.resolved_type or alloc.type
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.LOAD, dest=v,
                    lhs=MirOperand(kind='var', value=alloc),
                ))
                return v, None
            raise NameError(f"Unknown variable during MIR lowering: {expr.name}")
        
        elif isinstance(expr, HirBinOp):
            # Check for operator overloading on left operand
            lv, _ = self._lower_expr(expr.left)
            rv, _ = self._lower_expr(expr.right)
            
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

                # Constructor call in expression context: Vec(args)
                if expr.callee.resolved_def and isinstance(expr.callee.resolved_def, HirClass):
                    class_name = callee_name
                    struct_var = self._current_func.new_var(f"{class_name}_ctor")
                    struct_var.type = expr.resolved_type
                    struct_var.type_hint = class_name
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
            # Static isinstance for currently supported primitive/class types.
            self._lower_expr(expr.expr)
            result = 1 if self._type_matches(expr.expr.resolved_type, expr.type) else 0
            v = self._current_func.new_var("is_inst")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD, dest=v,
                lhs=MirOperand(kind='const', value=result), rhs=MirOperand(kind='const', value=0)))
            return v, None
        
        elif isinstance(expr, HirTypeExpr):
            self._lower_expr(expr.expr)
            type_id = self._type_id(expr.expr.resolved_type)
            v = self._current_func.new_var("type_id")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ADD, dest=v,
                lhs=MirOperand(kind='const', value=type_id), rhs=MirOperand(kind='const', value=0)))
            return v, None
        
        elif isinstance(expr, HirHasattr):
            obj_var, _ = self._lower_expr(expr.obj)
            result = 0
            if hasattr(obj_var, 'type_hint') and obj_var.type_hint:
                cls_name = obj_var.type_hint
                fields = self._class_fields.get(cls_name, {})
                if expr.name in fields:
                    result = 1
                methods = self._class_methods.get(cls_name, set())
                if expr.name in methods or f"{cls_name}__{expr.name}" in methods:
                    result = 1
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
                raise NotImplementedError("slice subscript lowering not implemented yet")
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
        
        elif isinstance(expr, HirRefExpr):
            # ref(x) → get address of x (the alloca pointer, not the loaded value)
            target_expr = expr.target
            if isinstance(target_expr, HirNameRef):
                alloc = self._var_map.get(target_expr.name)
                if alloc:
                    return alloc, None
                for p in self._current_func.params:
                    if p.name == f"%{target_expr.name}":
                        return p, None
            obj_var, _ = self._lower_expr(target_expr)
            return obj_var, None
        
        elif isinstance(expr, HirCrefExpr):
            # cref(x): same as ref but auto-deref on access
            target_expr = expr.target
            if isinstance(target_expr, HirNameRef):
                alloc = self._var_map.get(target_expr.name)
                if alloc:
                    return alloc, None
            obj_var, _ = self._lower_expr(target_expr)
            return obj_var, None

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
        
        raise NotImplementedError(f"Unsupported expression during MIR lowering: {type(expr).__name__}")
    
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

    def _type_matches(self, actual: HirType | None, expected: HirType | None) -> bool:
        """Static type compatibility used by the current isinstance implementation."""
        if actual is None or expected is None:
            return False
        actual = self._canonical_type(actual)
        expected = self._canonical_type(expected)
        if isinstance(actual, HirPrimitiveType) and isinstance(expected, HirPrimitiveType):
            return actual.kind == expected.kind
        if isinstance(actual, HirUnresolvedType) and isinstance(expected, HirUnresolvedType):
            if actual.name == expected.name:
                return True
            return self._is_subclass_name(actual.name, expected.name)
        return repr(actual) == repr(expected)

    def _canonical_type(self, typ: HirType) -> HirType:
        if isinstance(typ, HirUnresolvedType) and typ.name in ('None', 'NoneType'):
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        if isinstance(typ, HirVrefType):
            typ.inner = self._canonical_type(typ.inner)
            return typ
        return typ

    def _is_subclass_name(self, cls_name: str, base_name: str) -> bool:
        # Full inheritance metadata is not wired through MIR yet.
        return cls_name == base_name

    def _type_id(self, typ: HirType | None) -> int:
        """Stable compile-time type id for the current static type model."""
        if typ is None:
            name = 'unknown'
        elif isinstance(typ, HirPrimitiveType):
            name = typ.kind.name.lower()
        elif isinstance(typ, HirUnresolvedType):
            name = typ.name
        else:
            name = repr(typ)
        result = 1469598103934665603
        for ch in name:
            result ^= ord(ch)
            result *= 1099511628211
            result &= 0x7fffffffffffffff
        return result
    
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
    
    def _primitive_method_target(self, obj_type, method_name: str):
        if not isinstance(obj_type, HirPrimitiveType):
            return False
        return self._grounding.primitive_method(obj_type.kind.name.lower(), method_name)
    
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

    def _primitive_binop_target(self, expr: HirBinOp):
        method_name = self._get_operator_method(expr.op)
        if method_name not in {'__add__', '__sub__', '__mul__', '__truncdiv__', '__div__'}:
            return None
        left_type = self._primitive_type_name(expr.left.resolved_type)
        right_type = self._primitive_type_name(expr.right.resolved_type)
        if left_type is None or right_type is None:
            return None
        target = self._grounding.primitive_method_function(left_type, method_name, (right_type,))
        if target is False or target is None:
            return None
        return target

    def _primitive_type_name(self, typ) -> str | None:
        if isinstance(typ, HirPrimitiveType):
            return typ.kind.name.lower()
        return None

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
