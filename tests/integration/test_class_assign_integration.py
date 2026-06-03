import unittest

from cyc.support import jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import compile_source, ir_block, ir_function


class ClassAssignIntegrationTests(unittest.TestCase):
    def test_class_value_copy_initialization_calls_assign_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 10

            def main() -> int64:
                a = Box(5)
                b = a
                return b.value
        """)

        self.assertIn('call void @"Box____assign__"({i64}* %"b_addr", {i64}* %"a_addr"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_assign_copy_init"), 15)

    def test_class_value_copy_initialization_falls_back_to_raw_copy(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

            def main() -> int64:
                a = Box(5)
                b = a
                return b.value
        """)

        self.assertNotIn('Box____assign__', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_assign_raw_copy"), 5)

    def test_class_value_name_assignment_calls_assign_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 20

            def main() -> int64:
                a = Box(1)
                b = Box(5)
                b = a
                return b.value
        """)

        self.assertIn('call void @"Box____assign__"({i64}* %"b_addr", {i64}* %"a_addr"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_assign_name_assignment"), 21)

    def test_class_value_parameter_is_copied_with_assign_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 30

            def take(x: Box) -> int64:
                before = x.value
                x.value = 99
                return before

            def main() -> int64:
                a = Box(1)
                copied = take(a)
                return copied + a.value
        """)

        take_ir = ir[ir.index('define i64 @"take"'):]
        self.assertIn('call void @"Box____assign__"({i64}* %"x_addr", {i64}* %"x"', take_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_assign_value_parameter"), 32)

    def test_module_global_class_value_constructor_initialization(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

            g: Box = Box(7)

            def main() -> int64:
                return g.value
        """)

        main_ir = ir_function(ir, "main")
        init_ir = ir_function(ir, "__cy_module_init")
        self.assertIn('define void @"__cy_module_init"()', init_ir)
        self.assertIn('call void @"__cy_module_init"()', main_ir)
        self.assertIn('call void @"__cy_module_fini"()', main_ir)
        self.assertIn('call void @"Box____init__"({i64}* @"case__g", i64 7', init_ir)
        self.assertNotIn('call void @"Box____init__"({i64}* @"case__g", i64 7', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "global_class_ctor"), 7)

    def test_module_global_class_value_assignment_calls_assign_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 10

            g: Box = Box(1)

            def main() -> int64:
                local = Box(5)
                global g
                g = local
                return g.value
        """)

        self.assertIn('call void @"Box____assign__"({i64}* @"case__g", {i64}* %"local_addr"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "global_class_assign"), 15)

    def test_module_global_class_value_destructor_runs_before_main_return(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    self.value = self.value + 1

            g: Box = Box(1)

            def main() -> int64:
                return g.value
        """)

        main_ir = ir_function(ir, "main")
        fini_ir = ir_function(ir, "__cy_module_fini")
        self.assertIn('define void @"__cy_module_fini"()', fini_ir)
        self.assertIn('call void @"__cy_module_fini"()', main_ir)
        self.assertNotIn('call void @"Box____del__"({i64}* @"case__g")', main_ir)
        self.assertIn('call void @"Box____del__"({i64}* @"case__g")', fini_ir)
        self.assertLess(
            main_ir.index('call void @"__cy_module_fini"()'),
            main_ir.index('ret i64'),
        )

    def test_module_global_class_value_rolls_back_on_later_initializer_exception(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    if value == 2:
                        raise ValueError("bad")
                    self.value = value

                def __del__(self):
                    self.value = self.value + 10

            first: Box = Box(1)
            second: Box = Box(2)

            def main() -> int64:
                return first.value + second.value
        """)

        init_ir = ir_function(ir, "__cy_module_init")
        cleanup_ir = ir_block(init_ir, "call_exception_cleanup_1")
        self.assertIn('call void @"Box____del__"({i64}* @"case__first")', cleanup_ir)
        self.assertNotIn('call void @"Box____del__"({i64}* @"case__second")', cleanup_ir)
        self.assertIn('call void @"cy_panic_null_ref"()', cleanup_ir)


if __name__ == "__main__":
    unittest.main()
