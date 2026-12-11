import unittest
from functools import partial

from cyc.hir.modules import ModuleLoadError
from cyc.support import jit_execute, link_support_into_module
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source as _compile_source
from tests.integration.ref_model_helpers import function
from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider


# The ref/uref suite executes behavior and retains legacy typed-pointer raw-memory IR assertions.
compile_source = partial(
    _compile_source,
    ir_backend_provider=create_test_ir_backend_provider(),
)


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

    def test_assignment_rejects_non_lvalue_target(self):
        with self.assertRaisesRegex(ModuleLoadError, "Assignment target must be an addressable lvalue"):
            compile_source("""
                def main() -> int64:
                    1 = 2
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

    def test_ref_subscript_reads_pointer_offset(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([4, 8, 15])
                base: ref[int64] = ref(values[0])
                return base[2]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_subscript_read"), 15)
        self.assertIn("getelementptr i64", ir)

    def test_ref_subscript_writes_pointer_offset(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([1, 2, 3])
                base: ref[int64] = ref(values[0])
                base[1] = 9
                return values[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_subscript_write"), 9)

    def test_alloc_dealloc_raw_buffer_supports_generic_type_object(self):
        module, ir = compile_source("""
            def fill[T](seed: T) -> int64:
                values: ref[T] = alloc(T, 3)
                values[0] = seed
                values[1] = seed
                values[2] = seed
                total: int64 = values[0] + values[1] + values[2]
                dealloc(values)
                return total

            def main() -> int64:
                return fill(7)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "raw_alloc_generic"), 21)
        self.assertIn('call i8* @"cy_alloc"', ir)
        self.assertIn('call void @"cy_dealloc"', ir)

    def test_alloc_dealloc_raw_class_buffer_skips_init_and_del(self):
        module, ir = compile_source("""
            constructed: int64 = 0
            destroyed: int64 = 0

            class Box:
                def __init__(self):
                    global constructed
                    constructed = constructed + 1
                    self.value = 99

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def main() -> int64:
                values: ref[Box] = alloc(Box, 2)
                values[0].value = 4
                values[1].value = 5
                total: int64 = values[0].value + values[1].value
                dealloc(values)
                return total + constructed * 100 + destroyed * 1000
        """)

        self.assertNotIn('call void @"Box____init__"', ir)
        self.assertNotIn('call void @"Box____del__"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "raw_alloc_class_no_lifecycle"), 9)

    def test_typed_assignment_supports_ref_subscript_and_subscript_field_lvalues(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

            def main() -> int64:
                values: ref[Box] = alloc(Box, 2)
                values[0]: Box = Box(4)
                values[1].value: int64 = 5
                total: int64 = values[0].value + values[1].value
                dealloc(values)
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_ref_subscript_lvalues"), 9)

    def test_alloc_requires_type_object_first_argument(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values = alloc(1, 2)
                    return 0
            """)

    def test_dealloc_requires_ref_argument(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    dealloc(1)
                    return 0
            """)

    def test_typed_attr_assignment_in_generic_class_supports_raw_buffer_field(self):
        source = """
            class Vec[T]:
                def __init__(self):
                    self.data: ref[T] = alloc(T, 3)

                def __del__(self):
                    dealloc(self.data)

                def get(self, idx: int64) -> cref[T]:
                    return self.data[idx]

                def put(self, idx: int64, value: T):
                    self.data[idx] = value

            def main() -> int64:
                values = Vec[int64]()
                values.put(1, 9)
                item: cref[int64] = values.get(1)
                return item()
        """
        module, ir = compile_source(source)

        linked = link_support_into_module(ir)
        result = run_linked_main_result_isolated(linked, module_name="generic_raw_buffer_field")
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertIn('call i8* @"cy_alloc"', ir)
        self.assertIn('call void @"cy_dealloc"', ir)

        # Default native producer must adopt the same direct-construction ownership semantics.
        _, native_ir = _compile_source(source)
        native_linked = link_support_into_module(native_ir)
        native_result = run_linked_main_result_isolated(
            native_linked,
            module_name="native_generic_raw_buffer_field",
        )
        self.assertEqual(native_result.returncode, 9, native_result.stderr)

    def test_cref_subscript_assignment_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: array[int64, 2] = array[int64, 2]([1, 2])
                    base: cref[array[int64, 2]] = values
                    base[0] = 3
                    return 0
            """)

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

    def test_ref_rejects_direct_list_slice_lvalue(self):
        with self.assertRaisesRegex(ModuleLoadError, "ref\\(\\.\\.\\.\\) target must be an addressable lvalue"):
            compile_source("""
                def main() -> int64:
                    values: list[int64] = [1, 2, 3]
                    elem: ref[list[int64]] = ref(values[1:3])
                    return 0
            """)

    def test_ref_rejects_saved_slice_list_lvalue(self):
        with self.assertRaisesRegex(ModuleLoadError, "ref\\(\\.\\.\\.\\) target must be an addressable lvalue"):
            compile_source("""
                def main() -> int64:
                    values: list[int64] = [1, 2, 3]
                    sl = slice(1, 3)
                    elem: ref[list[int64]] = ref(values[sl])
                    return 0
            """)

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
        self.assertRegex(ir, r'(?:call|invoke) i8\* @"cy_dict_get_ref"')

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
