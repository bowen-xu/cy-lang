import re
import unittest

from cyc.support import jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import compile_source, ir_block, ir_function


class ClassAssignIntegrationTests(unittest.TestCase):
    def assertAssignCall(self, ir: str, target: str, source: str):
        assign_lines = [
            line.strip()
            for line in ir.splitlines()
            if (
                line.strip().startswith('call void @"Box____assign__"')
                or line.strip().startswith('invoke void @"Box____assign__"')
            )
        ]
        for line in assign_lines:
            if f'{{i64}}* {target}, ' not in line:
                continue
            if f'{{i64}}* {source}' in line:
                return
            temp_match = re.search(r', \{i64\}\* (%"[^"]+")\)', line)
            if temp_match is None:
                continue
            temp = temp_match.group(1)
            source_gep_i64 = f'{temp} = getelementptr {{i64}}, {{i64}}* {source}, i64 0'
            source_gep_i32 = f'{temp} = getelementptr {{i64}}, {{i64}}* {source}, i32 0'
            if source_gep_i64 in ir or source_gep_i32 in ir:
                return
        self.fail(f"missing Box.__assign__ call from {source} to {target}")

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

        self.assertAssignCall(ir, '%"b_addr"', '%"a_addr"')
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

    def test_typed_attr_assignment_can_introduce_class_field(self):
        module, ir = compile_source("""
            class Box:
                def touch(self) -> int64:
                    return 0

            def main() -> int64:
                box = Box()
                box.value: int64 = 4
                return box.value + 3
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_attr_declares_field"), 7)

    def test_typed_attr_assignment_can_introduce_variant_class_field(self):
        module, ir = compile_source("""
            class Box:
                def touch(self) -> int64:
                    return 0

            def main() -> int64:
                box = Box()
                box.value: int64 | float64 = 1
                box.value = 2.5
                if isinstance(box.value, float64):
                    return 8
                return 1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_attr_declares_variant_field"), 8)

    def test_typed_attr_assignment_preserves_generic_variant_field_layout(self):
        module, ir = compile_source("""
            class Box[T]:
                def touch(self) -> int64:
                    return 0

            def main() -> int64:
                box = Box[int64]()
                box.value: int64 | float64 = 1
                box.value = 2.5
                if isinstance(box.value, float64):
                    return 12
                return 1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_attr_generic_variant_field"), 12)

    def test_typed_attr_assignment_preserves_inherited_positional_match_order(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base = 0

            class Child(Base):
                def __init__(self):
                    self.base = 10

            def main() -> int64:
                child = Child()
                child.extra: int64 = 32
                match child:
                    case Child(int64 as base, int64 as extra):
                        return base + extra
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_attr_inherited_match_order"), 42)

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

        self.assertAssignCall(ir, '%"b_addr"', '%"a_addr"')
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
        self.assertAssignCall(take_ir, '%"x_addr"', '%"x"')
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
        self.assertIn('invoke void @"__cy_module_init"()', main_ir)
        self.assertIn('invoke void @"__cy_module_fini"()', main_ir)
        self.assertIn('invoke void @"Box____init__"({i64}* @"case__g", i64 7', init_ir)
        self.assertNotIn('invoke void @"Box____init__"({i64}* @"case__g", i64 7', main_ir)
        self.assertNotIn("__cy_exc_state", init_ir)
        self.assertNotIn("__cy_exc_state", main_ir)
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

        self.assertAssignCall(ir, '@"case__g"', '%"local_addr"')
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
        self.assertIn('invoke void @"__cy_module_fini"()', main_ir)
        self.assertNotIn('call void @"Box____del__"({i64}* @"case__g")', main_ir)
        self.assertIn('call void @"Box____del__"({i64}* @"case__g")', fini_ir)
        self.assertNotIn("__cy_exc_state", fini_ir)
        self.assertNotIn("__cy_exc_state", main_ir)
        fini_match = re.search(
            r'invoke void @"__cy_module_fini"\(\)\n\s+to label %"([^"]+)" unwind',
            main_ir,
        )
        self.assertIsNotNone(fini_match)
        ret_label = f"{fini_match.group(1)}:"
        self.assertIn(ret_label, main_ir)
        ret_region = main_ir[main_ir.index(ret_label):]
        self.assertIn("ret i64", ret_region)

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
        cleanup_ir = ir_block(init_ir, "module_global_ctor_cleanup_landing_1")
        self.assertIn('define void @"__cy_module_init"() personality', init_ir)
        self.assertIn('invoke void @"Box____init__"({i64}* @"case__first", i64 1)', init_ir)
        self.assertIn('invoke void @"Box____init__"({i64}* @"case__second", i64 2)', init_ir)
        self.assertIn('call void @"Box____del__"({i64}* @"case__first")', cleanup_ir)
        self.assertNotIn('call void @"Box____del__"({i64}* @"case__second")', cleanup_ir)
        self.assertIn("resume {i8*, i32}", cleanup_ir)
        self.assertNotIn('call void @"cy_panic_null_ref"()', cleanup_ir)
        self.assertNotIn("__cy_exc_state", init_ir)


if __name__ == "__main__":
    unittest.main()
