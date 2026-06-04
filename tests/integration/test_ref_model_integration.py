import os
import tempfile
import textwrap
import unittest

from cyc.compiler import compile_file
from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.hir.nodes import HirFunction, HirIf, HirMatch, HirReturn, HirTypeAlias, HirVariantConsExpr, HirVariantType, HirVarDecl
from cyc.support import ensure_support_ir, jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import REF_MODEL, ROOT, compile_source, function, ir_block


class RefModelIntegrationTests(unittest.TestCase):
    def setUp(self):
        reset_jit_state()

    @classmethod
    def tearDownClass(cls):
        reset_jit_state()

    def test_ref_model_demo_compiles_to_ir(self):
        ir = compile_file(REF_MODEL, search_paths=[os.path.dirname(REF_MODEL), ROOT], compiled={})
        self.assertIn('define i64 @"main"', ir)
        self.assertIn('call void @"bump"', ir)
        self.assertIn('call i64 @"dyn_speak"', ir)

    def test_ref_model_demo_runs_with_vref_support(self):
        ir = compile_file(REF_MODEL, search_paths=[os.path.dirname(REF_MODEL), ROOT], compiled={})
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, REF_MODEL), 53)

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

    def test_module_type_alias_accepts_primitive_annotation(self):
        module, ir = compile_source("""
            MyInt = int64

            def identity(x: MyInt) -> MyInt:
                return x

            def main() -> int64:
                value: MyInt = 41
                return identity(value) + 1
        """)

        self.assertIsInstance(module.declarations[0], HirTypeAlias)
        self.assertFalse(any(isinstance(decl, HirVarDecl) and decl.name == "MyInt" for decl in module.declarations))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_alias_primitive"), 42)

    def test_module_type_alias_accepts_container_and_callable_types(self):
        module, ir = compile_source("""
            Nums = list[int64]
            Op = callable[[int64], int64]

            def inc(x: int64) -> int64:
                return x + 1

            def apply(f: Op, x: int64) -> int64:
                return f(x)

            def main() -> int64:
                xs: Nums = [1, 2, 3]
                f: Op = inc
                return len(xs) + apply(f, xs[1])
        """)

        aliases = [decl.name for decl in module.declarations if isinstance(decl, HirTypeAlias)]
        self.assertIn("Nums", aliases)
        self.assertIn("Op", aliases)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_alias_container_callable"), 6)

    def test_module_type_alias_does_not_steal_class_or_function_aliases(self):
        module, ir = compile_source("""
            class Dog:
                value: int64

                def __init__(self):
                    self.value = 5

            DogAlias = Dog

            def inc(x: int64) -> int64:
                return x + 1

            f = inc

            def main() -> int64:
                d: DogAlias = DogAlias()
                return d.value + f(1)
        """)

        self.assertFalse(any(isinstance(decl, HirTypeAlias) and decl.name in ("DogAlias", "f") for decl in module.declarations))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_alias_preserves_other_aliases"), 7)

    def test_imported_module_type_alias_is_available_in_annotations(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            types_path = os.path.join(tmpdir, "types.cy")
            with open(types_path, "w") as f:
                f.write("MyInt = int64\n")
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from types import MyInt

                    def main() -> int64:
                        value: MyInt = 41
                        return value + 1
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_type_alias"), 42)

    def test_module_type_alias_can_chain_through_name_alias(self):
        module, ir = compile_source("""
            MyInt = int64
            OtherInt = MyInt

            def main() -> int64:
                value: OtherInt = 41
                return value + 1
        """)

        alias = next(decl for decl in module.declarations if isinstance(decl, HirVarDecl) and decl.name == "OtherInt")
        self.assertIsInstance(getattr(alias, "_type_alias", None), HirTypeAlias)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_alias_name_chain"), 42)

    def test_imported_module_type_alias_can_be_reexported_as_name_alias(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            types_path = os.path.join(tmpdir, "types.cy")
            with open(types_path, "w") as f:
                f.write("MyInt = int64\n")
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from types import MyInt

                    OtherInt = MyInt

                    def main() -> int64:
                        value: OtherInt = 41
                        return value + 1
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_type_alias_name_chain"), 42)

    def test_local_type_alias_name_chain_is_available_in_annotations(self):
        module, ir = compile_source("""
            MyInt = int64

            def main() -> int64:
                OtherInt = MyInt
                MoreInt = OtherInt
                value: MoreInt = 41
                return value + 1
        """)

        main = function(module, "main")
        alias = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "OtherInt")
        self.assertIsInstance(getattr(alias, "_type_alias", None), HirTypeAlias)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_type_alias_name_chain"), 42)

    def test_local_type_alias_accepts_primitive_annotation(self):
        module, ir = compile_source("""
            def main() -> int64:
                LocalInt = int64
                value: LocalInt = 41
                return value + 1
        """)

        main = function(module, "main")
        alias = next(stmt for stmt in main.body if isinstance(stmt, HirTypeAlias) and stmt.name == "LocalInt")
        self.assertIsNotNone(alias.resolved_type)
        self.assertFalse(any(isinstance(stmt, HirVarDecl) and stmt.name == "LocalInt" for stmt in main.body))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_type_alias_primitive"), 42)

    def test_local_type_alias_accepts_container_and_callable_types(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def main() -> int64:
                LocalNums = list[int64]
                LocalOp = callable[[int64], int64]
                xs: LocalNums = [1, 2, 3]
                f: LocalOp = inc
                return len(xs) + f(xs[1])
        """)

        main = function(module, "main")
        aliases = [stmt.name for stmt in main.body if isinstance(stmt, HirTypeAlias)]
        self.assertIn("LocalNums", aliases)
        self.assertIn("LocalOp", aliases)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_type_alias_container_callable"), 6)

    def test_local_type_alias_name_chain_does_not_leak_to_other_functions(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
            MyInt = int64

            def define_alias() -> int64:
                OtherInt = MyInt
                return 0

            def main() -> int64:
                value: OtherInt = 41
                return define_alias()
        """)

    def test_local_type_alias_explicit_expr_does_not_leak_to_other_functions(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
            def define_alias() -> int64:
                LocalInt = int64
                return 0

            def main() -> int64:
                value: LocalInt = 41
                return define_alias()
        """)

    def test_module_type_alias_cycle_is_rejected(self):
        with self.assertRaisesRegex(ModuleLoadError, "cyclic type alias involving A"):
            compile_source("""
            A = list[A]

            def main() -> int64:
                return 0
        """)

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

    def test_if_branch_literal_values_infer_variant_union(self):
        module, ir = compile_source("""
            def main() -> int64:
                cond = True
                if cond:
                    value = 1
                else:
                    value = 2.5
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = getattr(if_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(decl.name, "value")
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_literal_variant_union"), 1)

    def test_if_branch_literal_none_infers_optional_variant_union(self):
        module, ir = compile_source("""
            def main() -> int64:
                cond = False
                if cond:
                    value = 1
                else:
                    value = None
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, NoneType):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = getattr(if_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, nonetype]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_none_variant_union"), 10)

    def test_if_branch_literal_union_requires_complete_branches(self):
        with self.assertRaisesRegex(ModuleLoadError, "Variable used before assignment: value"):
            compile_source("""
                def main() -> int64:
                    cond = True
                    if cond:
                        value = 1
                    if isinstance(value, int64):
                        return 1
                    return 0
            """)

    def test_if_branch_literal_union_rejects_repeated_branch_write(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign float64 to int64"):
            compile_source("""
                def main() -> int64:
                    cond = True
                    if cond:
                        value = 1
                        value = 2
                    else:
                        value = 2.5
                    if isinstance(value, float64):
                        return 1
                    return 0
            """)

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

    def test_variant_class_value_member_type_context_runs(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 3

            class B:
                def __init__(self):
                    self.value = 5

            def main() -> int64:
                value: variant[A, B] = A()
                if isinstance(value, A):
                    return 3
                return 0
        """)

        self.assertIn("variant_value_ptr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_class_value_context"), 3)

    def test_if_branch_constructor_values_infer_variant_union(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 3

                def score(self) -> int64:
                    return self.value

            class B:
                def __init__(self):
                    self.value = 5

                def score(self) -> int64:
                    return self.value

            def main() -> int64:
                cond = False
                if cond:
                    value = A()
                else:
                    value = B()
                return value.score()
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = getattr(if_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[Unresolved(A), Unresolved(B)]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_constructor_variant_union"), 5)

    def test_if_branch_constructor_variant_union_destroys_active_member_once(self):
        module, ir = compile_source("""
            hits = 0

            class A:
                def __init__(self):
                    self.value = 3

                def __del__(self):
                    global hits
                    hits = hits + 10

            class B:
                def __init__(self):
                    self.value = 5

                def __del__(self):
                    global hits
                    hits = hits + 100

            def make() -> int64:
                cond = True
                if cond:
                    value = A()
                else:
                    value = B()
                return hits

            def main() -> int64:
                before = make()
                return before + hits
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_constructor_variant_dtor"), 10)

    def test_match_literal_values_infer_variant_union(self):
        module, ir = compile_source("""
            def main() -> int64:
                subject = 1
                match subject:
                    case 0:
                        value = 1
                    case _:
                        value = 2.5
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = getattr(match_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(decl.name, "value")
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_literal_variant_union"), 10)

    def test_match_value_union_requires_wildcard(self):
        with self.assertRaisesRegex(ModuleLoadError, "Undefined name: value"):
            compile_source("""
                def main() -> int64:
                    subject = 1
                    match subject:
                        case 0:
                            value = 1
                    if isinstance(value, int64):
                        return 1
                    return 0
            """)

    def test_match_constructor_values_infer_variant_union(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 3

                def score(self) -> int64:
                    return self.value

            class B:
                def __init__(self):
                    self.value = 5

                def score(self) -> int64:
                    return self.value

            def main() -> int64:
                subject = 1
                match subject:
                    case 0:
                        value = A()
                    case _:
                        value = B()
                return value.score()
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = getattr(match_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[Unresolved(A), Unresolved(B)]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_constructor_variant_union"), 5)

    def test_match_constructor_variant_union_destroys_active_member_once(self):
        module, ir = compile_source("""
            hits = 0

            class A:
                def __init__(self):
                    pass

                def __del__(self):
                    global hits
                    hits = hits + 10

            class B:
                def __init__(self):
                    pass

                def __del__(self):
                    global hits
                    hits = hits + 100

            def make() -> int64:
                subject = 0
                match subject:
                    case 0:
                        value = A()
                    case _:
                        value = B()
                return hits

            def main() -> int64:
                before = make()
                return before + hits
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_constructor_variant_dtor"), 10)

    def test_if_branch_arithmetic_values_infer_variant_union(self):
        module, ir = compile_source("""
            def main() -> int64:
                cond = True
                if cond:
                    value = 1 + 2
                else:
                    value = 2.5
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = getattr(if_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_arithmetic_variant_union"), 1)

    def test_if_branch_function_return_values_infer_variant_union(self):
        module, ir = compile_source("""
            def make_int() -> int64:
                return 4

            def make_float() -> float64:
                return 6.5

            def main() -> int64:
                cond = False
                if cond:
                    value = make_int()
                else:
                    value = make_float()
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = getattr(if_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_call_return_variant_union"), 10)

    def test_if_branch_function_alias_return_values_infer_variant_union(self):
        module, ir = compile_source("""
            def make_int() -> int64:
                return 4

            def make_float() -> float64:
                return 6.5

            int_factory = make_int
            float_factory = make_float

            def main() -> int64:
                cond = True
                if cond:
                    value = int_factory()
                else:
                    value = float_factory()
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = getattr(if_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_alias_call_return_variant_union"), 1)

    def test_if_branch_local_function_alias_return_values_infer_variant_union(self):
        module, ir = compile_source("""
            def make_int() -> int64:
                return 4

            def make_float() -> float64:
                return 6.5

            def main() -> int64:
                int_factory = make_int
                float_factory = make_float
                cond = False
                if cond:
                    value = int_factory()
                else:
                    value = float_factory()
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = getattr(if_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_local_alias_call_return_variant_union"), 10)

    def test_match_branch_function_return_values_infer_variant_union(self):
        module, ir = compile_source("""
            def make_int() -> int64:
                return 4

            def make_float() -> float64:
                return 6.5

            def main() -> int64:
                subject = 1
                match subject:
                    case 0:
                        value = make_int()
                    case _:
                        value = make_float()
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = getattr(match_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_call_return_variant_union"), 10)

    def test_match_branch_function_alias_return_values_infer_variant_union(self):
        module, ir = compile_source("""
            def make_int() -> int64:
                return 4

            def make_float() -> float64:
                return 6.5

            int_factory = make_int
            float_factory = make_float

            def main() -> int64:
                subject = 0
                match subject:
                    case 0:
                        value = int_factory()
                    case _:
                        value = float_factory()
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = getattr(match_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_alias_call_return_variant_union"), 1)

    def test_if_branch_class_return_values_infer_variant_union(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 3

                def score(self) -> int64:
                    return self.value

            class B:
                def __init__(self):
                    self.value = 5

                def score(self) -> int64:
                    return self.value

            def make_a() -> A:
                return A()

            def make_b() -> B:
                return B()

            def main() -> int64:
                cond = False
                if cond:
                    value = make_a()
                else:
                    value = make_b()
                return value.score()
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = getattr(if_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[Unresolved(A), Unresolved(B)]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_class_return_variant_union"), 5)

    def test_if_branch_class_return_variant_union_destroys_return_source_and_active_member(self):
        module, ir = compile_source("""
            hits = 0

            class A:
                def __init__(self):
                    pass

                def __del__(self):
                    global hits
                    hits = hits + 10

            class B:
                def __init__(self):
                    pass

                def __del__(self):
                    global hits
                    hits = hits + 100

            def make_a() -> A:
                return A()

            def make_b() -> B:
                return B()

            def make() -> int64:
                cond = True
                if cond:
                    value = make_a()
                else:
                    value = make_b()
                return hits

            def main() -> int64:
                before = make()
                return before + hits
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_class_return_variant_dtor"), 30)

    def test_match_branch_class_return_values_infer_variant_union(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 3

                def score(self) -> int64:
                    return self.value

            class B:
                def __init__(self):
                    self.value = 5

                def score(self) -> int64:
                    return self.value

            def make_a() -> A:
                return A()

            def make_b() -> B:
                return B()

            def main() -> int64:
                subject = 0
                match subject:
                    case 0:
                        value = make_a()
                    case _:
                        value = make_b()
                return value.score()
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = getattr(match_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[Unresolved(A), Unresolved(B)]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_return_variant_union"), 3)

    def test_if_branch_container_return_values_infer_variant_union(self):
        module, ir = compile_source("""
            def make_list() -> list[int64]:
                return [1, 2]

            def make_dict() -> dict[str, int64]:
                return {"a": 7}

            def main() -> int64:
                cond = False
                if cond:
                    value = make_list()
                else:
                    value = make_dict()
                total = 0
                if isinstance(value, list[int64]):
                    total = total + 1
                if isinstance(value, dict[str, int64]):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = getattr(if_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[list[int64], dict[str, int64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_container_return_variant_union"), 10)

    def test_match_branch_container_return_values_infer_variant_union(self):
        module, ir = compile_source("""
            def make_list() -> list[int64]:
                return [1, 2]

            def make_set() -> set[int64]:
                return {3}

            def main() -> int64:
                subject = 1
                match subject:
                    case 0:
                        value = make_list()
                    case _:
                        value = make_set()
                total = 0
                if isinstance(value, list[int64]):
                    total = total + 1
                if isinstance(value, set[int64]):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = getattr(match_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[list[int64], set[int64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_container_return_variant_union"), 10)

    def test_if_branch_container_literals_infer_variant_union(self):
        module, ir = compile_source("""
            def main() -> int64:
                cond = False
                if cond:
                    value = [1, 2]
                else:
                    value = {"a": 3}
                total = 0
                if isinstance(value, list[int64]):
                    total = total + 1
                if isinstance(value, dict[str, int64]):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = getattr(if_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[list[int64], dict[str, int64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_container_literal_variant_union"), 10)

    def test_match_branch_container_literals_infer_variant_union(self):
        module, ir = compile_source("""
            def main() -> int64:
                subject = 1
                match subject:
                    case 0:
                        value = [1, 2]
                    case _:
                        value = {3}
                total = 0
                if isinstance(value, list[int64]):
                    total = total + 1
                if isinstance(value, set[int64]):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = getattr(match_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[list[int64], set[int64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_container_literal_variant_union"), 10)

    def test_if_branch_tuple_literals_infer_variant_union(self):
        module, ir = compile_source("""
            def main() -> int64:
                cond = False
                if cond:
                    value = (1, 2)
                else:
                    value = (3.5, 4.5)
                total = 0
                if isinstance(value, tuple[int64, int64]):
                    total = total + 1
                if isinstance(value, tuple[float64, float64]):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = getattr(if_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[tuple[int64, int64], tuple[float64, float64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_tuple_literal_variant_union"), 10)

    def test_match_branch_tuple_literals_infer_variant_union(self):
        module, ir = compile_source("""
            def main() -> int64:
                subject = 0
                match subject:
                    case 0:
                        value = (1, True)
                    case _:
                        value = (2.5, False)
                total = 0
                if isinstance(value, tuple[int64, bool]):
                    total = total + 1
                if isinstance(value, tuple[float64, bool]):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = getattr(match_stmt, "_predeclare_variant_union_decls")[0]
        self.assertEqual(repr(decl.resolved_type), "variant[tuple[int64, bool], tuple[float64, bool]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_literal_variant_union"), 1)

    def test_tuple_literal_variant_union_rejects_owned_members(self):
        with self.assertRaisesRegex(ModuleLoadError, r"Cannot assign B to A"):
            compile_source("""
                class A:
                    def __init__(self):
                        pass

                class B:
                    def __init__(self):
                        pass

                def main() -> int64:
                    cond = True
                    if cond:
                        value = (A(), 1)
                    else:
                        value = (B(), 2)
                    return 0
            """)

    def test_container_literal_variant_union_requires_typed_elements(self):
        with self.assertRaisesRegex(ModuleLoadError, r"Cannot assign set\[int64\] to list\[Unresolved\(\?\)\]"):
            compile_source("""
                def main() -> int64:
                    cond = True
                    if cond:
                        value = []
                    else:
                        value = {1}
                    return 0
            """)

    def test_container_variant_assignment_and_scope_exit_destroy_active_member(self):
        module, ir = compile_source("""
            def make_list() -> list[int64]:
                return [1, 2]

            def make_set() -> set[int64]:
                return {3}

            def main() -> int64:
                value: variant[list[int64], set[int64]] = make_list()
                value = make_set()
                if isinstance(value, set[int64]):
                    return 1
                return 0
        """)

        self.assertIn("variant_destroy_member_0", ir)
        self.assertIn("variant_destroy_member_1", ir)
        self.assertIn('call void @"cy_list_free"', ir)
        self.assertIn('call void @"cy_set_free"', ir)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "container_variant_reassign_cleanup"), 1)

    def test_variant_class_value_member_explicit_constructor_runs(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 3

            class B:
                def __init__(self):
                    self.value = 5

            def main() -> int64:
                value: variant[A, B] = variant[A, B](B())
                if isinstance(value, B):
                    return 5
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_class_value_explicit"), 5)

    def test_variant_class_value_member_destructor_runs_on_scope_exit(self):
        module, ir = compile_source("""
            counter: int64 = 0

            class A:
                def __init__(self):
                    pass

                def __del__(self):
                    global counter
                    counter = counter + 10

            class B:
                def __init__(self):
                    pass

                def __del__(self):
                    global counter
                    counter = counter + 20

            def make():
                value: variant[A, B] = B()

            def main() -> int64:
                make()
                return counter
        """)

        self.assertIn('call void @"B____del__"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_class_value_dtor"), 20)

    def test_variant_class_value_assignment_destroys_previous_member(self):
        module, ir = compile_source("""
            counter: int64 = 0

            class A:
                def __init__(self):
                    pass

                def __del__(self):
                    global counter
                    counter = counter + 10

            class B:
                def __init__(self):
                    pass

                def __del__(self):
                    global counter
                    counter = counter + 20

            def main() -> int64:
                value: variant[A, B] = A()
                value = B()
                before_exit = counter
                return before_exit
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_class_value_reassign"), 10)

    def test_variant_class_value_parameter_is_destroyed_on_callee_exit(self):
        module, ir = compile_source("""
            counter: int64 = 0

            class A:
                def __init__(self):
                    pass

                def __del__(self):
                    global counter
                    counter = counter + 10

            class B:
                def __init__(self):
                    pass

                def __del__(self):
                    global counter
                    counter = counter + 20

            def take(value: variant[A, B]):
                pass

            def main() -> int64:
                take(A())
                return counter
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_class_value_param_dtor"), 10)

    def test_variant_class_value_global_is_destroyed_before_main_return(self):
        module, ir = compile_source("""
            counter: int64 = 0

            class A:
                def __init__(self):
                    pass

                def __del__(self):
                    global counter
                    counter = counter + 10

            class B:
                def __init__(self):
                    pass

                def __del__(self):
                    global counter
                    counter = counter + 20

            value: variant[A, B] = B()

            def main() -> int64:
                return counter
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('call void @"B____del__"', main_ir)

    def test_variant_class_value_method_dispatch_returns_active_member_result(self):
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
                value: variant[A, B] = B()
                return value.score()
        """)

        self.assertIn("variant_member_addr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_class_value_method"), 5)

    def test_variant_class_value_mutating_method_updates_stored_member(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 1

                def bump(self):
                    self.value = self.value + 10

                def score(self) -> int64:
                    return self.value

            class B:
                def __init__(self):
                    self.value = 2

                def bump(self):
                    self.value = self.value + 20

                def score(self) -> int64:
                    return self.value

            def main() -> int64:
                value: variant[A, B] = B()
                value.bump()
                return value.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_class_value_mutating_method"), 22)

    def test_variant_class_value_method_dispatch_requires_all_members_to_have_method(self):
        with self.assertRaisesRegex(ModuleLoadError, "variant member .*B.* has no method score"):
            compile_source("""
                class A:
                    def __init__(self):
                        pass

                    def score(self) -> int64:
                        return 3

                class B:
                    def __init__(self):
                        pass

                def main() -> int64:
                    value: variant[A, B] = A()
                    return value.score()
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

    def test_delayed_local_must_be_assigned_before_use(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    return value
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

    def test_class_alias_can_construct_and_annotate_values(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self):
                    self.score = 7

            DogAlias = Dog

            def main() -> int64:
                first = DogAlias()
                second: DogAlias = Dog()
                return first.score * 10 + second.score
        """)

        main = function(module, "main")
        alias = next(decl for decl in module.declarations if isinstance(decl, HirVarDecl) and decl.name == "DogAlias")
        self.assertEqual(getattr(alias, "_class_alias").name, "Dog")
        second = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "second")
        self.assertEqual(repr(second.resolved_type), "Unresolved(Dog)")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_alias_construct_annotate"), 77)

    def test_local_class_alias_can_construct_and_annotate_values(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self):
                    self.score = 6

            def main() -> int64:
                DogAlias = Dog
                first = DogAlias()
                second: DogAlias = Dog()
                return first.score * 10 + second.score
        """)

        main = function(module, "main")
        alias = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "DogAlias")
        self.assertEqual(getattr(alias, "_class_alias").name, "Dog")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_class_alias_construct_annotate"), 66)

    def test_local_class_alias_does_not_leak_to_other_functions(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Dog:
                    def __init__(self):
                        pass

                def define_alias() -> int64:
                    DogAlias = Dog
                    return 0

                def main() -> int64:
                    d: DogAlias = Dog()
                    return define_alias()
            """)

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

    def test_unannotated_function_cannot_return_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def helper():
                    return 1

                def main() -> int64:
                    helper()
                    return 0
            """)

    def test_function_alias_can_be_stored_as_runtime_value(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def main() -> int64:
                f = inc
                g = f
                return g(6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_alias_runtime_store"), 7)

    def test_function_alias_can_be_passed_as_runtime_value(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def apply(f: callable[[int64], int64], value: int64) -> int64:
                return f(value)

            def main() -> int64:
                f = inc
                return apply(f, 6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_alias_runtime_arg"), 7)

    def test_function_alias_can_be_returned_as_runtime_value(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def choose() -> callable[[int64], int64]:
                return inc

            def main() -> int64:
                f = choose()
                return f(6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_alias_runtime_return"), 7)

    def test_function_value_call_propagates_builtin_exception(self):
        module, ir = compile_source("""
            def fail(x: int64) -> int64:
                raise ValueError("bad")
                return x

            def apply(f: callable[[int64], int64], value: int64) -> int64:
                return f(value)

            def main() -> int64:
                f = fail
                try:
                    return apply(f, 6)
                except ValueError as e:
                    return len(e.message)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_value_exception"), 3)

    def test_function_value_can_be_stored_in_list_and_called(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def main() -> int64:
                funcs: list[callable[[int64], int64]] = [inc]
                f = funcs[0]
                return f(6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_value_list_call"), 7)

    def test_function_value_from_list_propagates_builtin_exception(self):
        module, ir = compile_source("""
            def fail(x: int64) -> int64:
                raise ValueError("bad")
                return x

            def main() -> int64:
                funcs: list[callable[[int64], int64]] = [fail]
                f = funcs[0]
                try:
                    return f(6)
                except ValueError as e:
                    return len(e.message)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_value_list_exception"), 3)

    def test_function_value_can_be_stored_in_tuple_and_called(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def dec(x: int64) -> int64:
                return x - 1

            def main() -> int64:
                funcs = (inc, dec)
                f = funcs[0]
                g = funcs[1]
                return f(6) * 10 + g(6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_value_tuple_call"), 75)

    def test_no_capture_lambda_can_be_returned_as_runtime_value(self):
        module, ir = compile_source("""
            def choose() -> callable[[int64], int64]:
                return lambda (x: int64): x + 1

            def main() -> int64:
                f = choose()
                return f(6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_runtime_return"), 7)

    def test_no_capture_lambda_can_be_passed_as_runtime_value(self):
        module, ir = compile_source("""
            def apply(f: callable[[int64], int64], value: int64) -> int64:
                return f(value)

            def main() -> int64:
                return apply(lambda (x: int64): x + 1, 6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_runtime_arg"), 7)

    def test_no_capture_lambda_can_be_stored_in_list_and_called(self):
        module, ir = compile_source("""
            def main() -> int64:
                funcs: list[callable[[int64], int64]] = [lambda (x: int64): x + 1]
                f = funcs[0]
                return f(6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_runtime_list_call"), 7)

    def test_no_capture_local_function_can_be_returned_as_runtime_value(self):
        module, ir = compile_source("""
            def choose() -> callable[[int64], int64]:
                def inc(x: int64) -> int64:
                    return x + 1
                return inc

            def main() -> int64:
                f = choose()
                return f(6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_function_runtime_return"), 7)

    def test_no_capture_local_function_can_be_passed_as_runtime_value(self):
        module, ir = compile_source("""
            def apply(f: callable[[int64], int64], value: int64) -> int64:
                return f(value)

            def main() -> int64:
                def inc(x: int64) -> int64:
                    return x + 1
                return apply(inc, 6)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_function_runtime_arg"), 7)

    def test_value_capturing_local_function_can_escape_as_runtime_value(self):
        module, ir = compile_source("""
            def make() -> callable[[int64], int64]:
                base = 10
                def add(x: int64) -> int64:
                    return x + base
                return add

            def main() -> int64:
                f = make()
                return f(1)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_local_function_runtime_return"), 11)

    def test_ref_capturing_local_function_can_escape_inside_live_scope(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                def add(x: int64) -> int64:
                    return x + ref(base)()
                f: callable[[int64], int64] = add
                first = f(1)
                base = 20
                second = f(1)
                return first * 100 + second
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_capturing_local_function_runtime_live_scope"), 1121)

    def test_ref_capturing_local_function_can_be_passed_inside_live_scope(self):
        module, ir = compile_source("""
            def apply(f: callable[[int64], int64], value: int64) -> int64:
                return f(value)

            def main() -> int64:
                base = 10
                def add(x: int64) -> int64:
                    return x + ref(base)()
                first = apply(add, 1)
                base = 20
                second = apply(add, 1)
                return first * 100 + second
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_capturing_local_function_runtime_arg_live_scope"), 1121)

    def test_ref_capturing_local_function_cannot_be_returned(self):
        with self.assertRaisesRegex(ModuleLoadError, "captures local variable\\(s\\) by reference: count"):
            compile_source("""
                def make_counter() -> callable[[], int64]:
                    count = 0
                    def inc() -> int64:
                        nonlocal count
                        count = count + 1
                        return count
                    return inc

                def main() -> int64:
                    counter = make_counter()
                    return counter()
            """)

    def test_ref_capturing_lambda_cannot_be_returned(self):
        with self.assertRaisesRegex(ModuleLoadError, "captures local variable\\(s\\) by reference: count"):
            compile_source("""
                def make_counter() -> callable[[], int64]:
                    count = 0
                    return lambda: ref(count)()

                def main() -> int64:
                    counter = make_counter()
                    return counter()
            """)

    def test_ref_capturing_callable_cannot_be_stored_in_list(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot store runtime callable .* in a container"):
            compile_source("""
                def main() -> int64:
                    base = 10
                    def add(x: int64) -> int64:
                        return x + ref(base)()
                    funcs: list[callable[[int64], int64]] = [add]
                    f = funcs[0]
                    return f(1)
            """)

    def test_ref_capturing_callable_cannot_be_stored_in_tuple(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot store runtime callable .* in a container"):
            compile_source("""
                def main() -> int64:
                    base = 10
                    def add(x: int64) -> int64:
                        return x + ref(base)()
                    funcs: tuple[callable[[int64], int64]] = (add,)
                    f = funcs[0]
                    return f(1)
            """)

    def test_ref_capturing_callable_cannot_be_stored_in_dict_value(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot store runtime callable .* in a container"):
            compile_source("""
                def main() -> int64:
                    base = 10
                    def add(x: int64) -> int64:
                        return x + ref(base)()
                    funcs: dict[int64, callable[[int64], int64]] = {1: add}
                    f = funcs[1]
                    return f(1)
            """)

    def test_value_capturing_local_function_can_escape_in_callable_list(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                def add(x: int64) -> int64:
                    return x + base
                funcs: list[callable[[int64], int64]] = [add]
                f = funcs[0]
                return f(1)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_local_function_runtime_list"), 11)

    def test_value_capturing_lambda_can_escape_as_runtime_value(self):
        module, ir = compile_source("""
            def make() -> callable[[int64], int64]:
                base = 10
                return lambda (x: int64): x + base

            def main() -> int64:
                add = make()
                return add(1)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_lambda_runtime_value"), 11)

    def test_value_capturing_callable_env_is_freed_on_scope_exit(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                f: callable[[int64], int64] = lambda (x: int64): x + base
                return f(1)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("callable_free_env", main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_env_cleanup"), 11)

    def test_value_capturing_callable_env_is_freed_on_exception_cleanup(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise ValueError
                return 0

            def main() -> int64:
                try:
                    base = 10
                    f: callable[[int64], int64] = lambda (x: int64): x + base
                    fail()
                    return f(1)
                except ValueError:
                    return 7
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup")
        self.assertIn("callable_free_env", cleanup_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_env_exception_cleanup"), 7)

    def test_value_capturing_callable_env_in_list_is_freed_on_cleanup(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                funcs: list[callable[[int64], int64]] = [lambda (x: int64): x + base]
                f = funcs[0]
                return f(1)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("list_cleanup", main_ir)
        self.assertIn("callable_free_env", main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_list_env_cleanup"), 11)

    def test_value_capturing_callable_env_in_dict_value_is_freed_on_cleanup(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                funcs: dict[int64, callable[[int64], int64]] = {1: lambda (x: int64): x + base}
                f = funcs[1]
                return f(1)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("dict_cleanup", main_ir)
        self.assertIn("callable_free_env", main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_dict_value_env_cleanup"), 11)

    def test_value_capturing_callable_is_rejected_as_dict_key(self):
        with self.assertRaisesRegex(ModuleLoadError, "dict key callable type .* is not hashable"):
            compile_source("""
            def main() -> int64:
                base = 10
                f: callable[[int64], int64] = lambda (x: int64): x + base
                scores: dict[callable[[int64], int64], int64] = {f: 1}
                return scores[f] + f(1)
        """)

    def test_value_capturing_callable_is_rejected_as_set_element(self):
        with self.assertRaisesRegex(ModuleLoadError, "set element callable type .* is not hashable"):
            compile_source("""
            def main() -> int64:
                base = 10
                f: callable[[int64], int64] = lambda (x: int64): x + base
                funcs: set[callable[[int64], int64]] = {f}
                if f not in funcs:
                    return 0
                return f(1)
        """)

    def test_function_value_is_rejected_as_dict_key(self):
        with self.assertRaisesRegex(ModuleLoadError, "dict key callable type .* is not hashable"):
            compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def dec(x: int64) -> int64:
                return x - 1

            def main() -> int64:
                scores: dict[callable[[int64], int64], int64] = {inc: 10}
                scores[dec] = 20
                if inc not in scores:
                    return 0
                if dec not in scores:
                    return 0
                return scores[inc] + scores[dec]
        """)

    def test_function_value_is_rejected_as_set_element(self):
        with self.assertRaisesRegex(ModuleLoadError, "set element callable type .* is not hashable"):
            compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def dec(x: int64) -> int64:
                return x - 1

            def main() -> int64:
                funcs: set[callable[[int64], int64]] = {inc}
                funcs.add(dec)
                funcs.add(inc)
                if inc not in funcs:
                    return 0
                if dec not in funcs:
                    return 0
                return len(funcs)
        """)
