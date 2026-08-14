import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest import mock

from cyc.codegen.declaration_context import CodegenDeclarationContext
from cyc.codegen.ir_backend_registry import PRODUCER_BACKEND_ENV
from cyc.compiler import compile_file


class FakeCodeGen:
    instances: ClassVar[list["FakeCodeGen"]] = []

    def __init__(
        self,
        module_name: str,
        *,
        ir_backend_provider: object | None = None,
        declaration_context: CodegenDeclarationContext | None = None,
    ) -> None:
        self.module_name = module_name
        self.ir_backend_provider = ir_backend_provider
        self.declaration_context = declaration_context
        self.hir_classes = None
        self.hir_protocols = None
        FakeCodeGen.instances.append(self)

    def set_hir_classes(self, classes):
        self.hir_classes = classes

    def set_hir_protocols(self, protocols):
        self.hir_protocols = protocols

    def generate_ir(self, mir_module):
        return f"raw-ir:{self.module_name}:{id(self.ir_backend_provider)}"


class CacheKeyProvider:
    def __init__(self, key: str):
        self._key = key

    def cache_key(self) -> str:
        return self._key


class CompilerIRBackendProviderTests(unittest.TestCase):
    def setUp(self):
        FakeCodeGen.instances = []

    def _compile_with_patches(self, source_path: Path, *, compiled: dict, provider):
        fake_hir = SimpleNamespace(declarations=())
        fake_mir = SimpleNamespace()
        with ExitStack() as stack:
            stack.enter_context(mock.patch("cyc.compiler.load_semantic_hir", return_value=fake_hir))
            stack.enter_context(mock.patch("cyc.compiler._run_post_inference_hir_passes", return_value=fake_hir))
            stack.enter_context(mock.patch("cyc.compiler._run_typeflow_return_gate"))
            stack.enter_context(mock.patch("cyc.compiler._attach_typeflow_report_modules"))
            lowerer_cls = stack.enter_context(mock.patch("cyc.compiler.MirLowerer"))
            stack.enter_context(mock.patch("cyc.compiler.LLVMCodeGen", FakeCodeGen))
            stack.enter_context(
                mock.patch(
                    "cyc.compiler.optimize_ir",
                    side_effect=lambda ir, opt_level: f"opt:{ir}:O{opt_level}",
                )
            )
            stack.enter_context(mock.patch("cyc.compiler.assert_no_inline_primitive_calls"))
            lowerer_cls.return_value.lower_module.return_value = fake_mir
            return compile_file(
                str(source_path),
                search_paths=[str(source_path.parent)],
                compiled=compiled,
                opt_level=0,
                ir_backend_provider=provider,
            )

    def test_compile_file_threads_ir_backend_provider_to_codegen(self):
        provider = object()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            path.write_text("def main() -> int64:\n    return 0\n", encoding="utf-8")

            result = self._compile_with_patches(path, compiled={}, provider=provider)

        self.assertEqual(len(FakeCodeGen.instances), 1)
        self.assertIs(FakeCodeGen.instances[0].ir_backend_provider, provider)
        self.assertIsNotNone(FakeCodeGen.instances[0].declaration_context)
        self.assertIn(f"raw-ir:main:{id(provider)}", result)

    def test_compile_file_cache_key_distinguishes_ir_backend_provider_identity(self):
        provider_a = object()
        provider_b = object()
        compiled = {}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            path.write_text("def main() -> int64:\n    return 0\n", encoding="utf-8")

            result_a = self._compile_with_patches(path, compiled=compiled, provider=provider_a)
            result_b = self._compile_with_patches(path, compiled=compiled, provider=provider_b)
            result_a_cached = self._compile_with_patches(path, compiled=compiled, provider=provider_a)

        self.assertIn(str(id(provider_a)), result_a)
        self.assertIn(str(id(provider_b)), result_b)
        self.assertEqual(result_a, result_a_cached)
        self.assertEqual(len(FakeCodeGen.instances), 2)

    def test_compile_file_cache_key_uses_provider_declared_cache_key(self):
        provider_a1 = CacheKeyProvider("native-producer:a")
        provider_a2 = CacheKeyProvider("native-producer:a")
        provider_b = CacheKeyProvider("native-producer:b")
        compiled = {}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            path.write_text("def main() -> int64:\n    return 0\n", encoding="utf-8")

            result_a1 = self._compile_with_patches(path, compiled=compiled, provider=provider_a1)
            result_a2 = self._compile_with_patches(path, compiled=compiled, provider=provider_a2)
            result_b = self._compile_with_patches(path, compiled=compiled, provider=provider_b)

        self.assertEqual(result_a1, result_a2)
        self.assertIn(str(id(provider_a1)), result_a1)
        self.assertNotIn(str(id(provider_a2)), result_a2)
        self.assertIn(str(id(provider_b)), result_b)
        self.assertEqual(len(FakeCodeGen.instances), 2)

    def test_compile_file_default_provider_cache_key_tracks_registry_selection(self):
        compiled = {}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.cy"
            path.write_text("def main() -> int64:\n    return 0\n", encoding="utf-8")

            with mock.patch.dict(os.environ, {PRODUCER_BACKEND_ENV: "native"}):
                result_native = self._compile_with_patches(path, compiled=compiled, provider=None)
            with mock.patch.dict(os.environ, {PRODUCER_BACKEND_ENV: "cpp"}):
                result_cpp = self._compile_with_patches(path, compiled=compiled, provider=None)
            with mock.patch.dict(os.environ, {PRODUCER_BACKEND_ENV: "native"}):
                result_native_cached = self._compile_with_patches(path, compiled=compiled, provider=None)

        self.assertEqual(result_native, result_native_cached)
        self.assertEqual(result_native, result_cpp)
        self.assertEqual(len(FakeCodeGen.instances), 1)

    def test_native_producer_capability_reports_complete_provider_contract(self):
        from cyc.codegen import ir_backend_registry

        with mock.patch.dict(
            os.environ, {PRODUCER_BACKEND_ENV: "native"}
        ), mock.patch(
            "cyc.codegen.native_ir_provider.native_ir_builder_probe_report",
            return_value={
                "available": True,
                "ok": True,
                "message": "native C++ LLVM IRBuilder probe succeeded",
                "module_ir_bytes": 128,
            },
        ):
            report = ir_backend_registry.ir_backend_provider_capabilities()

        self.assertTrue(report["available"])
        self.assertTrue(report["native_replacement"])
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["implemented_method_count"], report["contract_method_count"])
        self.assertEqual(report["native_cpp_ir_builder_probe"]["module_ir_bytes"], 128)
        self.assertIn("implements the current Python provider contract", report["message"])

    def test_native_producer_capability_reports_irbuilder_probe_failures(self):
        from cyc.codegen import ir_backend_registry

        with mock.patch.dict(
            os.environ, {PRODUCER_BACKEND_ENV: "native"}
        ), mock.patch(
            "cyc.codegen.native_ir_provider.native_ir_builder_probe_report",
            return_value={
                "available": False,
                "ok": False,
                "message": "RuntimeError: native library unavailable",
            },
        ):
            report = ir_backend_registry.ir_backend_provider_capabilities()

        self.assertFalse(report["available"])
        self.assertEqual(report["native_cpp_ir_builder_probe"]["message"], "RuntimeError: native library unavailable")
        self.assertEqual(report["message"], "native/C++ producer provider skeleton is available but probe failed")


if __name__ == "__main__":
    unittest.main()
