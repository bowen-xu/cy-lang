"""Static regression tests for Native IR provider module boundaries."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.native_ir_provider import NativeIRProviderSkeleton
from cyc.codegen.native_ir_provider_handles import NativeIRHandle
from cyc.codegen.native_ir_provider_host import NativeIRProviderHost

_CODEGEN_ROOT = Path(__file__).resolve().parents[2] / "cyc" / "codegen"
_PROVIDER_FACADE = "cyc.codegen.native_ir_provider"
_PUBLIC_IMPLEMENTATION_MODULES: tuple[str, ...] = (
    "native_ir_provider_arithmetic_and_casts.py",
    "native_ir_provider_calls_and_eh.py",
    "native_ir_provider_control_flow.py",
    "native_ir_provider_debug_info.py",
    "native_ir_provider_functions_and_globals.py",
    "native_ir_provider_memory_and_aggregates.py",
    "native_ir_provider_runtime.py",
    "native_ir_provider_types_modules_constants.py",
)


class NativeIRProviderStructureTests(unittest.TestCase):
    """Verify that the provider family maintains unidirectional dependencies and an explicit handle API."""

    def test_public_provider_responsibilities_do_not_import_facade(self) -> None:
        """Public responsibility implementations maintain unidirectional dependencies on the typed host/runtime."""

        implementation_paths = tuple(
            _CODEGEN_ROOT / filename for filename in _PUBLIC_IMPLEMENTATION_MODULES
        )

        imported_modules: list[tuple[str, str]] = []
        for path in implementation_paths:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            imported_modules.extend(
                (path.name, node.module or "")
                for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom)
            )

        self.assertNotIn(
            _PROVIDER_FACADE,
            {module for _, module in imported_modules},
        )
        self.assertFalse(
            any(
                module.startswith("cyc.") and module.rpartition(".")[2].startswith("_")
                for _, module in imported_modules
            )
        )

    def test_private_numbered_provider_fragments_are_removed(self) -> None:
        """Legacy numbered fragments and private core no longer form cross-module dependencies."""

        self.assertEqual(list(_CODEGEN_ROOT.glob("_native_ir_provider_*_01.py")), [])
        self.assertFalse((_CODEGEN_ROOT / "_native_ir_provider_core.py").exists())

    def test_provider_facade_imports_only_public_responsibility_modules(self) -> None:
        """Facade composes only public responsibility modules."""

        facade_path = _CODEGEN_ROOT / "native_ir_provider.py"
        tree = ast.parse(
            facade_path.read_text(encoding="utf-8"), filename=str(facade_path)
        )
        imported_modules = {
            node.module or ""
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
        }

        self.assertFalse(
            any(
                module.startswith("cyc.") and module.rpartition(".")[2].startswith("_")
                for module in imported_modules
            )
        )

    def test_provider_host_is_runtime_empty(self) -> None:
        """Typed host must not shadow facade MRO capabilities at runtime."""

        runtime_members = {
            name for name in NativeIRProviderHost.__dict__ if not name.startswith("__")
        }
        self.assertEqual(runtime_members, set())

    def test_native_provider_structurally_satisfies_backend_contract(self) -> None:
        """Facade satisfies the full provider contract without inheriting from Protocol."""

        provider = NativeIRProviderSkeleton.__new__(NativeIRProviderSkeleton)
        self.assertIsInstance(provider, IRBackendProvider)

    def test_native_handle_builder_methods_are_declared_explicitly(self) -> None:
        """Handle shortcut APIs remain explicitly declared in class definitions."""

        expected_methods = {
            "add",
            "sub",
            "mul",
            "fadd",
            "fsub",
            "fmul",
            "fdiv",
            "sdiv",
            "udiv",
            "srem",
            "urem",
            "and_",
            "or_",
            "xor",
            "shl",
            "lshr",
            "ashr",
            "not_",
        }

        self.assertLessEqual(expected_methods, NativeIRHandle.__dict__.keys())

    def test_native_provider_does_not_override_attribute_lookup(self) -> None:
        """Provider does not guess capabilities via attribute lookup fallback."""

        self.assertNotIn("__getattribute__", NativeIRProviderSkeleton.__dict__)
        self.assertNotIn(
            "__getattribute__",
            {
                name
                for base in NativeIRProviderSkeleton.__mro__[1:]
                if base is not object
                for name in base.__dict__
            },
        )


if __name__ == "__main__":
    _ = unittest.main()
