import re
import unittest

from cyc.hir.modules import ModuleLoadError
from cyc.hir.nodes import HirVarDecl
from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source, function


class ContainerIntegrationTests(unittest.TestCase):
    def setUp(self):
        reset_jit_state()

    @classmethod
    def tearDownClass(cls):
        reset_jit_state()

    def assert_ir_calls(self, ir: str, symbol: str, result_type: str | None = None):
        self.ir_call_index(ir, symbol, result_type)

    def ir_call_index(self, ir: str, symbol: str, result_type: str | None = None) -> int:
        result_pattern = {
            None: r"[^@\n]*?",
            "ptr": r"(?:ptr|i8\*)",
            "void": r"void",
            "i64": r"i64",
        }.get(result_type, re.escape(result_type))
        pattern = rf"\bcall\s+{result_pattern}\s+@\"?{re.escape(symbol)}\"?\s*\("
        match = re.search(pattern, ir)
        self.assertIsNotNone(match, f"missing call to {symbol}")
        return match.start()

    def assert_ir_call_count_at_least(
        self, ir: str, symbol: str, count: int, result_type: str | None = None
    ):
        result_pattern = {
            None: r"[^@\n]*?",
            "ptr": r"(?:ptr|i8\*)",
            "void": r"void",
            "i64": r"i64",
        }.get(result_type, re.escape(result_type))
        pattern = rf"\bcall\s+{result_pattern}\s+@\"?{re.escape(symbol)}\"?\s*\("
        self.assertGreaterEqual(len(re.findall(pattern, ir)), count)

    def assert_ir_call_before(
        self,
        ir: str,
        first_symbol: str,
        second_symbol: str,
        first_result_type: str | None = None,
        second_result_type: str | None = None,
    ):
        self.assertLess(
            self.ir_call_index(ir, first_symbol, first_result_type),
            self.ir_call_index(ir, second_symbol, second_result_type),
        )

    def assert_ir_defines(self, ir: str, symbol: str, result_type: str | None = None):
        result_pattern = r"[^@\n]*?" if result_type is None else re.escape(result_type)
        pattern = rf"\bdefine\s+{result_pattern}\s+@\"?{re.escape(symbol)}\"?\s*\("
        self.assertRegex(ir, pattern)

    def assert_ir_not_defines(self, ir: str, symbol: str, result_type: str | None = None):
        result_pattern = r"[^@\n]*?" if result_type is None else re.escape(result_type)
        pattern = rf"\bdefine\s+{result_pattern}\s+@\"?{re.escape(symbol)}\"?\s*\("
        self.assertIsNone(re.search(pattern, ir))

    def function_ir_from(self, ir: str, symbol: str, result_type: str = "i64") -> str:
        pattern = rf"\bdefine\s+{re.escape(result_type)}\s+@\"?{re.escape(symbol)}\"?\s*\("
        match = re.search(pattern, ir)
        self.assertIsNotNone(match, f"missing function definition for {symbol}")
        return ir[match.start():]

    def test_list_concat_preserves_order_and_length(self):
        module, ir = compile_source("""
            def main() -> int64:
                left: list[int64] = [1, 2]
                right: list[int64] = [3, 4]
                values: list[int64] = left + right
                return len(values) + values[0] * 1000 + values[1] * 100 + values[2] * 10 + values[3]
        """)

        self.assertIn("list_concat_left", ir)
        self.assertIn("list_concat_right", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_concat"), 1238)

    def test_list_value_assignment_clones_owner(self):
        module, ir = compile_source("""
            def main() -> int64:
                original: list[int64] = [1, 2]
                copied = original
                original.append(3)
                return len(original) * 10 + len(copied)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_value_assignment_clone"), 32)

    def test_list_argument_value_boundary_clones_source(self):
        module, ir = compile_source("""
            def grow(values: list[int64]) -> int64:
                values.append(9)
                return len(values)

            def main() -> int64:
                original: list[int64] = [1, 2]
                return grow(original) * 10 + len(original)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_argument_value_clone"), 32)

    def test_returning_local_list_preserves_returned_owner(self):
        module, ir = compile_source("""
            def make() -> list[int64]:
                values: list[int64] = [1, 2]
                return values

            def main() -> int64:
                values = make()
                return len(values)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_return_local_owner"), 2)

    def test_generic_twice_accepts_list_concat_duck_type(self):
        module, ir = compile_source("""
            def twice(x):
                return x + x

            def main() -> int64:
                values: list[int64] = twice([1, 2])
                return len(values) + values[0] * 1000 + values[1] * 100 + values[2] * 10 + values[3]
        """)

        self.assertIn("list_concat_left", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_concat_generic_twice"), 1216)

    def test_generic_list_concat_infers_type_from_keyword_argument(self):
        module, ir = compile_source("""
            def twice(x):
                return x + x

            def main() -> int64:
                values: list[int64] = twice(x=[1, 2])
                return len(values) + values[0] * 1000 + values[1] * 100 + values[2] * 10 + values[3]
        """)

        self.assertIn("list_concat_left", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_concat_generic_keyword"), 1216)

    def test_duck_function_infers_return_type_from_value_return(self):
        module, ir = compile_source("""
            def add(a, b):
                return a + b

            def main() -> int64:
                return add(20, 22)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "duck_return_add"), 42)

    def test_module_duck_parameter_named_self_is_not_method_self(self):
        module, ir = compile_source("""
            def identity(self):
                return self

            def main() -> int64:
                return identity(42)
        """)

        self.assert_ir_not_defines(ir, "identity", "i64")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "duck_param_named_self"), 42)

    def test_generic_type_parameter_call_returns_zero_value_for_primitive(self):
        module, ir = compile_source("""
            def zero[T: int64 | float64](x: T) -> T:
                return T()

            def main() -> int64:
                return zero(5)
        """)

        self.assert_ir_not_defines(ir, "zero", "i64")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_type_zero_i64"), 0)

    def test_generic_union_constraint_trunc_div_returns_same_type(self):
        module, ir = compile_source("""
            def safe_trunc_div[T: int64 | float64](a: T, b: T) -> T:
                if b == 0:
                    return T()
                return a // b

            def main() -> int64:
                return safe_trunc_div(7, 2) * 10 + safe_trunc_div(5, 0)
        """)

        self.assert_ir_not_defines(ir, "safe_trunc_div", "i64")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_union_trunc_div"), 30)

    def test_generic_type_parameter_call_uses_class_default_constructor(self):
        module, ir = compile_source("""
            class Box:
                value: int64 = 42

            def make[T: Box](x: T) -> T:
                return T()

            def main() -> int64:
                box = make(Box())
                return box.value
        """)

        self.assert_ir_defines(ir, "Box____init__", "void")
        self.assert_ir_not_defines(ir, "make", "{i64}")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_type_default_class"), 42)

    def test_bare_return_infers_none_return_type(self):
        module, ir = compile_source("""
            def noop():
                return

            def main() -> int64:
                noop()
                return 7
        """)

        self.assert_ir_defines(ir, "noop", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "bare_return_noop"), 7)

    def test_inferred_return_rejects_bare_and_value_return_mix(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot mix bare return and value return"):
            compile_source("""
                def bad(cond: bool):
                    if cond:
                        return
                    return 1

                def main() -> int64:
                    return bad(False)
            """)

    def test_dict_literal_lookup_assignment_len_and_membership_run(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20}
                values[2] = 5
                total = values[1] + values[2] + len(values)
                if 1 in values:
                    total = total + 100
                if 3 not in values:
                    total = total + 1000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_runtime"), 1117)
        self.assert_ir_calls(ir, "cy_dict_free", "void")

    def test_list_membership_scans_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3]
                if 2 in values:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_membership"), 1)
        self.assert_ir_calls(ir, "cy_list_get_ref", "ptr")

    def test_list_not_in_membership(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3]
                if 4 not in values:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_not_in_membership"), 1)
        self.assert_ir_calls(ir, "cy_list_get_ref", "ptr")

    def test_list_membership_rejects_wrong_value_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: list[int64] = [1, 2, 3]
                    return 1.5 in values
            """)

    def test_set_literal_add_len_and_membership_run(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: set[int64] = {1, 2, 2}
                values.add(3)
                total = len(values)
                if values.contains(2):
                    total = total + 10
                if 4 not in values:
                    total = total + 100
                if 3 in values:
                    total = total + 1000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_runtime"), 1113)
        self.assert_ir_calls(ir, "cy_set_free", "void")

    def test_membership_auto_dereferences_cref_dict_and_set(self):
        module, ir = compile_source("""
            def main() -> int64:
                d: dict[int64, int64] = {1: 10, 2: 20}
                cd: cref[dict[int64, int64]] = d
                s: set[int64] = {3, 4}
                cs: cref[set[int64]] = s
                total = 0
                if 1 in cd:
                    total = total + 1
                if 9 not in cd:
                    total = total + 10
                if 3 in cs:
                    total = total + 100
                if 8 not in cs:
                    total = total + 1000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "membership_cref"), 1111)

    def test_membership_auto_dereferences_cref_sequence_containers(self):
        module, ir = compile_source("""
            def main() -> int64:
                l: list[int64] = [1, 2, 3]
                cl: cref[list[int64]] = l
                a: array[int64, 3] = array[int64, 3]([4, 5, 6])
                ca: cref[array[int64, 3]] = a
                t = (7, 8, 9)
                ct: cref[tuple[int64, int64, int64]] = t
                total = 0
                if 2 in cl:
                    total = total + 1
                if 10 not in cl:
                    total = total + 10
                if 5 in ca:
                    total = total + 100
                if 11 not in ca:
                    total = total + 1000
                if 8 in ct:
                    total = total + 10000
                if 12 not in ct:
                    total = total + 100000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "membership_cref_sequence"), 111111)

    def test_contains_auto_dereferences_cref_dict_and_set(self):
        module, ir = compile_source("""
            def main() -> int64:
                d: dict[int64, int64] = {1: 10, 2: 20}
                cd: cref[dict[int64, int64]] = d
                s: set[int64] = {3, 4}
                cs: cref[set[int64]] = s
                total = 0
                if cd.contains(2):
                    total = total + 1
                if cs.contains(4):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "contains_cref"), 11)

    def test_contains_supports_sequence_containers(self):
        module, ir = compile_source("""
            def main() -> int64:
                l: list[int64] = [1, 2, 3]
                a: array[int64, 3] = array[int64, 3]([4, 5, 6])
                t = (7, 8, 9)
                total = 0
                if l.contains(2):
                    total = total + 1
                if not l.contains(10):
                    total = total + 10
                if a.contains(5):
                    total = total + 100
                if not a.contains(11):
                    total = total + 1000
                if t.contains(8):
                    total = total + 10000
                if not t.contains(12):
                    total = total + 100000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "contains_sequence"), 111111)

    def test_contains_auto_dereferences_cref_sequence_containers(self):
        module, ir = compile_source("""
            def main() -> int64:
                l: list[int64] = [1, 2, 3]
                cl: cref[list[int64]] = l
                a: array[int64, 3] = array[int64, 3]([4, 5, 6])
                ca: cref[array[int64, 3]] = a
                t = (7, 8, 9)
                ct: cref[tuple[int64, int64, int64]] = t
                total = 0
                if cl.contains(2):
                    total = total + 1
                if ca.contains(5):
                    total = total + 10
                if ct.contains(8):
                    total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "contains_cref_sequence"), 111)

    def test_contains_rejects_wrong_sequence_value_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: list[int64] = [1, 2, 3]
                    return values.contains(1.5)
            """)

    def test_mutating_set_method_through_cref_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    s: set[int64] = {1}
                    cs: cref[set[int64]] = s
                    cs.add(2)
                    return len(s)
            """)

    def test_set_subscript_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: set[int64] = {1, 2}
                    return values[0]
            """)

    def test_dict_str_key_uses_content_hash_and_equality(self):
        module, ir = compile_source("""
            def make_a() -> str:
                return "a"

            def main() -> int64:
                key = make_a()
                values: dict[str, int64] = {"a": 1}
                values[key] = 3
                if "a" in values:
                    return values["a"]
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_str_key"), 3)
        self.assert_ir_call_count_at_least(ir, "cy_dict_set", 2, "void")

    def test_set_str_element_uses_content_hash_and_equality(self):
        module, ir = compile_source("""
            def make_a() -> str:
                return "a"

            def main() -> int64:
                key = make_a()
                values: set[str] = {"a"}
                values.add(key)
                if key in values:
                    return len(values)
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_str_key"), 1)

    def test_set_variant_element_uses_tagged_hash_and_equality(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: set[int64 | float64] = {1}
                values.add(1.0)
                values.add(1)
                total = len(values)
                if 1 in values:
                    total = total + 10
                if 1.0 in values:
                    total = total + 100
                if 2 not in values:
                    total = total + 1000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_variant_element"), 1112)
        self.assertIn("__cy_hash_variant_int64_float64", ir)
        self.assertIn("__cy_eq_variant_int64_float64", ir)

    def test_dict_variant_key_uses_tagged_hash_and_equality(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64 | str, int64] = {1: 10, "1": 20}
                values[1] = 30
                total = values[1] + values["1"] + len(values)
                if 2 not in values:
                    total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_variant_key"), 152)
        self.assertIn("__cy_hash_variant_int64_str", ir)
        self.assertIn("__cy_eq_variant_int64_str", ir)

    def test_empty_dict_uses_declared_key_and_value_types(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[str, int64] = {}
                values["a"] = 4
                return values["a"] + len(values)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "empty_dict_declared_type"), 5)

    def test_empty_list_initializer_requires_type_annotation(self):
        with self.assertRaisesRegex(ModuleLoadError, "empty list initializer for values requires an explicit type annotation"):
            compile_source("""
                def main() -> int64:
                    values = []
                    return len(values)
            """)

    def test_empty_dict_initializer_requires_type_annotation(self):
        with self.assertRaisesRegex(ModuleLoadError, "empty dict initializer for values requires an explicit type annotation"):
            compile_source("""
                def main() -> int64:
                    values = {}
                    return len(values)
            """)

    def test_empty_set_literal_requires_declared_set_type_context(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: set[int64] = {}
                    return len(values)
            """)

    def test_empty_set_constructor_uses_declared_element_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: set[str] = set[str]()
                values.add("a")
                if "a" in values:
                    return len(values)
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "empty_set_constructor"), 1)

    def test_typed_direct_container_initialization_uses_declared_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                nums: list[int64]([1, 2])
                table: dict[str, int64]({"a": 10})
                seen: set[int64]({3, 3, 4})
                empty_nums: list[int64]()
                empty_table: dict[str, int64]()
                empty_seen: set[int64]()
                empty_nums.append(5)
                empty_table["b"] = 6
                empty_seen.add(7)
                return nums[0] + nums[1] + table["a"] + len(seen) + empty_nums[0] + empty_table["b"] + len(empty_seen)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_direct_container_init"), 27)

    def test_typed_direct_primitive_initialization_uses_zero_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                i: int64()
                f: float64()
                b: bool()
                s: str()
                if b:
                    return 1
                if f != 0.0:
                    return 2
                return i + len(s)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_direct_primitive_init"), 0)

    def test_for_loop_can_iterate_dict_keys(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                total = 0
                for key in values:
                    total = total + key
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_for_keys"), 6)
        self.assert_ir_calls(ir, "cy_dict_key_ref", "ptr")

    def test_dict_subscript_read_rejects_wrong_key_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: dict[int64, int64] = {1: 10}
                    return values[1.5]
            """)

    def test_subscript_read_rejects_non_subscriptable_target(self):
        with self.assertRaisesRegex(ModuleLoadError, "float64 does not support subscript access"):
            compile_source("""
                def main() -> int64:
                    value = 1.5
                    return value[0]
            """)

    def test_dict_subscript_write_rejects_wrong_key_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: dict[int64, int64] = {1: 10}
                    values[1.5] = 20
                    return 0
            """)

    def test_subscript_assignment_rejects_non_subscriptable_target(self):
        with self.assertRaisesRegex(ModuleLoadError, "float64 does not support subscript (assignment|access)"):
            compile_source("""
                def main() -> int64:
                    value = 1.5
                    value[0] = 20
                    return 0
            """)

    def test_dict_subscript_ref_rejects_wrong_key_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: dict[int64, int64] = {1: 10}
                    item: ref[int64] = ref(values[1.5])
                    return item()
            """)

    def test_for_loop_can_iterate_dict_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                total = 0
                for value in values.values():
                    total = total + value
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_for_values"), 60)
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")

    def test_saved_dict_values_view_can_be_iterated(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                view = values.values()
                total = 0
                for value in view:
                    total = total + value
                return total
        """)

        main = function(module, "main")
        view_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "view")
        self.assertEqual(repr(view_decl.resolved_type), "Unresolved(dict.values)")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_saved_values_view"), 60)
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")

    def test_saved_dict_values_view_owns_returned_temporary_source(self):
        module, ir = compile_source("""
            def make_values() -> dict[int64, int64]:
                return {1: 10, 2: 20, 3: 30}

            def main() -> int64:
                view = make_values().values()
                total = 0
                for value in view:
                    total = total + value
                return total
        """)

        self.assertIn("dict_view_free", ir)
        self.assert_ir_calls(ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_view_owns_returned_temporary"), 60)

    def test_saved_dict_values_view_frees_destructible_returned_temporary_source(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            def make_values() -> dict[int64, Box]:
                return {1: Box(5), 2: Box(6)}

            def exercise() -> int64:
                total = 0
                if True:
                    view = make_values().values()
                    for value in view:
                        total = total + value.value
                return total

            def main() -> int64:
                total = exercise()
                return destroyed * 100 + total
        """)

        exercise_ir = self.function_ir_from(ir, "exercise")
        self.assertIn("dict_view_free", exercise_ir)
        self.assertRegex(exercise_ir, r'(?:call|invoke) void @"?Box____del__"?')
        self.assert_ir_calls(exercise_ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_view_class_temp_cleanup"), 2211)

    def test_saved_dict_values_view_frees_destructible_returned_temporary_keys(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Key:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __hash__(self) -> int64:
                    return self.value

                def __eq__(self, other: cref[Key]) -> bool:
                    return self.value == other.value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            def make_values() -> dict[Key, int64]:
                return {Key(5): 10, Key(6): 20}

            def exercise() -> int64:
                total = 0
                if True:
                    view = make_values().values()
                    for value in view:
                        total = total + value
                return total

            def main() -> int64:
                total = exercise()
                return destroyed * 100 + total
        """)

        exercise_ir = self.function_ir_from(ir, "exercise")
        self.assertIn("dict_view_free", exercise_ir)
        self.assertIn("__cy_dtor_Key", ir)
        self.assert_ir_calls(exercise_ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_view_class_key_temp_cleanup"), 2230)

    def test_len_direct_dict_values_view(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                return len(values.values())
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_view_len"), 3)
        self.assert_ir_calls(ir, "cy_dict_len", "i64")

    def test_dict_values_and_items_loop_targets_are_typed_in_hir(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, float64] = {1: 1.5}
                for value in values.values():
                    pass
                for item in values.items():
                    pass
                return 0
        """)

        main = function(module, "main")
        value_loop = next(stmt for stmt in main.body if getattr(stmt, "targets", None) == ["value"])
        item_loop = next(stmt for stmt in main.body if getattr(stmt, "targets", None) == ["item"])
        self.assertEqual(repr(value_loop.target_declarations[0].resolved_type), "float64")
        self.assertEqual(
            repr(item_loop.target_declarations[0].resolved_type),
            "tuple[int64, float64]",
        )

    def test_for_loop_can_iterate_dict_items(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                total = 0
                for item in values.items():
                    total = total + item[0] + item[1]
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_for_items"), 66)
        self.assert_ir_calls(ir, "cy_dict_key_ref", "ptr")
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")

    def test_for_loop_can_unpack_dict_items_targets(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                total = 0
                for key, value in values.items():
                    total = total + key + value
                return total
        """)

        main = function(module, "main")
        item_loop = next(stmt for stmt in main.body if getattr(stmt, "targets", None) == ["key", "value"])
        self.assertEqual(repr(item_loop.target_declarations[0].resolved_type), "int64")
        self.assertEqual(repr(item_loop.target_declarations[1].resolved_type), "int64")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_for_items_unpack_targets"), 66)

    def test_for_loop_can_unpack_tuple_elements_from_list(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[tuple[int64, int64]] = [(1, 10), (2, 20), (3, 30)]
                total = 0
                for left, right in values:
                    total = total + left + right
                return total
        """)

        main = function(module, "main")
        loop = next(stmt for stmt in main.body if getattr(stmt, "targets", None) == ["left", "right"])
        self.assertEqual(repr(loop.target_declarations[0].resolved_type), "int64")
        self.assertEqual(repr(loop.target_declarations[1].resolved_type), "int64")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_tuple_loop_unpack_targets"), 66)

    def test_saved_list_iterator_can_unpack_tuple_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[tuple[int64, int64]] = [(1, 10), (2, 20), (3, 30)]
                it = iter(values)
                total = 0
                for left, right in it:
                    total = total + left + right
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_iterator_tuple_unpack_targets"), 66)

    def test_for_loop_can_unpack_tuple_elements_from_array(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[tuple[int64, int64], 3] = array[tuple[int64, int64], 3]([(1, 10), (2, 20), (3, 30)])
                total = 0
                for left, right in values:
                    total = total + left + right
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_tuple_loop_unpack_targets"), 66)

    def test_saved_array_iterator_can_unpack_tuple_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[tuple[int64, int64], 3] = array[tuple[int64, int64], 3]([(1, 10), (2, 20), (3, 30)])
                it = iter(values)
                total = 0
                for left, right in it:
                    total = total + left + right
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_iterator_tuple_unpack_targets"), 66)

    def test_for_loop_can_unpack_tuple_values_from_dict_values_view(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, tuple[int64, int64]] = {1: (1, 10), 2: (2, 20), 3: (3, 30)}
                total = 0
                for left, right in values.values():
                    total = total + left + right
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_tuple_unpack_targets"), 66)

    def test_saved_dict_values_iterator_can_unpack_tuple_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, tuple[int64, int64]] = {1: (1, 10), 2: (2, 20), 3: (3, 30)}
                it = iter(values.values())
                total = 0
                for left, right in it:
                    total = total + left + right
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_iterator_tuple_unpack_targets"), 66)

    def test_saved_dict_items_view_can_unpack_loop_targets(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                view = values.items()
                total = 0
                for key, value in view:
                    total = total + key + value
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_view_unpack_targets"), 66)

    def test_saved_dict_items_iterator_can_unpack_loop_targets(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                it = iter(values.items())
                total = 0
                for key, value in it:
                    total = total + key + value
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_iterator_unpack_targets"), 66)

    def test_saved_dict_items_view_can_be_enumerated(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                view = values.items()
                total = 0
                for i, item in enumerate(view):
                    total = total + i + item[0] + item[1]
                return total
        """)

        main = function(module, "main")
        view_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "view")
        self.assertEqual(repr(view_decl.resolved_type), "Unresolved(dict.items)")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_saved_items_view"), 69)
        self.assert_ir_calls(ir, "cy_dict_key_ref", "ptr")
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")

    def test_saved_dict_items_view_owns_returned_temporary_source(self):
        module, ir = compile_source("""
            def make_values() -> dict[int64, int64]:
                return {1: 10, 2: 20, 3: 30}

            def main() -> int64:
                view = make_values().items()
                total = 0
                for item in view:
                    total = total + item[0] + item[1]
                return total
        """)

        self.assertIn("dict_view_free", ir)
        self.assert_ir_calls(ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_view_owns_returned_temporary"), 66)

    def test_saved_dict_items_view_frees_destructible_returned_temporary_source(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            def make_values() -> dict[int64, Box]:
                return {1: Box(5), 2: Box(6)}

            def exercise() -> int64:
                total = 0
                if True:
                    view = make_values().items()
                    for key, value in view:
                        total = total + key + value.value
                return total

            def main() -> int64:
                total = exercise()
                return destroyed * 100 + total
        """)

        exercise_ir = self.function_ir_from(ir, "exercise")
        self.assertIn("dict_view_free", exercise_ir)
        self.assertRegex(exercise_ir, r'(?:call|invoke) void @"?Box____del__"?')
        self.assert_ir_calls(exercise_ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_view_class_temp_cleanup"), 2214)

    def test_iter_builtin_returns_saved_dict_values_iterator(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                it = iter(values.values())
                total = 0
                for value in it:
                    total = total + value
                return total
        """)

        main = function(module, "main")
        iter_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "it")
        self.assertEqual(repr(iter_decl.resolved_type), "Unresolved(dict.values.iterator)")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_iterator_saved"), 60)
        self.assertIn("for_dict_view_iter_cond", ir)
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")

    def test_saved_dict_values_iterator_owns_returned_temporary_source(self):
        module, ir = compile_source("""
            def make_values() -> dict[int64, int64]:
                return {1: 10, 2: 20, 3: 30}

            def main() -> int64:
                it = iter(make_values().values())
                total = 0
                for value in it:
                    total = total + value
                return total
        """)

        self.assertIn("iterator_free", ir)
        self.assert_ir_calls(ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_iterator_owns_returned_temporary"), 60)

    def test_saved_dict_values_iterator_frees_destructible_returned_temporary_source(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            def make_values() -> dict[int64, Box]:
                return {1: Box(5), 2: Box(6)}

            def exercise() -> int64:
                total = 0
                if True:
                    it = iter(make_values().values())
                    for value in it:
                        total = total + value.value
                return total

            def main() -> int64:
                total = exercise()
                return destroyed * 100 + total
        """)

        exercise_ir = self.function_ir_from(ir, "exercise")
        self.assertIn("iterator_free", exercise_ir)
        self.assertRegex(exercise_ir, r'(?:call|invoke) void @"?Box____del__"?')
        self.assert_ir_calls(exercise_ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_iterator_class_temp_cleanup"), 2211)

    def test_saved_dict_values_iterator_frees_destructible_returned_temporary_keys(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Key:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __hash__(self) -> int64:
                    return self.value

                def __eq__(self, other: cref[Key]) -> bool:
                    return self.value == other.value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            def make_values() -> dict[Key, int64]:
                return {Key(5): 10, Key(6): 20}

            def exercise() -> int64:
                total = 0
                if True:
                    it = iter(make_values().values())
                    for value in it:
                        total = total + value
                return total

            def main() -> int64:
                total = exercise()
                return destroyed * 100 + total
        """)

        exercise_ir = self.function_ir_from(ir, "exercise")
        self.assertIn("iterator_free", exercise_ir)
        self.assertIn("__cy_dtor_Key", ir)
        self.assert_ir_calls(exercise_ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_iterator_class_key_temp_cleanup"), 2230)

    def test_saved_dict_values_iterator_can_be_enumerated(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                it = iter(values.values())
                total = 0
                for i, value in enumerate(it):
                    total = total + i + value
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_iterator_enumerate"), 63)

    def test_saved_dict_values_iterator_resumes_after_break(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                it = iter(values.values())
                count = 0
                for value in it:
                    count = count + 1
                    break
                for value in it:
                    count = count + 1
                return count
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_iterator_resume_after_break"), 3)

    def test_iter_builtin_returns_saved_dict_items_iterator(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                it = iter(values.items())
                total = 0
                for item in it:
                    total = total + item[0] + item[1]
                return total
        """)

        main = function(module, "main")
        iter_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "it")
        self.assertEqual(repr(iter_decl.resolved_type), "Unresolved(dict.items.iterator)")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_iterator_saved"), 66)
        self.assertIn("for_dict_view_iter_cond", ir)
        self.assert_ir_calls(ir, "cy_dict_key_ref", "ptr")
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")

    def test_saved_dict_items_iterator_owns_returned_temporary_source(self):
        module, ir = compile_source("""
            def make_values() -> dict[int64, int64]:
                return {1: 10, 2: 20, 3: 30}

            def main() -> int64:
                it = iter(make_values().items())
                total = 0
                for item in it:
                    total = total + item[0] + item[1]
                return total
        """)

        self.assertIn("iterator_free", ir)
        self.assert_ir_calls(ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_iterator_owns_returned_temporary"), 66)

    def test_saved_dict_items_iterator_frees_destructible_returned_temporary_source(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            def make_values() -> dict[int64, Box]:
                return {1: Box(5), 2: Box(6)}

            def exercise() -> int64:
                total = 0
                if True:
                    it = iter(make_values().items())
                    for key, value in it:
                        total = total + key + value.value
                return total

            def main() -> int64:
                total = exercise()
                return destroyed * 100 + total
        """)

        exercise_ir = self.function_ir_from(ir, "exercise")
        self.assertIn("iterator_free", exercise_ir)
        self.assertRegex(exercise_ir, r'(?:call|invoke) void @"?Box____del__"?')
        self.assert_ir_calls(exercise_ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_iterator_class_temp_cleanup"), 2214)

    def test_saved_dict_items_iterator_can_be_enumerated(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                it = iter(values.items())
                total = 0
                for i, item in enumerate(it):
                    total = total + i + item[0] + item[1]
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_iterator_enumerate"), 69)

    def test_saved_dict_items_iterator_resumes_after_break(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                it = iter(values.items())
                count = 0
                for item in it:
                    count = count + 1
                    break
                for item in it:
                    count = count + 1
                return count
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_iterator_resume_after_break"), 3)

    def test_len_saved_dict_items_view(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                view = values.items()
                return len(view)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_saved_view_len"), 3)
        self.assert_ir_calls(ir, "cy_dict_len", "i64")

    def test_len_saved_dict_values_view_owns_returned_temporary_source(self):
        module, ir = compile_source("""
            def make_values() -> dict[int64, int64]:
                return {1: 10, 2: 20, 3: 30}

            def main() -> int64:
                view = make_values().values()
                return len(view)
        """)

        self.assertIn("dict_view_free", ir)
        self.assert_ir_calls(ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_view_len_owns_returned_temporary"), 3)

    def test_direct_dict_values_view_membership(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                if 20 in values.values():
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_membership"), 1)
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")

    def test_saved_dict_values_view_not_in_membership(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                view = values.values()
                if 40 not in view:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_saved_not_in"), 1)
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")

    def test_saved_dict_values_view_membership_owns_returned_temporary_source(self):
        module, ir = compile_source("""
            def make_values() -> dict[int64, int64]:
                return {1: 10, 2: 20, 3: 30}

            def main() -> int64:
                view = make_values().values()
                if 20 in view:
                    return 1
                return 0
        """)

        self.assertIn("dict_view_free", ir)
        self.assert_ir_calls(ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_view_membership_owns_returned_temporary"), 1)

    def test_direct_dict_items_view_membership(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                if (2, 20) in values.items():
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_membership"), 1)
        self.assert_ir_calls(ir, "cy_dict_key_ref", "ptr")
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")

    def test_saved_dict_items_view_not_in_membership(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                view = values.items()
                missing = (2, 30)
                if missing not in view:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_saved_not_in"), 1)
        self.assert_ir_calls(ir, "cy_dict_key_ref", "ptr")
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")


    def test_dict_items_membership_uses_nested_class_value_equality(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __eq__(self, other: cref[Box]) -> bool:
                    return self.value == other.value

            def main() -> int64:
                values: dict[int64, Box] = {1: Box(10), 2: Box(20)}
                if (2, Box(20)) in values.items():
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_nested_class_membership"), 1)

    def test_dict_items_view_membership_requires_tuple_pair(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: dict[int64, int64] = {1: 10}
                    return 1 in values.items()
            """)

    def test_for_loop_can_iterate_set_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: set[int64] = {1, 2, 3, 3}
                total = 0
                for item in values:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_for_values"), 6)
        self.assert_ir_calls(ir, "cy_set_elem_ref", "ptr")

    def test_for_loop_can_enumerate_dict_keys(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                total = 0
                for i, key in enumerate(values):
                    total = total + key + i
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_enumerate_keys"), 9)
        self.assert_ir_calls(ir, "cy_dict_key_ref", "ptr")

    def test_for_loop_can_enumerate_dict_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                total = 0
                for i, value in enumerate(values.values()):
                    total = total + value + i
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_enumerate_values"), 63)
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")

    def test_for_loop_can_enumerate_dict_items(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                total = 0
                for i, item in enumerate(values.items()):
                    total = total + i + item[0] + item[1]
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_enumerate_items"), 69)
        self.assert_ir_calls(ir, "cy_dict_key_ref", "ptr")
        self.assert_ir_calls(ir, "cy_dict_value_ref", "ptr")

    def test_for_loop_can_enumerate_set_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: set[int64] = {1, 2, 3, 3}
                total = 0
                for i, item in enumerate(values):
                    total = total + item + i
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_enumerate_values"), 9)
        self.assert_ir_calls(ir, "cy_set_elem_ref", "ptr")

    def test_iter_builtin_returns_saved_dict_key_iterator(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                it = iter(values)
                total = 0
                for key in it:
                    total = total + key
                return total
        """)

        main = function(module, "main")
        iter_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "it")
        self.assertEqual(repr(iter_decl.resolved_type), "Unresolved(dict.iterator)")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_iterator_saved"), 6)
        self.assertIn("for_dict_iter_cond", ir)
        self.assert_ir_calls(ir, "cy_dict_key_ref", "ptr")

    def test_saved_dict_key_iterator_owns_returned_temporary_source(self):
        module, ir = compile_source("""
            def make_values() -> dict[int64, int64]:
                return {1: 10, 2: 20, 3: 30}

            def main() -> int64:
                it = iter(make_values())
                total = 0
                for key in it:
                    total = total + key
                return total
        """)

        self.assertIn("iterator_free", ir)
        self.assert_ir_calls(ir, "cy_dict_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_iterator_owns_returned_temporary"), 6)

    def test_saved_dict_key_iterator_can_be_enumerated(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                it = iter(values)
                total = 0
                for i, key in enumerate(it):
                    total = total + i + key
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_iterator_enumerate"), 9)
        self.assertIn("for_dict_iter_cond", ir)

    def test_saved_dict_key_iterator_resumes_after_break(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                it = iter(values)
                count = 0
                for key in it:
                    count = count + 1
                    break
                for key in it:
                    count = count + 1
                return count
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_iterator_resume_after_break"), 3)

    def test_iter_builtin_returns_saved_set_iterator(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: set[int64] = {1, 2, 3, 3}
                it = iter(values)
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        main = function(module, "main")
        iter_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "it")
        self.assertEqual(repr(iter_decl.resolved_type), "Unresolved(set.iterator)")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_iterator_saved"), 6)
        self.assertIn("for_set_iter_cond", ir)
        self.assert_ir_calls(ir, "cy_set_elem_ref", "ptr")

    def test_saved_set_iterator_owns_returned_temporary_source(self):
        module, ir = compile_source("""
            def make_values() -> set[int64]:
                return {1, 2, 3, 3}

            def main() -> int64:
                it = iter(make_values())
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        self.assertIn("iterator_free", ir)
        self.assert_ir_calls(ir, "cy_set_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_iterator_owns_returned_temporary"), 6)

    def test_saved_set_iterator_frees_destructible_returned_temporary_source(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __hash__(self) -> int64:
                    return self.value

                def __eq__(self, other: cref[Box]) -> bool:
                    return self.value == other.value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            def make_values() -> set[Box]:
                return {Box(1), Box(2)}

            def exercise() -> int64:
                total = 0
                if True:
                    it = iter(make_values())
                    for item in it:
                        total = total + item.value
                return total

            def main() -> int64:
                total = exercise()
                return total * 10 + destroyed
        """)

        self.assertIn("__cy_dtor_Box", ir)
        self.assertIn("iterator_free", ir)
        self.assert_ir_calls(ir, "cy_set_free", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_iterator_frees_destructible_returned_temporary"), 36)

    def test_saved_set_iterator_can_be_enumerated(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: set[int64] = {1, 2, 3, 3}
                it = iter(values)
                total = 0
                for i, item in enumerate(it):
                    total = total + i + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_iterator_enumerate"), 9)
        self.assertIn("for_set_iter_cond", ir)

    def test_saved_set_iterator_resumes_after_break(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: set[int64] = {1, 2, 3, 3}
                it = iter(values)
                count = 0
                for item in it:
                    count = count + 1
                    break
                for item in it:
                    count = count + 1
                return count
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_iterator_resume_after_break"), 3)

    def test_dict_remove_updates_len_membership_iteration_and_reinsert(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                removed = values.remove(2)
                missing = values.remove(4)
                values[4] = 40
                total = len(values)
                if removed:
                    total = total + 10
                if missing:
                    total = total + 100
                if 2 not in values:
                    total = total + 20
                if 4 in values:
                    total = total + values[4]
                for key in values:
                    total = total + key
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_remove"), 81)
        self.assert_ir_calls(ir, "cy_dict_remove", "i64")

    def test_set_remove_updates_len_membership_iteration_and_reinsert(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: set[int64] = {1, 2, 3}
                removed = values.remove(2)
                missing = values.remove(4)
                values.add(4)
                total = len(values)
                if removed:
                    total = total + 10
                if missing:
                    total = total + 100
                if 2 not in values:
                    total = total + 20
                if 4 in values:
                    total = total + 40
                for item in values:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_remove"), 81)
        self.assert_ir_calls(ir, "cy_set_remove", "i64")

    def test_list_literal_append_index_and_len(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3]
                values.append(4)
                values[1] = 9
                return values[0] + values[1] + values[3] + len(values)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_basic"), 18)
        self.assert_ir_calls(ir, "cy_list_free", "void")

    def test_containers_are_released_at_scope_exit(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                if True:
                    values: list[int64] = [1, 2]
                    table: dict[int64, int64] = {1: 10}
                    seen: set[int64] = {1}
                    total = values[0] + table[1] + len(seen)
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "container_scope_cleanup"), 12)
        self.assert_ir_calls(ir, "cy_list_free", "void")
        self.assert_ir_calls(ir, "cy_dict_free", "void")
        self.assert_ir_calls(ir, "cy_set_free", "void")

    def test_list_of_class_values_destructs_elements_before_free(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    self.value = 99

            def main() -> int64:
                values: list[Box] = [Box(3), Box(4)]
                return values[0].value + values[1].value
        """)

        main_ir = self.function_ir_from(ir, "main")
        self.assertIn('list_cleanup_cond', main_ir)
        self.assert_ir_calls(main_ir, "cy_list_get_ref", "ptr")
        self.assert_ir_call_before(main_ir, "Box____del__", "cy_list_free", "void", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_class_cleanup"), 7)

    def test_dict_of_class_values_destructs_values_before_free(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    self.value = 99

            def main() -> int64:
                values: dict[int64, Box] = {1: Box(5), 2: Box(6)}
                return values[1].value + values[2].value
        """)

        main_ir = self.function_ir_from(ir, "main")
        self.assertIn('dict_cleanup_cond', main_ir)
        self.assert_ir_calls(main_ir, "cy_dict_value_ref", "ptr")
        self.assert_ir_call_before(main_ir, "Box____del__", "cy_dict_free", "void", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_class_value_cleanup"), 11)

    def test_list_membership_uses_class_value_equality(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __eq__(self, other: cref[Box]) -> bool:
                    return self.value == other.value

            def main() -> int64:
                values: list[Box] = [Box(1), Box(2)]
                if Box(2) in values:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_class_membership"), 1)

    def test_dict_values_membership_uses_class_value_equality(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __eq__(self, other: cref[Box]) -> bool:
                    return self.value == other.value

            def main() -> int64:
                values: dict[int64, Box] = {1: Box(10), 2: Box(20)}
                if Box(20) in values.values():
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_class_membership"), 1)

    def test_set_accepts_class_value_elements_with_hash_and_eq(self):
        module, ir = compile_source("""
            class Key:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __hash__(self) -> int64:
                    return self.value

                def __eq__(self, other: cref[Key]) -> bool:
                    return self.value == other.value

            def main() -> int64:
                values: set[Key] = {Key(1), Key(1), Key(2)}
                total = len(values)
                if Key(1) in values:
                    total = total + 10
                if values.contains(Key(2)):
                    total = total + 100
                return total
        """)

        self.assertIn("__cy_hash_Key", ir)
        self.assertIn("__cy_eq_Key", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "set_class_hash_eq"), 112)

    def test_dict_accepts_class_value_keys_with_hash_and_eq(self):
        module, ir = compile_source("""
            class Key:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __hash__(self) -> int64:
                    return self.value

                def __eq__(self, other: cref[Key]) -> bool:
                    return self.value == other.value

            def main() -> int64:
                values: dict[Key, int64] = {Key(1): 10, Key(1): 20, Key(2): 3}
                total = len(values)
                total = total + values[Key(1)]
                values[Key(2)] = 30
                if Key(2) in values:
                    total = total + values[Key(2)]
                return total
        """)

        self.assertIn("__cy_hash_Key", ir)
        self.assertIn("__cy_eq_Key", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_class_key_hash_eq"), 52)

    def test_set_rejects_class_value_elements_without_hash_semantics(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self, value: int64 = 0):
                        self.value = value

                def main() -> int64:
                    values: set[Box] = {Box(1)}
                    return len(values)
            """)

    def test_set_rejects_runtime_callable_elements(self):
        with self.assertRaisesRegex(ModuleLoadError, "set element callable type .* is not hashable"):
            compile_source("""
                def inc(x: int64) -> int64:
                    return x + 1

                def main() -> int64:
                    funcs: set[callable[[int64], int64]] = {inc}
                    return len(funcs)
            """)

    def test_dict_rejects_runtime_callable_keys(self):
        with self.assertRaisesRegex(ModuleLoadError, "dict key callable type .* is not hashable"):
            compile_source("""
                def inc(x: int64) -> int64:
                    return x + 1

                def main() -> int64:
                    funcs: dict[callable[[int64], int64], int64] = {inc: 1}
                    return len(funcs)
            """)

    def test_set_class_value_elements_with_destructor_are_destroyed_on_remove_and_free(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __hash__(self) -> int64:
                    return self.value

                def __eq__(self, other: cref[Box]) -> bool:
                    return self.value == other.value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            def exercise() -> int64:
                before_free = 0
                if True:
                    values: set[Box] = {Box(1), Box(1), Box(2)}
                    values.add(Box(2))
                    removed = values.remove(Box(1))
                    if removed:
                        before_free = destroyed * 10 + len(values)
                return before_free

            def main() -> int64:
                before_free = exercise()
                return before_free * 100 + destroyed
        """)

        self.assertIn("__cy_dtor_Box", ir)
        self.assert_ir_calls(ir, "cy_set_remove", "i64")
        linked = link_support_into_module(ir)
        # Final count includes scoped constructor temporaries as well as stored set elements.
        self.assertEqual(jit_execute(linked, "set_class_key_dtor"), 1110)

    def test_dict_class_value_keys_with_destructor_are_destroyed_on_remove_and_free(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Key:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __hash__(self) -> int64:
                    return self.value

                def __eq__(self, other: cref[Key]) -> bool:
                    return self.value == other.value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            def exercise() -> int64:
                before_free = 0
                if True:
                    values: dict[Key, int64] = {Key(1): 10, Key(1): 20, Key(2): 30}
                    removed = values.remove(Key(1))
                    if removed:
                        before_free = destroyed * 10 + len(values)
                return before_free

            def main() -> int64:
                before_free = exercise()
                return before_free * 100 + destroyed
        """)

        self.assertIn("__cy_dtor_Key", ir)
        self.assert_ir_calls(ir, "cy_dict_remove", "i64")
        linked = link_support_into_module(ir)
        # Final count includes scoped constructor temporaries as well as stored dict keys.
        self.assertEqual(jit_execute(linked, "dict_class_key_dtor"), 1108)

    def test_list_class_element_assignment_destructs_replaced_value(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    self.value = 99

            def main() -> int64:
                values: list[Box] = [Box(1), Box(2)]
                values[1] = Box(8)
                return values[0].value + values[1].value
        """)

        main_ir = self.function_ir_from(ir, "main")
        self.assert_ir_calls(main_ir, "Box____del__", "void")
        self.assertIn("list_elem", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_class_replace"), 9)

    def test_list_class_slice_assignment_destructs_replaced_values(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    self.value = 99

            def main() -> int64:
                values: list[Box] = [Box(1), Box(2), Box(3), Box(4)]
                repl: list[Box] = [Box(8)]
                values[1:3] = repl
                return len(values) + values[0].value + values[1].value + values[2].value
        """)

        main_ir = self.function_ir_from(ir, "main")
        self.assertIn("retired_reverse", main_ir)
        set_slice_index = self.ir_call_index(main_ir, "cy_list_set_slice", "void")
        after_set_slice = main_ir[set_slice_index:]
        self.assertIn("retired_reverse", after_set_slice)
        self.assert_ir_calls(after_set_slice, "Box____del__", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_class_slice_replace"), 16)

    def test_list_class_extended_and_reverse_slice_assignment_destructs_replaced_values(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    self.value = 99

            def extended() -> int64:
                values: list[Box] = [Box(1), Box(2), Box(3), Box(4)]
                repl: list[Box] = [Box(7), Box(9)]
                values[0:4:2] = repl
                return values[0].value + values[1].value + values[2].value + values[3].value

            def reverse() -> int64:
                values: list[Box] = [Box(1), Box(2), Box(3), Box(4)]
                repl: list[Box] = [Box(8), Box(9)]
                values[3:1:-1] = repl
                return values[0].value + values[1].value + values[2].value + values[3].value

            def main() -> int64:
                return extended() + reverse()
        """)

        extended_ir = self.function_ir_from(ir, "extended")
        reverse_ir = self.function_ir_from(ir, "reverse")
        for fn_ir in (extended_ir, reverse_ir):
            self.assertIn("retired_reverse", fn_ir)
            set_slice_index = self.ir_call_index(fn_ir, "cy_list_set_slice", "void")
            after_set_slice = fn_ir[set_slice_index:]
            self.assertIn("retired_reverse", after_set_slice)
            self.assert_ir_calls(after_set_slice, "Box____del__", "void")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_class_ext_reverse_slice_replace"), 42)

    def test_dict_class_value_assignment_and_remove_destruct_replaced_values(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    self.value = 99

            def main() -> int64:
                values: dict[int64, Box] = {1: Box(1), 2: Box(2)}
                values[1] = Box(9)
                removed = values.remove(2)
                if removed:
                    return values[1].value + len(values)
                return 0
        """)

        main_ir = self.function_ir_from(ir, "main")
        self.assert_ir_calls(main_ir, "Box____del__", "void")
        self.assertIn("dict_value", main_ir)
        self.assertIn('dict_remove_dtor', main_ir)
        self.assert_ir_calls(main_ir, "cy_dict_remove", "i64")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_class_replace_remove"), 10)

    def test_empty_list_uses_declared_element_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int8] = []
                values.append(7)
                return values[0]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "empty_list_declared_type"), 7)
        self.assert_ir_calls(ir, "cy_list_create", "ptr")

    def test_list_slice_returns_new_list(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3, 4, 5]
                part: list[int64] = values[1:5:2]
                part[0] = 9
                return part[0] + part[1] + len(part) + values[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_slice"), 17)
        self.assert_ir_calls(ir, "cy_list_slice", "ptr")

    def test_list_slice_supports_omitted_bounds_and_negative_step(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3, 4]
                rev: list[int64] = values[::-1]
                return rev[0] + rev[3] + len(rev)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_slice_reverse"), 9)

    def test_list_slice_assignment_replaces_range(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3, 4]
                values[1:3] = [8, 9, 10]
                return values[0] + values[1] + values[2] + values[3] + values[4] + len(values)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_slice_set"), 37)
        self.assert_ir_calls(ir, "cy_list_set_slice", "void")

    def test_saved_slice_value_can_read_list_slice(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3, 4, 5]
                sl = slice(1, 5, 2)
                part: list[int64] = values[sl]
                return part[0] + part[1] + len(part)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "saved_slice_list_read"), 8)
        self.assert_ir_calls(ir, "cy_list_slice", "ptr")

    def test_saved_slice_value_can_assign_list_slice(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3, 4]
                sl = slice(None, 2)
                values[sl] = [8, 9, 10]
                return values[0] + values[1] + values[2] + values[3] + values[4] + len(values)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "saved_slice_list_assign"), 39)
        self.assert_ir_calls(ir, "cy_list_set_slice", "void")

    def test_list_slice_assignment_can_insert_and_delete(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3]
                values[1:1] = [7, 8]
                values[3:4] = []
                return values[0] + values[1] + values[2] + values[3] + len(values)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_slice_insert_delete"), 23)

    def test_list_extended_slice_assignment_replaces_selected_slots(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3, 4, 5]
                values[0:5:2] = [9, 8, 7]
                return values[0] + values[1] + values[2] + values[3] + values[4] + len(values)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_ext_slice_set"), 35)

    def test_list_reverse_extended_slice_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3, 4]
                values[::-1] = [5, 6, 7, 8]
                return values[0] + values[1] + values[2] + values[3] + len(values)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_reverse_slice_set"), 30)

    def test_list_extended_slice_assignment_copies_rhs_before_writing(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3, 4]
                values[::2] = values[1::2]
                return values[0] + values[1] + values[2] + values[3]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_slice_self_assign"), 12)

    def test_list_extended_slice_assignment_lowers_length_check_to_runtime(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3]
                values[0:3:2] = [9]
                return 0
        """)

        self.assert_ir_calls(ir, "cy_list_set_slice", "void")
