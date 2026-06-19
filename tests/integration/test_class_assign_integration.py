import re
import os
import subprocess
import tempfile
import unittest

from cyc.support import emit_object, jit_execute, link_exe, link_support_into_module
from tests.integration.ref_model_helpers import compile_source, ir_block, ir_function


def execute_linked_main_value(ir: str) -> int:
    linked = link_support_into_module(ir)
    linked = re.sub(r'define\s+i64\s+@(?:"main"|main)\(', 'define i64 @"cy_test_main"(', linked, count=1)
    with tempfile.TemporaryDirectory() as tmpdir:
        obj_path = os.path.join(tmpdir, "case.o")
        runner_path = os.path.join(tmpdir, "runner.cpp")
        exe_path = os.path.join(tmpdir, "case")
        emit_object(linked, obj_path)
        with open(runner_path, "w") as f:
            f.write(
                '#include <cstdint>\n'
                '#include <iostream>\n'
                'extern "C" int64_t cy_test_main();\n'
                'int main() { std::cout << cy_test_main(); return 0; }\n'
            )
        subprocess.run(["clang++", obj_path, runner_path, "-o", exe_path], check=True)
        result = subprocess.run([exe_path], text=True, capture_output=True, check=True)
    return int(result.stdout)


class ClassAssignIntegrationTests(unittest.TestCase):
    def irFunctionWithPrefix(self, ir: str, name: str) -> str:
        pattern = re.compile(rf'define\s+.*@"{re.escape(name)}(?:__[^"]*)?"')
        match = pattern.search(ir)
        if match is None:
            self.fail(f"missing function with prefix {name}")
        next_define = ir.find("\ndefine ", match.end())
        if next_define == -1:
            return ir[match.start():]
        return ir[match.start():next_define]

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

    def test_class_value_ref_target_assignment_calls_assign_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 40

            def assign_to_ref(source: cref[Box], target: ref[Box]):
                target() = source

            def main() -> int64:
                a = Box(2)
                b = Box(5)
                assign_to_ref(a, ref(b))
                return b.value
        """)

        assign_to_ref_ir = ir_function(ir, "assign_to_ref")
        self.assertIn('call void @"Box____assign__"', assign_to_ref_ir)
        self.assertNotIn('store {i64} %"agg_copy"', assign_to_ref_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_assign_ref_target"), 42)

    def test_class_value_attr_assignment_calls_assign_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 50

            class Holder:
                def __init__(self):
                    self.item = Box(1)

            def main() -> int64:
                source = Box(2)
                holder = Holder()
                holder.item = source
                return holder.item.value
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        self.assertNotIn('store {i64} %"agg_copy"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_assign_attr_target"), 52)

    def test_class_value_ref_getitem_assignment_calls_assign_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 60

            class Shelf:
                item: Box

                def __init__(self):
                    self.item = Box(1)

                def __getitem__(self, index: int64) -> ref[Box]:
                    return ref(self.item)

            def main() -> int64:
                source = Box(2)
                shelf = Shelf()
                shelf[0] = source
                return shelf.item.value
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        self.assertNotIn('store {i64} %"agg_copy"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_assign_ref_getitem_target"), 62)

    def test_class_value_array_element_assignment_calls_assign_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 70

            def main() -> int64:
                source = Box(2)
                values: array[Box, 1] = array[Box, 1]([Box(1)])
                values[0] = source
                return values[0].value
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_assign_array_elem_target"), 72)

    def test_class_value_list_element_assignment_calls_assign_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 80

            def main() -> int64:
                source = Box(2)
                values: list[Box] = [Box(1)]
                values[0] = source
                return values[0].value
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_assign_list_elem_target"), 82)

    def test_class_value_dict_value_assignment_calls_assign_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 90

            def main() -> int64:
                source = Box(2)
                values: dict[int64, Box] = {1: Box(1)}
                values[1] = source
                return values[1].value
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_assign_dict_value_target"), 92)

    def test_array_element_class_assign_in_try_uses_zero_cost_invoke(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    raise ValueError

            def main() -> int64:
                source = Box(2)
                values: array[Box, 1] = array[Box, 1]([Box(1)])
                try:
                    values[0] = source
                except ValueError:
                    return 42
                return values[0].value
        """)

        main_ir = ir_function(ir, "main")
        assign_ir = ir_function(ir, "Box____assign__")
        self.assertNotIn("__cy_legacy_exc_state", assign_ir)
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 42)

    def test_attr_class_assign_in_try_uses_zero_cost_invoke(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    raise ValueError

            class Holder:
                def __init__(self):
                    self.item = Box(1)

            def main() -> int64:
                source = Box(2)
                holder = Holder()
                try:
                    holder.item = source
                except ValueError:
                    return 42
                return holder.item.value
        """)

        main_ir = ir_function(ir, "main")
        assign_ir = ir_function(ir, "Box____assign__")
        self.assertNotIn("__cy_legacy_exc_state", assign_ir)
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 42)

    def test_ref_getitem_class_assign_in_try_uses_zero_cost_invoke(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    raise ValueError

            class Shelf:
                item: Box

                def __init__(self):
                    self.item = Box(1)

                def __getitem__(self, index: int64) -> ref[Box]:
                    return ref(self.item)

            def main() -> int64:
                source = Box(2)
                shelf = Shelf()
                try:
                    shelf[0] = source
                except ValueError:
                    return 42
                return shelf.item.value
        """)

        main_ir = ir_function(ir, "main")
        assign_ir = ir_function(ir, "Box____assign__")
        self.assertNotIn("__cy_legacy_exc_state", assign_ir)
        self.assertIn('invoke {i64}* @"Shelf____getitem__"', main_ir)
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 42)

    def test_ref_target_class_assign_in_try_uses_zero_cost_invoke(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    raise ValueError

            def main() -> int64:
                a = Box(2)
                b = Box(5)
                p: ref[Box] = ref(b)
                try:
                    p() = a
                except ValueError:
                    return 42
                return b.value
        """)

        main_ir = ir_function(ir, "main")
        assign_ir = ir_function(ir, "Box____assign__")
        self.assertNotIn("__cy_legacy_exc_state", assign_ir)
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 42)

    def test_sequence_setitem_class_value_target_takes_precedence_over_assign(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 1000

            class Shelf:
                item: Box

                def __init__(self):
                    self.item = Box(1)

                def __setitem__(self, index: int64, value: cref[Box]):
                    self.item.value = value.value + index

            def main() -> int64:
                source = Box(30)
                shelf = Shelf()
                shelf[12] = source
                return shelf.item.value
        """)

        main_ir = ir_function(ir, "main")
        self.assertIn('invoke void @"Shelf____setitem__"', main_ir)
        self.assertNotIn('call void @"Box____assign__"({i64}* %"seq_setitem', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_assign_setitem_precedence"), 42)

    def test_local_class_assign_in_try_uses_zero_cost_invoke(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other.value + 10

            def main() -> int64:
                a = Box(5)
                b = Box(1)
                try:
                    b = a
                    return b.value
                except ValueError:
                    return 0
                return 0
        """)

        main_ir = ir_function(ir, "main")
        assign_ir = ir_function(ir, "Box____assign__")
        self.assertIn('define void @"Box____assign__"', assign_ir)
        self.assertNotIn("__cy_legacy_exc_state", assign_ir)
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_class_assign_zero_cost"), 15)

    def test_local_class_assign_exception_is_caught_by_zero_cost_try(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    raise ValueError

            def main() -> int64:
                a = Box(5)
                b = Box(1)
                try:
                    b = a
                    return b.value
                except ValueError:
                    return 42
                return 0
        """)

        main_ir = ir_function(ir, "main")
        assign_ir = ir_function(ir, "Box____assign__")
        self.assertIn('define void @"Box____assign__"', assign_ir)
        self.assertNotIn("__cy_legacy_exc_state", assign_ir)
        self.assertIn('invoke void @"Box____assign__"', main_ir)
        self.assertIn('landingpad', main_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertEqual(execute_linked_main_value(ir), 42)

    def test_local_class_assign_exception_propagates_to_outer_handler(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    raise ValueError

            def assign_then_fail(a: Box, b: Box):
                b = a

            def main() -> int64:
                a = Box(5)
                b = Box(1)
                try:
                    assign_then_fail(a, b)
                except ValueError:
                    return 42
                return 0
        """)

        make_ir = self.irFunctionWithPrefix(ir, "assign_then_fail")
        main_ir = ir_function(ir, "main")
        assign_ir = ir_function(ir, "Box____assign__")
        self.assertIn('define void @"Box____assign__"', assign_ir)
        self.assertNotIn("__cy_legacy_exc_state", assign_ir)
        self.assertRegex(make_ir, r'define void @"assign_then_fail(?:__[^"]*)?"')
        self.assertNotIn("__cy_legacy_exc_state", make_ir)
        self.assertIn('call void @"Box____assign__"', make_ir)
        self.assertRegex(main_ir, r'invoke void @"assign_then_fail(?:__[^"]*)?"')
        self.assertEqual(execute_linked_main_value(ir), 42)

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

        take_ir = self.irFunctionWithPrefix(ir, "take")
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
        self.assertNotIn("__cy_legacy_exc_state", init_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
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
        self.assertNotIn("__cy_legacy_exc_state", fini_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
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
        self.assertNotIn("__cy_legacy_exc_state", init_ir)


if __name__ == "__main__":
    unittest.main()
