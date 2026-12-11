"""Static regression tests for IR factory module dependency directions."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

_CODEGEN_ROOT = Path(__file__).resolve().parents[2] / "cyc" / "codegen"
_FACTORY_MODULE = "cyc.codegen.ir_factory"
_HOST_MODULE = "cyc.codegen.ir_factory_host"
_PROVIDER_ACCESS_MODULE = "cyc.codegen.ir_factory_provider"
_PROVIDER_CONTRACT_MODULE = "cyc.codegen.ir_backend_provider"
_CAPABILITY_FILES = (
    "ir_factory_builder.py",
    "ir_factory_builder_numeric.py",
    "ir_factory_constants.py",
    "ir_factory_eh.py",
    "ir_factory_modules.py",
    "ir_factory_types.py",
)
_LEGACY_PRIVATE_FILES = tuple(
    filename.replace("ir_factory_", "_ir_factory_") for filename in _CAPABILITY_FILES
)


def _imported_modules(path: Path) -> frozenset[str]:
    """Return the set of absolute import names in the target codegen module."""

    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            if node.level == 1:
                modules.add(f"cyc.codegen.{node.module}")
            elif node.level == 0:
                modules.add(node.module)
    return frozenset(modules)


class IRFactoryStructureTests(unittest.TestCase):
    """Verify that the factory facade and capability implementations maintain unidirectional dependencies."""

    def test_capabilities_are_public_modules_without_legacy_private_twins(self) -> None:
        for filename in _CAPABILITY_FILES:
            with self.subTest(filename=filename):
                self.assertTrue((_CODEGEN_ROOT / filename).is_file())
        for filename in _LEGACY_PRIVATE_FILES:
            with self.subTest(filename=filename):
                self.assertFalse((_CODEGEN_ROOT / filename).exists())

    def test_capabilities_depend_only_on_public_host(self) -> None:
        for filename in _CAPABILITY_FILES:
            with self.subTest(filename=filename):
                capability_imports = _imported_modules(_CODEGEN_ROOT / filename)
                self.assertIn(_HOST_MODULE, capability_imports)
                self.assertNotIn(_FACTORY_MODULE, capability_imports)
                self.assertFalse(
                    any(
                        module.startswith("cyc.codegen._")
                        for module in capability_imports
                    )
                )

    def test_builder_and_numeric_capabilities_are_independent(self) -> None:
        builder_imports = _imported_modules(_CODEGEN_ROOT / "ir_factory_builder.py")
        numeric_imports = _imported_modules(
            _CODEGEN_ROOT / "ir_factory_builder_numeric.py"
        )

        self.assertNotIn("cyc.codegen.ir_factory_builder_numeric", builder_imports)
        self.assertNotIn("cyc.codegen.ir_factory_builder", numeric_imports)

    def test_host_and_provider_form_a_one_way_foundation(self) -> None:
        host_imports = _imported_modules(_CODEGEN_ROOT / "ir_factory_host.py")
        provider_imports = _imported_modules(_CODEGEN_ROOT / "ir_factory_provider.py")

        self.assertIn(_PROVIDER_ACCESS_MODULE, host_imports)
        self.assertIn(_PROVIDER_CONTRACT_MODULE, provider_imports)
        self.assertNotIn(_HOST_MODULE, provider_imports)
        self.assertNotIn(_FACTORY_MODULE, host_imports | provider_imports)

        host_tree = ast.parse(
            (_CODEGEN_ROOT / "ir_factory_host.py").read_text(encoding="utf-8")
        )
        host_classes = [
            node
            for node in host_tree.body
            if isinstance(node, ast.ClassDef) and node.name == "IRFactoryCapabilityHost"
        ]
        self.assertEqual(1, len(host_classes))
        self.assertEqual([], host_classes[0].bases)

    def test_facade_composes_every_public_capability(self) -> None:
        factory_imports = _imported_modules(_CODEGEN_ROOT / "ir_factory.py")

        expected_capabilities = {
            f"cyc.codegen.{filename.removesuffix('.py')}"
            for filename in _CAPABILITY_FILES
        }
        self.assertTrue(expected_capabilities <= factory_imports)
        self.assertFalse(
            any(module.startswith("cyc.codegen._") for module in factory_imports)
        )


if __name__ == "__main__":
    _ = unittest.main()
