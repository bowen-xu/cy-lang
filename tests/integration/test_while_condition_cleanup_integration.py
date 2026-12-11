"""Verify cleanup boundaries between loop condition and loop body."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class WhileConditionCleanupIntegrationTests(unittest.TestCase):
    """Condition temporaries belong to the outer scope, and break must not clean them up early."""

    def test_break_preserves_condition_temporary_until_scope_exit(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Base:
                @interface
                def value(self) -> int64: ...

            class Guard(Base):
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                def value(self) -> int64:
                    return 1

            def check(item: vref[Base], flag: bool) -> bool:
                if flag:
                    return item.value() == 1
                return False

            def evaluate(flag: bool) -> int64:
                while check(vref[Base](Guard()), flag):
                    break
                return destroyed

            def main() -> int64:
                skipped_body = evaluate(False)
                broke = evaluate(True)
                return skipped_body * 100 + broke * 10 + destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="while_condition_cleanup"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 12)

    def test_static_condition_effects_survive_break_until_scope_exit(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def evaluate() -> int64:
                while isinstance(Guard(), Guard):
                    break
                return destroyed

            def main() -> int64:
                before_exit = evaluate()
                return before_exit * 10 + destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="static_condition_cleanup"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 1)
