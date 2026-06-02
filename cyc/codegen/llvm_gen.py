"""MIR → LLVM IR code generation using llvmlite."""

import llvmlite.ir as ll
import llvmlite.binding as llvm
from cyc.grounding.grounding_space import grounding_for_module
from cyc.codegen.calls import CallCodegenMixin
from cyc.codegen.container_cleanup import ContainerCleanupCodegenMixin
from cyc.codegen.containers import ContainerCodegenMixin
from cyc.codegen.externs import ExternDeclCodegenMixin
from cyc.codegen.memory import MemoryCodegenMixin
from cyc.codegen.numeric import NumericCodegenMixin
from cyc.codegen.objects import ObjectLifecycleCodegenMixin
from cyc.codegen.types import LLVMTypeCodegenMixin
from cyc.codegen.variant import VariantCodegenMixin
from cyc.codegen.vref import VrefCodegenMixin
from cyc.mir.ir import (
    MirModule,
    MirFunction,
    MirBasicBlock,
    MirInstr,
    Opcode,
)
from cyc.hir.nodes import HirAssign, HirClass, HirFunction, HirUnresolvedType


class LLVMCodeGen(
    CallCodegenMixin,
    ContainerCodegenMixin,
    ContainerCleanupCodegenMixin,
    ExternDeclCodegenMixin,
    MemoryCodegenMixin,
    NumericCodegenMixin,
    ObjectLifecycleCodegenMixin,
    LLVMTypeCodegenMixin,
    VrefCodegenMixin,
    VariantCodegenMixin,
):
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
        # vtable: { erased function slots, slot count, concrete runtime type id }
        self._vtable_type = ll.LiteralStructType([ll.PointerType(self._vfn_ptr_type), self._int64, self._int64])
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
        if self._emit_memory_instr(instr):
            pass

        elif self._emit_numeric_instr(instr):
            pass

        elif instr.opcode == Opcode.NEW_OBJECT:
            self._emit_new_object(instr)

        elif instr.opcode == Opcode.NEW_ARRAY:
            self._emit_new_array(instr)

        elif instr.opcode == Opcode.DELETE_OBJECT:
            self._emit_delete_object(instr)

        elif instr.opcode == Opcode.DELETE_ARRAY:
            self._emit_delete_array(instr)

        elif self._emit_container_instr(instr):
            pass

        elif instr.opcode == Opcode.VARIANT_NEW:
            self._emit_variant_new(instr)

        elif instr.opcode == Opcode.VARIANT_TAG:
            self._emit_variant_tag(instr)

        elif instr.opcode == Opcode.VARIANT_TYPE_ID:
            self._emit_variant_type_id(instr)

        elif instr.opcode == Opcode.VARIANT_HASATTR:
            self._emit_variant_hasattr(instr)

        elif instr.opcode == Opcode.VARIANT_UNWRAP:
            self._emit_variant_unwrap(instr)

        elif instr.opcode == Opcode.TRAP:
            panic = self._llvm_module.get_global("cy_panic_null_ref")
            self._builder.call(panic, [])
            self._builder.unreachable()
        
        elif self._emit_call_instr(instr):
            pass

        elif self._emit_vref_instr(instr):
            pass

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

        elif instr.opcode == Opcode.TRAP:
            panic = self._llvm_module.get_global("cy_panic_null_ref")
            builder.call(panic, [])
            builder.unreachable()
        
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
    
