import os
import unittest
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

from cyc.codegen.ir_backend_provider import (
    IRBackendBuilderProvider,
    IRBackendConstantProvider,
    IRBackendEHProvider,
    IRBackendModuleProvider,
    IRBackendProvider,
    IRBackendTypeProvider,
)
from cyc.codegen.ir_factory import LLVMIRFactoryMixin
from cyc.codegen.ir_backend_registry import (
    PRODUCER_BACKEND_ENV,
    create_default_ir_backend_provider,
    default_ir_backend_provider_cache_key,
    selected_ir_backend_provider_name,
)
from cyc.codegen.llvmlite_ir_provider import (
    LLVMLiteIRBackendProvider,
    LLVMLiteIRBuilderProviderMixin,
    LLVMLiteIRConstantProviderMixin,
    LLVMLiteIREHProviderMixin,
    LLVMLiteIRModuleProviderMixin,
    LLVMLiteIRTypeProviderMixin,
)
from cyc.codegen.llvm_gen import LLVMCodeGen


class RecordingIRBackend:
    def __init__(self):
        self.calls = []
        self.classes = {"Known": object}

    def cache_key(self) -> str:
        return "recording-ir-backend"

    def is_backend_instance(self, value, class_name: str) -> bool:
        self.calls.append(("is_backend_instance", value, class_name))
        return isinstance(value, self.classes[class_name])

    def int_type(self, bits: int):
        self.calls.append(("int_type", bits))
        return f"i{bits}"

    def float_type(self):
        self.calls.append(("float_type",))
        return "float"

    def double_type(self):
        self.calls.append(("double_type",))
        return "double"

    def void_type(self):
        self.calls.append(("void_type",))
        return "void"

    def pointer_type(self, typ):
        self.calls.append(("pointer_type", typ))
        return ("ptr", typ)

    def array_type(self, element_type, count: int):
        self.calls.append(("array_type", element_type, count))
        return ("array", element_type, count)

    def literal_struct_type(self, element_types):
        values = tuple(element_types)
        self.calls.append(("literal_struct_type", values))
        return ("struct", values)

    def function_type(self, ret_type, arg_types=()):
        values = tuple(arg_types)
        self.calls.append(("function_type", ret_type, values))
        return ("fn_type", ret_type, values)

    def function_type_arg_types(self, function_type):
        self.calls.append(("function_type_arg_types", function_type))
        return ("i64", "i8*")

    def function_type_return_type(self, function_type):
        self.calls.append(("function_type_return_type", function_type))
        return "i64"

    def module(self, name: str):
        self.calls.append(("module", name))
        return ("module", name)

    def set_module_triple(self, module, triple: str) -> None:
        self.calls.append(("set_module_triple", module, triple))

    def module_ir(self, module) -> str:
        self.calls.append(("module_ir", module))
        return f"; module {module!r}"

    def get_global(self, module, name: str):
        self.calls.append(("get_global", module, name))
        return ("required_global", module, name)

    def find_global(self, module, name: str):
        self.calls.append(("find_global", module, name))
        return ("optional_global", module, name)

    def function(self, module, function_type, name: str):
        self.calls.append(("function", module, function_type, name))
        return ("function", module, function_type, name)

    def global_variable(self, module, typ, name: str):
        self.calls.append(("global_variable", module, typ, name))
        return ("global", module, typ, name)

    def append_basic_block(self, function, name: str):
        self.calls.append(("append_basic_block", function, name))
        return ("block", function, name)

    def function_args(self, function):
        self.calls.append(("function_args", function))
        return ("arg0", "arg1")

    def function_arg_types(self, function):
        self.calls.append(("function_arg_types", function))
        return ("i64", "i8*")

    def function_return_type(self, function):
        self.calls.append(("function_return_type", function))
        return "i64"

    def function_set_personality(self, function, personality) -> None:
        self.calls.append(("function_set_personality", function, personality))

    def set_linkage(self, value, linkage: str) -> None:
        self.calls.append(("set_linkage", value, linkage))

    def set_global_constant(self, global_value, is_constant: bool) -> None:
        self.calls.append(("set_global_constant", global_value, is_constant))

    def set_initializer(self, global_value, initializer) -> None:
        self.calls.append(("set_initializer", global_value, initializer))

    def builder_at(self, block):
        self.calls.append(("builder_at", block))
        return ("builder", block)

    def builder_alloca(self, builder, typ, name: str = ""):
        self.calls.append(("builder_alloca", builder, typ, name))
        return ("alloca", builder, typ, name)

    def builder_load(self, builder, ptr, name: str = ""):
        self.calls.append(("builder_load", builder, ptr, name))
        return ("load", builder, ptr, name)

    def builder_store(self, builder, value, ptr):
        self.calls.append(("builder_store", builder, value, ptr))
        return ("store", builder, value, ptr)

    def builder_position_at_end(self, builder, block) -> None:
        self.calls.append(("builder_position_at_end", builder, block))

    def builder_extract_value(self, builder, aggregate, index, name: str = ""):
        self.calls.append(("builder_extract_value", builder, aggregate, index, name))
        return ("extract_value", builder, aggregate, index, name)

    def builder_insert_value(self, builder, aggregate, value, index, name: str = ""):
        self.calls.append(("builder_insert_value", builder, aggregate, value, index, name))
        return ("insert_value", builder, aggregate, value, index, name)

    def builder_select(self, builder, condition, true_value, false_value, name: str = ""):
        self.calls.append(("builder_select", builder, condition, true_value, false_value, name))
        return ("select", builder, condition, true_value, false_value, name)

    def builder_phi(self, builder, typ, name: str = ""):
        self.calls.append(("builder_phi", builder, typ, name))
        return ("phi", builder, typ, name)

    def builder_call(self, builder, function, args, name: str = ""):
        values = tuple(args)
        self.calls.append(("builder_call", builder, function, values, name))
        return ("call", builder, function, values, name)

    def builder_add(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_add", builder, lhs, rhs, name))
        return ("add", builder, lhs, rhs, name)

    def builder_sub(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_sub", builder, lhs, rhs, name))
        return ("sub", builder, lhs, rhs, name)

    def builder_mul(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_mul", builder, lhs, rhs, name))
        return ("mul", builder, lhs, rhs, name)

    def builder_sdiv(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_sdiv", builder, lhs, rhs, name))
        return ("sdiv", builder, lhs, rhs, name)

    def builder_udiv(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_udiv", builder, lhs, rhs, name))
        return ("udiv", builder, lhs, rhs, name)

    def builder_srem(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_srem", builder, lhs, rhs, name))
        return ("srem", builder, lhs, rhs, name)

    def builder_urem(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_urem", builder, lhs, rhs, name))
        return ("urem", builder, lhs, rhs, name)

    def builder_fadd(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_fadd", builder, lhs, rhs, name))
        return ("fadd", builder, lhs, rhs, name)

    def builder_fsub(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_fsub", builder, lhs, rhs, name))
        return ("fsub", builder, lhs, rhs, name)

    def builder_fmul(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_fmul", builder, lhs, rhs, name))
        return ("fmul", builder, lhs, rhs, name)

    def builder_fdiv(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_fdiv", builder, lhs, rhs, name))
        return ("fdiv", builder, lhs, rhs, name)

    def builder_and_(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_and_", builder, lhs, rhs, name))
        return ("and", builder, lhs, rhs, name)

    def builder_or_(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_or_", builder, lhs, rhs, name))
        return ("or", builder, lhs, rhs, name)

    def builder_xor(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_xor", builder, lhs, rhs, name))
        return ("xor", builder, lhs, rhs, name)

    def builder_shl(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_shl", builder, lhs, rhs, name))
        return ("shl", builder, lhs, rhs, name)

    def builder_lshr(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_lshr", builder, lhs, rhs, name))
        return ("lshr", builder, lhs, rhs, name)

    def builder_ashr(self, builder, lhs, rhs, name: str = ""):
        self.calls.append(("builder_ashr", builder, lhs, rhs, name))
        return ("ashr", builder, lhs, rhs, name)

    def builder_not_(self, builder, value, name: str = ""):
        self.calls.append(("builder_not_", builder, value, name))
        return ("not", builder, value, name)

    def builder_icmp_signed(self, builder, op: str, lhs, rhs, name: str = ""):
        self.calls.append(("builder_icmp_signed", builder, op, lhs, rhs, name))
        return ("icmp_signed", builder, op, lhs, rhs, name)

    def builder_icmp_unsigned(self, builder, op: str, lhs, rhs, name: str = ""):
        self.calls.append(("builder_icmp_unsigned", builder, op, lhs, rhs, name))
        return ("icmp_unsigned", builder, op, lhs, rhs, name)

    def builder_fcmp_ordered(self, builder, op: str, lhs, rhs, name: str = ""):
        self.calls.append(("builder_fcmp_ordered", builder, op, lhs, rhs, name))
        return ("fcmp_ordered", builder, op, lhs, rhs, name)

    def builder_inttoptr(self, builder, value, target_type, name: str = ""):
        self.calls.append(("builder_inttoptr", builder, value, target_type, name))
        return ("inttoptr", builder, value, target_type, name)

    def builder_ptrtoint(self, builder, value, target_type, name: str = ""):
        self.calls.append(("builder_ptrtoint", builder, value, target_type, name))
        return ("ptrtoint", builder, value, target_type, name)

    def builder_zext(self, builder, value, target_type, name: str = ""):
        self.calls.append(("builder_zext", builder, value, target_type, name))
        return ("zext", builder, value, target_type, name)

    def builder_sext(self, builder, value, target_type, name: str = ""):
        self.calls.append(("builder_sext", builder, value, target_type, name))
        return ("sext", builder, value, target_type, name)

    def builder_trunc(self, builder, value, target_type, name: str = ""):
        self.calls.append(("builder_trunc", builder, value, target_type, name))
        return ("trunc", builder, value, target_type, name)

    def builder_sitofp(self, builder, value, target_type, name: str = ""):
        self.calls.append(("builder_sitofp", builder, value, target_type, name))
        return ("sitofp", builder, value, target_type, name)

    def builder_uitofp(self, builder, value, target_type, name: str = ""):
        self.calls.append(("builder_uitofp", builder, value, target_type, name))
        return ("uitofp", builder, value, target_type, name)

    def builder_fptrunc(self, builder, value, target_type, name: str = ""):
        self.calls.append(("builder_fptrunc", builder, value, target_type, name))
        return ("fptrunc", builder, value, target_type, name)

    def builder_fpext(self, builder, value, target_type, name: str = ""):
        self.calls.append(("builder_fpext", builder, value, target_type, name))
        return ("fpext", builder, value, target_type, name)

    def builder_current_block(self, builder):
        self.calls.append(("builder_current_block", builder))
        return ("block", builder)

    def builder_current_function(self, builder):
        self.calls.append(("builder_current_function", builder))
        return ("current_function", builder)

    def block_is_terminated(self, block) -> bool:
        self.calls.append(("block_is_terminated", block))
        return block == "done"

    def block_name(self, block) -> str:
        self.calls.append(("block_name", block))
        return f"{block}_name"

    def builder_branch(self, builder, target_block):
        self.calls.append(("builder_branch", builder, target_block))
        return ("branch", builder, target_block)

    def builder_conditional_branch(self, builder, condition, true_block, false_block):
        self.calls.append(("builder_conditional_branch", builder, condition, true_block, false_block))
        return ("cbranch", builder, condition, true_block, false_block)

    def builder_return(self, builder, value):
        self.calls.append(("builder_return", builder, value))
        return ("ret", builder, value)

    def builder_return_void(self, builder):
        self.calls.append(("builder_return_void", builder))
        return ("ret_void", builder)

    def builder_unreachable(self, builder):
        self.calls.append(("builder_unreachable", builder))
        return ("unreachable", builder)

    def builder_invoke(self, builder, function, args, normal_block, unwind_block, name: str = ""):
        values = tuple(args)
        self.calls.append(("builder_invoke", builder, function, values, normal_block, unwind_block, name))
        return ("invoke", builder, function, values, normal_block, unwind_block, name)

    def builder_landingpad(self, builder, typ, name: str = "", cleanup: bool = False):
        self.calls.append(("builder_landingpad", builder, typ, name, cleanup))
        return ("landingpad", builder, typ, name, cleanup)

    def builder_resume(self, builder, value):
        self.calls.append(("builder_resume", builder, value))
        return ("resume", builder, value)

    def builder_switch(self, builder, value, default_block):
        self.calls.append(("builder_switch", builder, value, default_block))
        return ("switch", builder, value, default_block)

    def builder_bitcast(self, builder, value, target_type, name: str = ""):
        self.calls.append(("builder_bitcast", builder, value, target_type, name))
        return ("builder_bitcast", builder, value, target_type, name)

    def builder_gep(self, builder, value, indices, name: str = ""):
        values = tuple(indices)
        self.calls.append(("builder_gep", builder, value, values, name))
        return ("builder_gep", builder, value, values, name)

    def bitcast_value(self, value, target_type):
        self.calls.append(("bitcast_value", value, target_type))
        return ("bitcast", value, target_type)

    def gep_value(self, value, indices):
        values = tuple(indices)
        self.calls.append(("gep_value", value, values))
        return ("gep", value, values)

    def constant(self, typ, value):
        self.calls.append(("constant", typ, value))
        return ("constant", typ, value)

    def catch_clause(self, value):
        self.calls.append(("catch_clause", value))
        return ("catch", value)


class TestFactory(LLVMIRFactoryMixin):
    def __init__(self):
        self._ir_backend = RecordingIRBackend()
        self._llvm_module = ("module", "test")


class ConstructorRecordingIRBackend(RecordingIRBackend):
    def module(self, name: str):
        self.calls.append(("module", name))
        return SimpleNamespace(name=name, triple=None)

    def set_module_triple(self, module, triple: str) -> None:
        self.calls.append(("set_module_triple", module, triple))
        module.triple = triple


class LLVMIRFactoryProviderTests(unittest.TestCase):
    def test_provider_contract_accepts_current_and_recording_providers(self):
        providers = (RecordingIRBackend(), LLVMLiteIRBackendProvider())
        protocols = (
            IRBackendTypeProvider,
            IRBackendModuleProvider,
            IRBackendBuilderProvider,
            IRBackendConstantProvider,
            IRBackendEHProvider,
            IRBackendProvider,
        )
        for provider in providers:
            for protocol in protocols:
                with self.subTest(provider=type(provider).__name__, protocol=protocol.__name__):
                    self.assertIsInstance(provider, protocol)

    def test_llvmlite_provider_implementation_is_grouped_by_migration_area(self):
        provider = LLVMLiteIRBackendProvider()

        self.assertIsInstance(provider, LLVMLiteIRTypeProviderMixin)
        self.assertIsInstance(provider, LLVMLiteIRModuleProviderMixin)
        self.assertIsInstance(provider, LLVMLiteIRBuilderProviderMixin)
        self.assertIsInstance(provider, LLVMLiteIRConstantProviderMixin)
        self.assertIsInstance(provider, LLVMLiteIREHProviderMixin)

    def test_factory_helpers_delegate_to_provider(self):
        factory = TestFactory()
        value = object()

        self.assertTrue(factory._is_backend_instance(value, "Known"))
        self.assertEqual(factory._int_type(64), "i64")
        self.assertEqual(factory._float_type(), "float")
        self.assertEqual(factory._double_type(), "double")
        self.assertEqual(factory._void_type(), "void")
        self.assertEqual(factory._ptr_to("i64"), ("ptr", "i64"))
        self.assertEqual(factory._array_type("i8", 4), ("array", "i8", 4))
        self.assertEqual(factory._struct_type(["i8", "i64"]), ("struct", ("i8", "i64")))
        self.assertEqual(factory._fn_type("i64", ["i8"]), ("fn_type", "i64", ("i8",)))
        self.assertEqual(factory._fn_ptr_type("i64", ["i8"]), ("ptr", ("fn_type", "i64", ("i8",))))
        self.assertEqual(factory._function_type_arg_types("fn_type"), ("i64", "i8*"))
        self.assertEqual(factory._function_type_return_type("fn_type"), "i64")
        self.assertEqual(factory._create_module("mod"), ("module", "mod"))
        self.assertIsNone(factory._set_module_triple("x86_64-test-triple"))
        self.assertEqual(factory._module_ir(), "; module ('module', 'test')")
        self.assertEqual(factory._get_global("cy_alloc"), ("required_global", ("module", "test"), "cy_alloc"))
        self.assertEqual(factory._find_global("maybe_fn"), ("optional_global", ("module", "test"), "maybe_fn"))
        self.assertEqual(factory._bitcast_value("fn", "i8*"), ("bitcast", "fn", "i8*"))
        self.assertEqual(factory._gep_value("glob", [0, 1]), ("gep", "glob", (0, 1)))
        self.assertEqual(
            factory._create_function("f", "i64", ["i8"]),
            ("function", ("module", "test"), ("fn_type", "i64", ("i8",)), "f"),
        )
        self.assertEqual(
            factory._create_function_from_type("g", ("fn_type", "void", ())),
            ("function", ("module", "test"), ("fn_type", "void", ()), "g"),
        )
        self.assertEqual(factory._global_variable("glob", "i64"), ("global", ("module", "test"), "i64", "glob"))
        self.assertEqual(factory._append_basic_block("fn", "entry"), ("block", "fn", "entry"))
        self.assertEqual(factory._function_args("fn"), ("arg0", "arg1"))
        self.assertEqual(factory._function_arg_types("fn"), ("i64", "i8*"))
        self.assertEqual(factory._function_return_type("fn"), "i64")
        self.assertTrue(factory._function_set_personality("fn", "personality"))
        self.assertIsNone(factory._set_linkage("glob", "internal"))
        self.assertIsNone(factory._set_global_constant("glob", True))
        self.assertIsNone(factory._set_initializer("glob", "zero"))
        self.assertEqual(factory._ir_builder_at("block"), ("builder", "block"))
        self.assertEqual(factory._alloca("i64", name="slot", builder="builder"), ("alloca", "builder", "i64", "slot"))
        self.assertEqual(factory._load("ptr", name="value", builder="builder"), ("load", "builder", "ptr", "value"))
        self.assertEqual(factory._store("value", "ptr", builder="builder"), ("store", "builder", "value", "ptr"))
        self.assertIsNone(factory._position_at_end("next_block", builder="builder"))
        self.assertEqual(
            factory._extract_value("tuple", 1, name="field", builder="builder"),
            ("extract_value", "builder", "tuple", 1, "field"),
        )
        self.assertEqual(
            factory._insert_value("tuple", "value", 1, name="updated", builder="builder"),
            ("insert_value", "builder", "tuple", "value", 1, "updated"),
        )
        self.assertEqual(
            factory._select("cond", "yes", "no", name="choice", builder="builder"),
            ("select", "builder", "cond", "yes", "no", "choice"),
        )
        self.assertEqual(
            factory._phi("i64", name="joined", builder="builder"),
            ("phi", "builder", "i64", "joined"),
        )
        self.assertEqual(
            factory._call("fn", ["arg0", "arg1"], name="called", builder="builder"),
            ("call", "builder", "fn", ("arg0", "arg1"), "called"),
        )
        for helper_name in (
            "_add",
            "_sub",
            "_mul",
            "_sdiv",
            "_udiv",
            "_srem",
            "_urem",
            "_fadd",
            "_fsub",
            "_fmul",
            "_fdiv",
            "_and_",
            "_or_",
            "_xor",
            "_shl",
            "_lshr",
            "_ashr",
        ):
            with self.subTest(helper=helper_name):
                result = getattr(factory, helper_name)("lhs", "rhs", name="scalar", builder="builder")
                self.assertEqual(result, (helper_name.removeprefix("_").removesuffix("_"), "builder", "lhs", "rhs", "scalar"))
        self.assertEqual(factory._not_("value", name="inverse", builder="builder"), ("not", "builder", "value", "inverse"))
        self.assertEqual(
            factory._icmp_signed("<", "lhs", "rhs", name="lt", builder="builder"),
            ("icmp_signed", "builder", "<", "lhs", "rhs", "lt"),
        )
        self.assertEqual(
            factory._icmp_unsigned(">=", "lhs", "rhs", name="ge", builder="builder"),
            ("icmp_unsigned", "builder", ">=", "lhs", "rhs", "ge"),
        )
        self.assertEqual(
            factory._fcmp_ordered("==", "lhs", "rhs", name="feq", builder="builder"),
            ("fcmp_ordered", "builder", "==", "lhs", "rhs", "feq"),
        )
        for helper_name in (
            "_inttoptr",
            "_ptrtoint",
            "_zext",
            "_sext",
            "_trunc",
            "_sitofp",
            "_uitofp",
            "_fptrunc",
            "_fpext",
        ):
            with self.subTest(helper=helper_name):
                result = getattr(factory, helper_name)("value", "target", name="converted", builder="builder")
                self.assertEqual(result, (helper_name.removeprefix("_"), "builder", "value", "target", "converted"))
        self.assertEqual(factory._current_block("builder"), ("block", "builder"))
        self.assertEqual(factory._current_function("builder"), ("current_function", "builder"))
        self.assertFalse(factory._block_is_terminated("open"))
        self.assertTrue(factory._block_is_terminated("done"))
        self.assertEqual(factory._block_name("entry"), "entry_name")
        self.assertEqual(factory._branch("next", builder="builder"), ("branch", "builder", "next"))
        self.assertEqual(
            factory._cbranch("cond", "yes", "no", builder="builder"),
            ("cbranch", "builder", "cond", "yes", "no"),
        )
        self.assertEqual(factory._ret("value", builder="builder"), ("ret", "builder", "value"))
        self.assertEqual(factory._ret_void(builder="builder"), ("ret_void", "builder"))
        self.assertEqual(factory._unreachable(builder="builder"), ("unreachable", "builder"))
        self.assertEqual(
            factory._invoke("fn", ["arg"], "normal", "unwind", name="invoked", builder="builder"),
            ("invoke", "builder", "fn", ("arg",), "normal", "unwind", "invoked"),
        )
        self.assertEqual(
            factory._landingpad("lp_type", name="lp", cleanup=True, builder="builder"),
            ("landingpad", "builder", "lp_type", "lp", True),
        )
        self.assertEqual(factory._resume("landing", builder="builder"), ("resume", "builder", "landing"))
        self.assertEqual(factory._switch("value", "default", builder="builder"), ("switch", "builder", "value", "default"))
        self.assertEqual(
            factory._bitcast("value", "i8*", name="casted", builder="builder"),
            ("builder_bitcast", "builder", "value", "i8*", "casted"),
        )
        self.assertEqual(
            factory._gep("ptr", [0, 1], name="slot", builder="builder"),
            ("builder_gep", "builder", "ptr", (0, 1), "slot"),
        )
        self.assertEqual(factory._const("i64", 42), ("constant", "i64", 42))
        self.assertEqual(factory._catch_clause("ptr"), ("catch", "ptr"))

        call_names = [call[0] for call in factory._get_ir_backend().calls]
        self.assertIn("function_type", call_names)
        self.assertIn("function_type_arg_types", call_names)
        self.assertIn("function_type_return_type", call_names)
        self.assertIn("function", call_names)
        self.assertIn("set_module_triple", call_names)
        self.assertIn("get_global", call_names)
        self.assertIn("find_global", call_names)
        self.assertIn("append_basic_block", call_names)
        self.assertIn("function_args", call_names)
        self.assertIn("function_arg_types", call_names)
        self.assertIn("function_return_type", call_names)
        self.assertIn("function_set_personality", call_names)
        self.assertIn("set_linkage", call_names)
        self.assertIn("set_global_constant", call_names)
        self.assertIn("set_initializer", call_names)
        self.assertIn("builder_current_block", call_names)
        self.assertIn("builder_alloca", call_names)
        self.assertIn("builder_load", call_names)
        self.assertIn("builder_store", call_names)
        self.assertIn("builder_position_at_end", call_names)
        self.assertIn("builder_extract_value", call_names)
        self.assertIn("builder_insert_value", call_names)
        self.assertIn("builder_select", call_names)
        self.assertIn("builder_phi", call_names)
        self.assertIn("builder_call", call_names)
        self.assertIn("builder_add", call_names)
        self.assertIn("builder_sub", call_names)
        self.assertIn("builder_mul", call_names)
        self.assertIn("builder_sdiv", call_names)
        self.assertIn("builder_udiv", call_names)
        self.assertIn("builder_srem", call_names)
        self.assertIn("builder_urem", call_names)
        self.assertIn("builder_fadd", call_names)
        self.assertIn("builder_fsub", call_names)
        self.assertIn("builder_fmul", call_names)
        self.assertIn("builder_fdiv", call_names)
        self.assertIn("builder_and_", call_names)
        self.assertIn("builder_or_", call_names)
        self.assertIn("builder_xor", call_names)
        self.assertIn("builder_shl", call_names)
        self.assertIn("builder_lshr", call_names)
        self.assertIn("builder_ashr", call_names)
        self.assertIn("builder_not_", call_names)
        self.assertIn("builder_icmp_signed", call_names)
        self.assertIn("builder_icmp_unsigned", call_names)
        self.assertIn("builder_fcmp_ordered", call_names)
        self.assertIn("builder_inttoptr", call_names)
        self.assertIn("builder_ptrtoint", call_names)
        self.assertIn("builder_zext", call_names)
        self.assertIn("builder_sext", call_names)
        self.assertIn("builder_trunc", call_names)
        self.assertIn("builder_sitofp", call_names)
        self.assertIn("builder_uitofp", call_names)
        self.assertIn("builder_fptrunc", call_names)
        self.assertIn("builder_fpext", call_names)
        self.assertIn("builder_current_function", call_names)
        self.assertIn("block_is_terminated", call_names)
        self.assertIn("block_name", call_names)
        self.assertIn("builder_branch", call_names)
        self.assertIn("builder_conditional_branch", call_names)
        self.assertIn("builder_return", call_names)
        self.assertIn("builder_return_void", call_names)
        self.assertIn("builder_unreachable", call_names)
        self.assertIn("builder_invoke", call_names)
        self.assertIn("builder_landingpad", call_names)
        self.assertIn("builder_resume", call_names)
        self.assertIn("builder_switch", call_names)
        self.assertIn("builder_bitcast", call_names)
        self.assertIn("builder_gep", call_names)
        self.assertIn("bitcast_value", call_names)
        self.assertIn("gep_value", call_names)
        self.assertIn("catch_clause", call_names)
        self.assertEqual(factory._get_ir_backend().cache_key(), "recording-ir-backend")

    def test_llvm_codegen_constructor_accepts_provider_injection(self):
        provider = ConstructorRecordingIRBackend()

        with patch.object(LLVMCodeGen, "_declare_externs", lambda self: None):
            codegen = LLVMCodeGen("provider_injected", ir_backend_provider=provider)

        self.assertIs(codegen._ir_backend, provider)
        self.assertEqual(codegen.module.name, "provider_injected")
        self.assertIsNotNone(codegen.module.triple)
        call_names = [call[0] for call in provider.calls]
        self.assertIn("module", call_names)
        self.assertIn("set_module_triple", call_names)
        self.assertIn("int_type", call_names)
        self.assertIn("literal_struct_type", call_names)

    def test_ir_factory_import_does_not_force_llvmlite_provider_import(self):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "import cyc.codegen.ir_factory; "
                    "print('cyc.codegen.ir_backend_registry' in sys.modules); "
                    "print('cyc.codegen.llvmlite_ir_provider' in sys.modules)"
                ),
            ],
            check=True,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        self.assertEqual(result.stdout.splitlines(), ["False", "False"])

    def test_factory_default_provider_is_created_lazily(self):
        class LazyDefaultFactory(LLVMIRFactoryMixin):
            def __init__(self):
                self._llvm_module = None

        provider = RecordingIRBackend()
        with patch(
            "cyc.codegen.ir_backend_registry.create_default_ir_backend_provider",
            return_value=provider,
        ) as create_default:
            factory = LazyDefaultFactory()
            self.assertIsNone(factory._ir_backend)
            self.assertEqual(factory._int_type(8), "i8")

        create_default.assert_called_once_with()
        self.assertIs(factory._ir_backend, provider)

    def test_default_provider_registry_reports_configured_cache_key(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(selected_ir_backend_provider_name(), "llvmlite")
            self.assertEqual(default_ir_backend_provider_cache_key(), "llvmlite-ir-provider")

        with patch.dict(os.environ, {PRODUCER_BACKEND_ENV: "native"}):
            self.assertEqual(selected_ir_backend_provider_name(), "native")
            self.assertEqual(default_ir_backend_provider_cache_key(), "native-ir-provider")

        with patch.dict(os.environ, {PRODUCER_BACKEND_ENV: "unknown"}):
            with self.assertRaises(ValueError):
                default_ir_backend_provider_cache_key()

    def test_default_provider_registry_native_selection_returns_incremental_provider(self):
        from cyc.codegen.native_ir_provider import NativeIRProviderNotImplementedError

        with patch.dict(os.environ, {PRODUCER_BACKEND_ENV: "native"}):
            provider = create_default_ir_backend_provider()

        try:
            self.assertEqual(provider.cache_key(), "native-ir-provider")
            self.assertEqual(provider.int_type(64).kind, "type")
            with self.assertRaisesRegex(NativeIRProviderNotImplementedError, "bitcast_value"):
                provider.bitcast_value(None, None)
        finally:
            provider.close()


if __name__ == "__main__":
    unittest.main()
