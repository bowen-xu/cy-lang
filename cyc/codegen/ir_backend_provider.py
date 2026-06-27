"""Provider contract for LLVM IR object construction during Python codegen."""

from __future__ import annotations

from types import MappingProxyType
from typing import Protocol, runtime_checkable


@runtime_checkable
class IRBackendTypeProvider(Protocol):
    """Type construction and type-shape inspection for the producer backend."""

    def is_backend_instance(self, value, class_name: str) -> bool: ...

    def int_type(self, bits: int): ...

    def float_type(self): ...

    def double_type(self): ...

    def void_type(self): ...

    def pointer_type(self, typ): ...

    def array_type(self, element_type, count: int): ...

    def literal_struct_type(self, element_types): ...

    def function_type(self, ret_type, arg_types=()): ...

    def function_type_arg_types(self, function_type): ...

    def function_type_return_type(self, function_type): ...


@runtime_checkable
class IRBackendModuleProvider(Protocol):
    """Module, function, global, and symbol metadata construction."""

    def module(self, name: str): ...

    def set_module_triple(self, module, triple: str) -> None: ...

    def module_ir(self, module) -> str: ...

    def get_global(self, module, name: str): ...

    def find_global(self, module, name: str): ...

    def function(self, module, function_type, name: str): ...

    def global_variable(self, module, typ, name: str): ...

    def append_basic_block(self, function, name: str): ...

    def function_args(self, function): ...

    def function_arg_types(self, function): ...

    def function_return_type(self, function): ...

    def function_set_personality(self, function, personality) -> None: ...

    def function_add_attribute(self, function, attribute: str) -> None: ...

    def set_linkage(self, value, linkage: str) -> None: ...

    def set_global_constant(self, global_value, is_constant: bool) -> None: ...

    def set_initializer(self, global_value, initializer) -> None: ...


@runtime_checkable
class IRBackendBuilderProvider(Protocol):
    """Instruction builder and basic-block control-flow operations."""

    def builder_at(self, block): ...

    def builder_alloca(self, builder, typ, name: str = ""): ...

    def builder_load(self, builder, ptr, name: str = ""): ...

    def builder_store(self, builder, value, ptr): ...

    def builder_position_at_end(self, builder, block) -> None: ...

    def builder_extract_value(self, builder, aggregate, index, name: str = ""): ...

    def builder_insert_value(self, builder, aggregate, value, index, name: str = ""): ...

    def builder_select(self, builder, condition, true_value, false_value, name: str = ""): ...

    def builder_phi(self, builder, typ, name: str = ""): ...

    def builder_call(self, builder, function, args, name: str = ""): ...

    def builder_add(self, builder, lhs, rhs, name: str = ""): ...

    def builder_sub(self, builder, lhs, rhs, name: str = ""): ...

    def builder_mul(self, builder, lhs, rhs, name: str = ""): ...

    def builder_sdiv(self, builder, lhs, rhs, name: str = ""): ...

    def builder_udiv(self, builder, lhs, rhs, name: str = ""): ...

    def builder_srem(self, builder, lhs, rhs, name: str = ""): ...

    def builder_urem(self, builder, lhs, rhs, name: str = ""): ...

    def builder_fadd(self, builder, lhs, rhs, name: str = ""): ...

    def builder_fsub(self, builder, lhs, rhs, name: str = ""): ...

    def builder_fmul(self, builder, lhs, rhs, name: str = ""): ...

    def builder_fdiv(self, builder, lhs, rhs, name: str = ""): ...

    def builder_and_(self, builder, lhs, rhs, name: str = ""): ...

    def builder_or_(self, builder, lhs, rhs, name: str = ""): ...

    def builder_xor(self, builder, lhs, rhs, name: str = ""): ...

    def builder_shl(self, builder, lhs, rhs, name: str = ""): ...

    def builder_lshr(self, builder, lhs, rhs, name: str = ""): ...

    def builder_ashr(self, builder, lhs, rhs, name: str = ""): ...

    def builder_not_(self, builder, value, name: str = ""): ...

    def builder_icmp_signed(self, builder, op: str, lhs, rhs, name: str = ""): ...

    def builder_icmp_unsigned(self, builder, op: str, lhs, rhs, name: str = ""): ...

    def builder_fcmp_ordered(self, builder, op: str, lhs, rhs, name: str = ""): ...

    def builder_inttoptr(self, builder, value, target_type, name: str = ""): ...

    def builder_ptrtoint(self, builder, value, target_type, name: str = ""): ...

    def builder_zext(self, builder, value, target_type, name: str = ""): ...

    def builder_sext(self, builder, value, target_type, name: str = ""): ...

    def builder_trunc(self, builder, value, target_type, name: str = ""): ...

    def builder_sitofp(self, builder, value, target_type, name: str = ""): ...

    def builder_uitofp(self, builder, value, target_type, name: str = ""): ...

    def builder_fptrunc(self, builder, value, target_type, name: str = ""): ...

    def builder_fpext(self, builder, value, target_type, name: str = ""): ...

    def builder_current_block(self, builder): ...

    def builder_current_function(self, builder): ...

    def block_is_terminated(self, block) -> bool: ...

    def block_is_empty(self, block) -> bool: ...

    def block_name(self, block) -> str: ...

    def builder_branch(self, builder, target_block): ...

    def builder_conditional_branch(self, builder, condition, true_block, false_block): ...

    def builder_return(self, builder, value): ...

    def builder_return_void(self, builder): ...

    def builder_unreachable(self, builder): ...

    def builder_invoke(self, builder, function, args, normal_block, unwind_block, name: str = ""): ...

    def builder_landingpad(self, builder, typ, name: str = "", cleanup: bool = False): ...

    def builder_resume(self, builder, value): ...

    def builder_switch(self, builder, value, default_block): ...

    def builder_bitcast(self, builder, value, target_type, name: str = ""): ...

    def builder_gep(self, builder, value, indices, name: str = ""): ...


@runtime_checkable
class IRBackendConstantProvider(Protocol):
    """Constant and constant-expression construction."""

    def bitcast_value(self, value, target_type): ...

    def gep_value(self, value, indices): ...

    def constant(self, typ, value): ...


@runtime_checkable
class IRBackendEHProvider(Protocol):
    """EH-specific IR construction hooks."""

    def catch_clause(self, value): ...


@runtime_checkable
class IRBackendProvider(
    IRBackendTypeProvider,
    IRBackendModuleProvider,
    IRBackendBuilderProvider,
    IRBackendConstantProvider,
    IRBackendEHProvider,
    Protocol,
):
    """Complete provider contract for the transitional Python IR factory boundary.

    The smaller provider protocols mirror the migration groups used by the
    Cy-specific LLJIT producer plan. They let a future C++ producer replace
    type, module/function, builder, constant, and EH construction in coherent
    batches while keeping this aggregate protocol as the only object the
    current Python codegen needs to receive.
    """

    def cache_key(self) -> str: ...


IR_BACKEND_PROVIDER_MIGRATION_TARGETS = MappingProxyType({
    "array_type": "llvm::ArrayType::get(element_type, count)",
    "builder_alloca": "llvm::IRBuilder<>::CreateAlloca(type, nullptr, name)",
    "builder_load": "llvm::IRBuilder<>::CreateLoad(pointee_type, ptr, name)",
    "builder_store": "llvm::IRBuilder<>::CreateStore(value, ptr)",
    "builder_position_at_end": "llvm::IRBuilder<>::SetInsertPoint(block)",
    "builder_extract_value": "llvm::IRBuilder<>::CreateExtractValue(aggregate, index, name)",
    "builder_insert_value": "llvm::IRBuilder<>::CreateInsertValue(aggregate, value, index, name)",
    "builder_select": "llvm::IRBuilder<>::CreateSelect(condition, true_value, false_value, name)",
    "builder_phi": "llvm::IRBuilder<>::CreatePHI(type, reserved_values, name)",
    "builder_call": "llvm::IRBuilder<>::CreateCall(callee, args, name)",
    "builder_add": "llvm::IRBuilder<>::CreateAdd(lhs, rhs, name)",
    "builder_sub": "llvm::IRBuilder<>::CreateSub(lhs, rhs, name)",
    "builder_mul": "llvm::IRBuilder<>::CreateMul(lhs, rhs, name)",
    "builder_sdiv": "llvm::IRBuilder<>::CreateSDiv(lhs, rhs, name)",
    "builder_udiv": "llvm::IRBuilder<>::CreateUDiv(lhs, rhs, name)",
    "builder_srem": "llvm::IRBuilder<>::CreateSRem(lhs, rhs, name)",
    "builder_urem": "llvm::IRBuilder<>::CreateURem(lhs, rhs, name)",
    "builder_fadd": "llvm::IRBuilder<>::CreateFAdd(lhs, rhs, name)",
    "builder_fsub": "llvm::IRBuilder<>::CreateFSub(lhs, rhs, name)",
    "builder_fmul": "llvm::IRBuilder<>::CreateFMul(lhs, rhs, name)",
    "builder_fdiv": "llvm::IRBuilder<>::CreateFDiv(lhs, rhs, name)",
    "builder_and_": "llvm::IRBuilder<>::CreateAnd(lhs, rhs, name)",
    "builder_or_": "llvm::IRBuilder<>::CreateOr(lhs, rhs, name)",
    "builder_xor": "llvm::IRBuilder<>::CreateXor(lhs, rhs, name)",
    "builder_shl": "llvm::IRBuilder<>::CreateShl(lhs, rhs, name)",
    "builder_lshr": "llvm::IRBuilder<>::CreateLShr(lhs, rhs, name)",
    "builder_ashr": "llvm::IRBuilder<>::CreateAShr(lhs, rhs, name)",
    "builder_not_": "llvm::IRBuilder<>::CreateNot(value, name)",
    "builder_icmp_signed": "llvm::IRBuilder<>::CreateICmp(signed_predicate, lhs, rhs, name)",
    "builder_icmp_unsigned": "llvm::IRBuilder<>::CreateICmp(unsigned_predicate, lhs, rhs, name)",
    "builder_fcmp_ordered": "llvm::IRBuilder<>::CreateFCmp(ordered_predicate, lhs, rhs, name)",
    "builder_inttoptr": "llvm::IRBuilder<>::CreateIntToPtr(value, target_type, name)",
    "builder_ptrtoint": "llvm::IRBuilder<>::CreatePtrToInt(value, target_type, name)",
    "builder_zext": "llvm::IRBuilder<>::CreateZExt(value, target_type, name)",
    "builder_sext": "llvm::IRBuilder<>::CreateSExt(value, target_type, name)",
    "builder_trunc": "llvm::IRBuilder<>::CreateTrunc(value, target_type, name)",
    "builder_sitofp": "llvm::IRBuilder<>::CreateSIToFP(value, target_type, name)",
    "builder_uitofp": "llvm::IRBuilder<>::CreateUIToFP(value, target_type, name)",
    "builder_fptrunc": "llvm::IRBuilder<>::CreateFPTrunc(value, target_type, name)",
    "builder_fpext": "llvm::IRBuilder<>::CreateFPExt(value, target_type, name)",
    "bitcast_value": "llvm::ConstantExpr::getBitCast(value, target_type)",
    "gep_value": "llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)",
    "builder_at": "llvm::IRBuilder<> builder(block)",
    "builder_current_block": "llvm::IRBuilder<>::GetInsertBlock()",
    "builder_current_function": "llvm::IRBuilder<>::GetInsertBlock()->getParent()",
    "block_is_terminated": "llvm::BasicBlock::getTerminator() != nullptr",
    "block_is_empty": "llvm::BasicBlock::empty()",
    "block_name": "llvm::BasicBlock::getName()",
    "builder_branch": "llvm::IRBuilder<>::CreateBr(target_block)",
    "builder_conditional_branch": "llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)",
    "builder_return": "llvm::IRBuilder<>::CreateRet(value)",
    "builder_return_void": "llvm::IRBuilder<>::CreateRetVoid()",
    "builder_unreachable": "llvm::IRBuilder<>::CreateUnreachable()",
    "builder_invoke": "llvm::IRBuilder<>::CreateInvoke(callee, normal_block, unwind_block, args, name)",
    "builder_landingpad": "llvm::IRBuilder<>::CreateLandingPad(type, clauses, cleanup, name)",
    "builder_resume": "llvm::IRBuilder<>::CreateResume(value)",
    "builder_switch": "llvm::IRBuilder<>::CreateSwitch(value, default_block)",
    "builder_bitcast": "llvm::IRBuilder<>::CreateBitCast(value, target_type, name)",
    "builder_gep": "llvm::IRBuilder<>::CreateGEP(pointee_type, value, indices, name)",
    "cache_key": "stable producer backend/cache configuration discriminator",
    "catch_clause": "llvm::IRBuilder<> landingpad catch clause construction",
    "constant": "llvm::Constant / llvm::ConstantInt / llvm::ConstantFP / llvm::ConstantAggregate",
    "double_type": "llvm::Type::getDoubleTy(context)",
    "float_type": "llvm::Type::getFloatTy(context)",
    "function": "llvm::Function::Create(function_type, linkage, name, module)",
    "function_args": "llvm::Function::args() iteration",
    "function_arg_types": "llvm::Function::getFunctionType()->params() iteration",
    "function_return_type": "llvm::Function::getFunctionType()->getReturnType()",
    "function_add_attribute": "llvm::Function::addFnAttr(attribute)",
    "function_set_personality": "llvm::Function::setPersonalityFn(personality_function)",
    "function_type": "llvm::FunctionType::get(return_type, arg_types, is_var_arg)",
    "function_type_arg_types": "llvm::FunctionType::params() iteration",
    "function_type_return_type": "llvm::FunctionType::getReturnType()",
    "find_global": "llvm::Module::getNamedValue(name)",
    "get_global": "llvm::Module::getNamedValue(name) with required-symbol error handling",
    "global_variable": "new llvm::GlobalVariable(module, type, is_constant, linkage, initializer, name)",
    "append_basic_block": "llvm::BasicBlock::Create(context, name, function)",
    "int_type": "llvm::IntegerType::get(context, bits)",
    "is_backend_instance": "llvm::isa<> / llvm::dyn_cast<> checks at C++ lowering boundaries",
    "literal_struct_type": "llvm::StructType::get(context, element_types)",
    "module": "std::make_unique<llvm::Module>(name, context)",
    "module_ir": "llvm::Module::print(raw_string_ostream)",
    "pointer_type": "llvm::PointerType::get(pointee_or_context, address_space)",
    "set_module_triple": "llvm::Module::setTargetTriple(triple)",
    "set_global_constant": "llvm::GlobalVariable::setConstant(is_constant)",
    "set_initializer": "llvm::GlobalVariable::setInitializer(initializer)",
    "set_linkage": "llvm::GlobalValue::setLinkage(linkage)",
    "void_type": "llvm::Type::getVoidTy(context)",
})


IR_BACKEND_PROVIDER_MIGRATION_GROUPS = MappingProxyType({
    "array_type": "type",
    "builder_alloca": "builder",
    "builder_load": "builder",
    "builder_store": "builder",
    "builder_position_at_end": "builder",
    "builder_extract_value": "builder",
    "builder_insert_value": "builder",
    "builder_select": "builder",
    "builder_phi": "builder",
    "builder_call": "builder",
    "builder_add": "builder",
    "builder_sub": "builder",
    "builder_mul": "builder",
    "builder_sdiv": "builder",
    "builder_udiv": "builder",
    "builder_srem": "builder",
    "builder_urem": "builder",
    "builder_fadd": "builder",
    "builder_fsub": "builder",
    "builder_fmul": "builder",
    "builder_fdiv": "builder",
    "builder_and_": "builder",
    "builder_or_": "builder",
    "builder_xor": "builder",
    "builder_shl": "builder",
    "builder_lshr": "builder",
    "builder_ashr": "builder",
    "builder_not_": "builder",
    "builder_icmp_signed": "builder",
    "builder_icmp_unsigned": "builder",
    "builder_fcmp_ordered": "builder",
    "builder_inttoptr": "builder",
    "builder_ptrtoint": "builder",
    "builder_zext": "builder",
    "builder_sext": "builder",
    "builder_trunc": "builder",
    "builder_sitofp": "builder",
    "builder_uitofp": "builder",
    "builder_fptrunc": "builder",
    "builder_fpext": "builder",
    "bitcast_value": "constant",
    "gep_value": "constant",
    "builder_at": "builder",
    "builder_current_block": "builder",
    "builder_current_function": "builder",
    "block_is_terminated": "builder",
    "block_is_empty": "builder",
    "block_name": "builder",
    "builder_branch": "builder",
    "builder_conditional_branch": "builder",
    "builder_return": "builder",
    "builder_return_void": "builder",
    "builder_unreachable": "builder",
    "builder_invoke": "builder",
    "builder_landingpad": "builder",
    "builder_resume": "builder",
    "builder_switch": "builder",
    "builder_bitcast": "builder",
    "builder_gep": "builder",
    "cache_key": "provider",
    "catch_clause": "eh",
    "constant": "constant",
    "double_type": "type",
    "float_type": "type",
    "find_global": "module_function",
    "function": "module_function",
    "function_args": "module_function",
    "function_arg_types": "module_function",
    "function_return_type": "module_function",
    "function_add_attribute": "module_function",
    "function_set_personality": "module_function",
    "function_type": "type",
    "function_type_arg_types": "type",
    "function_type_return_type": "type",
    "get_global": "module_function",
    "global_variable": "module_function",
    "append_basic_block": "builder",
    "int_type": "type",
    "is_backend_instance": "type",
    "literal_struct_type": "type",
    "module": "module_function",
    "module_ir": "module_function",
    "pointer_type": "type",
    "set_module_triple": "module_function",
    "set_global_constant": "module_function",
    "set_initializer": "module_function",
    "set_linkage": "module_function",
    "void_type": "type",
})
