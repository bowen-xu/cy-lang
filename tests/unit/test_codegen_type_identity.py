"""Tests for canonical storage identity of codegen helper symbols."""

from __future__ import annotations

import unittest
from unittest import mock

from cyc.codegen.llvm_gen import LLVMCodeGen
from cyc.hir.nodes import HirFuncType, HirPrimitiveType, PrimitiveKind


class CodegenTypeIdentityTests(unittest.TestCase):
    """Verifies that diagnostic display changes do not leak into helper symbols."""

    def test_callable_destructor_symbol_does_not_depend_on_repr(self) -> None:
        func_type = HirFuncType(
            params=[HirPrimitiveType(PrimitiveKind.INT64)],
            return_type=HirPrimitiveType(PrimitiveKind.BOOL),
        )
        original = LLVMCodeGen("original")._callable_dtor_for_type(
            func_type,
            clean=True,
        ).name

        with mock.patch.object(HirPrimitiveType, "__repr__", return_value="changed"):
            changed = LLVMCodeGen("changed")._callable_dtor_for_type(
                func_type,
                clean=True,
            ).name

        self.assertEqual(original, changed)


if __name__ == "__main__":
    unittest.main()
