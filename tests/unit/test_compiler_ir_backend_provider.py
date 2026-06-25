import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cyc.compiler import compile_file


class FakeCodeGen:
    instances = []

    def __init__(self, module_name: str, *, ir_backend_provider=None):
        self.module_name = module_name
        self.ir_backend_provider = ir_backend_provider
        self.hir_classes = None
        self.hir_protocols = None
        FakeCodeGen.instances.append(self)

    def set_hir_classes(self, classes):
        self.hir_classes = classes

    def set_hir_protocols(self, protocols):
        self.hir_protocols = protocols

    def generate_ir(self, mir_module):
        return f"raw-ir:{self.module_name}:{id(self.ir_backend_provider)}"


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


if __name__ == "__main__":
    unittest.main()
