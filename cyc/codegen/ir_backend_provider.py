"""定义 Python codegen 与可替换 LLVM IR producer 之间的 opaque contract。"""

from __future__ import annotations

from collections.abc import Sequence
from types import MappingProxyType
from typing import Protocol, runtime_checkable

__all__: list[str] = [
    "IR_BACKEND_PROVIDER_MIGRATION_GROUPS",
    "IR_BACKEND_PROVIDER_MIGRATION_TARGETS",
    "IRBackendBuilderProvider",
    "IRBackendCacheKeyProvider",
    "IRBackendConstantProvider",
    "IRBackendEHProvider",
    "IRBackendModuleProvider",
    "IRBackendProvider",
    "IRBackendTypeProvider",
]


@runtime_checkable
class IRBackendCacheKeyProvider(Protocol):
    """声明 provider 用于编译缓存隔离的稳定身份能力。"""

    def cache_key(self) -> str:
        """返回影响编译缓存身份的稳定 provider 标识。"""

        ...


@runtime_checkable
class IRBackendTypeProvider(Protocol):
    """声明 producer 的类型构造与类型形状查询能力。"""

    def is_backend_instance(self, value: object, class_name: str) -> bool:
        """判断 opaque handle 是否属于指定 backend 类别。"""

        ...

    def int_type(self, bits: int) -> object:
        """创建整数类型。"""

        ...

    def float_type(self) -> object:
        """创建单精度浮点类型。"""

        ...

    def double_type(self) -> object:
        """创建双精度浮点类型。"""

        ...

    def void_type(self) -> object:
        """创建 void 类型。"""

        ...

    def pointer_type(self, typ: object) -> object:
        """创建 opaque pointer 类型。"""

        ...

    def array_type(self, element_type: object, count: int) -> object:
        """创建固定长度 array 类型。"""

        ...

    def literal_struct_type(self, element_types: Sequence[object]) -> object:
        """创建 literal struct 类型。"""

        ...

    def function_type(
        self,
        return_type: object,
        argument_types: Sequence[object] = (),
    ) -> object:
        """创建非 variadic function 类型。"""

        ...

    def function_type_arg_types(self, function_type: object) -> tuple[object, ...]:
        """返回 function type 的参数类型。"""

        ...

    def function_type_return_type(self, function_type: object) -> object:
        """返回 function type 的返回类型。"""

        ...


@runtime_checkable
class IRBackendModuleProvider(Protocol):
    """声明 module、function、global 与 symbol metadata 能力。"""

    def module(self, name: str) -> object:
        """创建 module。"""

        ...

    def set_module_triple(self, module: object, triple: str) -> None:
        """设置 module target triple。"""

        ...

    def module_ir(self, module: object) -> str:
        """序列化 module IR。"""

        ...

    def get_global(self, module: object, name: str) -> object:
        """返回必需的 global。"""

        ...

    def find_global(self, module: object, name: str) -> object | None:
        """查找可选 global。"""

        ...

    def function(self, module: object, function_type: object, name: str) -> object:
        """创建 function。"""

        ...

    def global_variable(self, module: object, typ: object, name: str) -> object:
        """创建 global variable。"""

        ...

    def append_basic_block(self, function: object, name: str) -> object:
        """向 function 追加 basic block。"""

        ...

    def function_args(self, function: object) -> tuple[object, ...]:
        """返回 function arguments。"""

        ...

    def function_arg_types(self, function: object) -> tuple[object, ...]:
        """返回 function 参数类型。"""

        ...

    def function_return_type(self, function: object) -> object:
        """返回 function 返回类型。"""

        ...

    def function_set_personality(self, function: object, personality: object) -> bool:
        """设置 function EH personality。"""

        ...

    def function_add_attribute(self, function: object, attribute: str) -> None:
        """向 function 添加 attribute。"""

        ...

    def set_linkage(self, value: object, linkage: str) -> None:
        """设置 global value linkage。"""

        ...

    def set_global_constant(self, global_value: object, is_constant: bool) -> None:
        """设置 global constant 标记。"""

        ...

    def set_initializer(self, global_value: object, initializer: object) -> None:
        """设置 global initializer。"""

        ...


@runtime_checkable
class IRBackendBuilderProvider(Protocol):
    """声明 instruction builder 与 basic-block 控制流能力。"""

    def builder_at(self, block: object) -> object:
        """创建定位到 block 的 builder。"""

        ...

    def builder_alloca(self, builder: object, typ: object, name: str = "") -> object:
        """生成 alloca。"""

        ...

    def builder_load(self, builder: object, pointer: object, name: str = "") -> object:
        """生成 load。"""

        ...

    def builder_store(self, builder: object, value: object, pointer: object) -> object:
        """生成 store。"""

        ...

    def builder_position_at_end(self, builder: object, block: object) -> None:
        """移动 builder insertion point。"""

        ...

    def builder_extract_value(
        self, builder: object, aggregate: object, index: int, name: str = ""
    ) -> object:
        """生成 extractvalue。"""

        ...

    def builder_insert_value(
        self,
        builder: object,
        aggregate: object,
        value: object,
        index: int,
        name: str = "",
    ) -> object:
        """生成 insertvalue。"""

        ...

    def builder_select(
        self,
        builder: object,
        condition: object,
        true_value: object,
        false_value: object,
        name: str = "",
    ) -> object:
        """生成 select。"""

        ...

    def builder_phi(self, builder: object, typ: object, name: str = "") -> object:
        """生成 PHI。"""

        ...

    def builder_call(
        self,
        builder: object,
        function: object,
        arguments: Sequence[object],
        name: str = "",
    ) -> object:
        """生成 call。"""

        ...

    def builder_add(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成整数加法。"""

        ...

    def builder_sub(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成整数减法。"""

        ...

    def builder_mul(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成整数乘法。"""

        ...

    def builder_sdiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成有符号除法。"""

        ...

    def builder_udiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成无符号除法。"""

        ...

    def builder_srem(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成有符号余数。"""

        ...

    def builder_urem(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成无符号余数。"""

        ...

    def builder_fadd(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成浮点加法。"""

        ...

    def builder_fsub(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成浮点减法。"""

        ...

    def builder_fmul(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成浮点乘法。"""

        ...

    def builder_fdiv(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成浮点除法。"""

        ...

    def builder_and_(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成按位与。"""

        ...

    def builder_or_(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成按位或。"""

        ...

    def builder_xor(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成按位异或。"""

        ...

    def builder_shl(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成左移。"""

        ...

    def builder_lshr(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成逻辑右移。"""

        ...

    def builder_ashr(
        self, builder: object, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成算术右移。"""

        ...

    def builder_not_(self, builder: object, value: object, name: str = "") -> object:
        """生成按位取反。"""

        ...

    def builder_icmp_signed(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成有符号整数比较。"""

        ...

    def builder_icmp_unsigned(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成无符号整数比较。"""

        ...

    def builder_fcmp_ordered(
        self, builder: object, op: str, lhs: object, rhs: object, name: str = ""
    ) -> object:
        """生成 ordered 浮点比较。"""

        ...

    def builder_inttoptr(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 integer-to-pointer cast。"""

        ...

    def builder_ptrtoint(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 pointer-to-integer cast。"""

        ...

    def builder_zext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 zero extension。"""

        ...

    def builder_sext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 sign extension。"""

        ...

    def builder_trunc(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 integer truncation。"""

        ...

    def builder_sitofp(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 signed-integer-to-float cast。"""

        ...

    def builder_uitofp(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 unsigned-integer-to-float cast。"""

        ...

    def builder_fptrunc(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 float truncation。"""

        ...

    def builder_fpext(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 float extension。"""

        ...

    def builder_current_block(self, builder: object) -> object:
        """返回 builder 当前 block。"""

        ...

    def builder_current_function(self, builder: object) -> object:
        """返回 builder 当前 function。"""

        ...

    def block_is_terminated(self, block: object) -> bool:
        """返回 block 是否已有 terminator。"""

        ...

    def block_is_empty(self, block: object) -> bool:
        """返回 block 是否为空。"""

        ...

    def block_name(self, block: object) -> str:
        """返回 block 名称。"""

        ...

    def builder_branch(self, builder: object, target_block: object) -> object:
        """生成无条件 branch。"""

        ...

    def builder_conditional_branch(
        self,
        builder: object,
        condition: object,
        true_block: object,
        false_block: object,
    ) -> object:
        """生成条件 branch。"""

        ...

    def builder_return(self, builder: object, value: object) -> object:
        """生成带值 return。"""

        ...

    def builder_return_void(self, builder: object) -> object:
        """生成 void return。"""

        ...

    def builder_unreachable(self, builder: object) -> object:
        """生成 unreachable。"""

        ...

    def builder_invoke(
        self,
        builder: object,
        function: object,
        arguments: Sequence[object],
        normal_block: object,
        unwind_block: object,
        name: str = "",
    ) -> object:
        """生成 invoke。"""

        ...

    def builder_landingpad(
        self,
        builder: object,
        typ: object,
        name: str = "",
        cleanup: bool = False,
    ) -> object:
        """生成 landingpad。"""

        ...

    def builder_resume(self, builder: object, value: object) -> object:
        """生成 resume。"""

        ...

    def builder_switch(
        self, builder: object, value: object, default_block: object
    ) -> object:
        """生成 switch。"""

        ...

    def builder_bitcast(
        self, builder: object, value: object, target_type: object, name: str = ""
    ) -> object:
        """生成 bitcast。"""

        ...

    def builder_gep(
        self,
        builder: object,
        value: object,
        indices: Sequence[object],
        name: str = "",
    ) -> object:
        """生成 GEP。"""

        ...


@runtime_checkable
class IRBackendConstantProvider(Protocol):
    """声明 constant 与 constant-expression 构造能力。"""

    def bitcast_value(self, value: object, target_type: object) -> object:
        """创建 constant bitcast。"""

        ...

    def gep_value(self, value: object, indices: Sequence[object]) -> object:
        """创建 constant GEP。"""

        ...

    def constant(self, typ: object, value: object) -> object:
        """创建 backend constant。"""

        ...


@runtime_checkable
class IRBackendEHProvider(Protocol):
    """声明 zero-cost EH 专用 IR 构造能力。"""

    def catch_clause(self, value: object) -> object:
        """创建 landingpad catch clause。"""

        ...


@runtime_checkable
class IRBackendProvider(
    IRBackendTypeProvider,
    IRBackendModuleProvider,
    IRBackendBuilderProvider,
    IRBackendConstantProvider,
    IRBackendEHProvider,
    IRBackendCacheKeyProvider,
    Protocol,
):
    """聚合 Python codegen 所需的完整、可替换 producer contract。"""


IR_BACKEND_PROVIDER_MIGRATION_TARGETS = (
    MappingProxyType(
        {
            "array_type": "llvm::ArrayType::get(element_type, count)",
            "builder_alloca": "llvm::IRBuilder<>::CreateAlloca(type, nullptr, name)",
            "builder_load": "llvm::IRBuilder<>::CreateLoad(pointee_type, ptr, name)",
            "builder_store": "llvm::IRBuilder<>::CreateStore(value, ptr)",
            "builder_position_at_end": "llvm::IRBuilder<>::SetInsertPoint(block)",
            "builder_extract_value": (
                "llvm::IRBuilder<>::CreateExtractValue(aggregate, index, name)"
            ),
            "builder_insert_value": (
                "llvm::IRBuilder<>::CreateInsertValue(aggregate, value, index, name)"
            ),
            "builder_select": (
                "llvm::IRBuilder<>::CreateSelect(condition, true_value, false_value, name)"
            ),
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
            "builder_icmp_signed": (
                "llvm::IRBuilder<>::CreateICmp(signed_predicate, lhs, rhs, name)"
            ),
            "builder_icmp_unsigned": (
                "llvm::IRBuilder<>::CreateICmp(unsigned_predicate, lhs, rhs, name)"
            ),
            "builder_fcmp_ordered": (
                "llvm::IRBuilder<>::CreateFCmp(ordered_predicate, lhs, rhs, name)"
            ),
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
            "builder_conditional_branch": (
                "llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)"
            ),
            "builder_return": "llvm::IRBuilder<>::CreateRet(value)",
            "builder_return_void": "llvm::IRBuilder<>::CreateRetVoid()",
            "builder_unreachable": "llvm::IRBuilder<>::CreateUnreachable()",
            "builder_invoke": (
                "llvm::IRBuilder<>::CreateInvoke(callee, normal_block, unwind_block, args, name)"
            ),
            "builder_landingpad": (
                "llvm::IRBuilder<>::CreateLandingPad(type, clauses, cleanup, name)"
            ),
            "builder_resume": "llvm::IRBuilder<>::CreateResume(value)",
            "builder_switch": "llvm::IRBuilder<>::CreateSwitch(value, default_block)",
            "builder_bitcast": "llvm::IRBuilder<>::CreateBitCast(value, target_type, name)",
            "builder_gep": "llvm::IRBuilder<>::CreateGEP(pointee_type, value, indices, name)",
            "cache_key": "stable producer backend/cache configuration discriminator",
            "catch_clause": "llvm::IRBuilder<> landingpad catch clause construction",
            "constant": (
                "llvm::Constant / llvm::ConstantInt / llvm::ConstantFP / "
                "llvm::ConstantAggregate"
            ),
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
            "global_variable": (
                "new llvm::GlobalVariable(module, type, is_constant, linkage, initializer, name)"
            ),
            "append_basic_block": "llvm::BasicBlock::Create(context, name, function)",
            "int_type": "llvm::IntegerType::get(context, bits)",
            "is_backend_instance": (
                "llvm::isa<> / llvm::dyn_cast<> checks at C++ lowering boundaries"
            ),
            "literal_struct_type": "llvm::StructType::get(context, element_types)",
            "module": "std::make_unique<llvm::Module>(name, context)",
            "module_ir": "llvm::Module::print(raw_string_ostream)",
            "pointer_type": "llvm::PointerType::get(pointee_or_context, address_space)",
            "set_module_triple": "llvm::Module::setTargetTriple(triple)",
            "set_global_constant": "llvm::GlobalVariable::setConstant(is_constant)",
            "set_initializer": "llvm::GlobalVariable::setInitializer(initializer)",
            "set_linkage": "llvm::GlobalValue::setLinkage(linkage)",
            "void_type": "llvm::Type::getVoidTy(context)",
        }
    )
)


IR_BACKEND_PROVIDER_MIGRATION_GROUPS = (
    MappingProxyType(
        {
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
        }
    )
)
