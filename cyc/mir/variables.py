"""MIR lowering helpers for variable declarations and constructors."""

from __future__ import annotations

from cyc.hir.nodes import *
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class VariableLoweringMixin:
    """Lower variable declarations and constructor-backed locals."""
    def _lower_var_decl(self, decl: HirVarDecl):
        if getattr(decl, "_function_alias", None) is not None:
            return

        mf = self._current_func
        if getattr(decl, '_is_redefinition', False):
            if decl.initializer:
                val, _ = self._lower_expr(decl.initializer)
                alloc = self._var_map.get(decl.name)
                if alloc is None:
                    target = getattr(decl, "_redefined_target", None)
                    if isinstance(target, HirVarDecl) and getattr(target, "is_global", False):
                        alloc = self._module_global_for_decl(target)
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
        storage_type = self._dict_view_storage_type(decl_type)
        alloc_var = MirVar(name=f"%{decl.name}_addr", type=storage_type, type_hint=struct_hint)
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

    def _dict_view_storage_type(self, typ):
        typ = self._canonical_type(typ)
        if self._is_dict_view_type(typ):
            return HirDictType(key=typ.key, value=typ.value)
        return typ

    def _is_ref_like_type(self, typ) -> bool:
        return isinstance(typ, (HirRefType, HirCrefType, HirUrefType, HirVrefType))

    def _lower_ctor_var_decl(self, decl: HirVarDecl):
        """Lower a constructor call: p = Point(args)."""
        mf = self._current_func
        call = decl.initializer
        class_name = call.callee.name

        self._cleanup_vars.append(("class", decl.name, class_name))

        alloc_var = MirVar(name=f"%{decl.name}_addr", type_hint=class_name)
        mf.locals.append(alloc_var)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA, dest=alloc_var,
        ))
        self._var_map[decl.name] = alloc_var

        ctor = self._resolved_constructor_for_call(call)
        self._emit_constructor_call(
            class_name=class_name,
            self_var=alloc_var,
            ctor=ctor,
            args=self._lower_constructor_arg_exprs(ctor, call),
        )
