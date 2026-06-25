import unittest
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.ir_factory import LLVMIRFactoryMixin
from cyc.codegen.llvmlite_ir_provider import LLVMLiteIRBackendProvider
from cyc.codegen.llvm_gen import LLVMCodeGen


class RecordingIRBackend:
    def __init__(self):
        self.calls = []
        self.classes = {"Known": object}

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

    def module(self, name: str):
        self.calls.append(("module", name))
        return ("module", name)

    def function(self, module, function_type, name: str):
        self.calls.append(("function", module, function_type, name))
        return ("function", module, function_type, name)

    def global_variable(self, module, typ, name: str):
        self.calls.append(("global_variable", module, typ, name))
        return ("global", module, typ, name)

    def builder_at(self, block):
        self.calls.append(("builder_at", block))
        return ("builder", block)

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


class LLVMIRFactoryProviderTests(unittest.TestCase):
    def test_provider_contract_accepts_current_and_recording_providers(self):
        self.assertIsInstance(RecordingIRBackend(), IRBackendProvider)
        self.assertIsInstance(LLVMLiteIRBackendProvider(), IRBackendProvider)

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
        self.assertEqual(factory._create_module("mod"), ("module", "mod"))
        self.assertEqual(
            factory._create_function("f", "i64", ["i8"]),
            ("function", ("module", "test"), ("fn_type", "i64", ("i8",)), "f"),
        )
        self.assertEqual(
            factory._create_function_from_type("g", ("fn_type", "void", ())),
            ("function", ("module", "test"), ("fn_type", "void", ()), "g"),
        )
        self.assertEqual(factory._global_variable("glob", "i64"), ("global", ("module", "test"), "i64", "glob"))
        self.assertEqual(factory._ir_builder_at("block"), ("builder", "block"))
        self.assertEqual(factory._const("i64", 42), ("constant", "i64", 42))
        self.assertEqual(factory._catch_clause("ptr"), ("catch", "ptr"))

        call_names = [call[0] for call in factory._get_ir_backend().calls]
        self.assertIn("function_type", call_names)
        self.assertIn("function", call_names)
        self.assertIn("catch_clause", call_names)

    def test_llvm_codegen_constructor_accepts_provider_injection(self):
        provider = ConstructorRecordingIRBackend()

        with patch.object(LLVMCodeGen, "_declare_externs", lambda self: None):
            codegen = LLVMCodeGen("provider_injected", ir_backend_provider=provider)

        self.assertIs(codegen._ir_backend, provider)
        self.assertEqual(codegen.module.name, "provider_injected")
        call_names = [call[0] for call in provider.calls]
        self.assertIn("module", call_names)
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
                    "print('cyc.codegen.llvmlite_ir_provider' in sys.modules)"
                ),
            ],
            check=True,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        self.assertEqual(result.stdout.strip(), "False")

    def test_factory_default_provider_is_created_lazily(self):
        class LazyDefaultFactory(LLVMIRFactoryMixin):
            def __init__(self):
                self._llvm_module = None

        provider = RecordingIRBackend()
        with patch(
            "cyc.codegen.llvmlite_ir_provider.create_default_ir_backend_provider",
            return_value=provider,
        ) as create_default:
            factory = LazyDefaultFactory()
            self.assertIsNone(factory._ir_backend)
            self.assertEqual(factory._int_type(8), "i8")

        create_default.assert_called_once_with()
        self.assertIs(factory._ir_backend, provider)


if __name__ == "__main__":
    unittest.main()
