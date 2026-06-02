import unittest

from cyc.hir.modules import ModuleLoadError
from cyc.support import jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import compile_source, function


class RefUrefIntegrationTests(unittest.TestCase):
    def test_uref_requires_unsafe_cast_to_restore_ref_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 7
                typed: ref[int64] = ref(value)
                erased: uref = typed
                restored: ref[int64] = ref[int64].unsafe_cast(erased)
                restored() = 8
                return value
        """)

        self.assertIsNotNone(function(module, "main"))
        self.assertIn('define i64 @"main"', ir)

    def test_ref_can_bind_class_field_lvalue(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 1

            def bump(x: ref[int64]):
                x() = x() + 4

            def main() -> int64:
                b = Box()
                bump(ref(b.value))
                return b.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "field_ref"), 5)

    def test_ref_requires_lvalue_target(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    r: ref[int64] = ref(1 + 2)
                    return 0
            """)

    def test_ref_pointer_addition_returns_ref(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 9
                r: ref[int64] = ref(value)
                same: ref[int64] = r + 0
                return same()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_ptr_add"), 9)
        self.assertIn("getelementptr i64", ir)

    def test_ref_pointer_difference(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([1, 2, 3])
                left: ref[int64] = ref(values[2])
                right: ref[int64] = ref(values[0])
                return left - right
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_ptr_diff"), 2)
        self.assertIn("ptrtoint i64*", ir)
        self.assertIn("sdiv i64", ir)

    def test_ref_can_bind_array_element_lvalue(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([1, 2, 3])
                elem: ref[int64] = ref(values[1])
                elem() = 7
                return values[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_ref_element"), 7)

    def test_ref_can_bind_list_element_lvalue(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3]
                elem: ref[int64] = ref(values[2])
                elem() = 8
                return values[2]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_ref_element"), 8)

    def test_ref_expression_can_be_explicitly_dereferenced(self):
        module, ir = compile_source("""
            def main() -> int64:
                a = 7
                return ref(a)()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_expr_deref"), 7)

    def test_ref_can_bind_dict_value_lvalue(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20}
                r: ref[int64] = ref(values[1])
                r() = r() + 5
                return values[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_dict_value"), 15)
        self.assertIn('call i8* @"cy_dict_get_ref"', ir)

    def test_uref_cannot_implicitly_restore_ref_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    erased: uref = None
                    restored: ref[int64] = erased
                    return 0
            """)


if __name__ == "__main__":
    unittest.main()
