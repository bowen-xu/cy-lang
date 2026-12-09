import re
import os
import unittest

from cyc.support import jit_execute, link_support_into_module
from tests.integration.lljit_execution_helpers import run_linked_main_value
from tests.integration.ref_model_helpers import compile_source, ir_block, ir_function
from tests.llvm_ir_assertions import ir_symbol_pattern, normalize_ir_identifiers


def execute_linked_main_value(ir: str) -> int:
    return run_linked_main_value(ir, module_name="class_assign_value")


class ClassAssignIntegrationTests(unittest.TestCase):
    def _symbol_pattern(self, name: str) -> str:
        return ir_symbol_pattern(name)

    def _normalize_ir_refs(self, ir: str) -> str:
        normalized = normalize_ir_identifiers(ir)
        normalized = re.sub(r'\{\s*i64\s*\}\*', "ptr", normalized)
        normalized = re.sub(r'\{\s*i8\*,\s*i32\s*\}', "{ ptr, i32 }", normalized)
        return normalized

    def irFunctionWithPrefix(self, ir: str, name: str) -> str:
        pattern = re.compile(rf'define\s+.*@("?){re.escape(name)}(?:__[^\s"]*)?\1')
        match = pattern.search(ir)
        if match is None:
            self.fail(f"missing function with prefix {name}")
        next_define = ir.find("\ndefine ", match.end())
        if next_define == -1:
            return ir[match.start():]
        return ir[match.start():next_define]

    def assertInstructionCall(self, ir: str, opcode: str, return_type: str, name: str):
        pattern = rf'\b{opcode}\s+{return_type}\s+{self._symbol_pattern(name)}\('
        self.assertRegex(ir, pattern)

    def assertFunctionDefinition(self, ir: str, return_type: str, name: str):
        pattern = rf'define\s+{return_type}\s+{self._symbol_pattern(name)}\('
        self.assertRegex(ir, pattern)

    def assertAssignCall(self, ir: str, target: str, source: str):
        normalized_ir = self._normalize_ir_refs(ir)
        normalized_target = self._normalize_ir_refs(target)
        normalized_source = self._normalize_ir_refs(source)
        assign_lines = [
            line.strip()
            for line in normalized_ir.splitlines()
            if (
                line.strip().startswith('call void @Box____assign__')
                or line.strip().startswith('invoke void @Box____assign__')
            )
        ]
        for line in assign_lines:
            if f'ptr {normalized_target}, ' not in line:
                continue
            if f'ptr {normalized_source}' in line:
                return
            temp_match = re.search(r', ptr (%[A-Za-z0-9_.]+)\)', line)
            if temp_match is None:
                continue
            temp = temp_match.group(1)
            source_gep_i64 = f'{temp} = getelementptr {{ i64 }}, ptr {normalized_source}, i64 0'
            source_gep_i32 = f'{temp} = getelementptr {{ i64 }}, ptr {normalized_source}, i32 0'
            source_gep_i64_compact = f'{temp} = getelementptr {{i64}}, ptr {normalized_source}, i64 0'
            source_gep_i32_compact = f'{temp} = getelementptr {{i64}}, ptr {normalized_source}, i32 0'
            if (
                source_gep_i64 in normalized_ir
                or source_gep_i32 in normalized_ir
                or source_gep_i64_compact in normalized_ir
                or source_gep_i32_compact in normalized_ir
            ):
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
        self.assertInstructionCall(assign_to_ref_ir, "call", "void", "Box____assign__")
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
        self.assertInstructionCall(main_ir, "invoke", "void", "Box____assign__")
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
        self.assertInstructionCall(main_ir, "invoke", "void", "Box____assign__")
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
        self.assertInstructionCall(main_ir, "invoke", "void", "Box____assign__")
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
        self.assertInstructionCall(main_ir, "invoke", "void", "Box____assign__")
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
        self.assertInstructionCall(main_ir, "invoke", "void", "Box____assign__")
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
        self.assertInstructionCall(main_ir, "invoke", "void", "Box____assign__")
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
        self.assertInstructionCall(main_ir, "invoke", "void", "Box____assign__")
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
        self.assertInstructionCall(main_ir, "invoke", r"(?:ptr|\{i64\}\*)", "Shelf____getitem__")
        self.assertInstructionCall(main_ir, "invoke", "void", "Box____assign__")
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
        self.assertInstructionCall(main_ir, "invoke", "void", "Box____assign__")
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
        self.assertInstructionCall(main_ir, "invoke", "void", "Shelf____setitem__")
        self.assertNotRegex(self._normalize_ir_refs(main_ir), r'call void @Box____assign__\(ptr %seq_setitem')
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
        self.assertFunctionDefinition(assign_ir, "void", "Box____assign__")
        self.assertNotIn("__cy_legacy_exc_state", assign_ir)
        self.assertInstructionCall(main_ir, "invoke", "void", "Box____assign__")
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
        self.assertFunctionDefinition(assign_ir, "void", "Box____assign__")
        self.assertNotIn("__cy_legacy_exc_state", assign_ir)
        self.assertInstructionCall(main_ir, "invoke", "void", "Box____assign__")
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
        self.assertFunctionDefinition(assign_ir, "void", "Box____assign__")
        self.assertNotIn("__cy_legacy_exc_state", assign_ir)
        self.assertRegex(make_ir, rf'define void {self._symbol_pattern("assign_then_fail")}')
        self.assertNotIn("__cy_legacy_exc_state", make_ir)
        self.assertInstructionCall(make_ir, "call", "void", "Box____assign__")
        self.assertRegex(main_ir, rf'invoke void {self._symbol_pattern("assign_then_fail")}')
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

        main_ir = ir_function(ir, "main")
        take_ir = self.irFunctionWithPrefix(ir, "take")
        self.assertRegex(main_ir, r"\b(?:call|invoke)\s+void\b.*Box____assign__")
        self.assertNotIn("Box____assign__", take_ir)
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
        normalized_init = self._normalize_ir_refs(init_ir)
        normalized_main = self._normalize_ir_refs(main_ir)
        self.assertFunctionDefinition(init_ir, "void", "__cy_module_init")
        self.assertInstructionCall(main_ir, "invoke", "void", "__cy_module_init")
        self.assertInstructionCall(main_ir, "invoke", "void", "__cy_module_fini")
        self.assertRegex(normalized_init, r'invoke void @Box____init__\(ptr @case__g, i64 7')
        self.assertNotRegex(normalized_main, r'invoke void @Box____init__\(ptr @case__g, i64 7')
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
        normalized_main = self._normalize_ir_refs(main_ir)
        normalized_fini = self._normalize_ir_refs(fini_ir)
        self.assertFunctionDefinition(fini_ir, "void", "__cy_module_fini")
        self.assertInstructionCall(main_ir, "invoke", "void", "__cy_module_fini")
        self.assertNotRegex(normalized_main, r'call void @Box____del__\(ptr @case__g\)')
        self.assertRegex(normalized_fini, r'call void @Box____del__\(ptr @case__g\)')
        self.assertNotIn("__cy_legacy_exc_state", fini_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        fini_match = re.search(
            r'invoke void @__cy_module_fini\(\)\n\s+to label %([A-Za-z0-9_.]+) unwind',
            normalized_main,
        )
        self.assertIsNotNone(fini_match)
        ret_label = f"{fini_match.group(1)}:"
        self.assertIn(ret_label, normalized_main)
        ret_region = normalized_main[normalized_main.index(ret_label):]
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
        normalized_init = self._normalize_ir_refs(init_ir)
        normalized_cleanup = re.split(
            r"\n\n[A-Za-z0-9_.]+:\s+; preds =",
            self._normalize_ir_refs(cleanup_ir),
            maxsplit=1,
        )[0]
        self.assertRegex(normalized_init, r'define void @__cy_module_init\(\) personality')
        self.assertRegex(normalized_init, r'invoke void @Box____init__\(ptr @case__first, i64 1\)')
        self.assertRegex(normalized_init, r'invoke void @Box____init__\(ptr @case__second, i64 2\)')
        self.assertRegex(normalized_cleanup, r'call void @Box____del__\(ptr @case__first\)')
        self.assertNotRegex(normalized_cleanup, r'call void @Box____del__\(ptr @case__second\)')
        self.assertRegex(normalized_cleanup, r"resume \{ (?:ptr|i8\*), i32 \}")
        self.assertNotRegex(normalized_cleanup, r'call void @cy_panic_null_ref\(\)')
        self.assertNotIn("__cy_legacy_exc_state", init_ir)


if __name__ == "__main__":
    unittest.main()
