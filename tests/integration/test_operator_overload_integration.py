import unittest

from cyc.support import jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import compile_source


class OperatorOverloadIntegrationTests(unittest.TestCase):
    def test_class_add_operator_calls_special_method(self):
        module, ir = compile_source("""
            class Vec:
                def __init__(self, x: int64, y: int64):
                    self.x = x
                    self.y = y

                def __add__(self, other: Vec) -> Vec:
                    return Vec(self.x + other.x, self.y + other.y)

            def main() -> int64:
                a = Vec(1, 2)
                b = Vec(3, 4)
                c = a + b
                return c.x + c.y
        """)

        self.assertIn('call {i64, i64} @"Vec____add__"({i64, i64}* %"a_addr", {i64, i64}* %"b_addr"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_add_operator"), 10)

    def test_class_comparison_operator_must_return_bool(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __lt__(self, other: Box) -> bool:
                    return self.value < other.value

            def main() -> int64:
                a = Box(1)
                b = Box(3)
                if a < b:
                    return 7
                return 0
        """)

        self.assertIn('call i1 @"Box____lt__"({i64}* %"a_addr", {i64}* %"b_addr"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_comparison_operator"), 7)

    def test_operator_overload_uses_latest_matching_method(self):
        module, ir = compile_source("""
            class Num:
                def __init__(self, value: int64):
                    self.value = value

                def __add__(self, other: Num) -> Num:
                    return Num(self.value + other.value)

                @overload
                def __add__(self, other: Num, bias: int64 = 10) -> Num:
                    return Num(self.value + other.value + bias)

            def main() -> int64:
                a = Num(1)
                b = Num(2)
                c = a + b
                return c.value
        """)

        self.assertIn('call {i64} @"Num____add____ov2"({i64}* %"a_addr", {i64}* %"b_addr", i64 10', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "operator_latest_overload"), 13)


if __name__ == "__main__":
    unittest.main()
