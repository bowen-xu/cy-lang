"""Verify objects flowing from branches to subsequent code and their destruction timing."""

from __future__ import annotations

import unittest

from cyc.hir.modules import ModuleLoadError
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class BranchFallthroughLifetimeTests(unittest.TestCase):
    """Objects still readable by subsequent code must be cleaned up when their owning scope exits."""

    def test_live_branch_object_survives_until_enclosing_scope_exit(self) -> None:
        for else_binding in ("value = A()", "other = B()"):
            with self.subTest(else_binding=else_binding):
                _, ir = compile_source(
                    f"""
                    destroyed: int64 = 0
                    class A:
                        value: int64
                        def __init__(self):
                            self.value = 2
                        def __del__(self):
                            global destroyed
                            destroyed = destroyed + 1
                        def get(self) -> int64:
                            return self.value
                    class B:
                        def __init__(self):
                            pass
                    def evaluate(flag: bool) -> int64:
                        if flag:
                            value = A()
                        else:
                            {else_binding}
                            return 0
                        return value.get() + destroyed * 10
                    def main() -> int64:
                        before_exit = evaluate(True)
                        return before_exit + destroyed * 100
                    """
                )
                result = run_linked_main_result_isolated(
                    ir, module_name="branch_fallthrough_lifetime"
                )
                self.assertFalse(result.stderr, result.stderr)
                self.assertEqual(result.returncode, 102)

    def test_early_return_else_branch_rejects_mismatched_type_for_same_name(
        self,
    ) -> None:
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign B to A"):
            _ = compile_source(
                """
                class A:
                    def __init__(self):
                        pass
                class B:
                    def __init__(self):
                        pass
                def evaluate(flag: bool) -> int64:
                    if flag:
                        value = A()
                    else:
                        value = B()
                        return 0
                    return 1
                def main() -> int64:
                    return evaluate(True)
                """
            )

    def test_branch_objects_follow_runtime_construction_order(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0
            class Item:
                number: int64
                def __init__(self, number: int64):
                    self.number = number
                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + self.number
            def evaluate(flag: bool) -> int64:
                if flag:
                    first = Item(1)
                    second = Item(2)
                else:
                    second = Item(2)
                    first = Item(1)
                return destroyed
            def main() -> int64:
                global destroyed
                before_exit = evaluate(True)
                if before_exit != 0 or destroyed != 21:
                    return 1
                destroyed = 0
                before_exit = evaluate(False)
                if before_exit != 0 or destroyed != 12:
                    return 2
                return 42
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="branch_owner_order")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)
