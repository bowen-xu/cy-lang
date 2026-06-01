import os
import tempfile
import textwrap
import unittest

from cyc.compiler import compile_file
from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.hir.nodes import HirCall, HirFunction, HirReturn, HirVariantConsExpr, HirVariantType, HirVarDecl, HirVrefType
from cyc.support import ensure_support_ir, jit_execute, link_support_into_module


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REF_MODEL = os.path.join(ROOT, "examples", "ref_model.cy")


def compile_source(source: str):
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "case.cy")
        with open(path, "w") as f:
            f.write(textwrap.dedent(source).lstrip())
        module = load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={}, include_entry_declarations=True)
        ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
        return module, ir


def function(module, name):
    for decl in module.declarations:
        if isinstance(decl, HirFunction) and (decl.source_name or decl.name) == name and decl.name == name:
            return decl
    raise AssertionError(f"missing function {name}")


class RefModelIntegrationTests(unittest.TestCase):
    def test_ref_model_demo_compiles_to_ir(self):
        ir = compile_file(REF_MODEL, search_paths=[os.path.dirname(REF_MODEL), ROOT], compiled={})
        self.assertIn('define i64 @"main"', ir)
        self.assertIn('call void @"bump"', ir)
        self.assertIn('call i64 @"dyn_speak"', ir)

    def test_ref_model_demo_runs_with_vref_support(self):
        ir = compile_file(REF_MODEL, search_paths=[os.path.dirname(REF_MODEL), ROOT], compiled={})
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, REF_MODEL), 53)

    def test_static_isinstance_accepts_subclass_as_base(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class Child(Base):
                def __init__(self):
                    pass

            def main() -> int64:
                value = Child()
                if isinstance(value, Base):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "isinstance_child_base"), 1)

    def test_static_isinstance_rejects_base_as_subclass(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class Child(Base):
                def __init__(self):
                    pass

            def main() -> int64:
                value = Base()
                if isinstance(value, Child):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "isinstance_base_child"), 0)

    def test_static_type_expr_uses_stable_type_ids(self):
        module, ir = compile_source("""
            def main() -> int64:
                a = 1
                b = 2
                c = 1.5
                same = type(a) == type(b)
                different = type(a) != type(c)
                if same and different:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_type_expr"), 1)

    def test_variant_constructor_is_checked_in_hir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def main() -> int64:
                        value: variant[int64, float64] = variant[int64, float64](1)
                        return 0
                """).lstrip())
            module = load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={}, include_entry_declarations=True)

        main = function(module, "main")
        decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "value")
        self.assertIsInstance(decl.type_annotation, HirVariantType)
        self.assertIsInstance(decl.initializer, HirVariantConsExpr)
        self.assertEqual(decl.initializer.selected_index, 0)

    def test_union_type_context_accepts_member_value_in_hir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def main() -> int64:
                        value: int64 | float64 = 42
                        return 0
                """).lstrip())
            module = load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={}, include_entry_declarations=True)

        main = function(module, "main")
        decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "value")
        self.assertEqual(repr(decl.type_annotation), "int64 | float64")
        self.assertIsInstance(decl.initializer, HirVariantConsExpr)
        self.assertEqual(decl.initializer.selected_index, 0)

    def test_union_type_context_runtime_constructs_variant(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64 | float64 = 42
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                if type(value) == type(1):
                    total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_union_runtime"), 101)
        self.assertIn("variant_data_ptr", ir)
        self.assertIn("variant_tag", ir)

    def test_variant_assignment_and_return_auto_box_in_hir(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def pick() -> variant[int64, float64]:
                        return 1

                    def main() -> int64:
                        value: variant[int64, float64] = variant[int64, float64](1)
                        value = 2
                        return 0
                """).lstrip())
            module = load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={}, include_entry_declarations=True)

        pick = function(module, "pick")
        ret = next(stmt for stmt in pick.body if isinstance(stmt, HirReturn))
        self.assertIsInstance(ret.value, HirVariantConsExpr)

        main = function(module, "main")
        redefinition = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and getattr(stmt, "_is_redefinition", False))
        self.assertIsInstance(redefinition.initializer, HirVariantConsExpr)

    def test_variant_constructor_rejects_non_member_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: variant[int64, float64] = variant[int64, float64]("x")
                    return 0
            """)

    def test_variant_constructor_runs_for_primitive_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: variant[int64, float64] = variant[int64, float64](1)
                if isinstance(value, int64):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_constructor_runtime"), 1)

    def test_variant_constructor_uses_selected_member_tag(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: variant[int64, float64] = variant[int64, float64](1.5)
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                if type(value) == type(1.0):
                    total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_float_tag"), 110)

    def test_variant_return_and_reassignment_run(self):
        module, ir = compile_source("""
            def pick() -> variant[int64, float64]:
                return 1

            def main() -> int64:
                value: variant[int64, float64] = pick()
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                value = 2.5
                if isinstance(value, float64):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_return_assign"), 11)

    def test_optional_none_variant_runs(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: optional[int64] = None
                total = 0
                if isinstance(value, NoneType):
                    total = total + 1
                if isinstance(value, int64):
                    total = total + 10
                if type(value) == type(None):
                    total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "optional_none_runtime"), 101)

    def test_explicit_variant_none_constructor_runs(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: variant[int64, None] = variant[int64, None](None)
                if isinstance(value, NoneType):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_none_runtime"), 1)

    def test_variant_function_argument_auto_boxes_positional_values(self):
        module, ir = compile_source("""
            def score(value: int64 | None) -> int64:
                if isinstance(value, NoneType):
                    return 40
                if isinstance(value, int64):
                    return 2
                return 0

            def main() -> int64:
                return score(7) + score(None)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_arg_autobox"), 42)

    def test_variant_function_argument_auto_boxes_keyword_values(self):
        module, ir = compile_source("""
            def score(value: optional[int64] = None) -> int64:
                if isinstance(value, NoneType):
                    return 5
                if isinstance(value, int64):
                    return 8
                return 0

            def main() -> int64:
                return score(value=1) + score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_kwarg_autobox"), 13)

    def test_static_hasattr_sees_class_fields_and_methods_through_inheritance(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 1

                def ping(self) -> int64:
                    return 1

            class Child(Base):
                def __init__(self):
                    self.child_value = 2

            def main() -> int64:
                value = Child()
                total = 0
                if hasattr(value, "base_value"):
                    total = total + 1
                if hasattr(value, "ping"):
                    total = total + 2
                if hasattr(value, "missing"):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hasattr_inherited_members"), 3)

    def test_static_hasattr_uses_ref_and_vref_annotation_type(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 1

                def ping(self) -> int64:
                    return 1

            class Child(Base):
                def __init__(self):
                    self.child_value = 2

            def main() -> int64:
                value = Child()
                r: ref[Child] = ref(value)
                v: vref[Base] = vref[Base](value)
                total = 0
                if hasattr(r, "child_value"):
                    total = total + 1
                if hasattr(v, "ping"):
                    total = total + 2
                if hasattr(v, "child_value"):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hasattr_ref_vref"), 3)

    def test_static_hasattr_uses_cref_annotation_type(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 1

                def ping(self) -> int64:
                    return 1

            class Child(Base):
                def __init__(self):
                    self.child_value = 2

            def main() -> int64:
                value = Child()
                c: cref[Base] = value
                total = 0
                if hasattr(c, "base_value"):
                    total = total + 1
                if hasattr(c, "ping"):
                    total = total + 2
                if hasattr(c, "child_value"):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hasattr_cref"), 3)

    def test_arithmetic_support_symbols_are_defined(self):
        support_ll = ensure_support_ir()
        with open(support_ll) as f:
            support_ir = f.read()

        self.assertIn("define i64 @_add_int64_int64", support_ir)
        self.assertNotIn("declare i64 @_add_int64_int64", support_ir)

    def test_memory_support_symbols_are_defined(self):
        support_ll = ensure_support_ir()
        with open(support_ll) as f:
            support_ir = f.read()

        self.assertRegex(support_ir, r"define .*@cy_alloc")
        self.assertIn("define void @cy_dealloc", support_ir)
        self.assertRegex(support_ir, r"define .*@cy_list_create")
        self.assertIn("define void @cy_list_append", support_ir)
        self.assertRegex(support_ir, r"define .*@cy_list_get_ref")
        self.assertIn("define i64 @cy_list_len", support_ir)
        self.assertRegex(support_ir, r"define .*@cy_list_slice")
        self.assertIn("define void @cy_list_set_slice", support_ir)
        self.assertRegex(support_ir, r"define .*@cy_dict_create")
        self.assertIn("define void @cy_dict_set", support_ir)
        self.assertRegex(support_ir, r"define .*@cy_dict_get_ref")
        self.assertRegex(support_ir, r"define .*@cy_dict_key_ref")
        self.assertRegex(support_ir, r"define .*@cy_dict_contains")
        self.assertRegex(support_ir, r"define .*@cy_dict_remove")
        self.assertRegex(support_ir, r"define .*@cy_dict_len")
        self.assertRegex(support_ir, r"define .*@cy_set_create")
        self.assertIn("define void @cy_set_add", support_ir)
        self.assertRegex(support_ir, r"define .*@cy_set_elem_ref")
        self.assertRegex(support_ir, r"define .*@cy_set_contains")
        self.assertRegex(support_ir, r"define .*@cy_set_remove")
        self.assertRegex(support_ir, r"define .*@cy_set_len")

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
        self.assertIn('call void @"cy_dict_free"', ir)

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
        self.assertIn('call void @"cy_set_free"', ir)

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

    def test_empty_dict_uses_declared_key_and_value_types(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[str, int64] = {}
                values["a"] = 4
                return values["a"] + len(values)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "empty_dict_declared_type"), 5)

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
        self.assertIn('call i8* @"cy_dict_key_ref"', ir)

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
        self.assertIn('call i8* @"cy_set_elem_ref"', ir)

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
        self.assertIn('call i8* @"cy_dict_key_ref"', ir)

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
        self.assertIn('call i8* @"cy_set_elem_ref"', ir)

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
        self.assertIn('call i64 @"cy_dict_remove"', ir)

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
        self.assertIn('call i64 @"cy_set_remove"', ir)

    def test_vref_annotation_controls_method_surface(self):
        module, ir = compile_source("""
            class Animal:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            class Dog(Animal):
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 2

            def dyn(x: vref[Animal]) -> int64:
                return x.speak()

            def main() -> int64:
                d = Dog()
                return dyn(vref[Animal](d))
        """)

        dyn = function(module, "dyn")
        self.assertIsInstance(dyn.params[0].type_annotation, HirVrefType)
        ret = next(stmt for stmt in dyn.body if isinstance(stmt, HirReturn))
        self.assertIsInstance(ret.value, HirCall)
        self.assertEqual(ret.value.resolved_func.source_name, "speak")
        self.assertIn('__cy_vtable_Dog_as_Animal', ir)
        self.assertIn('call i64 @"Dog__speak"', ir)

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

    def test_fixed_array_constructor_indexing_and_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([1, 2, 3])
                values[1] = 9
                return values[0] + values[1] + values[2]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_index_assign"), 13)
        self.assertIn("[3 x i64]", ir)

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

    def test_array_constructor_checks_static_size(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: array[int64, 2] = array[int64, 2]([1, 2, 3])
                    return 0
            """)

    def test_array_constructor_infers_ellipsis_size(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, ...] = array[int64, ...]([4, 5, 6])
                return values[2]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_ellipsis_size"), 6)

    def test_array_type_shorthand_infers_size(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64] = array[int64]([4, 5, 6])
                return values[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_shorthand"), 5)

    def test_array_default_initialization_uses_zero_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 2] = array[int64, 2]()
                return values[0] + values[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_default_init"), 0)

    def test_for_loop_can_iterate_array_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([2, 4, 6])
                total = 0
                for item in values:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_for_sum"), 12)
        self.assertIn("getelementptr [3 x i64]", ir)

    def test_for_loop_can_enumerate_array_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([3, 5, 7])
                total = 0
                for i, item in enumerate(values):
                    total = total + i * item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_enumerate"), 19)
        self.assertIn("getelementptr [3 x i64]", ir)

    def test_enumerate_array_targets_do_not_overwrite_outer_bindings(self):
        module, ir = compile_source("""
            def main() -> int64:
                i = 100
                item = 200
                values: array[int64, 2] = array[int64, 2]([1, 2])
                for i, item in enumerate(values):
                    pass
                return i + item
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_enumerate_shadow"), 300)

    def test_range_for_continue_runs_step_before_next_condition(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                for i in range(0, 5):
                    if i == 2:
                        continue
                    total = total + i
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "range_continue"), 8)

    def test_for_loop_variable_does_not_overwrite_outer_binding(self):
        module, ir = compile_source("""
            def main() -> int64:
                i = 100
                for i in range(0, 3):
                    pass
                return i
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "range_shadow"), 100)

    def test_raise_stop_iteration_breaks_range_for_loop(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                for i in range(0, 5):
                    if i == 3:
                        raise StopIteration
                    total = total + i
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "range_stop_iteration_break"), 3)

    def test_raise_stop_iteration_outside_for_is_not_lowered_as_break(self):
        with self.assertRaises(NotImplementedError):
            compile_source("""
                def main() -> int64:
                    raise StopIteration
                    return 0
            """)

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
        self.assertIn('call void @"cy_list_free"', ir)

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
        self.assertIn('call void @"cy_list_free"', ir)
        self.assertIn('call void @"cy_dict_free"', ir)
        self.assertIn('call void @"cy_set_free"', ir)

    def test_empty_list_uses_declared_element_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int8] = []
                values.append(7)
                return values[0]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "empty_list_declared_type"), 7)
        self.assertIn('call i8* @"cy_list_create"(i64 1)', ir)

    def test_len_supports_array_and_tuple(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([1, 2, 3])
                pair: tuple[int64, int64] = (4, 5)
                return len(values) + len(pair)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "len_array_tuple"), 5)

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

    def test_for_loop_can_iterate_list_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3]
                total = 0
                for item in values:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_for_sum"), 6)
        self.assertIn('call i64 @"cy_list_len"', ir)
        self.assertIn('call i8* @"cy_list_get_ref"', ir)

    def test_for_loop_list_variable_has_element_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int8] = []
                values.append(4)
                total = 1
                for item in values:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_for_int8"), 5)

    def test_for_loop_can_enumerate_list_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [3, 5, 7]
                total = 0
                for i, item in enumerate(values):
                    total = total + i * item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_enumerate"), 19)

    def test_raise_stop_iteration_breaks_list_for_loop(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64] = [1, 2, 3, 4]
                total = 0
                for item in values:
                    if item == 3:
                        raise StopIteration
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_stop_iteration_break"), 3)

    def test_enumerate_loop_targets_do_not_overwrite_outer_bindings(self):
        module, ir = compile_source("""
            def main() -> int64:
                i = 100
                item = 200
                values: list[int64] = [1, 2]
                for i, item in enumerate(values):
                    pass
                return i + item
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "list_enumerate_shadow"), 300)

    def test_enumerate_requires_two_loop_targets(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: list[int64] = [1, 2]
                    for item in enumerate(values):
                        pass
                    return 0
            """)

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
        self.assertIn('call i8* @"cy_list_slice"', ir)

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
        self.assertIn('call void @"cy_list_set_slice"', ir)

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

        self.assertIn('call void @"cy_list_set_slice"', ir)

    def test_tuple_static_subscript_reads_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, int64] = (2, 5)
                return values[0] + values[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_subscript_read"), 7)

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
        self.assertEqual(jit_execute(linked, "tuple_for_shadow"), 100)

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
        self.assertEqual(jit_execute(linked, "tuple_enumerate_shadow"), 300)

    def test_for_loop_can_iterate_heterogeneous_tuple_values_as_variant(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64, float64, bool] = (1, 2.0, True)
                total = 0
                for item in values:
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

    def test_tuple_subscript_assignment_checks_element_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: tuple[int64, int64] = (2, 5)
                    values[0] = 1.5
                    return 0
            """)

    def test_new_allocates_class_ref_and_del_releases_it(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    pass

                def get(self) -> int64:
                    return self.value

            def main() -> int64:
                p: ref[Box] = new Box(7)
                result = p.get() + p.value
                del p
                return result
        """)

        self.assertIn('@"cy_alloc"', ir)
        self.assertIn('call void @"Box____init__"', ir)
        self.assertIn('call void @"Box____del__"', ir)
        self.assertIn('call i64 @"Box__get"', ir)
        self.assertIn('call void @"cy_dealloc"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "new_del"), 14)

    def test_del_name_clears_ref_slot_after_deallocation(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

            def main() -> int64:
                p: ref[Box] = new Box()
                del p
                return 0
        """)

        self.assertIn('call void @"cy_dealloc"', ir)
        self.assertRegex(ir, r'store \{i64\}\* null, \{i64\}\*\* %"p_addr"')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_clears_ref"), 0)

    def test_del_requires_ref_target(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = 1
                    del value
                    return 0
            """)

    def test_vref_can_be_unsafe_cast_back_to_ref(self):
        module, ir = compile_source("""
            class Animal:
                def __init__(self):
                    pass

            class Dog(Animal):
                def __init__(self):
                    pass

            def main() -> int64:
                d = Dog()
                v: vref[Animal] = vref[Animal](d)
                restored: ref[Dog] = ref[Dog].unsafe_cast(v)
                return 0
        """)

        self.assertIsNotNone(function(module, "main"))
        self.assertIn('extractvalue {i8*, {i8**, i64}*}', ir)

    def test_vref_uses_child_override_with_default_argument(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                @overload
                def value(self, x: int64) -> int64:
                    return 1

            class Child(Base):
                def __init__(self):
                    pass

                @overload
                def value(self, x: int64, y: int64 = 1) -> int64:
                    return 2

            def dyn(x: vref[Base]) -> int64:
                return x.value(1)

            def main() -> int64:
                c = Child()
                return dyn(vref[Base](c))
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_child_override"), 2)

    def test_vref_distinguishes_overloaded_method_slots(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                def value(self, x: int64) -> int64:
                    return 1

                @overload
                def value(self, x: bool) -> int64:
                    return 2

            class Child(Base):
                def __init__(self):
                    pass

                def value(self, x: int64) -> int64:
                    return 10

                @overload
                def value(self, x: bool) -> int64:
                    return 20

            def dyn(x: vref[Base]) -> int64:
                return x.value(3) + x.value(True)

            def main() -> int64:
                c = Child()
                return dyn(vref[Base](c))
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_overload_slots"), 30)

    def test_vref_temporary_is_registered_for_scope_cleanup(self):
        module, ir = compile_source("""
            class Animal:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            class Tracked(Animal):
                def __init__(self):
                    pass

                def __del__(self):
                    pass

                def speak(self) -> int64:
                    return 3

            def dyn(x: vref[Animal]) -> int64:
                return x.speak()

            def main() -> int64:
                return dyn(vref[Animal](Tracked()))
        """)

        self.assertIn('call void @"Tracked____del__"', ir)
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertLess(main_ir.index('call void @"Tracked____del__"'), main_ir.index('ret i64'))

    def test_cref_cannot_be_none(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    x: cref[int64] = None
                    return 0
            """)

    def test_vref_assignment_must_be_explicit(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Animal:
                    def __init__(self):
                        pass

                class Dog(Animal):
                    def __init__(self):
                        pass

                def main() -> int64:
                    d = Dog()
                    x: vref[Animal] = d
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
