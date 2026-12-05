"""验证引用解引用地址保留其内容的 callable ABI。"""

from __future__ import annotations

import unittest

from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source


class ReferenceCallableStorageIntegrationTests(unittest.TestCase):
    """投影 lvalue 地址不能污染引用本身或丢失嵌套 callable ABI。"""

    def test_rebound_ref_and_reused_cref_keep_callable_storage_metadata(self) -> None:
        _, ir = compile_source(
            """
            def increment(value: int64) -> int64:
                return value + 1

            def double(value: int64) -> int64:
                return value * 2

            def read_ref(first: ref[tuple[callable[[int64], int64]]], second: ref[tuple[callable[[int64], int64]]]) -> int64:
                before = first()[0](10)
                first = second
                return before + first()[0](30)

            def read_cref(value: cref[tuple[callable[[int64], int64]]]) -> int64:
                first = value()[0](1)
                return first + value()[0](2)

            def main() -> int64:
                first: tuple[callable[[int64], int64]] = (increment,)
                second: tuple[callable[[int64], int64]] = (double,)
                return read_ref(ref(first), ref(second)) + read_cref(cref(first))
            """
        )
        reset_jit_state()
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "reference_callable_reuse"),
            76,
        )
