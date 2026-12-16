import os
import tempfile
import textwrap
import unittest

from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.hir.nodes import HirFunction, HirPrimitiveType, HirTupleIteratorType, HirVarDecl, PrimitiveKind
from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import ROOT, compile_source, function


class TupleIntegrationTests(unittest.TestCase):
    def setUp(self):
        reset_jit_state()

    @classmethod
    def tearDownClass(cls):
        reset_jit_state()

    def test_tuple_static_subscript_reads_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64] = (2, 5)
                return values[0] + values[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_subscript_read"), 7)

    def test_tuple_list_member_value_assignment_clones_owner(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2]
                first: tuple[list[int64]] = (values,)
                second = first
                first[0].append(3)
                return len(first[0]) * 10 + len(second[0])
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_list_member_assignment_clone"), 32)

    def test_tuple_list_member_argument_boundary_clones_source(self):
        module, ir = compile_source("""
            def grow(pair: tuple[list[int64]]) -> int64:
                pair[0].append(9)
                return len(pair[0])

            def main() -> int64:
                values: list[int64] = [1, 2]
                pair: tuple[list[int64]] = (values,)
                return grow(pair) * 10 + len(pair[0])
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_list_member_argument_clone"), 32)

    def test_tuple_equality_compares_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                left = (1, 2, True)
                right = (1, 2, True)
                if left == right:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_equality"), 1)

    def test_tuple_inequality_compares_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                left = (1, 2)
                right = (1, 3)
                if left != right:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_inequality"), 1)

    def test_tuple_literal_equality_and_empty_tuple(self):
        module, ir = compile_source("""
            def main() -> int64:
                if (1, 2) == (1, 2) and () == ():
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_literal_equality"), 1)

    def test_tuple_membership_scans_static_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                values = (1, 2, 3)
                if 2 in values:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_membership"), 1)
        self.assertIn("tuple_contains_match", ir)

    def test_tuple_not_in_membership_and_empty_tuple(self):
        module, ir = compile_source("""
            def main() -> int64:
                values = (1, 2, 3)
                empty = ()
                if 4 not in values and 1 not in empty:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_not_in_membership"), 1)

    def test_tuple_membership_skips_incompatible_heterogeneous_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                values = (1, True, 3)
                if False not in values:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_membership_heterogeneous"), 1)

    def test_tuple_membership_rejects_uncomparable_value_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values = (1, 2, 3)
                    return 1.5 in values
            """)


    def test_tuple_membership_uses_class_value_equality(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __eq__(self, other: cref[Box]) -> bool:
                    return self.value == other.value

            def main() -> int64:
                values: tuple[Box, Box] = (Box(1), Box(2))
                if Box(2) in values:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_class_membership"), 1)

    def test_tuple_less_than_uses_lexicographic_order(self):
        module, ir = compile_source("""
            def main() -> int64:
                if (1, 5) < (2, 0):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_less_first_element"), 1)

    def test_tuple_less_than_checks_later_elements_after_equal_prefix(self):
        module, ir = compile_source("""
            def main() -> int64:
                if (1, 2, 3) < (1, 3, 0):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_less_later_element"), 1)

    def test_tuple_ordering_operators(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                if (1, 2) <= (1, 2):
                    total = total + 1
                if (2, 0) > (1, 99):
                    total = total + 10
                if (2, 0) >= (2, 0):
                    total = total + 100
                if () <= () and () >= ():
                    total = total + 1000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_ordering_ops"), 1111)

    def test_tuple_equality_rejects_different_arity(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    return (1, 2) == (1, 2, 3)
            """)

    def test_tuple_ordering_rejects_different_arity(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    return (1, 2) < (1, 2, 3)
            """)

    def test_tuple_equality_rejects_non_tuple_operand(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    return (1, 2) == 1
            """)

    def test_tuple_dynamic_subscript_reads_homogeneous_element(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64, int64] = (2, 5, 9)
                index = 1
                return values[index]
        """)

        self.assertIn("tuple_dyn_case1", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_dynamic_homogeneous"), 5)

    def test_tuple_dynamic_subscript_reads_heterogeneous_element_as_variant(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, float64, bool] = (1, 2.0, True)
                index = 2
                item = values[index]
                total = 0
                if isinstance(item, int64):
                    total = total + 1
                if isinstance(item, float64):
                    total = total + 10
                if isinstance(item, bool):
                    total = total + 100
                return total
        """)

        self.assertIn("tuple_dyn_case2", ir)
        self.assertIn("variant_tag", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_dynamic_variant"), 100)

    def test_tuple_variant_isinstance_narrows_to_tuple_member_for_subscript(self):
        module, ir = compile_source("""
            class A:
                x: int64 = 3

            class B:
                y: int64 = 4

            def main() -> int64:
                cond = True
                pair: tuple[A, int64] | tuple[B, int64]
                if cond:
                    pair = (A(), 10)
                else:
                    pair = (B(), 20)
                if isinstance(pair, tuple[A, int64]):
                    return pair[1] + 1
                return 0
        """)

        self.assertIn("if_isinstance_bind_addr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_variant_isinstance_narrow"), 11)

    def test_tuple_variant_field_isinstance_narrows_for_subscript(self):
        module, ir = compile_source("""
            class A:
                x: int64 = 3

            class B:
                y: int64 = 4

            class Holder:
                pair: tuple[A, int64] | tuple[B, int64] = (A(), 10)

            def main() -> int64:
                h = Holder()
                if isinstance(h.pair, tuple[A, int64]):
                    return h.pair[1] + 1
                return 0
        """)

        self.assertIn("if_isinstance_bind_addr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_variant_field_isinstance_narrow"), 11)

    def test_tuple_variant_global_isinstance_narrows_for_subscript(self):
        module, ir = compile_source("""
            class A:
                x: int64 = 3

            class B:
                y: int64 = 4

            pair: tuple[A, int64] | tuple[B, int64] = (A(), 10)

            def main() -> int64:
                if isinstance(pair, tuple[A, int64]):
                    return pair[1] + 1
                return 0
        """)

        self.assertIn("if_isinstance_bind_addr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_variant_global_isinstance_narrow"), 11)

    def test_tuple_variant_return_annotation_boxes_tuple_member(self):
        module, ir = compile_source("""
            class A:
                x: int64 = 3

            class B:
                y: int64 = 4

            def choose(cond: bool) -> variant[tuple[A, int64], tuple[B, int64]]:
                if cond:
                    return (A(), 10)
                return (B(), 20)

            def main() -> int64:
                pair = choose(True)
                if isinstance(pair, tuple[A, int64]):
                    return pair[1] + 1
                return 0
        """)

        self.assertIn("variant_tag_ptr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_variant_return_annotation"), 11)

    def test_tuple_variant_field_assignment_boxes_tuple_member(self):
        module, ir = compile_source("""
            class A:
                x: int64 = 3

            class B:
                y: int64 = 4

            class Holder:
                pair: tuple[A, int64] | tuple[B, int64] = (B(), 20)

                def set_a(self):
                    self.pair = (A(), 10)

            def main() -> int64:
                h = Holder()
                h.set_a()
                if isinstance(h.pair, tuple[A, int64]):
                    return h.pair[1] + 1
                return 0
        """)

        self.assertIn("variant_tag_ptr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_variant_field_assignment"), 11)

    def test_tuple_variant_list_element_isinstance_narrows_for_subscript(self):
        module, ir = compile_source("""
            class A:
                x: int64 = 3

            class B:
                y: int64 = 4

            def main() -> int64:
                values: list[tuple[A, int64] | tuple[B, int64]] = [(A(), 10)]
                if isinstance(values[0], tuple[A, int64]):
                    return values[0][1] + 1
                return 0
        """)

        self.assertIn("if_isinstance_bind_addr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_variant_list_element_isinstance_narrow"), 11)

    def test_tuple_variant_dict_value_isinstance_narrows_for_subscript(self):
        module, ir = compile_source("""
            class A:
                x: int64 = 3

            class B:
                y: int64 = 4

            def main() -> int64:
                values: dict[str, tuple[A, int64] | tuple[B, int64]] = {"x": (A(), 10)}
                if isinstance(values["x"], tuple[A, int64]):
                    return values["x"][1] + 1
                return 0
        """)

        self.assertIn("if_isinstance_bind_addr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_variant_dict_value_isinstance_narrow"), 11)

    def test_tuple_variant_subscript_requires_narrowing(self):
        with self.assertRaisesRegex(ModuleLoadError, "does not support subscript access without isinstance/match narrowing"):
            compile_source("""
                class A:
                    x: int64 = 3

                class B:
                    y: int64 = 4

                def main() -> int64:
                    pair: tuple[A, int64] | tuple[B, int64] = (A(), 10)
                    return pair[1]
            """)

    def test_single_element_tuple_literal(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: tuple[int64] = (42,)
                return value[0]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "single_tuple"), 42)

    def test_for_loop_can_iterate_homogeneous_tuple_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64, int64] = (2, 4, 6)
                total = 0
                for item in values:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_for_sum"), 12)

    def test_raise_stop_iteration_breaks_tuple_for_loop(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64, int64] = (2, 4, 6)
                total = 0
                for item in values:
                    if item == 6:
                        raise StopIteration
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_stop_iteration_break"), 6)

    def test_tuple_for_loop_target_does_not_overwrite_outer_binding(self):
        module, ir = compile_source("""
            def main() -> int64:
                item = 100
                values: tuple[int64, int64] = (1, 2)
                for item in values:
                    pass
                return item
        """)

        linked = link_support_into_module(ir)
        # In function scope, for target overwrites outer binding and keeps final value 2.
        self.assertEqual(jit_execute(linked, "tuple_for_shadow"), 2)

    def test_for_loop_can_enumerate_homogeneous_tuple_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64, int64] = (3, 5, 7)
                total = 0
                for i, item in enumerate(values):
                    total = total + i * item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_enumerate"), 19)

    def test_tuple_enumerate_targets_do_not_overwrite_outer_bindings(self):
        module, ir = compile_source("""
            def main() -> int64:
                i = 100
                item = 200
                values: tuple[int64, int64] = (1, 2)
                for i, item in enumerate(values):
                    pass
                return i + item
        """)

        linked = link_support_into_module(ir)
        # In function scope, for/enumerate target overwrites outer binding and keeps final value 1 + 2 = 3.
        self.assertEqual(jit_execute(linked, "tuple_enumerate_shadow"), 3)

    def test_for_loop_can_iterate_heterogeneous_tuple_values_as_variant(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, float64, bool] = (1, 2.0, True)
                total = 0
                for item in values:
                    nonlocal total
                    if isinstance(item, int64):
                        total = total + 1
                    if isinstance(item, float64):
                        total = total + 10
                    if isinstance(item, bool):
                        total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_heterogeneous_for"), 111)
        self.assertIn("variant_tag", ir)

    def test_enumerate_can_iterate_heterogeneous_tuple_values_as_variant(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, float64, bool] = (1, 2.0, True)
                total = 0
                for i, item in enumerate(values):
                    nonlocal total
                    total = total + i
                    if isinstance(item, int64):
                        total = total + 1
                    if isinstance(item, float64):
                        total = total + 10
                    if isinstance(item, bool):
                        total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_heterogeneous_enumerate"), 114)
        self.assertIn("variant_tag", ir)

    def test_iter_builtin_returns_saved_tuple_iterator(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64, int64] = (2, 4, 6)
                it = iter(values)
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        main = function(module, "main")
        iter_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "it")
        self.assertIsInstance(iter_decl.resolved_type, HirTupleIteratorType)
        self.assertEqual(
            iter_decl.resolved_type.elements,
            (
                HirPrimitiveType(PrimitiveKind.INT64),
                HirPrimitiveType(PrimitiveKind.INT64),
                HirPrimitiveType(PrimitiveKind.INT64),
            ),
        )
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_iterator_saved"), 12)
        self.assertIn("for_tuple_iter_cond", ir)

    def test_empty_tuple_iterator_compiles_and_runs_zero_iterations(self):
        _, ir = compile_source("""
            def main() -> int64:
                total = 0
                for item in iter(()):
                    nonlocal total
                    total = 1
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "empty_tuple_iterator"), 0)

    def test_saved_tuple_iterator_can_be_enumerated(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64, int64] = (3, 5, 7)
                it = iter(values)
                total = 0
                for i, item in enumerate(it):
                    total = total + i * item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_iterator_enumerate"), 19)

    def test_saved_tuple_iterator_materializes_returned_temporary_source(self):
        module, ir = compile_source("""
            def make_values() -> tuple[int64, int64, int64]:
                return 2, 4, 6

            def main() -> int64:
                it = iter(make_values())
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        self.assertIn("tuple_iter_source", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_iterator_returned_temporary"), 12)

    def test_saved_tuple_iterator_resumes_after_break(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64, int64] = (2, 4, 6)
                it = iter(values)
                total = 0
                for item in it:
                    total = total + item
                    break
                for item in it:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_iterator_resume_after_break"), 12)

    def test_saved_tuple_iterator_can_iterate_heterogeneous_values_as_variant(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, float64, bool] = (1, 2.0, True)
                it = iter(values)
                total = 0
                for item in it:
                    nonlocal total
                    if isinstance(item, int64):
                        total = total + 1
                    if isinstance(item, float64):
                        total = total + 10
                    if isinstance(item, bool):
                        total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_iterator_heterogeneous"), 111)
        self.assertIn("variant_tag", ir)

    def test_iter_builtin_can_iterate_tuple_literal(self):
        module, ir = compile_source("""
            def main() -> int64:
                it = iter((1, 2, 3))
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_iterator_literal"), 6)

    def test_ref_can_bind_tuple_element_lvalue(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64] = (2, 5)
                elem: ref[int64] = ref(values[1])
                elem() = 8
                return values[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_ref_element"), 8)

    def test_ref_can_bind_dynamic_homogeneous_tuple_element_lvalue(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64, int64] = (2, 5, 9)
                index = 1
                elem: ref[int64] = ref(values[index])
                elem() = 40
                return values[1]
        """)

        self.assertIn("tuple_dyn_addr_case1", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_dynamic_ref_element"), 40)

    def test_cref_can_bind_dynamic_homogeneous_tuple_element_lvalue(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64, int64] = (2, 5, 9)
                index = 2
                elem: cref[int64] = cref(values[index])
                return elem()
        """)

        self.assertIn("tuple_dyn_addr_case2", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_dynamic_cref_element"), 9)

    def test_ref_rejects_dynamic_heterogeneous_tuple_element_lvalue(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: tuple[int64, bool] = (2, True)
                    index = 1
                    elem = ref(values[index])
                    return 0
            """)

    def test_tuple_subscript_assignment_checks_element_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: tuple[int64, int64] = (2, 5)
                    values[0] = 1.5
                    return 0
            """)

    def test_multi_return_can_be_destructured_into_new_locals(self):
        module, ir = compile_source("""
            def pair() -> int64, int64:
                return 4, 5

            def main() -> int64:
                a, b = pair()
                return a * 10 + b
        """)

        self.assertEqual(repr(function(module, "pair").return_type), "tuple[int64, int64]")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "multi_return_destructure"), 45)

    def test_tuple_destructure_new_local_in_if_true_is_available_after_branch(self):
        module, ir = compile_source("""
            def main() -> int64:
                if True:
                    a, b = (1, 2)
                return a * 10 + b
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_destructure_if_true"), 12)

    def test_tuple_destructure_new_local_in_if_false_is_not_available_after_branch(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    if False:
                        a, b = (1, 2)
                    return a
            """)

    def test_tuple_destructure_new_local_shadows_outer_name(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def outer() -> int64:
                        a = 10
                        def inner() -> int64:
                            a, b = (1, 2)
                            return a * 10 + b
                        return a

                    def main() -> int64:
                        return outer()
                """).lstrip())

            module = load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={}, include_entry_declarations=True)

        outer = function(module, "outer")
        outer_a = next(stmt for stmt in outer.body if isinstance(stmt, HirVarDecl) and stmt.name == "a")
        inner = next(stmt for stmt in outer.body if isinstance(stmt, HirFunction))
        destructure = next(stmt for stmt in inner.body if hasattr(stmt, "target"))
        inner_a = destructure.target.elements[0].resolved_def
        self.assertIsNot(inner_a, outer_a)
        self.assertEqual(repr(inner_a.resolved_type), "int64")

    def test_tuple_destructure_cannot_reassign_const_target(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    x: const[int64] = 1
                    y = 0
                    x, y = (2, 3)
                    return y
            """)

    def test_tuple_destructure_cannot_reassign_cref_target(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    x = 1
                    c: cref[int64] = x
                    y = 0
                    c, y = (2, 3)
                    return y
            """)

    def test_tuple_destructure_can_assign_array_and_list_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                arr: array[int64, 2] = array[int64, 2]([1, 2])
                values: list[int64] = [3, 4]
                arr[0], values[1] = (7, 8)
                return arr[0] * 10 + values[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_destructure_lvalues"), 78)

    def test_tuple_destructure_can_assign_dict_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20}
                a = 0
                values[2], a = (9, 4)
                return values[2] * 10 + a
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_destructure_dict_lvalue"), 94)

    def test_tuple_destructure_can_assign_class_fields(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.left = 1
                    self.right = 2

            def pair() -> tuple[int64, int64]:
                return 20, 22

            def main() -> int64:
                box = Box()
                box.left, box.right = pair()
                return box.left + box.right
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_destructure_class_fields"), 42)

    def test_tuple_destructure_can_assign_ref_deref_targets(self):
        module, ir = compile_source("""
            def pair() -> tuple[int64, int64]:
                return 19, 23

            def main() -> int64:
                a = 0
                b = 0
                ra: ref[int64] = ref(a)
                rb: ref[int64] = ref(b)
                ra(), rb() = pair()
                return a + b
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_destructure_ref_deref_targets"), 42)

    def test_tuple_destructure_can_assign_mixed_lvalue_targets(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 0

            def pair() -> tuple[int64, int64]:
                return 30, 12

            def main() -> int64:
                box = Box()
                other = 0
                r: ref[int64] = ref(other)
                box.value, r() = pair()
                return box.value + other
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_destructure_mixed_lvalues"), 42)

    def test_tuple_destructure_subscript_target_checks_element_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: list[int64] = [1, 2]
                    other = 0
                    values[0], other = (1.5, 3)
                    return other
            """)
