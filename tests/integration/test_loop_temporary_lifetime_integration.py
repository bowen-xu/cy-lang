"""Verify scoping and repeated evaluation of temporaries in loop conditions."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class LoopTemporaryLifetimeIntegrationTests(unittest.TestCase):
    """Loop control should not prematurely clean up condition temporaries in enclosing scopes."""

    def test_repeated_condition_temporaries_survive_break_until_scope_exit(
        self,
    ) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Base:
                @interface
                def value(self) -> int64: ...

            class Item(Base):
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                def value(self) -> int64:
                    return 1

            def check(item: vref[Base]) -> bool:
                return item.value() == 1

            def evaluate() -> int64:
                index = 0
                while check(vref[Base](Item())):
                    index = index + 1
                    if index == 3:
                        break
                return destroyed

            def main() -> int64:
                before_exit = evaluate()
                return before_exit * 10 + destroyed
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="loop_temporary_break")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 3)
