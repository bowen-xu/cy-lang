import unittest
from functools import partial

from cyc.support import jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import compile_source as _compile_source
from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider


# Behavioral assertions here pair with legacy typed-pointer operator call shapes; pin the test provider.
compile_source = partial(
    _compile_source,
    ir_backend_provider=create_test_ir_backend_provider(),
)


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

        self.assertIn('call {i64, i64} @"Vec____add__"({i64, i64}* %"a_addr", {i64, i64}*', ir)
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

        self.assertIn('call i1 @"Box____lt__"({i64}* %"a_addr", {i64}*', ir)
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

        self.assertRegex(
            ir,
            r'call \{i64\} @"Num____add____ov2"\(\{i64\}\* %"a_addr", \{i64\}\* %"[^"]+", i64 10\)',
        )
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "operator_latest_overload"), 13)

    def test_class_operator_overload_supports_all_documented_binary_ops(self):
        module, ir = compile_source("""
            class Num:
                def __init__(self, value: int64):
                    self.value = value

                def __sub__(self, other: Num) -> Num:
                    return Num(14)

                def __mul__(self, other: Num) -> Num:
                    return Num(120)

                def __div__(self, other: Num) -> Num:
                    return Num(4)

                def __truncdiv__(self, other: Num) -> Num:
                    return Num(3)

                def __mod__(self, other: Num) -> Num:
                    return Num(2)

                def __eq__(self, other: Num) -> bool:
                    return self.value == other.value

                def __ne__(self, other: Num) -> bool:
                    return self.value != other.value

                def __le__(self, other: Num) -> bool:
                    return self.value <= other.value

                def __gt__(self, other: Num) -> bool:
                    return self.value > other.value

                def __ge__(self, other: Num) -> bool:
                    return self.value >= other.value

            def main() -> int64:
                a = Num(20)
                b = Num(6)
                total = (a - b).value + (a * b).value + (a / b).value + (a // b).value + (a % b).value
                if a == b:
                    total = total + 1000
                if a != b:
                    total = total + 100
                if b <= a:
                    total = total + 10
                if a > b:
                    total = total + 1
                if a >= b:
                    total = total + 10000
                return total
        """)

        self.assertIn('call {i64} @"Num____truncdiv__"', ir)
        self.assertIn('call i1 @"Num____ge__"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_documented_operator_overloads"), 10254)

    def test_primitive_integer_modulo_uses_numeric_lowering(self):
        module, ir = compile_source("""
            def main() -> int64:
                return (20 // 6) * 10 + (20 % 6)
        """)

        self.assertIn("srem", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "primitive_integer_modulo"), 32)


if __name__ == "__main__":
    unittest.main()
