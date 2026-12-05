"""验证收窄绑定下 cleanup 仍使用实际 owner 存储。"""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class CleanupNarrowedBindingIntegrationTests(unittest.TestCase):
    """参数重赋值及 match 收窄不能清理已经失效的入口 SSA 值。"""

    def test_match_cleanup_uses_reassigned_variant_parameter_storage(self) -> None:
        _, ir = compile_source("""
        destroyed: int64 = 0
        class Item:
            def __init__(self):
                pass
            def __del__(self):
                global destroyed
                destroyed = destroyed + 1
        def run(value: variant[list[Item], int64]) -> int64:
            value = 42
            match value:
                case int64 as number:
                    return number
                case list[Item] as items:
                    return len(items)
            return 0
        def main() -> int64:
            item = Item()
            value: variant[list[Item], int64] = [item]
            result = run(value)
            if result == 42 and destroyed == 1:
                return 42
            return destroyed
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="variant_match_reassigned_param"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)
