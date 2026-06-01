"""MIR → LLVM IR code generation using llvmlite."""

import sys
import llvmlite.ir as ll
import llvmlite.binding as llvm
from cyc.grounding.grounding_space import all_grounded_functions, grounding_for_module
from cyc.codegen.containers import ContainerCodegenMixin
from cyc.codegen.variant import VariantCodegenMixin
from cyc.codegen.vref import VrefCodegenMixin
from cyc.mir.ir import (
    MirModule, MirFunction, MirBasicBlock, MirInstr, MirVar, MirOperand, Opcode,
)
from cyc.hir.nodes import (
    HirPrimitiveType, PrimitiveKind, HirFunction, HirAssign, HirAttr,
    HirNameRef, HirClass, HirUnresolvedType, HirRefType, HirCrefType,
    HirUrefType, HirVrefType, HirConstType, HirFuncType, HirTupleType, HirArrayType,
    HirVariantType, HirUnionType,
    HirListType, HirDictType, HirSetType,
)


class LLVMCodeGen(ContainerCodegenMixin, VrefCodegenMixin, VariantCodegenMixin):
    """Generate LLVM IR from MIR."""
    
    def __init__(self, module_name: str = "main"):
        self._llvm_module = ll.Module(name=module_name)
        self._llvm_module.triple = llvm.get_default_triple()
        self._var_cache: dict[str, ll.Value] = {}
        self._block_cache: dict[str, ll.Block] = {}
        self._func_cache: dict[str, ll.Function] = {}
        self._class_types: dict[str, ll.Type] = {}
        self._hir_classes: list[HirClass] = []
        self._hir_class_map: dict[str, HirClass] = {}
        self._builder: ll.IRBuilder | None = None
        self._global_strs: list = []
        self._unsigned_values: set[str] = set()
        self._grounding = grounding_for_module(module_name)
        
        self._int64 = ll.IntType(64)
        self._int32 = ll.IntType(32)
        self._int8 = ll.IntType(8)
        self._int1 = ll.IntType(1)
        self._double = ll.DoubleType()
        self._void = ll.VoidType()
        self._ptr = ll.PointerType(self._int64)
        
        # str type: {i8*, i64}
        self._str_type = ll.LiteralStructType([ll.PointerType(self._int8), self._int64])
        self._vfn_ptr_type = ll.PointerType(self._int8)
        self._vtable_type = ll.LiteralStructType([ll.PointerType(self._vfn_ptr_type), self._int64])
        self._vref_type = ll.LiteralStructType([ll.PointerType(self._int8), ll.PointerType(self._vtable_type)])
        
        self._declare_externs()
    
    @property
    def module(self) -> ll.Module:
        return self._llvm_module
    
    def generate(self, mir: MirModule) -> ll.Module:
        """Generate LLVM IR for entire MIR module."""
        # First pass: declare all struct types
        for cls in self._hir_classes:
            self._declare_class_type(cls)
        # Pass 1: declare all function stubs
        for func in mir.functions:
            self._declare_function(func)
        # Pass 2: generate function bodies
        for func in mir.functions:
            self._generate_function(func)
        return self._llvm_module
    
    def set_hir_classes(self, classes: list):
        """Set HIR class definitions for type generation."""
        self._hir_classes = classes
        self._hir_class_map = {cls.name: cls for cls in classes}

    def _llvm_type_name(self, name: str):
        mapping = {
            'int8': self._int8,
            'uint8': self._int8,
            'int16': ll.IntType(16),
            'uint16': ll.IntType(16),
            'int32': self._int32,
            'uint32': self._int32,
            'int64': self._int64,
            'uint64': self._int64,
            'float32': ll.FloatType(),
            'float64': self._double,
            'bool': self._int1,
            'str': self._str_type,
            'None': self._void,
            'NoneType': self._void,
        }
        return mapping.get(name, self._int64)
    
    def _declare_externs(self):
        """Declare external C support functions."""
        # str type: {i8*, i64} LLVM struct
        str_t = ll.LiteralStructType([ll.PointerType(self._int8), self._int64])
        self._str_llvm_type = str_t

        for grounded in all_grounded_functions():
            ll.Function(self._llvm_module, ll.FunctionType(self._llvm_type_name(grounded.return_type), [self._llvm_type_name(t) for t in grounded.params]), grounded.c_symbol or grounded.name)

        # malloc
        ll.Function(self._llvm_module,
            ll.FunctionType(ll.PointerType(self._int64), [self._int64]), "malloc")
        ll.Function(self._llvm_module,
            ll.FunctionType(ll.PointerType(self._int8), [self._int64, self._int64]), "cy_alloc")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._void, [ll.PointerType(self._int8)]), "cy_dealloc")
        ll.Function(self._llvm_module,
            ll.FunctionType(ll.PointerType(self._int8), [self._int64]), "cy_list_create")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._void, [ll.PointerType(self._int8)]), "cy_list_free")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._void, [ll.PointerType(self._int8), ll.PointerType(self._int8)]), "cy_list_append")
        ll.Function(self._llvm_module,
            ll.FunctionType(ll.PointerType(self._int8), [ll.PointerType(self._int8), self._int64]), "cy_list_get_ref")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._int64, [ll.PointerType(self._int8)]), "cy_list_len")
        ll.Function(self._llvm_module,
            ll.FunctionType(ll.PointerType(self._int8), [
                ll.PointerType(self._int8), self._int64, self._int64,
                self._int64, self._int64, self._int64,
            ]), "cy_list_slice")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._void, [
                ll.PointerType(self._int8), self._int64, self._int64,
                self._int64, self._int64, self._int64, ll.PointerType(self._int8),
            ]), "cy_list_set_slice")
        ll.Function(self._llvm_module,
            ll.FunctionType(ll.PointerType(self._int8), [self._int64, self._int64, self._int64]), "cy_dict_create")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._void, [ll.PointerType(self._int8)]), "cy_dict_free")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._void, [
                ll.PointerType(self._int8), ll.PointerType(self._int8), ll.PointerType(self._int8)
            ]), "cy_dict_set")
        ll.Function(self._llvm_module,
            ll.FunctionType(ll.PointerType(self._int8), [
                ll.PointerType(self._int8), ll.PointerType(self._int8)
            ]), "cy_dict_get_ref")
        ll.Function(self._llvm_module,
            ll.FunctionType(ll.PointerType(self._int8), [
                ll.PointerType(self._int8), self._int64
            ]), "cy_dict_key_ref")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._int64, [ll.PointerType(self._int8), ll.PointerType(self._int8)]), "cy_dict_contains")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._int64, [ll.PointerType(self._int8), ll.PointerType(self._int8)]), "cy_dict_remove")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._int64, [ll.PointerType(self._int8)]), "cy_dict_len")
        ll.Function(self._llvm_module,
            ll.FunctionType(ll.PointerType(self._int8), [self._int64, self._int64]), "cy_set_create")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._void, [ll.PointerType(self._int8)]), "cy_set_free")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._void, [ll.PointerType(self._int8), ll.PointerType(self._int8)]), "cy_set_add")
        ll.Function(self._llvm_module,
            ll.FunctionType(ll.PointerType(self._int8), [
                ll.PointerType(self._int8), self._int64
            ]), "cy_set_elem_ref")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._int64, [ll.PointerType(self._int8), ll.PointerType(self._int8)]), "cy_set_contains")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._int64, [ll.PointerType(self._int8), ll.PointerType(self._int8)]), "cy_set_remove")
        ll.Function(self._llvm_module,
            ll.FunctionType(self._int64, [ll.PointerType(self._int8)]), "cy_set_len")
        ll.Function(self._llvm_module, ll.FunctionType(self._void, []), "cy_panic_null_ref")
    
    def _declare_class_type(self, cls):
        """Declare LLVM struct type for a class. Also handles inheritance."""
        from cyc.hir.nodes import HirFunction, HirAssign
        field_types = []
        
        # Collect fields from __init__ (including inherited)
        classes_to_scan = [cls]
        if hasattr(cls, '_base_class') and cls._base_class:
            classes_to_scan.append(cls._base_class)
        
        for scan_cls in classes_to_scan:
            for member in scan_cls.members:
                is_init = (isinstance(member, HirFunction) and 
                           (member.name == '__init__' or member.name.endswith('____init__')))
                if is_init:
                    for stmt in member.body:
                        if isinstance(stmt, HirAssign):
                            target = stmt.target
                            if hasattr(target, 'obj') and hasattr(target.obj, 'name') and target.obj.name == 'self':
                                field_types.append(self._int64)
        
        if not field_types:
            field_types = [self._int64]
        struct_type = ll.LiteralStructType(field_types)
        self._class_types[cls.name] = struct_type
    
    def _declare_function(self, func: MirFunction):
        """Declare LLVM function stub (for forward references)."""
        is_method = '__' in func.name and func.name not in self._func_cache
        struct_type = None
        if is_method:
            cls_name = func.name.split('__')[0]
            struct_type = self._class_types.get(cls_name)
        
        ret_type = self._void
        if func.return_type is not None:
            ret_type = self._llvm_type(func.return_type)
            # Check if return type is a class (struct)
            if isinstance(func.return_type, HirUnresolvedType) and func.return_type.name in self._class_types:
                ret_type = self._class_types[func.return_type.name]
        if is_method and 'init' in func.name.lower():
            ret_type = self._void
        
        param_types = []
        for i, param in enumerate(func.params):
            if i == 0 and is_method and struct_type:
                param_types.append(ll.PointerType(struct_type))
            elif param.type_hint and param.type_hint in self._class_types:
                param_types.append(ll.PointerType(self._class_types[param.type_hint]))
            elif param.type is not None:
                param_types.append(self._llvm_type(param.type))
            else:
                param_types.append(self._int64)
        
        llvm_func_type = ll.FunctionType(ret_type, param_types)
        llvm_func = ll.Function(self._llvm_module, llvm_func_type, func.name)
        self._func_cache[func.name] = llvm_func
    
    def _generate_function(self, func: MirFunction):
        """Translate a MIR function body to LLVM IR."""
        llvm_func = self._func_cache.get(func.name)
        if not llvm_func:
            self._declare_function(func)
            llvm_func = self._func_cache.get(func.name)
        if not llvm_func:
            return
        
        # Create entry block
        entry = llvm_func.append_basic_block("entry")
        self._builder = ll.IRBuilder(entry)
        self._var_cache = {}
        self._block_cache = {}
        self._block_cache["entry"] = entry
        
        # Map parameters: record LLVM args for MIR to look up
        # Do NOT create allocas here — MIR ALLOCA/STORE instructions handle that
        for i, param in enumerate(func.params):
            arg = llvm_func.args[i]
            clean_name = param.name.lstrip('%')
            arg.name = clean_name
            # Store param value in cache so MIR STORE can find it
            self._var_cache[param.name] = arg
            self._mark_unsigned(arg, param.type)
        
        # Create remaining blocks
        for label, bb in func.blocks.items():
            if label != "entry":
                llvm_bb = llvm_func.append_basic_block(label)
                self._block_cache[label] = llvm_bb
        
        # Translate instructions block by block
        for label, bb in func.blocks.items():
            self._translate_block(llvm_func, bb)
        
        # If entry block has no terminator, add one
        if not entry.is_terminated:
            self._builder = ll.IRBuilder(entry)
            self._builder.ret_void()
    
    def _translate_block(self, llvm_func: ll.Function, bb: MirBasicBlock):
        llvm_bb = self._block_cache.get(bb.label)
        if not llvm_bb:
            return
        
        self._builder = ll.IRBuilder(llvm_bb)
        
        for instr in bb.instructions:
            self._translate_instr(instr)
        
        if bb.terminator:
            self._translate_terminator(bb.terminator)
        elif self._builder.block.is_terminated:
            pass  # already has terminator from br insertion
    
    def _translate_instr(self, instr: MirInstr):
        builder = self._builder
        
        if instr.opcode == Opcode.ALLOCA:
            var_name = instr.dest.name.strip('%')
            alloc_type = self._int64
            # Check type_hint on the MIR variable for struct type
            if hasattr(instr.dest, 'type_hint') and instr.dest.type_hint:
                cls_name = instr.dest.type_hint
                if cls_name in self._class_types:
                    alloc_type = self._class_types[cls_name]
            elif instr.dest.type is not None:
                alloc_type = self._llvm_type(instr.dest.type)
            result = builder.alloca(alloc_type, name=var_name)
            self._var_cache[instr.dest.name] = result
            self._mark_unsigned(result, instr.dest.type)
        
        elif instr.opcode == Opcode.STORE:
            src = self._get_operand(instr.lhs)
            dst = self._get_operand(instr.rhs)
            # If dst is an integer (ref value), cast to pointer first
            if isinstance(dst, ll.Value) and isinstance(dst.type, ll.IntType):
                self._trap_if_null(dst, "null_ref_store")
                dst = self._builder.inttoptr(dst, ll.PointerType(self._int64))
            elif self._is_nullable_ref_value(dst):
                self._trap_if_null(dst, "null_ref_store")
            # Type conversion for store
            if isinstance(src, ll.Value) and isinstance(dst, ll.Value):
                if hasattr(dst, 'type') and hasattr(dst.type, 'pointee'):
                    dst_pointee = dst.type.pointee
                    # aggregate pointer → aggregate value copy
                    if hasattr(src.type, 'pointee') and str(src.type.pointee) == str(dst_pointee):
                        src = self._builder.load(src, name="agg_copy")
                    if isinstance(src.type, ll.IntType) and isinstance(dst_pointee, ll.LiteralStructType) and str(dst_pointee) == str(self._vref_type):
                        src = ll.Constant(self._vref_type, None)
                    # ptr → int conversion
                    if isinstance(dst_pointee, ll.IntType) and hasattr(src.type, 'pointee'):
                        src = self._builder.ptrtoint(src, dst_pointee)
                    # int → ptr conversion
                    elif isinstance(src.type, ll.IntType) and hasattr(dst_pointee, 'pointee'):
                        src = self._builder.inttoptr(src, dst_pointee)
                    # ptr → ptr bitcast
                    elif hasattr(src.type, 'pointee') and src.type != dst_pointee:
                        src = self._builder.bitcast(src, dst_pointee)
                    # struct value → store to struct pointer
                    elif hasattr(src.type, 'elements') and hasattr(dst_pointee, 'elements'):
                        if str(src.type) == str(dst_pointee):
                            pass  # types match, store directly
                    elif src.type != dst_pointee:
                        src = self._coerce_value_to_type(src, dst_pointee)
                builder.store(src, dst)
            else:
                builder.store(src, dst)
        
        elif instr.opcode == Opcode.LOAD:
            ptr = self._get_operand(instr.lhs)
            # If ptr is an integer (ref value), cast to pointer first
            if isinstance(ptr.type, ll.IntType):
                self._trap_if_null(ptr, "null_ref_load")
                ptr = self._builder.inttoptr(ptr, ll.PointerType(self._int64))
            elif self._is_nullable_ref_value(ptr):
                self._trap_if_null(ptr, "null_ref_load")
            if isinstance(ptr, ll.AllocaInstr) or hasattr(ptr, 'type') and hasattr(ptr.type, 'pointee'):
                result = builder.load(ptr, name=instr.dest.name.strip('%'))
                self._mark_unsigned(result, instr.dest.type)
            elif hasattr(ptr, 'type'):
                raise TypeError(f"Cannot load from non-pointer value {ptr} of type {ptr.type}")
            else:
                raise TypeError(f"Cannot load from operand without LLVM type: {ptr}")
            self._var_cache[instr.dest.name] = result
        
        elif instr.opcode == Opcode.ADD:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            if instr.lhs and instr.rhs and instr.lhs.kind == 'const' and instr.rhs.kind == 'const':
                result = self._make_const(instr.lhs.value + instr.rhs.value, instr.dest.type)
            else:
                l, r = self._coerce_numeric_pair(l, r)
                if self._is_float(l) or self._is_float(r):
                    result = builder.fadd(l, r, name=instr.dest.name.strip('%'))
                else:
                    result = builder.add(l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
            self._mark_unsigned(result, instr.dest.type)

        elif instr.opcode == Opcode.SUB:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            result = builder.fsub(l, r, name=instr.dest.name.strip('%')) if self._is_float(l) or self._is_float(r) else builder.sub(l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
            self._mark_unsigned(result, instr.dest.type)

        elif instr.opcode == Opcode.MUL:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            result = builder.fmul(l, r, name=instr.dest.name.strip('%')) if self._is_float(l) or self._is_float(r) else builder.mul(l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
            self._mark_unsigned(result, instr.dest.type)

        elif instr.opcode == Opcode.DIV:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            if self._is_float(l) or self._is_float(r):
                result = builder.fdiv(l, r, name=instr.dest.name.strip('%'))
            elif self._is_unsigned(l):
                result = builder.udiv(l, r, name=instr.dest.name.strip('%'))
            else:
                result = builder.sdiv(l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
            self._mark_unsigned(result, instr.dest.type)

        elif instr.opcode == Opcode.IDIV:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            result = builder.udiv(l, r, name=instr.dest.name.strip('%')) if self._is_unsigned(l) else builder.sdiv(l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
            self._mark_unsigned(result, instr.dest.type)

        elif instr.opcode == Opcode.NEG:
            operand = self._get_operand(instr.lhs)
            if self._is_float(operand):
                zero = ll.Constant(operand.type, 0.0)
                result = builder.fsub(zero, operand, name=instr.dest.name.strip('%'))
            else:
                zero = ll.Constant(operand.type, 0)
                result = builder.sub(zero, operand, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
            self._mark_unsigned(result, instr.dest.type)

        elif instr.opcode == Opcode.CMP_EQ:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            result = builder.fcmp_ordered('==', l, r, name=instr.dest.name.strip('%')) if self._is_float(l) or self._is_float(r) else builder.icmp_signed('==', l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result

        elif instr.opcode == Opcode.CMP_NE:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            result = builder.fcmp_ordered('!=', l, r, name=instr.dest.name.strip('%')) if self._is_float(l) or self._is_float(r) else builder.icmp_signed('!=', l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result

        elif instr.opcode == Opcode.CMP_LT:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            if self._is_float(l) or self._is_float(r):
                result = builder.fcmp_ordered('<', l, r, name=instr.dest.name.strip('%'))
            elif self._is_unsigned(l):
                result = builder.icmp_unsigned('<', l, r, name=instr.dest.name.strip('%'))
            else:
                result = builder.icmp_signed('<', l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result

        elif instr.opcode == Opcode.CMP_LE:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            if self._is_float(l) or self._is_float(r):
                result = builder.fcmp_ordered('<=', l, r, name=instr.dest.name.strip('%'))
            elif self._is_unsigned(l):
                result = builder.icmp_unsigned('<=', l, r, name=instr.dest.name.strip('%'))
            else:
                result = builder.icmp_signed('<=', l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result

        elif instr.opcode == Opcode.CMP_GT:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            if self._is_float(l) or self._is_float(r):
                result = builder.fcmp_ordered('>', l, r, name=instr.dest.name.strip('%'))
            elif self._is_unsigned(l):
                result = builder.icmp_unsigned('>', l, r, name=instr.dest.name.strip('%'))
            else:
                result = builder.icmp_signed('>', l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result

        elif instr.opcode == Opcode.CMP_GE:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            if self._is_float(l) or self._is_float(r):
                result = builder.fcmp_ordered('>=', l, r, name=instr.dest.name.strip('%'))
            elif self._is_unsigned(l):
                result = builder.icmp_unsigned('>=', l, r, name=instr.dest.name.strip('%'))
            else:
                result = builder.icmp_signed('>=', l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result

        elif instr.opcode == Opcode.MOD:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            result = builder.urem(l, r, name=instr.dest.name.strip('%')) if self._is_unsigned(l) else builder.srem(l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
            self._mark_unsigned(result, instr.dest.type)
        
        elif instr.opcode == Opcode.AND:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            result = builder.and_(l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
        
        elif instr.opcode == Opcode.OR:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            result = builder.or_(l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
        
        elif instr.opcode == Opcode.XOR:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            result = builder.xor(l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
        
        elif instr.opcode == Opcode.SHL:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            result = builder.shl(l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
            self._mark_unsigned(result, instr.dest.type)
        
        elif instr.opcode == Opcode.SHR:
            l = self._get_operand(instr.lhs)
            r = self._get_operand(instr.rhs)
            l, r = self._coerce_numeric_pair(l, r)
            result = builder.lshr(l, r, name=instr.dest.name.strip('%')) if self._is_unsigned(l) else builder.ashr(l, r, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
            self._mark_unsigned(result, instr.dest.type)

        elif instr.opcode == Opcode.PTR_ADD:
            ptr = self._get_operand(instr.lhs)
            offset = self._get_operand(instr.rhs)
            if isinstance(ptr.type, ll.IntType):
                self._trap_if_null(ptr, "null_ref_ptradd")
                inner_type = self._llvm_type(instr.dest.type.inner) if isinstance(instr.dest.type, HirRefType) else self._int64
                ptr = self._builder.inttoptr(ptr, ll.PointerType(inner_type))
            elif self._is_nullable_ref_value(ptr):
                self._trap_if_null(ptr, "null_ref_ptradd")
            if not hasattr(ptr.type, "pointee"):
                raise TypeError(f"PTR_ADD requires pointer, got {ptr.type}")
            if not isinstance(offset.type, ll.IntType):
                raise TypeError(f"PTR_ADD offset must be integer, got {offset.type}")
            if offset.type.width != self._int64.width:
                offset = self._coerce_value_to_type(offset, self._int64)
            result = self._builder.gep(ptr, [offset], name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result

        elif instr.opcode == Opcode.PTR_DIFF:
            left = self._get_operand(instr.lhs)
            right = self._get_operand(instr.rhs)
            if not hasattr(left.type, "pointee") or not hasattr(right.type, "pointee"):
                raise TypeError(f"PTR_DIFF requires pointers, got {left.type} and {right.type}")
            self._trap_if_null(left, "null_ref_ptrdiff_left")
            self._trap_if_null(right, "null_ref_ptrdiff_right")
            left_addr = self._builder.ptrtoint(left, self._int64, name=f"{instr.dest.name.strip('%')}_left_addr")
            right_addr = self._builder.ptrtoint(right, self._int64, name=f"{instr.dest.name.strip('%')}_right_addr")
            byte_diff = self._builder.sub(left_addr, right_addr, name=f"{instr.dest.name.strip('%')}_byte_diff")
            elem_size = self._abi_sizeof(left.type.pointee)
            result = self._builder.sdiv(byte_diff, ll.Constant(self._int64, elem_size), name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = result
        
        elif instr.opcode == Opcode.GEP:
            ptr = self._get_operand(instr.lhs)
            idx_value = instr.rhs.value if instr.rhs else 0
            if instr.rhs and instr.rhs.kind == 'var':
                idx = self._get_operand(instr.rhs)
                if isinstance(idx.type, ll.IntType) and idx.type.width != self._int32.width:
                    idx = self._coerce_value_to_type(idx, self._int32)
            else:
                idx = ll.Constant(self._int32, idx_value)
            try:
                result = self._builder.gep(ptr, [ll.Constant(self._int32, 0), idx], name=instr.dest.name.strip('%'))
                self._var_cache[instr.dest.name] = result
            except Exception as e:
                print(f"GEP ERROR: ptr={ptr}, ptr.type={ptr.type if hasattr(ptr,'type') else 'N/A'}", file=sys.stderr)
                print(f"  lhs={instr.lhs}", file=sys.stderr)
                print(f"  cache keys: {list(self._var_cache.keys())}", file=sys.stderr)
                raise

        elif instr.opcode == Opcode.NEW_OBJECT:
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            class_name = meta.get("class_name")
            struct_type = self._class_types.get(class_name)
            if struct_type is None:
                raise TypeError(f"Unknown class for new: {class_name}")
            alloc = self._llvm_module.get_global("cy_alloc")
            raw = self._builder.call(alloc, [
                ll.Constant(self._int64, self._abi_sizeof(struct_type)),
                ll.Constant(self._int64, 1),
            ], name="new_raw")
            obj_ptr = self._builder.bitcast(raw, ll.PointerType(struct_type), name=instr.dest.name.strip('%'))
            ctor_name = f"{class_name}____init__"
            ctor = self._func_cache.get(ctor_name)
            if ctor is not None:
                args = [obj_ptr]
                for idx, arg_var in enumerate(meta.get("args", [])):
                    arg = self._get_operand(MirOperand(kind='var', value=arg_var))
                    if idx + 1 < len(ctor.function_type.args):
                        arg = self._coerce_value_to_type(arg, ctor.function_type.args[idx + 1])
                    args.append(arg)
                self._builder.call(ctor, args)
            self._var_cache[instr.dest.name] = obj_ptr

        elif instr.opcode == Opcode.DELETE_OBJECT:
            obj = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            class_name = meta.get("class_name")
            struct_type = self._class_types.get(class_name)
            if struct_type is None:
                raise TypeError(f"Unknown class for del: {class_name}")
            obj = self._coerce_value_to_type(obj, ll.PointerType(struct_type))
            self._trap_if_null(obj, "null_del")
            dtor = self._func_cache.get(f"{class_name}____del__")
            if dtor is not None:
                self._builder.call(dtor, [obj])
            dealloc = self._llvm_module.get_global("cy_dealloc")
            erased = self._builder.bitcast(obj, ll.PointerType(self._int8), name="del_ptr")
            self._builder.call(dealloc, [erased])

        elif self._emit_container_instr(instr):
            pass

        elif instr.opcode == Opcode.VARIANT_NEW:
            self._emit_variant_new(instr)

        elif instr.opcode == Opcode.VARIANT_TAG:
            self._emit_variant_tag(instr)

        elif instr.opcode == Opcode.VARIANT_TYPE_ID:
            self._emit_variant_type_id(instr)
        
        elif instr.opcode == Opcode.CALL:
            func_name = None
            if isinstance(instr.lhs.value, str):
                func_name = instr.lhs.value
            elif hasattr(instr.lhs.value, 'name'):
                func_name = instr.lhs.value.name
            if not func_name:
                raise NameError(f"Cannot resolve callee for CALL instruction: {instr}")
            
            args_raw = instr.rhs.value if isinstance(instr.rhs.value, list) else []
            grounded = self._grounding.function(func_name)
            
            # ---- Grounded _print handling ----
            if func_name == '_print':
                if len(args_raw) == 1 and isinstance(args_raw[0], MirVar):
                    str_val = self._get_operand(MirOperand(kind='var', value=args_raw[0]))
                    fn = self._llvm_module.get_global('_print')
                    if fn:
                        self._builder.call(fn, [str_val])
                else:
                    raise TypeError("_print expects exactly one str value")
                return
                return

            if func_name == '_str_literal':
                data = args_raw[0] if args_raw and isinstance(args_raw[0], bytes) else b''
                arr_type = ll.ArrayType(self._int8, len(data))
                idx = len(self._global_strs)
                gs = ll.GlobalVariable(self._llvm_module, arr_type, name=f"str_{idx}")
                self._global_strs.append(gs)
                gs.initializer = ll.Constant(arr_type, bytearray(data))
                gs.global_constant = True
                gs.linkage = 'internal'
                zero = ll.Constant(self._int32, 0)
                ptr = self._builder.gep(gs, [zero, zero])
                str_t = self._str_llvm_type
                value = ll.Constant(str_t, None)
                value = self._builder.insert_value(value, ptr, 0, name="str_ptr")
                value = self._builder.insert_value(value, ll.Constant(self._int64, len(data)), 1, name="str_val")
                self._var_cache[instr.dest.name] = value
                return
            
            # ---- Grounded __str__ functions ----
            if grounded:
                ll_args = []
                for a in args_raw:
                    if isinstance(a, MirOperand):
                        ll_args.append(self._get_operand(a))
                    elif isinstance(a, MirVar):
                        ll_args.append(self._get_operand(MirOperand(kind='var', value=a)))
                fn = self._llvm_module.get_global(grounded.c_symbol or grounded.name)
                if fn:
                    result = self._builder.call(fn, ll_args, name=instr.dest.name.strip('%'))
                    self._var_cache[instr.dest.name] = result
                return

            support_fn = self._llvm_module.globals.get(func_name)
            if isinstance(support_fn, ll.Function):
                args = []
                for idx, a in enumerate(args_raw):
                    arg = self._get_operand(MirOperand(kind='var', value=a)) if isinstance(a, MirVar) else self._get_operand(a)
                    if idx < len(support_fn.function_type.args):
                        arg = self._coerce_value_to_type(arg, support_fn.function_type.args[idx])
                    args.append(arg)
                if isinstance(support_fn.function_type.return_type, ll.VoidType):
                    self._builder.call(support_fn, args)
                else:
                    result = self._builder.call(support_fn, args, name=instr.dest.name.strip('%'))
                    self._var_cache[instr.dest.name] = result
                return
            
            if func_name and func_name in self._func_cache:
                callee = self._func_cache[func_name]
                args = []
                for idx, a in enumerate(instr.rhs.value if isinstance(instr.rhs.value, list) else []):
                    arg = self._get_operand(MirOperand(kind='var', value=a))
                    if idx < len(callee.function_type.args):
                        arg = self._coerce_value_to_type(arg, callee.function_type.args[idx])
                    args.append(arg)
                if isinstance(callee.function_type.return_type, ll.VoidType):
                    self._builder.call(callee, args)
                else:
                    result = self._builder.call(callee, args, name=instr.dest.name.strip('%'))
                    self._var_cache[instr.dest.name] = result
                return

            raise NameError(f"Unknown function during LLVM codegen: {func_name}")

        elif instr.opcode == Opcode.VREF_CONSTRUCT:
            obj = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            target_name = self._type_name(meta.get("target_type"))
            actual_name = self._type_name(meta.get("actual_type")) or target_name
            if target_name is None or actual_name is None:
                raise TypeError("vref construction requires class target and actual types")
            obj_ptr = self._coerce_value_to_type(obj, ll.PointerType(self._int8))
            vtable = self._vtable_pointer(target_name, actual_name)
            value = ll.Constant(self._vref_type, None)
            value = self._builder.insert_value(value, obj_ptr, 0, name=f"{instr.dest.name.strip('%')}_obj")
            value = self._builder.insert_value(value, vtable, 1, name=instr.dest.name.strip('%'))
            self._var_cache[instr.dest.name] = value
            return

        elif instr.opcode == Opcode.VREF_CALL:
            vref_value = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            if meta.get("extract_object"):
                obj_ptr = self._builder.extract_value(vref_value, 0, name=instr.dest.name.strip('%'))
                self._trap_if_null(obj_ptr, "null_vref_cast")
                target_type = self._llvm_type(instr.dest.type)
                self._var_cache[instr.dest.name] = self._coerce_value_to_type(obj_ptr, target_type)
                return
            method = meta.get("method")
            call_args = meta.get("args", [])
            if not isinstance(method, HirFunction):
                raise TypeError("vref call requires resolved method metadata")
            method_index = self._vref_method_index(method)
            obj_ptr = self._builder.extract_value(vref_value, 0, name="vref_obj")
            vtable_ptr = self._builder.extract_value(vref_value, 1, name="vref_vtable")
            self._trap_if_null(obj_ptr, "null_vref_obj")
            self._trap_if_null(vtable_ptr, "null_vref_table")
            slots_ptr = self._builder.extract_value(self._builder.load(vtable_ptr, name="vtable"), 0, name="vref_slots")
            slot = self._builder.gep(slots_ptr, [ll.Constant(self._int32, method_index)], name="vref_slot")
            erased_fn = self._builder.load(slot, name="vref_fn_erased")
            owner_name = self._method_owner_name(method)
            concrete_fn_type = self._vref_wrapper_function_type(owner_name, method)
            fn = self._builder.bitcast(erased_fn, ll.PointerType(concrete_fn_type), name="vref_fn")
            args = [obj_ptr]
            for idx, arg_var in enumerate(call_args):
                arg = self._get_operand(MirOperand(kind='var', value=arg_var))
                if idx + 1 < len(concrete_fn_type.args):
                    arg = self._coerce_value_to_type(arg, concrete_fn_type.args[idx + 1])
                args.append(arg)
            if isinstance(concrete_fn_type.return_type, ll.VoidType):
                self._builder.call(fn, args)
            else:
                result = self._builder.call(fn, args, name=instr.dest.name.strip('%'))
                self._var_cache[instr.dest.name] = result
                self._mark_unsigned(result, instr.dest.type)
            return

        else:
            raise NotImplementedError(f"Unsupported MIR opcode during LLVM codegen: {instr.opcode}")
    
    def _translate_terminator(self, instr: MirInstr):
        builder = self._builder
        
        if instr.opcode == Opcode.RET:
            val = self._get_operand(instr.lhs) if instr.lhs else None
            if val:
                ret_type = self._builder.function.function_type.return_type
                if val.type != ret_type:
                    val = self._coerce_value_to_type(val, ret_type)
                builder.ret(val)
            else:
                builder.ret_void()
        
        elif instr.opcode == Opcode.RET_VOID:
            builder.ret_void()
        
        elif instr.opcode == Opcode.BR:
            label = instr.lhs.value if instr.lhs else "entry"
            target = self._block_cache.get(label)
            if target:
                builder.branch(target)
        
        elif instr.opcode == Opcode.BR_COND:
            cond = self._get_operand(instr.lhs)
            true_label, false_label = instr.rhs.value if instr.rhs else ("entry", "entry")
            true_bb = self._block_cache.get(true_label)
            false_bb = self._block_cache.get(false_label)
            if true_bb and false_bb:
                builder.cbranch(cond, true_bb, false_bb)
    
    def _get_operand(self, op: MirOperand | None) -> ll.Value:
        """Resolve a MIR operand to an LLVM Value."""
        if op is None:
            return ll.Constant(self._int64, 0)
        
        if op.kind == 'var':
            if isinstance(op.value, MirVar):
                name = op.value.name
                # Check var_cache with exact name
                if name in self._var_cache:
                    return self._var_cache[name]
                # Fallback: try without % prefix
                clean = name.lstrip('%')
                if clean in self._var_cache:
                    return self._var_cache[clean]
                # Fallback: try with % prefix
                if f"%{clean}" in self._var_cache:
                    return self._var_cache[f"%{clean}"]
                # Fallback: try as param
                for f in self._func_cache.values():
                    for arg in f.args:
                        if arg.name == clean or arg.name == name:
                            return arg
                raise KeyError(f"Unknown variable during LLVM codegen: {name}")
            elif isinstance(op.value, ll.Value):
                return op.value
            raise TypeError(f"Unsupported var operand value: {op.value!r}")
        
        elif op.kind == 'const':
            llvm_type = self._llvm_type(op.type) if op.type is not None else None
            if isinstance(llvm_type, ll.VoidType):
                llvm_type = None
            if isinstance(op.value, bool):
                return ll.Constant(llvm_type or self._int1, 1 if op.value else 0)
            elif isinstance(op.value, int):
                if isinstance(llvm_type, (ll.FloatType, ll.DoubleType)):
                    return ll.Constant(llvm_type, float(op.value))
                return ll.Constant(llvm_type or self._int64, op.value)
            elif isinstance(op.value, float):
                return ll.Constant(llvm_type or self._double, op.value)
            elif op.value is None:
                return ll.Constant(llvm_type or self._int64, 0)
            raise TypeError(f"Unsupported const operand value: {op.value!r}")
        
        raise TypeError(f"Unsupported operand kind: {op.kind}")
    
    def _make_const(self, value: int | float | bool, hir_type=None) -> ll.Value:
        llvm_type = self._llvm_type(hir_type) if hir_type is not None else None
        if isinstance(llvm_type, ll.VoidType):
            llvm_type = None
        if hasattr(llvm_type, "pointee") and value == 0:
            return ll.Constant(llvm_type, None)
        if isinstance(value, bool):
            return ll.Constant(llvm_type or self._int1, 1 if value else 0)
        if isinstance(value, float):
            return ll.Constant(llvm_type or self._double, value)
        if isinstance(llvm_type, (ll.FloatType, ll.DoubleType)):
            return ll.Constant(llvm_type, float(value))
        return ll.Constant(llvm_type or self._int64, value)

    def _coerce_value_to_type(self, value: ll.Value, target_type: ll.Type) -> ll.Value:
        if value.type == target_type:
            return value
        if isinstance(value.type, ll.LiteralStructType) and isinstance(target_type, ll.LiteralStructType):
            if str(value.type) == str(target_type):
                return value
        if isinstance(value.type, ll.IntType) and isinstance(target_type, ll.IntType):
            if value.type.width < target_type.width:
                coerced = self._builder.zext(value, target_type)
                if self._is_unsigned(value):
                    self._mark_llvm_unsigned(coerced)
                return coerced
            if value.type.width > target_type.width:
                coerced = self._builder.trunc(value, target_type)
                if self._is_unsigned(value):
                    self._mark_llvm_unsigned(coerced)
                return coerced
        if isinstance(value.type, ll.IntType) and isinstance(target_type, (ll.FloatType, ll.DoubleType)):
            return self._builder.uitofp(value, target_type) if self._is_unsigned(value) else self._builder.sitofp(value, target_type)
        if isinstance(value.type, (ll.FloatType, ll.DoubleType)) and isinstance(target_type, ll.IntType):
            return self._builder.fptoui(value, target_type) if self._is_unsigned(value) else self._builder.fptosi(value, target_type)
        if isinstance(value.type, ll.FloatType) and isinstance(target_type, ll.DoubleType):
            return self._builder.fpext(value, target_type)
        if isinstance(value.type, ll.DoubleType) and isinstance(target_type, ll.FloatType):
            return self._builder.fptrunc(value, target_type)
        if hasattr(value.type, 'pointee') and hasattr(target_type, 'pointee'):
            return self._builder.bitcast(value, target_type)
        if isinstance(value.type, ll.IntType) and hasattr(target_type, 'pointee'):
            return self._builder.inttoptr(value, target_type)
        if hasattr(value.type, 'pointee') and isinstance(target_type, ll.IntType):
            return self._builder.ptrtoint(value, target_type)
        if isinstance(value.type, ll.IntType) and isinstance(target_type, ll.LiteralStructType) and str(target_type) == str(self._vref_type):
            return ll.Constant(self._vref_type, None)
        return value

    def _is_nullable_ref_value(self, value: ll.Value) -> bool:
        if not hasattr(value, "type") or not hasattr(value.type, "pointee"):
            return False
        return not isinstance(value, ll.AllocaInstr)

    def _trap_if_null(self, value: ll.Value, label: str) -> None:
        if self._builder is None or self._builder.block.is_terminated:
            return
        ptr_value = value
        if isinstance(value.type, ll.IntType):
            ptr_value = self._builder.inttoptr(value, ll.PointerType(self._int8), name=f"{label}_ptr")
        elif hasattr(value.type, "pointee") and value.type != ll.PointerType(self._int8):
            ptr_value = self._builder.bitcast(value, ll.PointerType(self._int8), name=f"{label}_ptr")
        elif not hasattr(value.type, "pointee"):
            return

        is_null = self._builder.icmp_unsigned("==", ptr_value, ll.Constant(ptr_value.type, None), name=f"{label}_is_null")
        ok_block = self._builder.append_basic_block(f"{label}_ok")
        trap_block = self._builder.append_basic_block(f"{label}_trap")
        self._builder.cbranch(is_null, trap_block, ok_block)

        self._builder.position_at_end(trap_block)
        panic = self._llvm_module.get_global("cy_panic_null_ref")
        self._builder.call(panic, [])
        self._builder.unreachable()

        self._builder.position_at_end(ok_block)

    def _type_name(self, typ) -> str | None:
        if isinstance(typ, HirUnresolvedType):
            return typ.name
        if isinstance(typ, HirRefType):
            return self._type_name(typ.inner)
        if isinstance(typ, HirVrefType):
            return self._type_name(typ.inner)
        return None

    def _coerce_numeric_pair(self, lhs: ll.Value, rhs: ll.Value) -> tuple[ll.Value, ll.Value]:
        """Coerce numeric operands to compatible LLVM types for arithmetic/cmp."""
        if self._is_float(lhs) or self._is_float(rhs):
            target_type = self._double if isinstance(lhs.type, ll.DoubleType) or isinstance(rhs.type, ll.DoubleType) else ll.FloatType()
            if isinstance(lhs.type, ll.IntType):
                lhs = self._builder.uitofp(lhs, target_type) if self._is_unsigned(lhs) else self._builder.sitofp(lhs, target_type)
            if isinstance(rhs.type, ll.IntType):
                rhs = self._builder.uitofp(rhs, target_type) if self._is_unsigned(rhs) else self._builder.sitofp(rhs, target_type)
            return lhs, rhs

        if isinstance(lhs.type, ll.IntType) and isinstance(rhs.type, ll.IntType) and lhs.type.width != rhs.type.width:
            target_width = max(lhs.type.width, rhs.type.width)
            target_type = ll.IntType(target_width)
            if lhs.type.width < target_width:
                lhs_was_unsigned = self._is_unsigned(lhs)
                lhs = self._builder.zext(lhs, target_type)
                if lhs_was_unsigned:
                    self._mark_llvm_unsigned(lhs)
            elif lhs.type.width > target_width:
                lhs_was_unsigned = self._is_unsigned(lhs)
                lhs = self._builder.trunc(lhs, target_type)
                if lhs_was_unsigned:
                    self._mark_llvm_unsigned(lhs)
            if rhs.type.width < target_width:
                rhs_was_unsigned = self._is_unsigned(rhs)
                rhs = self._builder.zext(rhs, target_type)
                if rhs_was_unsigned:
                    self._mark_llvm_unsigned(rhs)
            elif rhs.type.width > target_width:
                rhs_was_unsigned = self._is_unsigned(rhs)
                rhs = self._builder.trunc(rhs, target_type)
                if rhs_was_unsigned:
                    self._mark_llvm_unsigned(rhs)
        return lhs, rhs

    def _is_float(self, value: ll.Value) -> bool:
        return isinstance(value.type, (ll.FloatType, ll.DoubleType))

    def _is_unsigned(self, value: ll.Value) -> bool:
        name = getattr(value, 'name', '')
        return name in self._unsigned_values or f"%{name}" in self._unsigned_values

    def _mark_unsigned(self, value: ll.Value, hir_type) -> None:
        if not self._is_unsigned_type(hir_type):
            return
        self._mark_llvm_unsigned(value)

    def _mark_llvm_unsigned(self, value: ll.Value) -> None:
        name = getattr(value, 'name', '')
        if name:
            self._unsigned_values.add(name)
            self._unsigned_values.add(f"%{name}")

    def _is_unsigned_type(self, hir_type) -> bool:
        return isinstance(hir_type, HirPrimitiveType) and hir_type.kind in (
            PrimitiveKind.UINT8, PrimitiveKind.UINT16,
            PrimitiveKind.UINT32, PrimitiveKind.UINT64,
        )
    
    def _llvm_type(self, hir_type) -> ll.Type:
        """Map HIR type to LLVM type."""
        if hir_type is None:
            return self._int64  # default when no type info available
        if isinstance(hir_type, HirPrimitiveType):
            kind = hir_type.kind
            if kind in (PrimitiveKind.INT64, PrimitiveKind.UINT64):
                return self._int64
            elif kind in (PrimitiveKind.INT32, PrimitiveKind.UINT32):
                return self._int32
            elif kind in (PrimitiveKind.INT16, PrimitiveKind.UINT16):
                return ll.IntType(16)
            elif kind in (PrimitiveKind.INT8, PrimitiveKind.UINT8):
                return self._int8
            elif kind == PrimitiveKind.BOOL:
                return self._int1
            elif kind in (PrimitiveKind.FLOAT32,):
                return ll.FloatType()
            elif kind in (PrimitiveKind.FLOAT64,):
                return self._double
            elif kind == PrimitiveKind.STR:
                return self._str_type
            elif kind in (PrimitiveKind.NONETYPE,):
                return self._void
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            inner = self._llvm_type(hir_type.inner)
            if isinstance(inner, ll.VoidType):
                inner = self._int8
            return ll.PointerType(inner)
        if isinstance(hir_type, HirUrefType):
            return ll.PointerType(self._int8)
        if isinstance(hir_type, HirVrefType):
            return self._vref_type
        if isinstance(hir_type, HirListType):
            return ll.PointerType(self._int8)
        if isinstance(hir_type, (HirDictType, HirSetType)):
            return ll.PointerType(self._int8)
        if isinstance(hir_type, HirConstType):
            return self._llvm_type(hir_type.inner)
        if isinstance(hir_type, HirFuncType):
            return ll.PointerType(self._int8)
        if isinstance(hir_type, HirTupleType):
            elem_types = [self._llvm_type(t) for t in hir_type.elements]
            return ll.LiteralStructType(elem_types or [self._int64])
        if isinstance(hir_type, HirUnionType):
            return self._llvm_variant_type(hir_type)
        if isinstance(hir_type, HirVariantType):
            return self._llvm_variant_type(hir_type)
        if isinstance(hir_type, HirArrayType):
            size = hir_type.size
            if size == '...' or size is None:
                raise TypeError(f"Cannot lower array type without concrete size: {hir_type}")
            if hasattr(size, "value"):
                size = size.value
            return ll.ArrayType(self._llvm_type(hir_type.inner), int(size))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in self._class_types:
            return self._class_types[hir_type.name]
        return self._int64  # default

    def _abi_sizeof(self, typ: ll.Type) -> int:
        if isinstance(typ, ll.IntType):
            return max(1, (typ.width + 7) // 8)
        if isinstance(typ, ll.FloatType):
            return 4
        if isinstance(typ, ll.DoubleType):
            return 8
        if hasattr(typ, "pointee"):
            return 8
        if isinstance(typ, ll.ArrayType):
            return self._abi_sizeof(typ.element) * typ.count
        if isinstance(typ, ll.LiteralStructType):
            return sum(self._abi_sizeof(elem) for elem in typ.elements)
        return 8
