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


def ir_block(ir: str, label: str) -> str:
    start = ir.index(f"{label}:")
    rest = ir[start + len(label) + 2:]
    end = len(rest)
    for idx, line in enumerate(rest.splitlines(keepends=True)):
        if idx > 0 and line and not line.startswith((" ", "\t", "}")) and line.rstrip().endswith(":"):
            end = sum(len(prev) for prev in rest.splitlines(keepends=True)[:idx])
            break
    return rest[:end]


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

    def test_nested_variant_type_context_is_flattened_in_hir(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: variant[int64, variant[float64, bool], int64] = 1
                return 0
        """)

        main = function(module, "main")
        decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "value")
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64, bool]")
        self.assertIsInstance(decl.initializer, HirVariantConsExpr)
        self.assertEqual(decl.initializer.selected_index, 0)

    def test_nested_variant_runtime_uses_flat_member_tags(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: variant[int64, variant[float64, bool]] = 1.5
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                if isinstance(value, bool):
                    total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nested_variant_runtime"), 10)

    def test_nested_optional_type_context_is_flattened_in_hir(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: optional[optional[int64]] = None
                return 0
        """)

        main = function(module, "main")
        decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "value")
        self.assertEqual(repr(decl.resolved_type), "variant[int64, nonetype]")
        self.assertIsInstance(decl.initializer, HirVariantConsExpr)
        self.assertEqual(decl.initializer.selected_index, 1)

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

    def test_type_expr_uses_ref_annotation_type(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

            def main() -> int64:
                box = Box()
                r: ref[Box] = ref(box)
                c: cref[Box] = box
                total = 0
                if type(r) == type(box):
                    total = total + 1
                if type(c) == type(box):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_ref_annotation"), 11)

    def test_type_expr_uses_vref_annotation_not_concrete_object_type(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class Child(Base):
                def __init__(self):
                    pass

            def main() -> int64:
                child = Child()
                base = Base()
                v: vref[Base] = vref[Base](child)
                total = 0
                if isinstance(v, Base):
                    total = total + 1
                if isinstance(v, Child):
                    total = total + 10
                if type(v) == type(base):
                    total = total + 100
                if type(v) == type(child):
                    total = total + 1000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_vref_annotation"), 101)

    def test_variant_hasattr_checks_active_member_tag(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 1

                def read(self) -> int64:
                    return self.value

            def main() -> int64:
                value: variant[int64, vref[Box]] = 1
                total = 0
                if hasattr(value, "__str__"):
                    total = total + 1
                if hasattr(value, "read"):
                    total = total + 10
                value = vref[Box](Box())
                if hasattr(value, "__str__"):
                    total = total + 100
                if hasattr(value, "read"):
                    total = total + 1000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_hasattr"), 1001)

    def test_variant_hasattr_uses_class_inheritance_members(self):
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
                value: variant[int64, vref[Base]] = vref[Base](Child())
                total = 0
                if hasattr(value, "base_value"):
                    total = total + 1
                if hasattr(value, "ping"):
                    total = total + 10
                if hasattr(value, "child_value"):
                    total = total + 100
                if hasattr(value, "__str__"):
                    total = total + 1000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_hasattr_inheritance"), 11)

    def test_variant_method_dispatch_uses_active_class_member(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.value = 2

                def score(self) -> int64:
                    return self.value

            class Right:
                def __init__(self):
                    self.value = 9

                def score(self) -> int64:
                    return self.value

            def main() -> int64:
                left = Left()
                right = Right()
                item: variant[ref[Left], ref[Right]] = ref(right)
                return item.score()
        """)

        self.assertIn("variant_method_case1", ir)
        self.assertIn("variant_method_receiver", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_method_dispatch"), 9)

    def test_variant_method_dispatch_requires_all_members_to_have_method(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Left:
                    def __init__(self):
                        pass

                    def score(self) -> int64:
                        return 1

                class Right:
                    def __init__(self):
                        pass

                def main() -> int64:
                    left = Left()
                    item: variant[ref[Left], ref[Right]] = ref(left)
                    return item.score()
            """)

    def test_variant_class_value_member_is_rejected_in_type_context(self):
        with self.assertRaisesRegex(ModuleLoadError, "variant class value member A is not supported yet"):
            compile_source("""
                class A:
                    def __init__(self):
                        pass

                class B:
                    def __init__(self):
                        pass

                def main() -> int64:
                    value: variant[A, B] = A()
                    return 0
            """)

    def test_variant_class_value_member_is_rejected_in_explicit_constructor(self):
        with self.assertRaisesRegex(ModuleLoadError, "variant class value member A is not supported yet"):
            compile_source("""
                class A:
                    def __init__(self):
                        pass

                class B:
                    def __init__(self):
                        pass

                def main() -> int64:
                    value: variant[A, B] = variant[A, B](A())
                    return 0
            """)

    def test_variant_ref_class_members_remain_supported(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    pass

                def score(self) -> int64:
                    return 3

            class B:
                def __init__(self):
                    pass

                def score(self) -> int64:
                    return 5

            def main() -> int64:
                item = A()
                value: variant[ref[A], ref[B]] = ref(item)
                return value.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_ref_class_members"), 3)

    def test_variant_ref_class_isinstance_uses_member_annotation_type(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class Child(Base):
                def __init__(self):
                    pass

            class Other:
                def __init__(self):
                    pass

            def main() -> int64:
                child = Child()
                value: variant[ref[Child], ref[Other]] = ref(child)
                total = 0
                if isinstance(value, Base):
                    total = total + 1
                if isinstance(value, Child):
                    total = total + 10
                if isinstance(value, Other):
                    total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_ref_class_isinstance"), 11)

    def test_variant_ref_base_member_does_not_infer_concrete_subclass(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class Child(Base):
                def __init__(self):
                    pass

            class Other:
                def __init__(self):
                    pass

            def main() -> int64:
                child = Child()
                value: variant[ref[Base], ref[Other]] = ref(child)
                total = 0
                if isinstance(value, Base):
                    total = total + 1
                if isinstance(value, Child):
                    total = total + 10
                if isinstance(value, Other):
                    total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_ref_base_isinstance"), 1)

    def test_variant_ref_type_expr_uses_member_annotation_type_id(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class Other:
                def __init__(self):
                    pass

            def main() -> int64:
                base = Base()
                value: variant[ref[Base], ref[Other]] = ref(base)
                if type(value) == type(base):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_ref_type_expr"), 1)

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
        self.assertRegex(support_ir, r"define .*@cy_dict_value_ref")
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
        self.assertIn('call i8* @"cy_list_get_ref"', ir)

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
        self.assertIn('call i8* @"cy_list_get_ref"', ir)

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

    def test_dict_subscript_read_rejects_wrong_key_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: dict[int64, int64] = {1: 10}
                    return values[1.5]
            """)

    def test_dict_subscript_write_rejects_wrong_key_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: dict[int64, int64] = {1: 10}
                    values[1.5] = 20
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
        self.assertIn('call i8* @"cy_dict_value_ref"', ir)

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
        self.assertIn('call i8* @"cy_dict_value_ref"', ir)

    def test_len_direct_dict_values_view(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                return len(values.values())
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_values_view_len"), 3)
        self.assertIn('call i64 @"cy_dict_len"', ir)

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
        self.assertEqual(repr(value_loop._target_decls[0].resolved_type), "float64")
        self.assertEqual(repr(item_loop._target_decls[0].resolved_type), "tuple[int64, float64]")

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
        self.assertIn('call i8* @"cy_dict_key_ref"', ir)
        self.assertIn('call i8* @"cy_dict_value_ref"', ir)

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
        self.assertIn('call i8* @"cy_dict_key_ref"', ir)
        self.assertIn('call i8* @"cy_dict_value_ref"', ir)

    def test_len_saved_dict_items_view(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[int64, int64] = {1: 10, 2: 20, 3: 30}
                view = values.items()
                return len(view)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_items_saved_view_len"), 3)
        self.assertIn('call i64 @"cy_dict_len"', ir)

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
        self.assertIn('call i8* @"cy_dict_value_ref"', ir)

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
        self.assertIn('call i8* @"cy_dict_value_ref"', ir)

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
        self.assertIn('call i8* @"cy_dict_key_ref"', ir)
        self.assertIn('call i8* @"cy_dict_value_ref"', ir)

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
        self.assertIn('call i8* @"cy_dict_key_ref"', ir)
        self.assertIn('call i8* @"cy_dict_value_ref"', ir)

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
        self.assertIn('call i8* @"cy_dict_value_ref"', ir)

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
        self.assertIn('call i8* @"cy_dict_key_ref"', ir)
        self.assertIn('call i8* @"cy_dict_value_ref"', ir)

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

    def test_array_size_accepts_top_level_const_name(self):
        module, ir = compile_source("""
            SIZE: const[int64] = 3

            def main() -> int64:
                values: array[int64, SIZE] = array[int64, SIZE]([2, 4, 6])
                return len(values) + values[2]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_const_size"), 9)
        self.assertIn("[3 x i64]", ir)

    def test_array_size_accepts_local_const_name(self):
        module, ir = compile_source("""
            def main() -> int64:
                SIZE: const[int64] = 2
                values: array[int64, SIZE] = array[int64, SIZE]([5, 7])
                return len(values) + values[1]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_local_const_size"), 9)
        self.assertIn("[2 x i64]", ir)

    def test_new_array_size_accepts_const_name(self):
        module, ir = compile_source("""
            SIZE: const[int64] = 2

            def main() -> int64:
                values: ref[array[int64, SIZE]] = new array[int64, SIZE]()
                values()[0] = 4
                values()[1] = 8
                total = len(values()) + values()[0] + values()[1]
                del values
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "new_array_const_size"), 14)

    def test_array_size_rejects_non_const_name(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    size = 2
                    values: array[int64, size] = array[int64, size]([1, 2])
                    return values[0]
            """)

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

    def test_uncaught_stop_iteration_outside_for_lowers_to_trap(self):
        module, ir = compile_source("""
            def main() -> int64:
                raise StopIteration
                return 0
        """)

        self.assertIn('call void @"cy_panic_null_ref"()', ir)
        self.assertIn('unreachable', ir)
        self.assertNotIn('ret i64 0', ir)

    def test_uncaught_builtin_exception_lowers_to_trap(self):
        module, ir = compile_source("""
            def main() -> int64:
                raise ValueError()
                return 0
        """)

        self.assertIn('call void @"cy_panic_null_ref"()', ir)
        self.assertIn('unreachable', ir)
        self.assertNotIn('ret i64 0', ir)

    def test_try_catch_runs_catch_and_skips_statements_after_raise(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 1
                try:
                    total = total + 10
                    raise StopIteration
                    total = total + 100
                catch StopIteration:
                    total = total + 1000
                return total
        """)

        self.assertIn("try_check", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_raise_skip"), 1011)

    def test_stop_iteration_outside_for_can_be_caught(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise StopIteration()
                catch StopIteration:
                    total = 7
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_stop_iteration"), 7)

    def test_try_catch_matches_later_builtin_exception_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise ValueError()
                    total = 100
                catch StopIteration:
                    total = 1
                catch ValueError:
                    total = 2
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_value_error_match"), 2)

    def test_builtin_exception_message_is_type_checked_and_caught_by_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                catch ValueError:
                    return 7
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_value_error_message"), 7)

    def test_builtin_exception_message_must_be_str(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    raise ValueError(1)
                    return 0
            """)

    def test_builtin_exception_constructor_rejects_multiple_messages(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    raise ValueError("a", "b")
                    return 0
            """)

    def test_try_catch_exception_catches_regular_builtin_errors(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise RuntimeError
                catch Exception:
                    total = 9
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_exception_base"), 9)

    def test_try_catch_base_exception_catches_stop_iteration(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise StopIteration
                catch Exception:
                    total = 1
                catch BaseException:
                    total = 5
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_base_exception"), 5)

    def test_try_catch_as_binds_builtin_exception_type_id(self):
        module, ir = compile_source("""
            def main() -> int64:
                expected = type(ValueError)
                result = 0
                try:
                    raise ValueError()
                catch ValueError as e:
                    if e == expected:
                        result = 1
                return result
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_catch_as_type_id"), 1)

    def test_try_catch_as_name_is_scoped_to_catch_body(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError
                    catch ValueError as e:
                        pass
                    return e
            """)

    def test_try_catch_catches_builtin_exception_from_called_function(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise ValueError
                return 1

            def main() -> int64:
                try:
                    value = fail()
                    return value
                catch ValueError:
                    return 7
                return 0
        """)

        self.assertIn('define i64 @"fail"(i64* %"__cy_exc_flag", i64* %"__cy_exc_type")', ir)
        self.assertIn('call i64 @"fail"(i64* %"exc_flag', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cross_function_catch"), 7)

    def test_uncaught_cross_function_exception_in_main_lowers_to_trap_after_call(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise ValueError
                return 1

            def main() -> int64:
                fail()
                return 9
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("call_exc_flag", main_ir)
        self.assertIn("call_exception_cleanup", main_ir)
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup")
        self.assertIn('call void @"cy_panic_null_ref"()', cleanup_ir)
        self.assertIn("unreachable", cleanup_ir)

    def test_try_catch_catches_builtin_exception_through_call_chain(self):
        module, ir = compile_source("""
            def leaf() -> int64:
                raise RuntimeError
                return 1

            def middle() -> int64:
                return leaf()

            def main() -> int64:
                try:
                    return middle()
                catch RuntimeError:
                    return 11
                return 0
        """)

        self.assertIn('define i64 @"leaf"(i64* %"__cy_exc_flag", i64* %"__cy_exc_type")', ir)
        self.assertIn('define i64 @"middle"(i64* %"__cy_exc_flag", i64* %"__cy_exc_type")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cross_function_chain_catch"), 11)

    def test_cross_function_exception_skips_caller_statements_during_propagation(self):
        module, ir = compile_source("""
            def leaf() -> int64:
                raise RuntimeError
                return 1

            def mark() -> int64:
                raise ValueError
                return 2

            def middle() -> int64:
                leaf()
                mark()
                return 99

            def main() -> int64:
                try:
                    return middle()
                catch RuntimeError:
                    return 11
                catch ValueError:
                    return 22
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cross_function_skip_after_raise"), 11)

    def test_cross_function_exception_runs_try_body_cleanup_before_catch(self):
        module, ir = compile_source("""
            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

            def fail() -> int64:
                raise ValueError
                return 1

            def main() -> int64:
                try:
                    value = Tracked()
                    fail()
                catch ValueError:
                    return 3
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("call_exception_cleanup", main_ir)
        cleanup_ir = main_ir[main_ir.index('call_exception_cleanup:'):main_ir.index('catch_dispatch:')]
        self.assertIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('br label %"try_check"', cleanup_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cross_function_cleanup"), 3)

    def test_try_catch_catches_builtin_exception_from_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

                def fail(self) -> int64:
                    raise ValueError
                    return 1

            def main() -> int64:
                b = Box()
                try:
                    return b.fail()
                catch ValueError:
                    return 7
                return 0
        """)

        self.assertIn('define i64 @"Box__fail"({i64}* %"self", i64* %"__cy_exc_flag", i64* %"__cy_exc_type")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "method_exception_catch"), 7)

    def test_try_catch_catches_builtin_exception_from_value_constructor(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                try:
                    b = Box()
                    return 1
                catch ValueError:
                    return 7
                return 0
        """)

        self.assertIn('define void @"Box____init__"', ir)
        self.assertIn('i64* %"__cy_exc_flag", i64* %"__cy_exc_type"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "constructor_exception_value"), 7)

    def test_try_catch_catches_builtin_exception_from_new_constructor(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                try:
                    p: ref[Box] = new Box()
                    return 1
                catch ValueError:
                    return 7
                return 0
        """)

        self.assertIn('define void @"Box____init__"', ir)
        self.assertIn('i64* %"__cy_exc_flag", i64* %"__cy_exc_type"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "constructor_exception_new"), 7)

    def test_uncaught_constructor_exception_in_main_lowers_to_trap_after_call(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                b = Box()
                return 9
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('call void @"Box____init__"', main_ir)
        self.assertIn("call_exc_flag", main_ir)
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup")
        self.assertIn('call void @"cy_panic_null_ref"()', cleanup_ir)
        self.assertIn("unreachable", cleanup_ir)

    def test_value_constructor_uses_latest_matching_overload_with_default_args(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                @overload
                def __init__(self, value: int64, extra: int64 = 5):
                    self.value = value + extra

            def main() -> int64:
                b = Box(7)
                return b.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "constructor_overload_default"), 12)

    def test_method_exception_propagates_through_method_chain(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

                def leaf(self) -> int64:
                    raise RuntimeError
                    return 1

                def mark(self) -> int64:
                    raise ValueError
                    return 2

                def middle(self) -> int64:
                    self.leaf()
                    self.mark()
                    return 99

            def main() -> int64:
                b = Box()
                try:
                    return b.middle()
                catch RuntimeError:
                    return 11
                catch ValueError:
                    return 22
                return 0
        """)

        self.assertIn('define i64 @"Box__leaf"({i64}* %"self", i64* %"__cy_exc_flag", i64* %"__cy_exc_type")', ir)
        self.assertIn('define i64 @"Box__middle"({i64}* %"self", i64* %"__cy_exc_flag", i64* %"__cy_exc_type")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "method_exception_chain"), 11)

    def test_try_body_local_destructor_runs_before_catch_dispatch_on_raise(self):
        module, ir = compile_source("""
            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

            def main() -> int64:
                try:
                    value = Tracked()
                    raise ValueError
                catch ValueError:
                    return 1
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        raise_path_ir = main_ir[main_ir.index('call_no_exception:'):main_ir.index('call_exception_cleanup:')]
        self.assertLess(raise_path_ir.index('call void @"Tracked____del__"'), raise_path_ir.index('br label %"try_check"'))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_cleanup_local"), 1)

    def test_try_outer_local_is_not_cleaned_before_catch_dispatch(self):
        module, ir = compile_source("""
            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

                def value(self) -> int64:
                    return 4

            def main() -> int64:
                outer = Tracked()
                try:
                    raise ValueError
                catch ValueError:
                    return outer.value()
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        raise_path_ir = ir_block(main_ir, "call_no_exception")
        catch_return_ir = ir_block(main_ir, "call_no_exception_1")
        self.assertNotIn('call void @"Tracked____del__"', raise_path_ir)
        self.assertIn('call void @"Tracked____del__"', catch_return_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_cleanup_outer"), 4)

    def test_catch_body_local_destructor_runs_before_after_catch(self):
        module, ir = compile_source("""
            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

            def main() -> int64:
                result = 0
                try:
                    raise ValueError
                catch ValueError:
                    value = Tracked()
                    result = 5
                return result
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        catch_ir = main_ir[main_ir.index('catch_ValueError:'):]
        self.assertLess(catch_ir.index('call void @"Tracked____del__"'), catch_ir.index('br label %"after_catch"'))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "catch_cleanup_local"), 5)

    def test_catch_body_local_destructor_runs_before_return(self):
        module, ir = compile_source("""
            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

            def main() -> int64:
                try:
                    raise ValueError
                catch ValueError:
                    value = Tracked()
                    return 7
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertLess(main_ir.index('call void @"Tracked____del__"'), main_ir.index('ret i64 7'))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "catch_cleanup_return"), 7)

    def test_raise_inside_catch_without_outer_try_lowers_to_trap(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError
                catch ValueError:
                    raise RuntimeError
                return 9
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        catch_ir = main_ir[main_ir.index('catch_ValueError:'):main_ir.index('catch_unmatched:')]
        self.assertIn('call void @"cy_panic_null_ref"()', catch_ir)
        self.assertIn('unreachable', catch_ir)
        self.assertNotIn('br label %"after_catch"', catch_ir)

    def test_raise_inside_catch_can_be_caught_by_outer_try(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    try:
                        raise ValueError
                    catch ValueError:
                        raise RuntimeError
                catch RuntimeError:
                    return 4
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "catch_reraise_outer"), 4)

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

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('list_cleanup_cond', main_ir)
        self.assertIn('call i8* @"cy_list_get_ref"', main_ir)
        self.assertLess(main_ir.index('call void @"Box____del__"'), main_ir.index('call void @"cy_list_free"'))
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

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('dict_cleanup_cond', main_ir)
        self.assertIn('call i8* @"cy_dict_value_ref"', main_ir)
        self.assertLess(main_ir.index('call void @"Box____del__"'), main_ir.index('call void @"cy_dict_free"'))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "dict_class_value_cleanup"), 11)

    def test_set_rejects_class_value_elements_until_hash_semantics_exist(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self, value: int64 = 0):
                        self.value = value

                def main() -> int64:
                    values: set[Box] = {Box(1)}
                    return len(values)
            """)

    def test_array_class_element_assignment_destructs_replaced_value(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    self.value = 99

            def main() -> int64:
                values: array[Box, 2] = array[Box, 2]([Box(1), Box(2)])
                values[0] = Box(7)
                return values[0].value + values[1].value
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('call void @"Box____del__"({i64}* %"arr_elem', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_class_replace"), 9)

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

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('call void @"Box____del__"({i64}* %"list_elem', main_ir)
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

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('list_slice_dtor_contig_cond', main_ir)
        self.assertLess(main_ir.index('list_slice_dtor'), main_ir.index('call void @"cy_list_set_slice"'))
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

        self.assertIn('list_slice_dtor_pos_cond', ir)
        self.assertIn('list_slice_dtor_neg_cond', ir)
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

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('dict_set_replace_dtor', main_ir)
        self.assertIn('dict_remove_dtor', main_ir)
        self.assertIn('call i64 @"cy_dict_remove"', main_ir)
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

    def test_array_membership_scans_static_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([1, 2, 3])
                if 2 in values:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_membership"), 1)
        self.assertIn("array_contains_match", ir)

    def test_array_not_in_membership_and_empty_array(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64, 3] = array[int64, 3]([1, 2, 3])
                empty: array[int64, 0] = array[int64, 0]()
                if 4 not in values and 1 not in empty:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "array_not_in_membership"), 1)

    def test_array_membership_rejects_wrong_value_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: array[int64, 3] = array[int64, 3]([1, 2, 3])
                    return 1.5 in values
            """)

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

    def test_class_sequence_len_and_getitem_methods(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 10

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = Seq()
                return len(values) + values[0] + values[2]
        """)

        self.assertIn('call i64 @"Seq____len__"({i64}* %"values_addr", i64* %"entry_exc_flag', ir)
        self.assertIn('call i64 @"Seq____getitem__"({i64}* %"values_addr", i64 0, i64* %"entry_exc_flag', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_methods"), 25)

    def test_class_sequence_len_exception_can_be_caught(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    raise ValueError
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return index

            def main() -> int64:
                values = Seq()
                try:
                    return len(values)
                catch ValueError:
                    return 7
                return 0
        """)

        self.assertIn('define i64 @"Seq____len__"({i64}* %"self", i64* %"__cy_exc_flag", i64* %"__cy_exc_type")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_len_exception"), 7)

    def test_class_sequence_getitem_exception_can_be_caught(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    raise RuntimeError
                    return index

            def main() -> int64:
                values = Seq()
                try:
                    return values[1]
                catch RuntimeError:
                    return 11
                return 0
        """)

        self.assertIn('define i64 @"Seq____getitem__"({i64}* %"self", i64 %"index", i64* %"__cy_exc_flag", i64* %"__cy_exc_type")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_getitem_exception"), 11)

    def test_for_loop_can_iterate_class_sequence_protocol(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 4

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = Seq()
                total = 0
                for item in values:
                    total = total + item
                return total
        """)

        self.assertIn("for_seq_cond", ir)
        self.assertIn('call i64 @"Seq____len__"({i64}* %"values_addr", i64* %"entry_exc_flag', ir)
        self.assertIn('call i64 @"Seq____getitem__"({i64}* %"values_addr", i64 %"seq_idx', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_for"), 15)

    def test_class_sequence_for_catches_getitem_exception(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    if index == 1:
                        raise RuntimeError
                    return index

            def main() -> int64:
                values = Seq()
                total = 0
                try:
                    for item in values:
                        total = total + item
                catch RuntimeError:
                    return total + 20
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_for_getitem_exception"), 20)

    def test_for_loop_can_enumerate_class_sequence_protocol(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 4

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = Seq()
                total = 0
                for i, item in enumerate(values):
                    total = total + i + item
                return total
        """)

        self.assertIn("for_seq_cond", ir)
        self.assertIn('call i64 @"Seq____len__"({i64}* %"values_addr", i64* %"entry_exc_flag', ir)
        self.assertIn('call i64 @"Seq____getitem__"({i64}* %"values_addr", i64 %"seq_idx', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_sequence_enumerate"), 18)

    def test_for_loop_can_enumerate_ref_sequence_protocol(self):
        module, ir = compile_source("""
            class Seq:
                def __init__(self):
                    self.base = 10

                def __len__(self) -> int64:
                    return 2

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = Seq()
                ref_values: ref[Seq] = ref(values)
                total = 0
                for i, item in enumerate(ref_values):
                    total = total + i + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_sequence_enumerate"), 22)

    def test_for_loop_can_enumerate_vref_sequence_protocol(self):
        module, ir = compile_source("""
            class BaseSeq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 2

                def __getitem__(self, index: int64) -> int64:
                    return index

            class ChildSeq(BaseSeq):
                def __init__(self):
                    self.base = 20

                def __len__(self) -> int64:
                    return 2

                def __getitem__(self, index: int64) -> int64:
                    return self.base + index

            def main() -> int64:
                values = ChildSeq()
                dyn_values: vref[BaseSeq] = vref[BaseSeq](values)
                total = 0
                for i, item in enumerate(dyn_values):
                    total = total + i + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_sequence_enumerate"), 42)

    def test_for_loop_can_iterate_iterator_protocol(self):
        module, ir = compile_source("""
            class Iter:
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                total = 0
                for item in values:
                    total = total + item
                return total
        """)

        self.assertIn("for_iter_next", ir)
        self.assertIn('call {i64}* @"Iter____iter__"', ir)
        self.assertIn('call i64 @"Iter____next__"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "iterator_protocol_for"), 6)

    def test_iter_builtin_returns_iterator_protocol_object(self):
        module, ir = compile_source("""
            class Iter:
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                it = iter(values)
                total = 0
                for item in it:
                    total = total + item
                return total
        """)

        self.assertIn('call {i64}* @"Iter____iter__"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "iter_builtin_protocol"), 6)

    def test_iter_builtin_rejects_builtin_container_without_runtime_iterator(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: list[int64] = [1, 2, 3]
                    it = iter(values)
                    return 0
            """)

    def test_for_loop_can_enumerate_iterator_protocol(self):
        module, ir = compile_source("""
            class Iter:
                def __init__(self):
                    self.value = 4

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 7:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                total = 0
                for i, item in enumerate(values):
                    total = total + i + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "iterator_protocol_enumerate"), 21)

    def test_iterator_protocol_propagates_non_stop_iteration_exception(self):
        module, ir = compile_source("""
            class Iter:
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value == 2:
                        raise RuntimeError
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                total = 0
                try:
                    for item in values:
                        total = total + item
                catch RuntimeError:
                    return total + 20
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "iterator_protocol_runtime_error"), 21)

    def test_for_loop_can_iterate_vref_iterator_protocol(self):
        module, ir = compile_source("""
            class BaseIter:
                def __init__(self):
                    pass

                def __iter__(self) -> vref[BaseIter]:
                    return vref[BaseIter](self)

                def __next__(self) -> int64:
                    raise StopIteration
                    return 0

            class ChildIter(BaseIter):
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> vref[BaseIter]:
                    return vref[BaseIter](self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = ChildIter()
                dyn_values: vref[BaseIter] = vref[BaseIter](values)
                total = 0
                for item in dyn_values:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_iterator_protocol"), 6)

    def test_for_loop_can_iterate_cref_iterator_protocol(self):
        module, ir = compile_source("""
            class Iter:
                def __init__(self):
                    self.value = 0

                def __iter__(self) -> ref[Iter]:
                    return ref(self)

                def __next__(self) -> int64:
                    self.value = self.value + 1
                    if self.value > 3:
                        raise StopIteration
                    return self.value

            def main() -> int64:
                values = Iter()
                view: cref[Iter] = values
                total = 0
                for item in view:
                    total = total + item
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_iterator_protocol"), 6)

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

    def test_ref_rejects_dynamic_tuple_element_lvalue(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: tuple[int64, int64] = (2, 5)
                    index = 1
                    elem: ref[int64] = ref(values[index])
                    return elem()
            """)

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

    def test_del_attribute_ref_releases_without_clearing_source_slot(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Box:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Holder:
                def __init__(self):
                    self.ptr = new Box()

            def main() -> int64:
                holder = Holder()
                del holder.ptr
                return destroyed
        """)

        self.assertIn('call void @"Box____del__"', ir)
        self.assertIn('call void @"cy_dealloc"', ir)
        self.assertNotRegex(ir, r'store \{i64\}\* null, \{i64\}\*\* %".*ptr')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_attr_ref"), 1)

    def test_repeated_del_of_same_ref_name_is_compile_time_error(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self):
                        pass

                def main() -> int64:
                    p: ref[Box] = new Box()
                    del p
                    del p
                    return 0
            """)

    def test_del_ref_name_can_be_reassigned_before_second_del(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

            def main() -> int64:
                p: ref[Box] = new Box()
                del p
                p = new Box()
                del p
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_reassign"), 0)

    def test_del_after_all_if_branches_deleted_ref_is_compile_time_error(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box:
                    def __init__(self):
                        pass

                def main() -> int64:
                    p: ref[Box] = new Box()
                    if True:
                        del p
                    else:
                        del p
                    del p
                    return 0
            """)

    def test_delayed_local_must_be_assigned_before_use(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    return value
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

    def test_local_functions_lower_to_unique_internal_symbols(self):
        module, ir = compile_source("""
            def first() -> int64:
                def inner() -> int64:
                    return 11
                return inner()

            def second() -> int64:
                def inner() -> int64:
                    return 22
                return inner()

            def main() -> int64:
                return first() + second()
        """)

        self.assertIn('define i64 @"first__local_inner_0"', ir)
        self.assertIn('define i64 @"second__local_inner_1"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_function_unique_symbols"), 33)

    def test_local_function_direct_call_passes_captured_values(self):
        module, ir = compile_source("""
            def outer() -> int64:
                base = 7
                def inner(x: int64) -> int64:
                    return base + x
                return inner(5)

            def main() -> int64:
                return outer()
        """)

        self.assertIn('define i64 @"outer__local_inner_0"(i64 %"x", i64 %"base"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_function_capture"), 12)

    def test_local_function_nonlocal_capture_updates_outer_slot(self):
        module, ir = compile_source("""
            def outer() -> int64:
                count = 0
                def inc() -> int64:
                    nonlocal count
                    count = count + 1
                    return count
                first = inc()
                second = inc()
                return count * 100 + first * 10 + second

            def main() -> int64:
                return outer()
        """)

        inner = next(stmt for stmt in function(module, "outer").body if isinstance(stmt, HirFunction))
        self.assertEqual([decl.name for decl in inner.captured_by_ref], ["count"])
        self.assertIn('define i64 @"outer__local_inc_0"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_function_nonlocal_capture"), 212)

    def test_local_function_inside_main_receives_exception_state(self):
        module, ir = compile_source("""
            def main() -> int64:
                def inner() -> int64:
                    return 9
                return inner()
        """)

        self.assertIn('define i64 @"main__local_inner_0"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_function_main"), 9)

    def test_lambda_alias_can_be_called_directly(self):
        module, ir = compile_source("""
            def main() -> int64:
                add = lambda (x: int64), (y: int64): x + y
                return add(3, 4)
        """)

        main = function(module, "main")
        alias = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "add")
        self.assertEqual(repr(alias.resolved_type), "HirFuncType(params=[int64, int64], return_type=int64)")
        self.assertIn('define i64 @"__lambda_case_0"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_direct_call"), 7)

    def test_function_alias_can_be_called_directly(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def main() -> int64:
                f = inc
                return f(6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_alias_direct_call"), 7)

    def test_lambda_return_type_is_inferred_from_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                is_three = lambda (x: int64): x == 3
                if is_three(3):
                    return 1
                return 0
        """)

        main = function(module, "main")
        alias = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "is_three")
        self.assertEqual(repr(alias.resolved_type), "HirFuncType(params=[int64], return_type=bool)")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_bool_return"), 1)

    def test_lambda_alias_captures_outer_value_for_direct_call(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                add = lambda (x: int64): x + base
                return add(5)
        """)

        main = function(module, "main")
        alias = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "add")
        self.assertEqual([decl.name for decl in alias._function_alias.captured_vars], ["base"])
        self.assertEqual(repr(alias.resolved_type), "HirFuncType(params=[int64], return_type=int64)")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_capture_direct"), 15)

    def test_lambda_alias_capture_uses_call_site_current_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                add = lambda (x: int64): x + base
                first = add(1)
                base = 20
                second = add(1)
                return first * 100 + second
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_capture_call_site_value"), 1121)

    def test_lambda_alias_capture_allows_keyword_call(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                add = lambda (x: int64): x + base
                return add(x=5)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_capture_keyword"), 15)

    def test_lambda_alias_ref_capture_updates_with_outer_slot(self):
        module, ir = compile_source("""
            def main() -> int64:
                z = 10
                f = lambda (x: int64): x + ref(z)()
                first = f(1)
                z = 20
                second = f(1)
                return first * 100 + second
        """)

        main = function(module, "main")
        alias = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "f")
        self.assertEqual([decl.name for decl in alias._function_alias.captured_vars], ["z"])
        self.assertEqual([decl.name for decl in alias._function_alias.captured_by_ref], ["z"])
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_ref_capture"), 1121)

    def test_ref_expression_can_be_explicitly_dereferenced(self):
        module, ir = compile_source("""
            def main() -> int64:
                a = 7
                return ref(a)()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_expr_deref"), 7)

    def test_unannotated_function_cannot_return_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def helper():
                    return 1

                def main() -> int64:
                    helper()
                    return 0
            """)

    def test_function_alias_is_not_runtime_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    add = lambda (x: int64), (y: int64): x + y
                    return add
            """)

    def test_if_true_assignment_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                if True:
                    value = 1
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_true_definite_assignment"), 1)

    def test_if_false_without_else_does_not_assign_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    if False:
                        value = 1
                    return value
            """)

    def test_if_false_else_assignment_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                if False:
                    value = 1
                else:
                    value = 2
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_false_else_definite_assignment"), 2)

    def test_const_bool_if_condition_guides_definite_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                FLAG: const[bool] = True
                value: int64
                if FLAG:
                    value = 3
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "const_bool_if_definite_assignment"), 3)

    def test_if_else_assignment_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                if True:
                    value = 1
                else:
                    value = 2
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_else_definite_assignment"), 1)

    def test_loop_body_assignment_does_not_definitely_assign_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    while False:
                        value = 1
                    return value
            """)

    def test_try_assignment_must_reach_all_paths_before_use(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    try:
                        value = 1
                    catch RuntimeError:
                        pass
                    return value
            """)

    def test_try_catch_assignment_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                try:
                    value = 1
                catch RuntimeError:
                    value = 2
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_catch_definite_assignment"), 1)

    def test_del_requires_ref_target(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = 1
                    del value
                    return 0
            """)

    def test_new_array_allocates_zero_initialized_array_ref(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: ref[array[int64, 3]] = new array[int64, 3]()
                values()[0] = 4
                values()[2] = 9
                return values()[0] + values()[1] + values()[2]
        """)

        self.assertIn('@"cy_alloc"', ir)
        self.assertIn('store [3 x i64] zeroinitializer', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "new_array_zero"), 13)

    def test_new_array_accepts_initializer_list(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: ref[array[int64, 3]] = new array[int64, 3]([2, 5, 9])
                values()[1] = values()[1] + 1
                return values()[0] + values()[1] + values()[2]
        """)

        self.assertIn('store [3 x i64] zeroinitializer', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "new_array_init"), 17)

    def test_new_array_initializer_can_infer_ellipsis_size(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: ref[array[int64, 3]] = new array[int64, ...]([4, 5, 6])
                return values()[0] + values()[1] + values()[2]
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "new_array_infer_size"), 15)

    def test_del_releases_array_ref_and_clears_name_slot(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: ref[array[int64, 2]] = new array[int64, 2]()
                values()[0] = 4
                del values
                return 0
        """)

        self.assertIn('call void @"cy_dealloc"', ir)
        self.assertIn('store [2 x i64]* null, [2 x i64]** %"values_addr"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "del_array"), 0)

    def test_new_array_of_class_default_constructs_and_del_destructs_elements(self):
        module, ir = compile_source("""
            class Counter:
                def __init__(self, value: int64 = 3):
                    self.value = value

                def __del__(self):
                    self.value = 99

            def main() -> int64:
                values: ref[array[Counter, 2]] = new array[Counter, 2]()
                total = values()[0].value + values()[1].value
                del values
                return total
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertEqual(main_ir.count('call void @"Counter____init__"'), 2)
        del_ir = main_ir[main_ir.index('null_del_array_ok:'):main_ir.index('null_del_array_trap:')]
        self.assertEqual(del_ir.count('call void @"Counter____del__"'), 2)
        self.assertLess(del_ir.index('call void @"Counter____del__"'), del_ir.index('call void @"cy_dealloc"'))
        self.assertLess(
            del_ir.index('i32 0, i32 1'),
            del_ir.index('i32 0, i32 0', del_ir.index('i32 0, i32 1')),
        )
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_array_lifetime"), 6)

    def test_new_array_default_constructor_exception_cleans_constructed_prefix(self):
        module, ir = compile_source("""
            constructed: int64 = 0
            destructed: int64 = 0

            class Counter:
                def __init__(self):
                    global constructed
                    constructed = constructed + 1
                    if constructed == 2:
                        raise ValueError("bad")

                def __del__(self):
                    global destructed
                    destructed = destructed + 1

            def main() -> int64:
                try:
                    values: ref[array[Counter, 3]] = new array[Counter, 3]()
                    del values
                    return 100
                catch ValueError:
                    return constructed * 10 + destructed
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("new_array_ctor_cleanup", main_ir)
        self.assertIn('call void @"Counter____del__"', main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_array_ctor_exception_cleanup"), 21)

    def test_uncaught_new_array_constructor_exception_in_main_lowers_to_trap(self):
        module, ir = compile_source("""
            class Counter:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                values: ref[array[Counter, 1]] = new array[Counter, 1]()
                return 9
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("new_array_ctor_cleanup", main_ir)
        self.assertIn("call_exception_cleanup", main_ir)
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup")
        self.assertIn('call void @"cy_panic_null_ref"()', cleanup_ir)
        self.assertIn("unreachable", cleanup_ir)

    def test_new_array_of_class_accepts_initializer_list_and_destructs_elements(self):
        module, ir = compile_source("""
            class Counter:
                def __init__(self, value: int64 = 0):
                    self.value = value

                def __del__(self):
                    self.value = 99

            def main() -> int64:
                values: ref[array[Counter, 2]] = new array[Counter, 2]([Counter(4), Counter(5)])
                total = values()[0].value + values()[1].value
                del values
                return total
        """)

        self.assertIn('%"new_array_elem_value" = load {i64}', ir)
        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertGreaterEqual(main_ir.count('call void @"Counter____del__"'), 2)
        self.assertLess(main_ir.index('call void @"Counter____del__"'), main_ir.index('call void @"cy_dealloc"'))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_array_init_list"), 9)

    def test_new_array_of_class_requires_default_constructor_for_empty_initializer(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Counter:
                    def __init__(self, value: int64):
                        self.value = value

                def main() -> int64:
                    values: ref[array[Counter, 2]] = new array[Counter, 2]()
                    del values
                    return 0
            """)

    def test_new_array_requires_concrete_size_and_matching_initializer(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values = new array[int64, ...]()
                    return 0
            """)
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values = new array[int64, 2]([1, 2, 3])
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
        self.assertIn('extractvalue {i8*, {i8**, i64, i64}*}', ir)
        self.assertIn('vref_cast_type_id', ir)
        self.assertIn('vref_cast_type_match', ir)

    def test_vref_unsafe_cast_checks_runtime_type_id(self):
        module, ir = compile_source("""
            class Animal:
                def __init__(self):
                    pass

            class Dog(Animal):
                def __init__(self):
                    pass

            class Cat(Animal):
                def __init__(self):
                    pass

            def main() -> int64:
                c = Cat()
                v: vref[Animal] = vref[Animal](c)
                restored: ref[Dog] = ref[Dog].unsafe_cast(v)
                return 0
        """)

        self.assertIsNotNone(function(module, "main"))
        self.assertIn('bad_vref_cast_trap', ir)
        self.assertIn('call void @"cy_panic_null_ref"()', ir)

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

    def test_vref_method_exception_can_be_caught(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                def fail(self) -> int64:
                    return 1

            class Child(Base):
                def __init__(self):
                    pass

                def fail(self) -> int64:
                    raise ValueError
                    return 2

            def dyn(x: vref[Base]) -> int64:
                return x.fail()

            def main() -> int64:
                c = Child()
                try:
                    return dyn(vref[Base](c))
                catch ValueError:
                    return 7
                return 0
        """)

        self.assertIn('__cy_vref_wrap_Child_as_Base_', ir)
        self.assertIn('i64* %"__cy_exc_flag"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_exception_catch"), 7)

    def test_vref_method_exception_skips_caller_statements(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                def leaf(self) -> int64:
                    return 1

                def mark(self) -> int64:
                    return 2

            class Child(Base):
                def __init__(self):
                    pass

                def leaf(self) -> int64:
                    raise RuntimeError
                    return 1

                def mark(self) -> int64:
                    raise ValueError
                    return 2

            def dyn(x: vref[Base]) -> int64:
                x.leaf()
                x.mark()
                return 99

            def main() -> int64:
                c = Child()
                try:
                    return dyn(vref[Base](c))
                catch RuntimeError:
                    return 11
                catch ValueError:
                    return 22
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_exception_skip"), 11)

    def test_vref_sequence_getitem_exception_can_be_caught(self):
        module, ir = compile_source("""
            class BaseSeq:
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    return index

            class ChildSeq(BaseSeq):
                def __init__(self):
                    pass

                def __len__(self) -> int64:
                    return 3

                def __getitem__(self, index: int64) -> int64:
                    if index == 1:
                        raise RuntimeError
                    return index

            def main() -> int64:
                values = ChildSeq()
                dyn_values: vref[BaseSeq] = vref[BaseSeq](values)
                total = 0
                try:
                    for item in dyn_values:
                        total = total + item
                catch RuntimeError:
                    return total + 30
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_sequence_exception"), 30)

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

    def test_vref_temporary_is_cleaned_when_called_function_raises(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Animal:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

                def speak(self) -> int64:
                    return 1

            def fail(x: vref[Animal]) -> int64:
                raise ValueError("bad")
                return 0

            def main() -> int64:
                try:
                    fail(vref[Animal](Animal()))
                    return 100
                catch ValueError:
                    return destroyed
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup_1")
        self.assertIn('call void @"Animal____del__"', cleanup_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_temp_cross_exception_cleanup"), 1)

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
