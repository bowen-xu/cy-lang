"""Native IR provider 模块边界的静态回归测试。"""

from __future__ import annotations

import ast
from pathlib import Path
import unittest

from cyc.codegen._native_ir_provider_core import NativeIRHandle
from cyc.codegen.native_ir_provider import NativeIRProviderSkeleton


_CODEGEN_ROOT = Path(__file__).resolve().parents[2] / "cyc" / "codegen"
_PROVIDER_FACADE = "cyc.codegen.native_ir_provider"


class NativeIRProviderStructureTests(unittest.TestCase):
    """验证 provider family 保持单向依赖和显式 handle API。"""

    def test_provider_fragments_do_not_import_facade(self) -> None:
        fragment_paths = sorted(_CODEGEN_ROOT.glob("_native_ir_provider_*_01.py"))

        imported_modules: list[tuple[str, str]] = []
        for path in fragment_paths:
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

    def test_native_handle_builder_methods_are_declared_explicitly(self) -> None:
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
    unittest.main()
