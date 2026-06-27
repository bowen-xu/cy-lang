"""Central LLVM IR factory boundary for Python codegen."""

from __future__ import annotations

from types import MappingProxyType

from cyc.codegen.ir_backend_provider import IRBackendProvider


IR_FACTORY_METHOD_MIGRATION_TARGETS = MappingProxyType({
    "_array_type": "llvm::ArrayType::get(element_type, count)",
    "_append_basic_block": "llvm::BasicBlock::Create(context, name, function)",
    "_alloca": "llvm::IRBuilder<>::CreateAlloca(type, nullptr, name)",
    "_load": "llvm::IRBuilder<>::CreateLoad(pointee_type, ptr, name)",
    "_store": "llvm::IRBuilder<>::CreateStore(value, ptr)",
    "_position_at_end": "llvm::IRBuilder<>::SetInsertPoint(block)",
    "_extract_value": "llvm::IRBuilder<>::CreateExtractValue(aggregate, index, name)",
    "_insert_value": "llvm::IRBuilder<>::CreateInsertValue(aggregate, value, index, name)",
    "_select": "llvm::IRBuilder<>::CreateSelect(condition, true_value, false_value, name)",
    "_phi": "llvm::IRBuilder<>::CreatePHI(type, reserved_values, name)",
    "_call": "llvm::IRBuilder<>::CreateCall(callee, args, name)",
    "_add": "llvm::IRBuilder<>::CreateAdd(lhs, rhs, name)",
    "_sub": "llvm::IRBuilder<>::CreateSub(lhs, rhs, name)",
    "_mul": "llvm::IRBuilder<>::CreateMul(lhs, rhs, name)",
    "_sdiv": "llvm::IRBuilder<>::CreateSDiv(lhs, rhs, name)",
    "_udiv": "llvm::IRBuilder<>::CreateUDiv(lhs, rhs, name)",
    "_srem": "llvm::IRBuilder<>::CreateSRem(lhs, rhs, name)",
    "_urem": "llvm::IRBuilder<>::CreateURem(lhs, rhs, name)",
    "_fadd": "llvm::IRBuilder<>::CreateFAdd(lhs, rhs, name)",
    "_fsub": "llvm::IRBuilder<>::CreateFSub(lhs, rhs, name)",
    "_fmul": "llvm::IRBuilder<>::CreateFMul(lhs, rhs, name)",
    "_fdiv": "llvm::IRBuilder<>::CreateFDiv(lhs, rhs, name)",
    "_and_": "llvm::IRBuilder<>::CreateAnd(lhs, rhs, name)",
    "_or_": "llvm::IRBuilder<>::CreateOr(lhs, rhs, name)",
    "_xor": "llvm::IRBuilder<>::CreateXor(lhs, rhs, name)",
    "_shl": "llvm::IRBuilder<>::CreateShl(lhs, rhs, name)",
    "_lshr": "llvm::IRBuilder<>::CreateLShr(lhs, rhs, name)",
    "_ashr": "llvm::IRBuilder<>::CreateAShr(lhs, rhs, name)",
    "_not_": "llvm::IRBuilder<>::CreateNot(value, name)",
    "_icmp_signed": "llvm::IRBuilder<>::CreateICmp(signed_predicate, lhs, rhs, name)",
    "_icmp_unsigned": "llvm::IRBuilder<>::CreateICmp(unsigned_predicate, lhs, rhs, name)",
    "_fcmp_ordered": "llvm::IRBuilder<>::CreateFCmp(ordered_predicate, lhs, rhs, name)",
    "_inttoptr": "llvm::IRBuilder<>::CreateIntToPtr(value, target_type, name)",
    "_ptrtoint": "llvm::IRBuilder<>::CreatePtrToInt(value, target_type, name)",
    "_zext": "llvm::IRBuilder<>::CreateZExt(value, target_type, name)",
    "_sext": "llvm::IRBuilder<>::CreateSExt(value, target_type, name)",
    "_trunc": "llvm::IRBuilder<>::CreateTrunc(value, target_type, name)",
    "_sitofp": "llvm::IRBuilder<>::CreateSIToFP(value, target_type, name)",
    "_uitofp": "llvm::IRBuilder<>::CreateUIToFP(value, target_type, name)",
    "_fptrunc": "llvm::IRBuilder<>::CreateFPTrunc(value, target_type, name)",
    "_fpext": "llvm::IRBuilder<>::CreateFPExt(value, target_type, name)",
    "_bitcast_value": "llvm::ConstantExpr::getBitCast(value, target_type)",
    "_catch_clause": "llvm::IRBuilder<> landingpad catch clause construction",
    "_const": "llvm::Constant / llvm::ConstantInt / llvm::ConstantFP / llvm::ConstantAggregate",
    "_create_function": "llvm::Function::Create(function_type, linkage, name, module)",
    "_create_function_from_type": "llvm::Function::Create(function_type, linkage, name, module)",
    "_create_module": "std::make_unique<llvm::Module>(name, context)",
    "_double_type": "llvm::Type::getDoubleTy(context)",
    "_float_type": "llvm::Type::getFloatTy(context)",
    "_fn_ptr_type": "llvm::PointerType::get(function_type, address_space)",
    "_fn_type": "llvm::FunctionType::get(return_type, arg_types, is_var_arg)",
    "_function_type_arg_types": "llvm::FunctionType::params() iteration",
    "_function_type_return_type": "llvm::FunctionType::getReturnType()",
    "_function_add_attribute": "llvm::Function::addFnAttr(attribute)",
    "_function_set_personality": "llvm::Function::setPersonalityFn(personality_function)",
    "_function_args": "llvm::Function::args() iteration",
    "_function_arg_types": "llvm::Function::getFunctionType()->params() iteration",
    "_function_return_type": "llvm::Function::getFunctionType()->getReturnType()",
    "_gep_value": "llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)",
    "_find_global": "llvm::Module::getNamedValue(name)",
    "_get_global": "llvm::Module::getNamedValue(name) with required-symbol error handling",
    "_global_variable": "new llvm::GlobalVariable(module, type, is_constant, linkage, initializer, name)",
    "_current_block": "llvm::IRBuilder<>::GetInsertBlock()",
    "_current_function": "llvm::IRBuilder<>::GetInsertBlock()->getParent()",
    "_block_is_empty": "llvm::BasicBlock::empty()",
    "_block_is_terminated": "llvm::BasicBlock::getTerminator() != nullptr",
    "_block_name": "llvm::BasicBlock::getName()",
    "_branch": "llvm::IRBuilder<>::CreateBr(target_block)",
    "_cbranch": "llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)",
    "_ret": "llvm::IRBuilder<>::CreateRet(value)",
    "_ret_void": "llvm::IRBuilder<>::CreateRetVoid()",
    "_unreachable": "llvm::IRBuilder<>::CreateUnreachable()",
    "_invoke": "llvm::IRBuilder<>::CreateInvoke(callee, normal_block, unwind_block, args, name)",
    "_landingpad": "llvm::IRBuilder<>::CreateLandingPad(type, clauses, cleanup, name)",
    "_resume": "llvm::IRBuilder<>::CreateResume(value)",
    "_switch": "llvm::IRBuilder<>::CreateSwitch(value, default_block)",
    "_bitcast": "llvm::IRBuilder<>::CreateBitCast(value, target_type, name)",
    "_gep": "llvm::IRBuilder<>::CreateGEP(pointee_type, value, indices, name)",
    "_get_ir_backend": "C++ producer dependency injection boundary / context-owned LLVM IR construction backend",
    "_int_type": "llvm::IntegerType::get(context, bits)",
    "_ir_builder_at": "llvm::IRBuilder<> builder(block)",
    "_is_backend_instance": "llvm::isa<> / llvm::dyn_cast<> checks at C++ lowering boundaries",
    "_module_ir": "llvm::Module::print(raw_string_ostream)",
    "_ptr_to": "llvm::PointerType::get(pointee_or_context, address_space)",
    "_set_global_constant": "llvm::GlobalVariable::setConstant(is_constant)",
    "_set_initializer": "llvm::GlobalVariable::setInitializer(initializer)",
    "_set_linkage": "llvm::GlobalValue::setLinkage(linkage)",
    "_set_module_triple": "llvm::Module::setTargetTriple(triple)",
    "_struct_type": "llvm::StructType::get(context, element_types)",
    "_void_type": "llvm::Type::getVoidTy(context)",
})


IR_FACTORY_METHOD_MIGRATION_GROUPS = MappingProxyType({
    "_array_type": "type",
    "_append_basic_block": "builder",
    "_alloca": "builder",
    "_load": "builder",
    "_store": "builder",
    "_position_at_end": "builder",
    "_extract_value": "builder",
    "_insert_value": "builder",
    "_select": "builder",
    "_phi": "builder",
    "_call": "builder",
    "_add": "builder",
    "_sub": "builder",
    "_mul": "builder",
    "_sdiv": "builder",
    "_udiv": "builder",
    "_srem": "builder",
    "_urem": "builder",
    "_fadd": "builder",
    "_fsub": "builder",
    "_fmul": "builder",
    "_fdiv": "builder",
    "_and_": "builder",
    "_or_": "builder",
    "_xor": "builder",
    "_shl": "builder",
    "_lshr": "builder",
    "_ashr": "builder",
    "_not_": "builder",
    "_icmp_signed": "builder",
    "_icmp_unsigned": "builder",
    "_fcmp_ordered": "builder",
    "_inttoptr": "builder",
    "_ptrtoint": "builder",
    "_zext": "builder",
    "_sext": "builder",
    "_trunc": "builder",
    "_sitofp": "builder",
    "_uitofp": "builder",
    "_fptrunc": "builder",
    "_fpext": "builder",
    "_bitcast_value": "constant",
    "_catch_clause": "eh",
    "_const": "constant",
    "_create_function": "module_function",
    "_create_function_from_type": "module_function",
    "_create_module": "module_function",
    "_double_type": "type",
    "_float_type": "type",
    "_fn_ptr_type": "type",
    "_fn_type": "type",
    "_function_type_arg_types": "type",
    "_function_type_return_type": "type",
    "_function_add_attribute": "module_function",
    "_function_set_personality": "module_function",
    "_function_args": "module_function",
    "_function_arg_types": "module_function",
    "_function_return_type": "module_function",
    "_gep_value": "constant",
    "_find_global": "module_function",
    "_get_global": "module_function",
    "_global_variable": "module_function",
    "_current_block": "builder",
    "_current_function": "builder",
    "_block_is_empty": "builder",
    "_block_is_terminated": "builder",
    "_block_name": "builder",
    "_branch": "builder",
    "_cbranch": "builder",
    "_ret": "builder",
    "_ret_void": "builder",
    "_unreachable": "builder",
    "_invoke": "builder",
    "_landingpad": "builder",
    "_resume": "builder",
    "_switch": "builder",
    "_bitcast": "builder",
    "_gep": "builder",
    "_get_ir_backend": "provider",
    "_int_type": "type",
    "_ir_builder_at": "builder",
    "_is_backend_instance": "type",
    "_module_ir": "module_function",
    "_ptr_to": "type",
    "_set_global_constant": "module_function",
    "_set_initializer": "module_function",
    "_set_linkage": "module_function",
    "_set_module_triple": "module_function",
    "_struct_type": "type",
    "_void_type": "type",
})


class LLVMIRTypeFactoryMixin:
    """Construct and identify LLVM type/value objects during Python codegen."""

    _ir_backend: IRBackendProvider | None = None

    def _get_ir_backend(self) -> IRBackendProvider:
        backend = self._ir_backend
        if backend is None:
            # Keep the concrete default provider decision outside the factory.
            # Explicit provider injection can bypass llvmlite entirely, and the
            # eventual native/C++ producer cutover only needs to update the
            # registry.
            from cyc.codegen.ir_backend_registry import create_default_ir_backend_provider

            backend = create_default_ir_backend_provider()
            self._ir_backend = backend
        return backend

    def _is_backend_instance(self, value, class_name: str) -> bool:
        return self._get_ir_backend().is_backend_instance(value, class_name)

    def _int_type(self, bits: int):
        return self._get_ir_backend().int_type(bits)

    def _float_type(self):
        return self._get_ir_backend().float_type()

    def _double_type(self):
        return self._get_ir_backend().double_type()

    def _void_type(self):
        return self._get_ir_backend().void_type()

    def _ptr_to(self, typ):
        return self._get_ir_backend().pointer_type(typ)

    def _array_type(self, element_type, count: int):
        return self._get_ir_backend().array_type(element_type, count)

    def _struct_type(self, element_types):
        return self._get_ir_backend().literal_struct_type(element_types)

    def _fn_type(self, ret_type, arg_types=()):
        return self._get_ir_backend().function_type(ret_type, arg_types)

    def _fn_ptr_type(self, ret_type, arg_types=()):
        return self._ptr_to(self._fn_type(ret_type, arg_types))

    def _function_type_arg_types(self, function_type):
        return self._get_ir_backend().function_type_arg_types(function_type)

    def _function_type_return_type(self, function_type):
        return self._get_ir_backend().function_type_return_type(function_type)


class LLVMIRModuleFactoryMixin:
    """Construct module-level LLVM objects during Python codegen."""

    def _create_module(self, name: str):
        return self._get_ir_backend().module(name)

    def _set_module_triple(self, triple: str, module=None) -> None:
        self._get_ir_backend().set_module_triple(self._llvm_module if module is None else module, triple)

    def _module_ir(self, module=None) -> str:
        return self._get_ir_backend().module_ir(self._llvm_module if module is None else module)

    def _get_global(self, name: str, module=None):
        return self._get_ir_backend().get_global(self._llvm_module if module is None else module, name)

    def _find_global(self, name: str, module=None):
        return self._get_ir_backend().find_global(self._llvm_module if module is None else module, name)

    def _create_function(self, name: str, ret_type, arg_types=()):
        return self._get_ir_backend().function(self._llvm_module, self._fn_type(ret_type, arg_types), name)

    def _create_function_from_type(self, name: str, fn_type):
        return self._get_ir_backend().function(self._llvm_module, fn_type, name)

    def _global_variable(self, name: str, typ):
        return self._get_ir_backend().global_variable(self._llvm_module, typ, name)

    def _append_basic_block(self, function, name: str):
        return self._get_ir_backend().append_basic_block(function, name)

    def _function_args(self, function):
        return self._get_ir_backend().function_args(function)

    def _function_arg_types(self, function):
        return self._get_ir_backend().function_arg_types(function)

    def _function_return_type(self, function):
        return self._get_ir_backend().function_return_type(function)

    def _function_set_personality(self, function, personality) -> bool:
        setter = getattr(self._get_ir_backend(), "function_set_personality", None)
        if setter is None:
            return False
        setter(function, personality)
        return True

    def _function_add_attribute(self, function, attribute: str) -> None:
        self._get_ir_backend().function_add_attribute(function, attribute)

    def _set_linkage(self, value, linkage: str) -> None:
        self._get_ir_backend().set_linkage(value, linkage)

    def _set_global_constant(self, global_value, is_constant: bool) -> None:
        self._get_ir_backend().set_global_constant(global_value, is_constant)

    def _set_initializer(self, global_value, initializer) -> None:
        self._get_ir_backend().set_initializer(global_value, initializer)


class LLVMIRBuilderFactoryMixin:
    """Construct instruction builders at explicit insertion points."""

    def _ir_builder_at(self, block):
        return self._get_ir_backend().builder_at(block)

    def _alloca(self, typ, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_alloca(
            self._builder if builder is None else builder,
            typ,
            name,
        )

    def _load(self, ptr, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_load(
            self._builder if builder is None else builder,
            ptr,
            name,
        )

    def _store(self, value, ptr, *, builder=None):
        return self._get_ir_backend().builder_store(
            self._builder if builder is None else builder,
            value,
            ptr,
        )

    def _position_at_end(self, block, *, builder=None) -> None:
        self._get_ir_backend().builder_position_at_end(
            self._builder if builder is None else builder,
            block,
        )

    def _extract_value(self, aggregate, index, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_extract_value(
            self._builder if builder is None else builder,
            aggregate,
            index,
            name,
        )

    def _insert_value(self, aggregate, value, index, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_insert_value(
            self._builder if builder is None else builder,
            aggregate,
            value,
            index,
            name,
        )

    def _select(self, condition, true_value, false_value, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_select(
            self._builder if builder is None else builder,
            condition,
            true_value,
            false_value,
            name,
        )

    def _phi(self, typ, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_phi(
            self._builder if builder is None else builder,
            typ,
            name,
        )

    def _call(self, function, args, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_call(
            self._builder if builder is None else builder,
            function,
            args,
            name,
        )

    def _add(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_add(self._builder if builder is None else builder, lhs, rhs, name)

    def _sub(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_sub(self._builder if builder is None else builder, lhs, rhs, name)

    def _mul(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_mul(self._builder if builder is None else builder, lhs, rhs, name)

    def _sdiv(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_sdiv(self._builder if builder is None else builder, lhs, rhs, name)

    def _udiv(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_udiv(self._builder if builder is None else builder, lhs, rhs, name)

    def _srem(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_srem(self._builder if builder is None else builder, lhs, rhs, name)

    def _urem(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_urem(self._builder if builder is None else builder, lhs, rhs, name)

    def _fadd(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fadd(self._builder if builder is None else builder, lhs, rhs, name)

    def _fsub(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fsub(self._builder if builder is None else builder, lhs, rhs, name)

    def _fmul(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fmul(self._builder if builder is None else builder, lhs, rhs, name)

    def _fdiv(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fdiv(self._builder if builder is None else builder, lhs, rhs, name)

    def _and_(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_and_(self._builder if builder is None else builder, lhs, rhs, name)

    def _or_(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_or_(self._builder if builder is None else builder, lhs, rhs, name)

    def _xor(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_xor(self._builder if builder is None else builder, lhs, rhs, name)

    def _shl(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_shl(self._builder if builder is None else builder, lhs, rhs, name)

    def _lshr(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_lshr(self._builder if builder is None else builder, lhs, rhs, name)

    def _ashr(self, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_ashr(self._builder if builder is None else builder, lhs, rhs, name)

    def _not_(self, value, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_not_(self._builder if builder is None else builder, value, name)

    def _icmp_signed(self, op: str, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_icmp_signed(
            self._builder if builder is None else builder,
            op,
            lhs,
            rhs,
            name,
        )

    def _icmp_unsigned(self, op: str, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_icmp_unsigned(
            self._builder if builder is None else builder,
            op,
            lhs,
            rhs,
            name,
        )

    def _fcmp_ordered(self, op: str, lhs, rhs, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fcmp_ordered(
            self._builder if builder is None else builder,
            op,
            lhs,
            rhs,
            name,
        )

    def _inttoptr(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_inttoptr(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _ptrtoint(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_ptrtoint(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _zext(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_zext(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _sext(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_sext(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _trunc(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_trunc(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _sitofp(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_sitofp(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _uitofp(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_uitofp(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _fptrunc(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fptrunc(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _fpext(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_fpext(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _current_block(self, builder=None):
        return self._get_ir_backend().builder_current_block(self._builder if builder is None else builder)

    def _current_function(self, builder=None):
        return self._get_ir_backend().builder_current_function(self._builder if builder is None else builder)

    def _block_is_terminated(self, block=None):
        return self._get_ir_backend().block_is_terminated(self._current_block() if block is None else block)

    def _block_is_empty(self, block):
        backend = self._get_ir_backend()
        checker = getattr(backend, "block_is_empty", None)
        if checker is not None:
            return checker(block)
        return not bool(getattr(block, "instructions", ()))

    def _block_name(self, block):
        return self._get_ir_backend().block_name(block)

    def _branch(self, target_block, *, builder=None):
        return self._get_ir_backend().builder_branch(self._builder if builder is None else builder, target_block)

    def _cbranch(self, condition, true_block, false_block, *, builder=None):
        return self._get_ir_backend().builder_conditional_branch(
            self._builder if builder is None else builder,
            condition,
            true_block,
            false_block,
        )

    def _ret(self, value, *, builder=None):
        return self._get_ir_backend().builder_return(self._builder if builder is None else builder, value)

    def _ret_void(self, *, builder=None):
        return self._get_ir_backend().builder_return_void(self._builder if builder is None else builder)

    def _unreachable(self, *, builder=None):
        return self._get_ir_backend().builder_unreachable(self._builder if builder is None else builder)

    def _invoke(self, function, args, normal_block, unwind_block, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_invoke(
            self._builder if builder is None else builder,
            function,
            args,
            normal_block,
            unwind_block,
            name,
        )

    def _landingpad(self, typ, *, name: str = "", cleanup: bool = False, builder=None):
        return self._get_ir_backend().builder_landingpad(
            self._builder if builder is None else builder,
            typ,
            name,
            cleanup,
        )

    def _resume(self, value, *, builder=None):
        return self._get_ir_backend().builder_resume(
            self._builder if builder is None else builder,
            value,
        )

    def _switch(self, value, default_block, *, builder=None):
        return self._get_ir_backend().builder_switch(
            self._builder if builder is None else builder,
            value,
            default_block,
        )

    def _bitcast(self, value, target_type, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_bitcast(
            self._builder if builder is None else builder,
            value,
            target_type,
            name,
        )

    def _gep(self, value, indices, *, name: str = "", builder=None):
        return self._get_ir_backend().builder_gep(
            self._builder if builder is None else builder,
            value,
            indices,
            name,
        )


class LLVMIRConstantFactoryMixin:
    """Construct LLVM constants at the producer boundary."""

    def _bitcast_value(self, value, target_type):
        return self._get_ir_backend().bitcast_value(value, target_type)

    def _gep_value(self, value, indices):
        return self._get_ir_backend().gep_value(value, indices)

    def _const(self, typ, value):
        return self._get_ir_backend().constant(typ, value)


class LLVMIREHFactoryMixin:
    """Construct EH-specific LLVM IR objects at the producer boundary."""

    def _catch_clause(self, value):
        return self._get_ir_backend().catch_clause(value)


class LLVMIRFactoryMixin(
    LLVMIRTypeFactoryMixin,
    LLVMIRModuleFactoryMixin,
    LLVMIRBuilderFactoryMixin,
    LLVMIRConstantFactoryMixin,
    LLVMIREHFactoryMixin,
):
    """Compose the transitional llvmlite-backed factory surface for codegen."""
