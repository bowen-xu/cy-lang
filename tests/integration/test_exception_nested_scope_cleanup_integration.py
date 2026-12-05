"""验证异常跨越嵌套块时的作用域清理。"""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class ExceptionNestedScopeCleanupIntegrationTests(unittest.TestCase):
    """只清理异常退出的作用域，并在 catch 前完成这些清理。"""

    def test_raise_and_call_unwind_clean_all_scopes_inside_try(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def explode():
                raise ValueError("expected")

            def run(direct: bool) -> int64:
                outside = Guard()
                try:
                    first = Guard()
                    if direct:
                        second = Guard()
                        raise ValueError("expected")
                    else:
                        second = Guard()
                        explode()
                except ValueError:
                    return destroyed
                return 99

            def main() -> int64:
                first = run(True)
                second = run(False)
                return first * 10 + second + destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="nested_exception_cleanup"
        )
        self.assertFalse(result.stderr, result.stderr)
        # 第一轮 catch 前 2 个、返回后 3 个；第二轮 catch 前累计 5 个、返回后 6 个。
        self.assertEqual(result.returncode, 31)
