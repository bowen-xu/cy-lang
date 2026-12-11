"""Test-only LLVM IR construction helpers.

Production codegen must not depend on ``cyc.codegen.ir``. These helpers keep
unit-test fixtures readable without keeping a production llvmlite-backed
provider alive.

The provider in this module is only an Adapter for legacy typed-pointer unit tests.
The production registry remains native-only; new tests should prefer verifying
the native provider rather than expanding this compatibility surface.
"""

from __future__ import annotations

import llvmlite.ir as _ir

from cyc.codegen.ir_backend_provider import (
    IRBackendBuilderProvider,
    IRBackendConstantProvider,
    IRBackendEHProvider,
    IRBackendModuleProvider,
    IRBackendProvider,
    IRBackendTypeProvider,
)
from cyc.codegen.llvm_gen import LLVMCodeGen as _ProductionLLVMCodeGen


def create_int_type(bits: int):
    return _ir.IntType(int(bits))


def create_float_type():
    return _ir.FloatType()


def create_double_type():
    return _ir.DoubleType()


def create_void_type():
    return _ir.VoidType()


def create_pointer_type(typ):
    return _ir.PointerType(typ)


def create_array_type(element_type, count: int):
    return _ir.ArrayType(element_type, int(count))


def create_literal_struct_type(element_types):
    return _ir.LiteralStructType(list(element_types))


def create_function_type(ret_type, arg_types=()):
    return _ir.FunctionType(ret_type, list(arg_types))


def create_module(name: str):
    return _ir.Module(name=name)


def create_function(module, function_type, name: str):
    return _ir.Function(module, function_type, name)


def create_global_variable(module, typ, name: str):
    return _ir.GlobalVariable(module, typ, name=name)


def create_ir_builder_at(block):
    return _ir.IRBuilder(block)


def create_constant(typ, value):
    return _ir.Constant(typ, value)


def _mro_contains_class_name(value, class_name: str) -> bool:
    """Return whether ``value`` is an instance of a backend class by name.

    The transitional provider is the only production codegen module that owns
    the ``llvmlite.ir`` dependency. ``cyc.codegen.ir`` remains as a legacy
    tests/tooling fixture until the Python producer is fully removed.
    """

    return any(cls.__name__ == class_name for cls in type(value).__mro__)


class LLVMLiteIRTypeProviderMixin(IRBackendTypeProvider):
    """llvmlite-backed type construction group."""

    def is_backend_instance(self, value, class_name: str) -> bool:
        return _mro_contains_class_name(value, class_name)

    def int_type(self, bits: int):
        return _ir.IntType(int(bits))

    def float_type(self):
        return _ir.FloatType()

    def double_type(self):
        return _ir.DoubleType()

    def void_type(self):
        return _ir.VoidType()

    def pointer_type(self, typ):
        return _ir.PointerType(typ)

    def array_type(self, element_type, count: int):
        return _ir.ArrayType(element_type, int(count))

    def literal_struct_type(self, element_types):
        return _ir.LiteralStructType(list(element_types))

    def function_type(self, ret_type, arg_types=()):
        return _ir.FunctionType(ret_type, list(arg_types))

    def function_type_arg_types(self, function_type):
        return tuple(function_type.args)

    def function_type_return_type(self, function_type):
        return function_type.return_type


class LLVMLiteIRModuleProviderMixin(IRBackendModuleProvider):
    """llvmlite-backed module, function, and global construction group."""

    def module(self, name: str):
        return _ir.Module(name=name)

    def set_module_triple(self, module, triple: str) -> None:
        module.triple = triple

    def module_ir(self, module) -> str:
        ir = str(module)
        for function_name, personality in self._test_personalities.get(
            module,
            {},
        ).items():
            ir = _inject_test_personality(ir, function_name, personality)
        return ir

    def get_global(self, module, name: str):
        return module.get_global(name)

    def find_global(self, module, name: str):
        return module.globals.get(name)

    def function(self, module, function_type, name: str):
        return _ir.Function(module, function_type, name)

    def global_variable(self, module, typ, name: str):
        return _ir.GlobalVariable(module, typ, name=name)

    def append_basic_block(self, function, name: str):
        return function.append_basic_block(name)

    def function_args(self, function):
        return tuple(function.args)

    def function_arg_types(self, function):
        return tuple(function.function_type.args)

    def function_return_type(self, function):
        return function.function_type.return_type

    def function_set_personality(self, function, personality) -> bool:
        function.attributes.personality = personality
        self._test_personalities.setdefault(function.module, {})[
            function.name
        ] = personality.name
        # The provider output contract for module_ir includes this metadata.
        return True

    def function_add_attribute(self, function, attribute: str) -> None:
        function.attributes.add(attribute)

    def set_linkage(self, value, linkage: str) -> None:
        value.linkage = linkage

    def set_global_constant(self, global_value, is_constant: bool) -> None:
        global_value.global_constant = is_constant

    def set_initializer(self, global_value, initializer) -> None:
        global_value.initializer = initializer


class LLVMLiteIRBuilderProviderMixin(IRBackendBuilderProvider):
    """llvmlite-backed instruction builder group."""

    def builder_at(self, block):
        return _ir.IRBuilder(block)

    def builder_alloca(self, builder, typ, name: str = ""):
        return builder.alloca(typ, name=name)

    def builder_load(self, builder, ptr, name: str = ""):
        return builder.load(ptr, name=name)

    def builder_store(self, builder, value, ptr):
        return builder.store(value, ptr)

    def builder_position_at_end(self, builder, block) -> None:
        builder.position_at_end(block)

    def builder_extract_value(self, builder, aggregate, index, name: str = ""):
        return builder.extract_value(aggregate, index, name=name)

    def builder_insert_value(self, builder, aggregate, value, index, name: str = ""):
        return builder.insert_value(aggregate, value, index, name=name)

    def builder_select(self, builder, condition, true_value, false_value, name: str = ""):
        return builder.select(condition, true_value, false_value, name=name)

    def builder_phi(self, builder, typ, name: str = ""):
        return builder.phi(typ, name=name)

    def builder_call(self, builder, function, args, name: str = ""):
        return builder.call(function, list(args), name=name)

    def builder_add(self, builder, lhs, rhs, name: str = ""):
        return builder.add(lhs, rhs, name=name)

    def builder_sub(self, builder, lhs, rhs, name: str = ""):
        return builder.sub(lhs, rhs, name=name)

    def builder_mul(self, builder, lhs, rhs, name: str = ""):
        return builder.mul(lhs, rhs, name=name)

    def builder_sdiv(self, builder, lhs, rhs, name: str = ""):
        return builder.sdiv(lhs, rhs, name=name)

    def builder_udiv(self, builder, lhs, rhs, name: str = ""):
        return builder.udiv(lhs, rhs, name=name)

    def builder_srem(self, builder, lhs, rhs, name: str = ""):
        return builder.srem(lhs, rhs, name=name)

    def builder_urem(self, builder, lhs, rhs, name: str = ""):
        return builder.urem(lhs, rhs, name=name)

    def builder_fadd(self, builder, lhs, rhs, name: str = ""):
        return builder.fadd(lhs, rhs, name=name)

    def builder_fsub(self, builder, lhs, rhs, name: str = ""):
        return builder.fsub(lhs, rhs, name=name)

    def builder_fmul(self, builder, lhs, rhs, name: str = ""):
        return builder.fmul(lhs, rhs, name=name)

    def builder_fdiv(self, builder, lhs, rhs, name: str = ""):
        return builder.fdiv(lhs, rhs, name=name)

    def builder_and_(self, builder, lhs, rhs, name: str = ""):
        return builder.and_(lhs, rhs, name=name)

    def builder_or_(self, builder, lhs, rhs, name: str = ""):
        return builder.or_(lhs, rhs, name=name)

    def builder_xor(self, builder, lhs, rhs, name: str = ""):
        return builder.xor(lhs, rhs, name=name)

    def builder_shl(self, builder, lhs, rhs, name: str = ""):
        return builder.shl(lhs, rhs, name=name)

    def builder_lshr(self, builder, lhs, rhs, name: str = ""):
        return builder.lshr(lhs, rhs, name=name)

    def builder_ashr(self, builder, lhs, rhs, name: str = ""):
        return builder.ashr(lhs, rhs, name=name)

    def builder_not_(self, builder, value, name: str = ""):
        return builder.not_(value, name=name)

    def builder_icmp_signed(self, builder, op: str, lhs, rhs, name: str = ""):
        return builder.icmp_signed(op, lhs, rhs, name=name)

    def builder_icmp_unsigned(self, builder, op: str, lhs, rhs, name: str = ""):
        return builder.icmp_unsigned(op, lhs, rhs, name=name)

    def builder_fcmp_ordered(self, builder, op: str, lhs, rhs, name: str = ""):
        return builder.fcmp_ordered(op, lhs, rhs, name=name)

    def builder_inttoptr(self, builder, value, target_type, name: str = ""):
        return builder.inttoptr(value, target_type, name=name)

    def builder_ptrtoint(self, builder, value, target_type, name: str = ""):
        # LLVM IRBuilder returns constant expressions for constant inputs, for global initializers.
        if isinstance(value, _ir.Constant):
            return value.ptrtoint(target_type)
        return builder.ptrtoint(value, target_type, name=name)

    def builder_zext(self, builder, value, target_type, name: str = ""):
        return builder.zext(value, target_type, name=name)

    def builder_sext(self, builder, value, target_type, name: str = ""):
        return builder.sext(value, target_type, name=name)

    def builder_trunc(self, builder, value, target_type, name: str = ""):
        return builder.trunc(value, target_type, name=name)

    def builder_sitofp(self, builder, value, target_type, name: str = ""):
        return builder.sitofp(value, target_type, name=name)

    def builder_uitofp(self, builder, value, target_type, name: str = ""):
        return builder.uitofp(value, target_type, name=name)

    def builder_fptrunc(self, builder, value, target_type, name: str = ""):
        return builder.fptrunc(value, target_type, name=name)

    def builder_fpext(self, builder, value, target_type, name: str = ""):
        return builder.fpext(value, target_type, name=name)

    def builder_current_block(self, builder):
        return builder.block

    def builder_current_function(self, builder):
        return builder.function

    def block_is_terminated(self, block) -> bool:
        return block.is_terminated

    def block_is_empty(self, block) -> bool:
        return not block.instructions

    def block_name(self, block) -> str:
        return block.name

    def builder_branch(self, builder, target_block):
        return builder.branch(target_block)

    def builder_conditional_branch(self, builder, condition, true_block, false_block):
        return builder.cbranch(condition, true_block, false_block)

    def builder_return(self, builder, value):
        return builder.ret(value)

    def builder_return_void(self, builder):
        return builder.ret_void()

    def builder_unreachable(self, builder):
        return builder.unreachable()

    def builder_invoke(self, builder, function, args, normal_block, unwind_block, name: str = ""):
        return builder.invoke(function, list(args), normal_block, unwind_block, name=name)

    def builder_landingpad(self, builder, typ, name: str = "", cleanup: bool = False):
        return builder.landingpad(typ, name=name, cleanup=cleanup)

    def builder_resume(self, builder, value):
        return builder.resume(value)

    def builder_switch(self, builder, value, default_block):
        return builder.switch(value, default_block)

    def builder_bitcast(self, builder, value, target_type, name: str = ""):
        return builder.bitcast(value, target_type, name=name)

    def builder_gep(self, builder, value, indices, name: str = ""):
        return builder.gep(value, list(indices), name=name)


class LLVMLiteIRConstantProviderMixin(IRBackendConstantProvider):
    """llvmlite-backed constant construction group."""

    def bitcast_value(self, value, target_type):
        return value.bitcast(target_type)

    def gep_value(self, value, indices):
        return value.gep(indices)

    def constant(self, typ, value):
        return _ir.Constant(typ, value)


class LLVMLiteIREHProviderMixin(IRBackendEHProvider):
    """llvmlite-backed EH construction group."""

    def catch_clause(self, value):
        return _ir.CatchClause(value)


class LLVMLiteIRBackendProvider(
    LLVMLiteIRTypeProviderMixin,
    LLVMLiteIRModuleProviderMixin,
    LLVMLiteIRBuilderProviderMixin,
    LLVMLiteIRConstantProviderMixin,
    LLVMLiteIREHProviderMixin,
    IRBackendProvider,
):
    """Provider object behind the transitional Python IR factory boundary.

    The implementation mirrors the provider contract's migration groups so the
    future C++ producer can replace one construction group at a time without
    changing feature-family codegen mixins.
    """

    def __init__(self) -> None:
        self._test_personalities: dict[object, dict[str, str]] = {}

    def cache_key(self) -> str:
        return "llvmlite-ir-provider"


def create_test_ir_backend_provider() -> IRBackendProvider:
    """Return an llvmlite provider isolated within the test process."""

    return LLVMLiteIRBackendProvider()


def _inject_test_personality(ir: str, function_name: str, personality: str) -> str:
    """Fill in the personality that the llvmlite test Adapter cannot serialize."""

    quoted_symbol = f'@"{function_name}"('
    bare_symbol = f"@{function_name}("
    personality_attr = (
        "personality i32 (i32, i32, i64, i8*, i8*)* "
        f'@"{personality}"'
    )
    updated_lines: list[str] = []
    injected = False
    pending_header = False
    for line in ir.splitlines():
        if pending_header:
            if " personality " in line:
                pending_header = False
            elif line.strip() == "{":
                updated_lines[-1] = (
                    f"{updated_lines[-1].rstrip()} {personality_attr} {{"
                )
                injected = True
                pending_header = False
                continue
            elif line.rstrip().endswith("{"):
                brace_index = line.rfind("{")
                line = (
                    f"{line[:brace_index].rstrip()} {personality_attr} "
                    f"{line[brace_index:]}"
                )
                injected = True
                pending_header = False
            updated_lines.append(line)
            continue
        if (
            not injected
            and line.startswith("define ")
            and " personality " not in line
            and (quoted_symbol in line or bare_symbol in line)
        ):
            if line.rstrip().endswith("{"):
                brace_index = line.rfind("{")
                line = (
                    f"{line[:brace_index].rstrip()} {personality_attr} "
                    f"{line[brace_index:]}"
                )
                injected = True
            else:
                pending_header = True
        updated_lines.append(line)
    if not injected:
        raise KeyError(
            f"Could not inject test personality for function: {function_name}"
        )
    return "\n".join(updated_lines) + ("\n" if ir.endswith("\n") else "")


class LLVMCodeGen(_ProductionLLVMCodeGen):
    """Inject the test-only llvmlite provider for legacy typed-pointer unit tests."""

    def __init__(self, module_name: str = "main") -> None:
        super().__init__(
            module_name,
            ir_backend_provider=create_test_ir_backend_provider(),
        )
        # Unit tests calling cleanup helpers directly skip the module declaration phase.
        self._declare_eh_personalities([])
