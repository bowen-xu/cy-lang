import unittest

from cyc.hir.modules import ModuleLoadError
from cyc.support import jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import compile_source


class CrefIntegrationTests(unittest.TestCase):
    def test_len_auto_dereferences_cref_containers(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3]
                a: cref[list[int64]] = values
                fixed: array[int64, 2] = array[int64, 2]([4, 5])
                b: cref[array[int64, 2]] = fixed
                pair: tuple[int64, int64] = (6, 7)
                c: cref[tuple[int64, int64]] = pair
                return len(a) + len(b) + len(c)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "len_cref_containers"), 7)

    def test_for_loop_auto_dereferences_cref_containers(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3]
                a: cref[list[int64]] = values
                fixed: array[int64, 2] = array[int64, 2]([4, 5])
                b: cref[array[int64, 2]] = fixed
                pair: tuple[int64, int64] = (6, 7)
                c: cref[tuple[int64, int64]] = pair
                total = 0
                for item in a:
                    total = total + item
                for item in b:
                    total = total + item
                for item in c:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "for_cref_containers"), 28)

    def test_enumerate_auto_dereferences_cref_containers(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [3, 5]
                a: cref[list[int64]] = values
                fixed: array[int64, 2] = array[int64, 2]([7, 11])
                b: cref[array[int64, 2]] = fixed
                pair: tuple[int64, int64] = (13, 17)
                c: cref[tuple[int64, int64]] = pair
                total = 0
                for i, item in enumerate(a):
                    total = total + i + item
                for i, item in enumerate(b):
                    total = total + i + item
                for i, item in enumerate(c):
                    total = total + i + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "enumerate_cref_containers"), 59)

    def test_for_loop_auto_dereferences_cref_dict_and_set(self):
        module, ir = compile_source("""
            def main() -> int64:
                d: dict[int64, int64] = {1: 10, 2: 20}
                cd: cref[dict[int64, int64]] = d
                s: set[int64] = {3, 4}
                cs: cref[set[int64]] = s
                total = 0
                for key in cd:
                    total = total + key
                for item in cs:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "for_cref_hash"), 10)

    def test_enumerate_auto_dereferences_cref_dict_and_set(self):
        module, ir = compile_source("""
            def main() -> int64:
                d: dict[int64, int64] = {1: 10, 2: 20}
                cd: cref[dict[int64, int64]] = d
                s: set[int64] = {3, 4}
                cs: cref[set[int64]] = s
                total = 0
                for i, key in enumerate(cd):
                    total = total + i + key
                for i, item in enumerate(cs):
                    total = total + i + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "enumerate_cref_hash"), 12)

    def test_cref_cannot_be_none(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    x: cref[int64] = None
                    return 0
            """)

    def test_cref_cannot_be_reassigned(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    a = 1
                    b = 2
                    c: cref[int64] = a
                    c = b
                    return 0
            """)

    def test_cref_cannot_be_written_through(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    a = 1
                    c: cref[int64] = a
                    c() = 2
                    return a
            """)

    def test_cref_can_read_through_explicit_deref(self):
        module, ir = compile_source("""
            def main() -> int64:
                a = 7
                c: cref[int64] = a
                return c()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_read"), 7)

    def test_cref_auto_dereferences_in_rvalue_expressions(self):
        module, ir = compile_source("""
            def add_one(x: cref[int64]) -> int64:
                return x + 1

            def main() -> int64:
                a = 6
                c: cref[int64] = a
                return add_one(c) + c
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_auto_deref"), 13)

    def test_cref_auto_dereferences_for_field_and_index_reads(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

            def main() -> int64:
                b = Box(5)
                c: cref[Box] = b
                values: array[int64, 2] = array[int64, 2]([7, 9])
                arr: cref[array[int64, 2]] = values
                return c.value + arr[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_field_index_read"), 14)

    def test_cref_parameter_auto_binds_lvalue(self):
        module, ir = compile_source("""
            def read(x: cref[int64]) -> int64:
                return x + 1

            def main() -> int64:
                value = 6
                return read(value)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_param_bind"), 7)

    def test_cref_parameter_auto_binds_field_and_array_element(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

            def read(x: cref[int64]) -> int64:
                return x + 2

            def main() -> int64:
                box = Box(5)
                values: array[int64, 2] = array[int64, 2]([7, 9])
                return read(box.value) + read(values[1])
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_param_field_index_bind"), 18)

    def test_cref_can_bind_dict_value_lvalue(self):
        module, ir = compile_source("""
            def read(x: cref[int64]) -> int64:
                return x + 1

            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20}
                c: cref[int64] = cref(values[2])
                return read(values[1]) + c
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_dict_value"), 31)
        self.assertIn('call i8* @"cy_dict_get_ref"', ir)

    def test_cref_parameter_rejects_non_lvalue(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def read(x: cref[int64]) -> int64:
                    return x

                def main() -> int64:
                    return read(1 + 2)
            """)

    def test_cref_parameter_rejects_list_slice_lvalue(self):
        with self.assertRaisesRegex(ModuleLoadError, "cref parameter requires an addressable lvalue"):
            compile_source("""
                def read(values: cref[list[int64]]) -> int64:
                    return len(values)

                def main() -> int64:
                    values: list[int64] = [1, 2, 3]
                    return read(values[1:3])
            """)

    def test_cref_parameter_rejects_none(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def read(x: cref[int64]) -> int64:
                    return x

                def main() -> int64:
                    return read(None)
            """)

    def test_cref_field_view_is_readonly(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self):
                        self.value = 1

                def main() -> int64:
                    b = Box()
                    c: cref[Box] = b
                    c().value = 2
                    return b.value
            """)

    def test_cref_auto_field_view_is_readonly(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self):
                        self.value = 1

                def main() -> int64:
                    b = Box()
                    c: cref[Box] = b
                    c.value = 2
                    return b.value
            """)

    def test_cref_can_call_const_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                @const
                def read(self) -> int64:
                    return self.value + 1

            def main() -> int64:
                b = Box(8)
                c: cref[Box] = b
                return c.read()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_const_method"), 9)

    def test_cref_rejects_non_const_method(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self, value: int64):
                        self.value = value

                    def read(self) -> int64:
                        return self.value

                def main() -> int64:
                    b = Box(8)
                    c: cref[Box] = b
                    return c.read()
            """)

    def test_cref_method_overload_ignores_non_const_candidates(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                @const
                def value_of(self, x: int64) -> int64:
                    return self.value + x

                @overload
                def value_of(self, x: int64, y: int64 = 100) -> int64:
                    self.value = self.value + y
                    return self.value + x

            def main() -> int64:
                b = Box(5)
                c: cref[Box] = b
                return c.value_of(7)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_const_overload_filter"), 12)

    def test_cref_method_overload_uses_latest_const_candidate(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                @const
                def value_of(self, x: int64) -> int64:
                    return self.value + x

                @overload
                @const
                def value_of(self, x: int64, y: int64 = 10) -> int64:
                    return self.value + x + y

            def main() -> int64:
                b = Box(5)
                c: cref[Box] = b
                return c.value_of(7)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_const_overload_latest"), 22)

    def test_const_method_cannot_write_self_field(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self, value: int64):
                        self.value = value

                    @const
                    def bump(self) -> int64:
                        self.value = self.value + 1
                        return self.value

                def main() -> int64:
                    b = Box(8)
                    return b.bump()
            """)

    def test_const_method_cannot_call_non_const_self_method(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot call non-const method through cref"):
            compile_source("""
                class Box:
                    def __init__(self, value: int64):
                        self.value = value

                    def bump(self):
                        self.value = self.value + 1

                    @const
                    def read(self) -> int64:
                        self.bump()
                        return self.value

                def main() -> int64:
                    b = Box(8)
                    return b.read()
            """)

    def test_const_method_can_call_const_self_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                @const
                def read_value(self) -> int64:
                    return self.value

                @const
                def read(self) -> int64:
                    return self.read_value() + 1

            def main() -> int64:
                b = Box(8)
                return b.read()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "const_method_calls_const_self_method"), 9)

    def test_const_method_self_overload_ignores_non_const_candidates(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                @const
                def value_of(self, x: int64) -> int64:
                    return self.value + x

                @overload
                def value_of(self, x: int64, y: int64 = 100) -> int64:
                    self.value = self.value + y
                    return self.value + x

                @const
                def read(self) -> int64:
                    return self.value_of(7)

            def main() -> int64:
                b = Box(5)
                return b.read()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "const_method_self_overload_filter"), 12)

    def test_const_method_can_call_staticmethod_through_self(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                @staticmethod
                def offset(x: int64) -> int64:
                    return x + 1

                @const
                def read(self) -> int64:
                    return self.offset(self.value)

            def main() -> int64:
                b = Box(8)
                return b.read()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "const_method_calls_staticmethod_through_self"), 9)

    def test_cref_array_element_view_is_readonly(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: array[int64, 2] = array[int64, 2]([1, 2])
                    c: cref[array[int64, 2]] = values
                    c()[0] = 3
                    return values[0]
            """)

    def test_cref_auto_array_element_view_is_readonly(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: array[int64, 2] = array[int64, 2]([1, 2])
                    c: cref[array[int64, 2]] = values
                    c[0] = 3
                    return values[0]
            """)
