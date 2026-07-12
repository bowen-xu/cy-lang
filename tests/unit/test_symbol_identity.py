"""函数 symbol identity 与 capability 测试。"""

from __future__ import annotations

import copy
import unittest

from cyc.hir.nodes import HirFunction
from cyc.hir.symbol_identity import (
    FunctionCapability,
    FunctionInstanceKind,
)


class FunctionSymbolIdentityTests(unittest.TestCase):
    """验证身份字段不依赖最终 emitted name 反向解析。"""

    def test_entrypoint_capability_is_recorded_at_definition(self) -> None:
        function = HirFunction("main")

        self.assertTrue(
            function.symbol_identity.has(FunctionCapability.ENTRYPOINT)
        )

    def test_deepcopy_preserves_but_isolates_symbol_identity(self) -> None:
        function = HirFunction("print")
        function.symbol_identity.instance_kind = FunctionInstanceKind.VARARGS
        function.symbol_identity.add(FunctionCapability.VARIADIC_PRINT)

        cloned = copy.deepcopy(function)
        cloned.symbol_identity.owner_name = "Console"

        self.assertTrue(
            cloned.symbol_identity.has(FunctionCapability.VARIADIC_PRINT)
        )
        self.assertIsNone(function.symbol_identity.owner_name)


if __name__ == "__main__":
    unittest.main()
