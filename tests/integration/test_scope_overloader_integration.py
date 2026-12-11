import os
import tempfile
import textwrap
import unittest
from functools import partial

from cyc.compiler import compile_file as _compile_file
from cyc.grammar.lexer import parse
from cyc.hir.builder import HirBuilder
from cyc.hir.decorators import decorators_mark_const_method, function_decorator_binding_mode, import_decorator_binding_mode
from cyc.hir.module_imports import select_imports
from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.hir.nodes import HirCall, HirExprStmt, HirFunction, HirLiteral, HirNameRef, HirPrimitiveType, HirReturn
from cyc.support import jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import ir_function
from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider


# Overload resolution assertions in this suite depend on legacy typed-pointer IR symbol shapes.
compile_file = partial(
    _compile_file,
    ir_backend_provider=create_test_ir_backend_provider(),
)


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEMO = os.path.join(ROOT, "examples", "overload_model", "scope_sensitive.cy")
IMPORT_A = os.path.join(ROOT, "examples", "overload_model", "import_user_a.cy")
IMPORT_B = os.path.join(ROOT, "examples", "overload_model", "import_user_b.cy")
IMPORT_OVERLOAD_USER = os.path.join(ROOT, "examples", "overload_model", "import_overload_user.cy")
IMPORT_OVERLOAD_ALIAS = os.path.join(ROOT, "examples", "overload_model", "import_overload_alias.cy")
IMPORT_ORDER_USER = os.path.join(ROOT, "examples", "overload_model", "import_order_user.cy")
MODULE_WISE_SELF_CALL = os.path.join(ROOT, "examples", "overload_model", "module_wise_self_call.cy")
INHERITED_METHOD_LATEST = os.path.join(ROOT, "examples", "overload_model", "inherited_method_latest.cy")
GENERIC_CONSTRAINT_LATEST = os.path.join(ROOT, "examples", "overload_model", "generic_constraint_latest.cy")
IMPORT_CYCLE_A = os.path.join(ROOT, "examples", "overload_model", "import_cycle_a.cy")


def function(module, name):
    for decl in module.declarations:
        if isinstance(decl, HirFunction) and (decl.source_name or decl.name) == name and decl.name == name:
            return decl
    raise AssertionError(f"missing function {name}")


def returned_call(func):
    stmt = func.body[0]
    if not isinstance(stmt, HirReturn):
        raise AssertionError(f"{func.name} first statement is not return")
    return stmt.value


def collect_calls(expr):
    calls = []
    if isinstance(expr, HirCall):
        calls.append(expr)
        for arg in expr.args:
            calls.extend(collect_calls(arg))
        for arg in expr.kwargs.values():
            calls.extend(collect_calls(arg))
    elif hasattr(expr, "left") and hasattr(expr, "right"):
        calls.extend(collect_calls(expr.left))
        calls.extend(collect_calls(expr.right))
    return calls


def type_name(t):
    if isinstance(t, HirPrimitiveType):
        return t.kind.name.lower()
    return t.name


class ScopeOverloaderIntegrationTests(unittest.TestCase):
    def test_print_none_return_lowers_to_void(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def main() -> int64:
                        print("Hello, Cy!")
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn('define void @"print__va_1_str"', ir)
        self.assertIn("ret void", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "print_none_return"), 0)

    def test_print_varargs_keywords_are_consumed_by_specialization(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def main() -> int64:
                        print("Hello", True, "Cy", 42, sep="-", end="!\\n")
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("print__va_4_str_bool_str_int64__kw_end_str_sep_str", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "print_varargs_keywords"), 0)

    def test_time_builtin_module_import_runs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from time import time

                    def main() -> int64:
                        start: float64 = time()
                        end: float64 = time()
                        if end < start:
                            return 1
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn('declare double @"_time"()', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "time_builtin_module"), 0)

    def test_time_private_runtime_symbol_is_not_exported(self):
        source = textwrap.dedent("""
            from time import _time

            def main() -> int64:
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            user_path = os.path.join(tmpdir, "user.cy")
            with open(user_path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Module time has no exported symbol _time", str(err.exception))

    def test_time_private_runtime_symbol_is_not_global(self):
        source = textwrap.dedent("""
            def main() -> int64:
                value: float64 = _time()
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            user_path = os.path.join(tmpdir, "user.cy")
            with open(user_path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Undefined name: _time", str(err.exception))

    def test_demo_resolves_final_overload_sets(self):
        module = load_semantic_hir(
            DEMO,
            search_paths=[os.path.dirname(DEMO), ROOT],
            compiled={},
            include_entry_declarations=True,
        )

        before = function(module, "before_overwrite")
        before_calls = [
            c for c in collect_calls(returned_call(before))
            if isinstance(c.callee, HirNameRef) and c.callee.name == "pick"
        ]
        self.assertEqual([c.resolved_func.name for c in before_calls], ["pick__ov3"])

        after = function(module, "after_overwrite")
        after_calls = [
            c for c in collect_calls(returned_call(after))
            if isinstance(c.callee, HirNameRef) and c.callee.name == "pick"
        ]
        self.assertEqual([c.resolved_func.name for c in after_calls], ["pick__ov3"])

        after_new = function(module, "after_new_overload")
        call = returned_call(after_new)
        self.assertIsInstance(call, HirCall)
        self.assertEqual(call.resolved_func.name, "pick__ov4")

        nested = function(module, "nested_scope")
        nested_func = next(stmt for stmt in nested.body if isinstance(stmt, HirFunction))
        self.assertEqual(nested_func.source_name, "scoped")
        self.assertTrue(nested_func.is_local_function)
        self.assertNotIn("scoped", nested.scope.overloads)
        return_stmt = next(stmt for stmt in nested.body if isinstance(stmt, HirReturn))
        nested_call = return_stmt.value
        self.assertIsInstance(nested_call, HirCall)
        self.assertEqual(nested_call.resolved_func.source_name, "scoped")
        self.assertIs(nested_call.resolved_func, nested_func)

    def test_demo_compiles_to_ir_with_selected_symbols(self):
        ir = compile_file(DEMO, search_paths=[os.path.dirname(DEMO), ROOT], compiled={})
        self.assertIn('call i64 @"pick__ov3"', ir)
        self.assertIn('call i64 @"pick__ov4"', ir)

    def test_inherited_method_latest_demo_compiles_and_selects_child_method(self):
        module = load_semantic_hir(
            INHERITED_METHOD_LATEST,
            search_paths=[os.path.dirname(INHERITED_METHOD_LATEST), ROOT],
            compiled={},
            include_entry_declarations=True,
        )

        main = function(module, "main")
        child = next(decl for decl in module.declarations if getattr(decl, "name", None) == "Child")
        child_value = next(
            member for member in child.members
            if isinstance(member, HirFunction) and member.source_name == "value"
        )
        call = next(stmt.value for stmt in main.body if isinstance(stmt, HirReturn))
        self.assertIs(call.resolved_func, child_value)

        ir = compile_file(INHERITED_METHOD_LATEST, search_paths=[os.path.dirname(INHERITED_METHOD_LATEST), ROOT], compiled={})
        self.assertRegex(ir, r'(call|invoke) i64 @"Child__value__ov1"\(\{i64\}\* %"c_addr", i64 1, i64 1\)')

    def test_inherited_method_can_fallback_to_base_candidate(self):
        source = textwrap.dedent("""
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
                def value(self, x: int64, y: int64) -> int64:
                    return 2

            def main() -> int64:
                c = Child()
                return c.value(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "inherited_method_fallback.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )
            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        base = next(decl for decl in module.declarations if getattr(decl, "name", None) == "Base")
        base_value = next(
            member for member in base.members
            if isinstance(member, HirFunction) and member.source_name == "value"
        )
        call = next(stmt.value for stmt in function(module, "main").body if isinstance(stmt, HirReturn))
        self.assertIs(call.resolved_func, base_value)
        self.assertRegex(ir, r'(call|invoke) i64 @"Base__value__ov1"\(\{i64\}\* %"c_addr", i64 1\)')

    def test_generic_constraint_latest_demo_compiles_and_filters_candidates(self):
        module = load_semantic_hir(
            GENERIC_CONSTRAINT_LATEST,
            search_paths=[os.path.dirname(GENERIC_CONSTRAINT_LATEST), ROOT],
            compiled={},
            include_entry_declarations=True,
        )

        use_int = returned_call(function(module, "use_int"))
        use_fallback = returned_call(function(module, "use_fallback"))
        self.assertTrue(use_int.resolved_func.name.startswith("pick__ov2"))
        self.assertTrue(use_fallback.resolved_func.name.startswith("fallback__ov1"))

        ir = compile_file(GENERIC_CONSTRAINT_LATEST, search_paths=[os.path.dirname(GENERIC_CONSTRAINT_LATEST), ROOT], compiled={})
        self.assertIn('define i64 @"main"', ir)

    def test_imported_overload_can_be_extended_per_importer(self):
        compiled = {}
        module_a = load_semantic_hir(
            IMPORT_A,
            search_paths=[os.path.dirname(IMPORT_A), ROOT],
            compiled=compiled,
            include_entry_declarations=True,
        )
        module_b = load_semantic_hir(
            IMPORT_B,
            search_paths=[os.path.dirname(IMPORT_B), ROOT],
            compiled=compiled,
            include_entry_declarations=True,
        )

        self.assertIn("mix", module_a.scope.imports)
        self.assertIn("mix", module_b.scope.imports)
        self.assertIsNot(module_a.scope.overloads["mix"], module_b.scope.overloads["mix"])

        calls_a = [
            c for c in collect_calls(returned_call(function(module_a, "main")))
            if isinstance(c.callee, HirNameRef) and c.callee.name == "mix"
        ]
        calls_b = [
            c for c in collect_calls(returned_call(function(module_b, "main")))
            if isinstance(c.callee, HirNameRef) and c.callee.name == "mix"
        ]

        self.assertEqual([c.resolved_func.source_name for c in calls_a], ["mix", "mix"])
        self.assertEqual([c.resolved_func.source_name for c in calls_b], ["mix", "mix"])
        self.assertTrue(calls_a[0].resolved_func.name.startswith("import_base__"))
        self.assertTrue(calls_b[0].resolved_func.name.startswith("import_base__"))
        self.assertEqual(type_name(calls_a[1].resolved_func.params[0].type_annotation), "str")
        self.assertEqual(type_name(calls_b[1].resolved_func.params[0].type_annotation), "bool")

    def test_decorated_import_merges_same_name_overloads_from_multiple_modules(self):
        module = load_semantic_hir(
            IMPORT_OVERLOAD_USER,
            search_paths=[os.path.dirname(IMPORT_OVERLOAD_USER), ROOT],
            compiled={},
            include_entry_declarations=True,
        )

        foo_overloads = module.scope.lookup_overloads("foo")
        boo_overloads = module.scope.lookup_overloads("boo")
        self.assertEqual([type_name(f.params[0].type_annotation) for f in foo_overloads.funcs], ["str", "float64", "bool"])
        self.assertEqual([type_name(f.params[0].type_annotation) for f in boo_overloads.funcs], ["int64", "bool"])
        self.assertEqual([source.source_module.name for source in foo_overloads.imported_from], ["import_overload_a", "import_overload_b"])
        self.assertEqual([source.source_name for source in foo_overloads.imported_from], ["foo", "foo"])
        self.assertEqual([source.source_module.name for source in boo_overloads.imported_from], ["import_overload_a", "import_overload_b"])

        main_return = next(stmt.value for stmt in function(module, "main").body if isinstance(stmt, HirReturn))
        calls = [c for c in collect_calls(main_return) if isinstance(c.callee, HirNameRef)]
        selected = [
            type_name(c.resolved_func.params[0].type_annotation)
            for c in calls
            if c.callee.name in {"foo", "boo"}
        ]
        self.assertEqual(selected, ["str", "float64", "bool", "int64", "bool"])

        ir = compile_file(IMPORT_OVERLOAD_USER, search_paths=[os.path.dirname(IMPORT_OVERLOAD_USER), ROOT], compiled={})
        self.assertIn('define i64 @"main"', ir)

    def test_decorated_import_alias_demo_compiles(self):
        ir = compile_file(IMPORT_OVERLOAD_ALIAS, search_paths=[os.path.dirname(IMPORT_OVERLOAD_ALIAS), ROOT], compiled={})
        self.assertIn('define i64 @"main"', ir)

    def test_import_order_demo_compiles_and_uses_later_imported_overload(self):
        module = load_semantic_hir(
            IMPORT_ORDER_USER,
            search_paths=[os.path.dirname(IMPORT_ORDER_USER), ROOT],
            compiled={},
            include_entry_declarations=True,
        )

        main_return = next(stmt.value for stmt in function(module, "main").body if isinstance(stmt, HirReturn))
        calls = [c for c in collect_calls(main_return) if isinstance(c.callee, HirNameRef) and c.callee.name == "choose"]
        self.assertEqual(calls[0].resolved_func.source_name, "choose")
        self.assertEqual(len(calls[0].resolved_func.params), 2)

        ir = compile_file(IMPORT_ORDER_USER, search_paths=[os.path.dirname(IMPORT_ORDER_USER), ROOT], compiled={})
        self.assertIn('define i64 @"main"', ir)

    def test_decorated_import_alias_overloads_under_local_name(self):
        base_source = textwrap.dedent("""
            def foo1(x: str) -> int64:
                return 10

            def boo1(x: float64) -> int64:
                return 20
        """)
        user_source = textwrap.dedent("""
            @overload
            from base import foo1 as foo, boo1 as boo

            @overload
            def foo(x: bool) -> int64:
                return 30

            def main() -> int64:
                return foo("x") + foo(True) + boo(1.0)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            module = load_semantic_hir(
                user_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        foo_overloads = module.scope.lookup_overloads("foo")
        boo_overloads = module.scope.lookup_overloads("boo")
        self.assertEqual([type_name(f.params[0].type_annotation) for f in foo_overloads.funcs], ["str", "bool"])
        self.assertEqual([type_name(f.params[0].type_annotation) for f in boo_overloads.funcs], ["float64"])

        main_return = next(stmt.value for stmt in function(module, "main").body if isinstance(stmt, HirReturn))
        calls = [c for c in collect_calls(main_return) if isinstance(c.callee, HirNameRef)]
        self.assertEqual(
            [type_name(c.resolved_func.params[0].type_annotation) for c in calls if c.callee.name in {"foo", "boo"}],
            ["str", "bool", "float64"],
        )

    def test_empty_overload_import_decorator_call_overloads_under_local_name(self):
        base_source = textwrap.dedent("""
            def foo1(x: str) -> int64:
                return 10
        """)
        user_source = textwrap.dedent("""
            @overload()
            from base import foo1 as foo

            @overload
            def foo(x: bool) -> int64:
                return 30

            def main() -> int64:
                return foo("x") + foo(True)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            module = load_semantic_hir(
                user_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

            ir = compile_file(user_path, search_paths=[tmpdir, ROOT], compiled={})

        foo_overloads = module.scope.lookup_overloads("foo")
        self.assertEqual([type_name(f.params[0].type_annotation) for f in foo_overloads.funcs], ["str", "bool"])
        self.assertIn('define i64 @"main"', ir)

    def test_empty_function_decorator_calls_are_rejected(self):
        source = textwrap.dedent("""
            @overload()
            def foo(x: int64) -> int64:
                return x

            def main() -> int64:
                return foo(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "empty_overload_function_decorator.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@overload decorator does not accept arguments", str(err.exception))

        source = textwrap.dedent("""
            class Box:
                @overload()
                def foo(self, x: int64) -> int64:
                    return x

            def main() -> int64:
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "empty_overload_method_decorator.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@overload decorator does not accept arguments", str(err.exception))

        source = textwrap.dedent("""
            class Box:
                @staticmethod()
                def foo(x: int64) -> int64:
                    return x

            def main() -> int64:
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "empty_staticmethod_decorator.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@staticmethod decorator does not accept arguments", str(err.exception))

        source = textwrap.dedent("""
            class Box:
                @const()
                def foo(self) -> int64:
                    return 1

            def main() -> int64:
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "empty_const_decorator.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@const decorator does not accept arguments", str(err.exception))

    def test_overload_namespace_import_is_rejected(self):
        source = textwrap.dedent("""
            @overload
            import base

            def main() -> int64:
                return 0
        """)
        base_source = textwrap.dedent("""
            def foo(x: int64) -> int64:
                return 1
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@overload import module does not import any functions", str(err.exception))

    def test_unknown_import_decorator_is_rejected(self):
        source = textwrap.dedent("""
            @custom
            from base import foo

            def main() -> int64:
                return foo(1)
        """)
        base_source = textwrap.dedent("""
            def foo(x: int64) -> int64:
                return x
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Unsupported import decorator @custom", str(err.exception))

    def test_missing_import_module_is_rejected_even_when_unused(self):
        source = textwrap.dedent("""
            from missing_module import value

            def main() -> int64:
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            user_path = os.path.join(tmpdir, "user.cy")
            with open(user_path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Import module not found: missing_module", str(err.exception))

    def test_missing_explicit_import_symbol_is_rejected_even_when_unused(self):
        base_source = textwrap.dedent("""
            def existing() -> int64:
                return 1
        """)
        user_source = textwrap.dedent("""
            from base import missing

            def main() -> int64:
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Module base has no exported symbol missing", str(err.exception))

    def test_overload_import_of_non_function_is_rejected_even_when_unused(self):
        base_source = textwrap.dedent("""
            value: int64 = 1
        """)
        user_source = textwrap.dedent("""
            @overload
            from base import value

            def main() -> int64:
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@overload from base import value requires a function symbol", str(err.exception))

    def test_overload_import_decorator_arguments_are_rejected(self):
        source = textwrap.dedent("""
            @overload("base")
            from base import foo

            def main() -> int64:
                return foo(1)
        """)
        base_source = textwrap.dedent("""
            def foo(x: int64) -> int64:
                return x
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@overload import decorator does not accept arguments", str(err.exception))

    def test_unknown_function_decorator_is_rejected(self):
        source = textwrap.dedent("""
            @custom
            def foo(x: int64) -> int64:
                return x

            def main() -> int64:
                return foo(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "unknown_function_decorator.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Unsupported module function decorator @custom", str(err.exception))

    def test_const_decorator_is_rejected_on_module_function(self):
        source = textwrap.dedent("""
            @const
            def foo(x: int64) -> int64:
                return x

            def main() -> int64:
                return foo(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "const_module_function.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@const decorator is not supported on module function foo", str(err.exception))

    def test_staticmethod_decorator_is_rejected_on_local_function(self):
        source = textwrap.dedent("""
            def main() -> int64:
                @staticmethod
                def foo(x: int64) -> int64:
                    return x
                return foo(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "staticmethod_local_function.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@staticmethod decorator is not supported on local function foo", str(err.exception))

    def test_interface_decorator_is_allowed_on_module_function(self):
        source = textwrap.dedent("""
            @interface
            def foo(x: int64) -> int64:
                return x + 1

            def main() -> int64:
                return foo(41)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "interface_module_function.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})
            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertTrue(function(module, "foo").is_interface_abi)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_imported_keyed_class_interface_vref_uses_imported_surface(self):
        lib_source = textwrap.dedent("""
            class Readable:
                type Item

                @interface
                def get(self) -> Item: ...
        """)
        user_source = textwrap.dedent("""
            from lib import Readable

            class Box(Readable[Item = int64]):
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 42

            def main() -> int64:
                box = Box()
                return vref[Readable[Item = int64]](box).get()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            lib_path = os.path.join(tmpdir, "lib.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(lib_path, "w") as f:
                f.write(lib_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            ir = compile_file(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("__cy_vtable_Box_as_Readable__Item_int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_imported_generic_class_interface_vref_uses_imported_surface(self):
        lib_source = textwrap.dedent("""
            class Reader[T]:
                @interface
                def get(self) -> T: ...
        """)
        user_source = textwrap.dedent("""
            from lib import Reader

            class Box(Reader[int64]):
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 43

            def main() -> int64:
                box = Box()
                return vref[Reader[int64]](box).get()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            lib_path = os.path.join(tmpdir, "lib.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(lib_path, "w") as f:
                f.write(lib_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            ir = compile_file(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("__cy_vtable_Box_as_Reader__int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 43)

    def test_imported_hard_protocol_keyed_vref_uses_imported_surface(self):
        lib_source = textwrap.dedent("""
            class Readable(Protocol):
                type Item

                @interface
                def get(self) -> Item: ...
        """)
        user_source = textwrap.dedent("""
            from lib import Readable

            class Box(Readable[Item = int64]):
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 44

            def main() -> int64:
                box = Box()
                return vref[Readable[Item = int64]](box).get()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            lib_path = os.path.join(tmpdir, "lib.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(lib_path, "w") as f:
                f.write(lib_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            ir = compile_file(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("__cy_vtable_Box_as_Readable__Item_int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 44)

    def test_interface_decorator_is_rejected_on_local_function(self):
        source = textwrap.dedent("""
            def main() -> int64:
                @interface
                def foo(x: int64) -> int64:
                    return x
                return foo(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "interface_local_function.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@interface decorator is not supported on local function foo", str(err.exception))

    def test_interface_decorator_is_rejected_on_class(self):
        source = textwrap.dedent("""
            @interface
            class Box:
                def __init__(self):
                    self.value = 1

            def main() -> int64:
                b = Box()
                return b.value
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "interface_class_decorator.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@interface decorator is not supported on class Box", str(err.exception))

    def test_interface_decorator_rejects_arguments(self):
        source = textwrap.dedent("""
            class Box:
                @interface(1)
                def value(self) -> int64:
                    return 1

            def main() -> int64:
                b = Box()
                return b.value()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "interface_decorator_arguments.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@interface decorator does not accept arguments", str(err.exception))

    def test_staticmethod_instance_call_does_not_bind_self(self):
        source = textwrap.dedent("""
            class Box:
                def __init__(self):
                    self.value = 10

                @staticmethod
                def score(x: int64) -> int64:
                    return x + 1

            def main() -> int64:
                box = Box()
                return box.score(41)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "staticmethod_instance_call.cy")
            with open(path, "w") as f:
                f.write(source)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
        self.assertIn('invoke i64 @"Box__score"(i64 41', ir)
        self.assertNotIn('call i64 @"Box__score"({i64}* %"box_addr"', ir)
        self.assertIn('define i64 @"Box__score"(i64 %"x")', ir)
        score_ir = ir[ir.index('define i64 @"Box__score"'):ir.index('define i64 @"main"')]
        self.assertNotIn("__cy_legacy_exc_state", score_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_staticmethod_param_rewrite_comes_from_decorator_metadata(self):
        source = textwrap.dedent("""
            class Box:
                @staticmethod
                def score(self: int64, x: int64) -> int64:
                    return x + 1
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "staticmethod_hir_metadata.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        box = next(decl for decl in module.declarations if getattr(decl, "name", None) == "Box")
        score = next(member for member in box.members if getattr(member, "name", None) == "score")
        self.assertEqual([param.name for param in score.params], ["x"])

    def test_staticmethod_can_be_called_through_class_name(self):
        source = textwrap.dedent("""
            class Box:
                @staticmethod
                def score(x: int64) -> int64:
                    return x + 1

            def main() -> int64:
                return Box.score(41)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "staticmethod_class_call.cy")
            with open(path, "w") as f:
                f.write(source)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_const_staticmethod_conflict_comes_from_decorator_metadata(self):
        source = textwrap.dedent("""
            class Box:
                @staticmethod
                @const
                def score(self) -> int64:
                    return 1

            def main() -> int64:
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "const_staticmethod_conflict.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@const and @staticmethod cannot be combined on class method score", str(err.exception))

    def test_class_name_call_rejects_non_staticmethod(self):
        source = textwrap.dedent("""
            class Box:
                def value(self) -> int64:
                    return 1

            def main() -> int64:
                return Box.value()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_name_non_staticmethod_call.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Box.value is not a staticmethod", str(err.exception))

    def test_class_decorator_is_rejected_with_explicit_boundary(self):
        source = textwrap.dedent("""
            @custom
            class Box:
                def __init__(self):
                    self.value = 1

            def main() -> int64:
                b = Box()
                return b.value
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_decorator_boundary.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Unsupported class decorator @custom", str(err.exception))

    def test_known_function_decorator_is_rejected_on_class_via_registry(self):
        source = textwrap.dedent("""
            @staticmethod
            class Box:
                def __init__(self):
                    self.value = 1

            def main() -> int64:
                b = Box()
                return b.value
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "known_class_decorator_boundary.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@staticmethod decorator is not supported on class Box", str(err.exception))

    def test_repeated_overload_import_decorators_are_idempotent(self):
        source = textwrap.dedent("""
            @overload
            @overload
            from base import foo

            @overload
            def foo(x: bool) -> int64:
                return 30

            def main() -> int64:
                return foo(1) + foo(True)
        """)
        base_source = textwrap.dedent("""
            def foo(x: int64) -> int64:
                return 12
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                user_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )
            ir = compile_file(user_path, search_paths=[tmpdir, ROOT], compiled={})

        foo_overloads = module.scope.lookup_overloads("foo")
        self.assertEqual([type_name(f.params[0].type_annotation) for f in foo_overloads.funcs], ["int64", "bool"])
        parsed_base = HirBuilder("base").visit(parse(base_source))
        parsed_user = HirBuilder("user").visit(parse(source))
        _, resolved_imports = select_imports(parsed_base, parsed_user.imports[0])
        self.assertEqual(resolved_imports[0].mode, "append")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_import_decorator_call_metadata_is_preserved_in_hir(self):
        source = textwrap.dedent("""
            @custom("x", flag=True)
            from base import foo

            def main() -> int64:
                return 0
        """)
        module = HirBuilder("user").visit(parse(source))
        decorator = module.imports[0].decorator_calls[0]

        self.assertEqual(decorator.name, "custom")
        self.assertIsInstance(decorator.args[0], HirLiteral)
        self.assertEqual(decorator.args[0].value, "x")
        self.assertIn("flag", decorator.kwargs)

    def test_import_binding_mode_comes_from_decorator_metadata(self):
        source = textwrap.dedent("""
            @overload
            from base import foo
        """)
        module = HirBuilder("user").visit(parse(source))

        self.assertEqual(import_decorator_binding_mode(module.imports[0].decorator_calls), "append")

    def test_known_non_import_decorator_is_rejected_on_import(self):
        source = textwrap.dedent("""
            @staticmethod
            from base import foo

            def main() -> int64:
                return foo(1)
        """)
        base_source = textwrap.dedent("""
            def foo(x: int64) -> int64:
                return x
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Unsupported import decorator @staticmethod", str(err.exception))

    def test_plain_def_after_wildcard_import_restarts_local_overload_set(self):
        base_source = textwrap.dedent("""
            @overload
            def foo(x: float64) -> int64:
                return 1
        """)
        user_source = textwrap.dedent("""
            from base import *

            def foo(x: str) -> int64:
                return 2

            @overload
            def foo(x: bool) -> int64:
                return 3

            def local_str() -> int64:
                return foo("x")

            def local_bool() -> int64:
                return foo(True)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            module = load_semantic_hir(
                user_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        overloads = module.scope.overloads["foo"]
        self.assertEqual(overloads.imported_from, [])
        self.assertEqual([type_name(f.params[0].type_annotation) for f in overloads.funcs], ["str", "bool"])

        self.assertEqual(returned_call(function(module, "local_str")).resolved_func.source_name, "foo")
        self.assertEqual(type_name(returned_call(function(module, "local_str")).resolved_func.params[0].type_annotation), "str")
        self.assertEqual(type_name(returned_call(function(module, "local_bool")).resolved_func.params[0].type_annotation), "bool")

    def test_plain_def_after_wildcard_import_overwrites_import_for_all_calls(self):
        base_source = textwrap.dedent("""
            @overload
            def foo(x: float64) -> int64:
                return 1
        """)
        user_source = textwrap.dedent("""
            from base import *

            def foo(x: str) -> int64:
                return 2

            @overload
            def foo(x: bool) -> int64:
                return 3

            def main() -> int64:
                return foo("x")
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            module = load_semantic_hir(
                user_path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        main_call = returned_call(function(module, "main"))
        self.assertEqual(type_name(main_call.resolved_func.params[0].type_annotation), "str")
        overloads = module.scope.overloads["foo"]
        self.assertEqual([type_name(f.params[0].type_annotation) for f in overloads.funcs], ["str", "bool"])

    def test_namespace_import_exposes_public_names(self):
        base_source = textwrap.dedent("""
            def value() -> int64:
                return 42
        """)
        user_source = textwrap.dedent("""
            import base

            def main() -> int64:
                return base.value()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            ir = compile_file(user_path, search_paths=[tmpdir, ROOT], compiled={})

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "namespace_import_public"), 42)

    def test_namespace_import_union_parameter_calls_are_statically_specialized(self):
        base_source = textwrap.dedent("""
            def score(value: int64 | float64) -> int64:
                if isinstance(value, int64):
                    return 7
                return 8
        """)
        user_source = textwrap.dedent("""
            import base

            def main() -> int64:
                return base.score(1) * 10 + base.score(2.5)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            ir = compile_file(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertRegex(ir, r'define i64 @"score__[^"]*"\(i64 %"value"')
        self.assertRegex(ir, r'define i64 @"score__[^"]*"\(double %"value"')
        self.assertNotIn('define i64 @"score"(', ir)
        self.assertNotIn("variant_tag", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 78)

    def test_namespace_import_hides_private_names(self):
        base_source = textwrap.dedent("""
            def _secret() -> int64:
                return 13

            def value() -> int64:
                return 42
        """)
        user_source = textwrap.dedent("""
            import base

            def main() -> int64:
                return base._secret()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            with self.assertRaises(ModuleLoadError):
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

    def test_explicit_import_hides_private_names(self):
        base_source = textwrap.dedent("""
            def _secret() -> int64:
                return 13
        """)
        user_source = textwrap.dedent("""
            from base import _secret

            def main() -> int64:
                return _secret()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            with self.assertRaises(ModuleLoadError):
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

    def test_wildcard_import_hides_private_names(self):
        base_source = textwrap.dedent("""
            def _secret() -> int64:
                return 13

            def value() -> int64:
                return 42
        """)
        user_source = textwrap.dedent("""
            from base import *

            def main() -> int64:
                return _secret()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            base_path = os.path.join(tmpdir, "base.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(base_path, "w") as f:
                f.write(base_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            with self.assertRaises(ModuleLoadError):
                load_semantic_hir(user_path, search_paths=[tmpdir, ROOT], compiled={})

    def test_local_plain_function_can_shadow_module_overload(self):
        source = textwrap.dedent("""
            @overload
            def foo(x: int64) -> int64:
                return 1

            def main() -> int64:
                def foo(x: float64) -> int64:
                    return 2
                return foo(1.0)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "local_shadow.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        main = function(module, "main")
        local_func = next(stmt for stmt in main.body if isinstance(stmt, HirFunction))
        call = next(stmt.value for stmt in main.body if isinstance(stmt, HirReturn))
        self.assertIs(call.resolved_func, local_func)
        self.assertTrue(local_func.is_local_function)
        self.assertNotIn("foo", main.scope.overloads)

    def test_local_overload_function_is_rejected(self):
        source = textwrap.dedent("""
            def main() -> int64:
                @overload
                def foo(x: int64) -> int64:
                    return 1
                return foo(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "local_overload.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("@overload function foo must be defined at module or class level", str(err.exception))

    def test_function_binding_mode_comes_from_decorator_metadata(self):
        source = textwrap.dedent("""
            @overload
            def foo(x: int64) -> int64:
                return x

            def bar(x: int64) -> int64:
                return x
        """)

        tree = parse(source)
        module = HirBuilder(module_name="decorator_binding_mode").visit(tree)
        foo = next(decl for decl in module.declarations if getattr(decl, "name", None) == "foo")
        bar = next(decl for decl in module.declarations if getattr(decl, "name", None) == "bar")
        self.assertEqual(function_decorator_binding_mode(foo.decorator_calls), "append")
        self.assertEqual(function_decorator_binding_mode(bar.decorator_calls), "replace")

    def test_const_method_capability_comes_from_decorator_metadata(self):
        source = textwrap.dedent("""
            class Box:
                @const
                def value(self) -> int64:
                    return 1
        """)

        tree = parse(source)
        module = HirBuilder(module_name="const_method_metadata").visit(tree)
        box = next(decl for decl in module.declarations if getattr(decl, "name", None) == "Box")
        value = next(member for member in box.members if getattr(member, "name", None) == "value")
        self.assertTrue(decorators_mark_const_method(value.decorator_calls))

    def test_local_generic_function_is_rejected(self):
        source = textwrap.dedent("""
            def main() -> int64:
                def id[T](x: T) -> T:
                    return x
                return id(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "local_generic.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Generic function id must be defined at module or class level", str(err.exception))

    def test_class_methods_can_be_overloaded_and_overwritten(self):
        source = textwrap.dedent("""
            class Box:
                @overload
                def value(self, x: bool) -> int64:
                    return 1

                @overload
                def value(self, x: float64) -> int64:
                    return 2

                def value(self, x: str) -> int64:
                    return 3

                @overload
                def value(self, x: int64) -> int64:
                    return 4

            def main() -> int64:
                b = Box()
                return b.value("x") + b.value(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_methods.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        box = next(decl for decl in module.declarations if getattr(decl, "name", None) == "Box")
        overloads = box.scope.overloads["value"]
        self.assertEqual([type_name(f.params[1].type_annotation) for f in overloads.funcs], ["str", "int64"])

        main_return = next(stmt.value for stmt in function(module, "main").body if isinstance(stmt, HirReturn))
        calls = [c for c in collect_calls(main_return) if getattr(c.callee, "name", None) == "value"]
        self.assertEqual([type_name(c.resolved_func.params[1].type_annotation) for c in calls], ["str", "int64"])

    def test_ambiguous_overload_matches_use_latest_candidate(self):
        source = textwrap.dedent("""
            def foo(x: int64, y: float64 = 1.0) -> int64:
                return 1

            @overload
            def foo(x: int64) -> int64:
                return 2

            @overload
            def foo(x: int64, y: bool = True) -> int64:
                return 3

            def main() -> int64:
                return foo(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "ambiguous_latest.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        call = next(stmt.value for stmt in function(module, "main").body if isinstance(stmt, HirReturn))
        self.assertEqual(call.resolved_func.name, "foo__ov3")
        self.assertEqual(type_name(call.resolved_func.params[1].type_annotation), "bool")

    def test_inherited_method_overload_uses_latest_candidate(self):
        source = textwrap.dedent("""
            class Base:
                @overload
                def value(self, x: int64) -> int64:
                    return 1

            class Child(Base):
                @overload
                def value(self, x: int64, y: int64 = 2) -> int64:
                    return 2

            def main() -> int64:
                c = Child()
                return c.value(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "inherited_method_latest.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        child = next(decl for decl in module.declarations if getattr(decl, "name", None) == "Child")
        child_method = next(member for member in child.members if isinstance(member, HirFunction))
        call = next(stmt.value for stmt in function(module, "main").body if isinstance(stmt, HirReturn))
        self.assertIs(call.resolved_func, child_method)

    def test_generic_constraints_participate_in_overload_matching(self):
        source = textwrap.dedent("""
            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: int64 | float64](x: T) -> int64:
                return 2

            def use_int() -> int64:
                return pick(1)

            def use_str() -> int64:
                return pick("x")
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "generic_constraints.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        int_call = returned_call(function(module, "use_int"))
        str_call = returned_call(function(module, "use_str"))
        self.assertTrue(int_call.resolved_func.name.startswith("pick__ov2"))
        self.assertTrue(str_call.resolved_func.name.startswith("pick__ov1"))

    def test_class_generic_constraint_filters_overload_candidates_nominally(self):
        source = textwrap.dedent("""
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

            class Plain:
                def __init__(self):
                    pass

            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: Animal](x: T) -> int64:
                return x.speak()

            def use_dog() -> int64:
                return pick(Dog())

            def use_plain() -> int64:
                return pick(Plain())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_generic_constraints.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        dog_call = returned_call(function(module, "use_dog"))
        plain_call = returned_call(function(module, "use_plain"))
        self.assertTrue(dog_call.resolved_func.name.startswith("pick__ov2"))
        self.assertTrue(plain_call.resolved_func.name.startswith("pick__ov1"))

    def test_class_interface_generic_constraint_filters_overload_candidates_structurally(self):
        source = textwrap.dedent("""
            class Scored:
                @interface
                def score(self) -> int64: ...

            class Box:
                def __init__(self):
                    pass

                def score(self) -> int64:
                    return 10

            class Plain:
                def __init__(self):
                    pass

            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: Scored](x: T) -> int64:
                return x.score()

            def use_box() -> int64:
                return pick(Box())

            def use_plain() -> int64:
                return pick(Plain())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_interface_constraints.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        box_call = returned_call(function(module, "use_box"))
        plain_call = returned_call(function(module, "use_plain"))
        self.assertTrue(box_call.resolved_func.name.startswith("pick__ov2"))
        self.assertTrue(plain_call.resolved_func.name.startswith("pick__ov1"))

    def test_class_interface_generic_constraint_uses_inherited_requirements(self):
        source = textwrap.dedent("""
            class Named:
                @interface
                def name_len(self) -> int64: ...

            class Ranked(Named):
                @interface
                def rank(self) -> int64: ...

            class Entry:
                def __init__(self):
                    pass

                def name_len(self) -> int64:
                    return 3

                def rank(self) -> int64:
                    return 4

            class OnlyRank:
                def __init__(self):
                    pass

                def rank(self) -> int64:
                    return 5

            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: Ranked](x: T) -> int64:
                return x.name_len() + x.rank()

            def use_entry() -> int64:
                return pick(Entry())

            def use_only_rank() -> int64:
                return pick(OnlyRank())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "protocol_inherited_constraints.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        entry_call = returned_call(function(module, "use_entry"))
        only_rank_call = returned_call(function(module, "use_only_rank"))
        self.assertTrue(entry_call.resolved_func.name.startswith("pick__ov2"))
        self.assertTrue(only_rank_call.resolved_func.name.startswith("pick__ov1"))

    def test_class_interface_generic_constraint_requires_matching_method_return_type(self):
        source = textwrap.dedent("""
            class Scored:
                @interface
                def score(self) -> int64: ...

            class BadBox:
                def __init__(self):
                    pass

                def score(self) -> str:
                    return "bad"

            def pick[T: Scored](x: T) -> int64:
                return 1

            def main() -> int64:
                return pick(BadBox())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_interface_bad_return.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError):
                load_semantic_hir(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    include_entry_declarations=True,
                )

    def test_class_interface_generic_constraint_substitutes_associated_return_type(self):
        source = textwrap.dedent("""
            class Readable:
                type Item

                @interface
                def get(self) -> Item: ...

            class IntBox:
                type Item = int64

                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            class StrBox:
                type Item = str

                def __init__(self):
                    pass

                def get(self) -> str:
                    return "ok"

            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: Readable](x: T) -> int64:
                return 2

            def use_int() -> int64:
                return pick(IntBox())

            def use_str() -> int64:
                return pick(StrBox())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_interface_associated_return_constraint.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        int_call = returned_call(function(module, "use_int"))
        str_call = returned_call(function(module, "use_str"))
        self.assertTrue(int_call.resolved_func.name.startswith("pick__ov2"))
        self.assertTrue(str_call.resolved_func.name.startswith("pick__ov2"))

    def test_class_interface_generic_constraint_rejects_associated_return_mismatch(self):
        source = textwrap.dedent("""
            class Readable:
                type Item

                @interface
                def get(self) -> Item: ...

            class BadBox:
                type Item = int64

                def __init__(self):
                    pass

                def get(self) -> str:
                    return "bad"

            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: Readable](x: T) -> int64:
                return 2

            def main() -> int64:
                return pick(BadBox())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_interface_associated_return_mismatch.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        call = returned_call(function(module, "main"))
        self.assertTrue(call.resolved_func.name.startswith("pick__ov1"))

    def test_class_interface_generic_constraint_accepts_bare_associated_type_name(self):
        source = textwrap.dedent("""
            class Readable:
                type Item

                @interface
                def get(self) -> Item: ...

            class IntBox:
                type Item = int64

                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: Readable](x: T) -> int64:
                return 2

            def main() -> int64:
                return pick(IntBox())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_interface_bare_associated_type.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        call = returned_call(function(module, "main"))
        self.assertTrue(call.resolved_func.name.startswith("pick__ov2"))

    def test_class_interface_child_can_restate_parent_associated_type_signature(self):
        source = textwrap.dedent("""
            class Readable:
                type Item

                @interface
                def get(self) -> Item: ...

            class LoudReadable(Readable):
                @interface
                def get(self) -> Item: ...

                @interface
                def level(self) -> int64: ...

            class IntBox:
                type Item = int64

                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

                def level(self) -> int64:
                    return 3

            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: LoudReadable](x: T) -> int64:
                return 2

            def main() -> int64:
                return pick(IntBox())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_interface_child_restates_associated_signature.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        call = returned_call(function(module, "main"))
        self.assertTrue(call.resolved_func.name.startswith("pick__ov2"))

    def test_class_interface_associated_type_default_satisfies_static_signature(self):
        source = textwrap.dedent("""
            class Readable(Protocol):
                type Item = int64

                @interface
                def get(self) -> Item: ...

            class Box:
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: Readable](x: T) -> int64:
                return 2

            def main() -> int64:
                return pick(Box())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_interface_associated_default.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        call = returned_call(function(module, "main"))
        self.assertTrue(call.resolved_func.name.startswith("pick__ov2"))

    def test_class_interface_associated_type_default_can_be_overridden_by_class(self):
        source = textwrap.dedent("""
            class Readable(Protocol):
                type Item = int64

                @interface
                def get(self) -> Item: ...

            class Box:
                type Item = str

                def __init__(self):
                    pass

                def get(self) -> str:
                    return "ok"

            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: Readable](x: T) -> int64:
                return 2

            def main() -> int64:
                return pick(Box())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_interface_associated_default_override.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        call = returned_call(function(module, "main"))
        self.assertTrue(call.resolved_func.name.startswith("pick__ov2"))

    def test_class_interface_associated_type_parent_default_conflict_is_rejected(self):
        source = textwrap.dedent("""
            class Left(Protocol):
                type Item = int64

            class Right(Protocol):
                type Item = str

            class Both(Left, Right):
                @interface
                def get(self) -> int64: ...

            class Box:
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            def pick[T: Both](x: T) -> int64:
                return 1

            def main() -> int64:
                return pick(Box())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_interface_associated_default_conflict.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError):
                load_semantic_hir(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    include_entry_declarations=True,
                )

    def test_class_interface_associated_type_local_default_resolves_parent_requirement(self):
        source = textwrap.dedent("""
            class Base(Protocol):
                type Item

                @interface
                def get(self) -> Item: ...

            class IntReadable(Base):
                type Item = int64

            class Box:
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: IntReadable](x: T) -> int64:
                return 2

            def main() -> int64:
                return pick(Box())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_interface_associated_local_default.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        call = returned_call(function(module, "main"))
        self.assertTrue(call.resolved_func.name.startswith("pick__ov2"))

    def test_class_interface_associated_type_local_default_resolves_parent_default_conflict(self):
        source = textwrap.dedent("""
            class Left(Protocol):
                type Item = int64

            class Right(Protocol):
                type Item = str

            class Both(Left, Right):
                type Item = int64

                @interface
                def get(self) -> Item: ...

            class Box:
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            @overload
            def pick[T](x: T) -> int64:
                return 1

            @overload
            def pick[T: Both](x: T) -> int64:
                return 2

            def main() -> int64:
                return pick(Box())
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "class_interface_associated_default_conflict_resolved.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        call = returned_call(function(module, "main"))
        self.assertTrue(call.resolved_func.name.startswith("pick__ov2"))

    def test_local_function_redefinition_is_rejected(self):
        source = textwrap.dedent("""
            def main() -> int64:
                def foo(x: int64) -> int64:
                    return 1
                def foo(x: float64) -> int64:
                    return 2
                return foo(1)
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "local_redefinition.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Local function foo cannot redefine another local function", str(err.exception))

    def test_module_wise_overload_body_uses_final_overload_set(self):
        module = load_semantic_hir(
            MODULE_WISE_SELF_CALL,
            search_paths=[os.path.dirname(MODULE_WISE_SELF_CALL), ROOT],
            compiled={},
            include_entry_declarations=True,
        )

        after = function(module, "after_module_scan")
        outer_call = returned_call(after)
        self.assertIsInstance(outer_call, HirCall)
        self.assertEqual(outer_call.resolved_func.name, "chain__ov1")

        inner_call = returned_call(outer_call.resolved_func)
        self.assertIsInstance(inner_call, HirCall)
        self.assertEqual(inner_call.resolved_func.source_name, "chain")
        self.assertEqual(type_name(inner_call.resolved_func.params[0].type_annotation), "int64")

    def test_global_initializer_can_call_later_function_after_prescan(self):
        source = textwrap.dedent("""
            x: int64 = value()

            def value() -> int64:
                return 1

            def main() -> int64:
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "global_initializer.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        global_x = next(decl for decl in module.declarations if getattr(decl, "name", None) == "x")
        self.assertIsInstance(global_x.initializer, HirCall)
        self.assertEqual(global_x.initializer.resolved_func.source_name, "value")

    def test_module_global_read_runs(self):
        source = textwrap.dedent("""
            x: int64 = 41

            def main() -> int64:
                return x + 1
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "global_read.cy")
            with open(path, "w") as f:
                f.write(source)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            self.assertEqual(jit_execute(link_support_into_module(ir), "global_read"), 42)

    def test_module_global_initializer_runs_at_main_entry(self):
        source = textwrap.dedent("""
            x: int64 = value()

            def value() -> int64:
                return 7

            def main() -> int64:
                return x
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "global_initializer_run.cy")
            with open(path, "w") as f:
                f.write(source)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            self.assertEqual(jit_execute(link_support_into_module(ir), "global_initializer_run"), 7)

    def test_module_global_class_value_is_initialized_at_main_entry(self):
        source = textwrap.dedent("""
            class Box:
                def __init__(self):
                    self.value = 7

            g: Box = Box()

            def main() -> int64:
                return g.value
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "global_class_value.cy")
            with open(path, "w") as f:
                f.write(source)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            self.assertEqual(jit_execute(link_support_into_module(ir), "global_class_value"), 7)

    def test_entry_module_name_is_main(self):
        source = textwrap.dedent("""
            def main() -> int64:
                if __name__ == "__main__":
                    return 7
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "entry_name.cy")
            with open(path, "w") as f:
                f.write(source)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertEqual(jit_execute(link_support_into_module(ir), "entry_name"), 7)

    def test_imported_module_name_is_module_name(self):
        dep_source = textwrap.dedent("""
            def module_name_value() -> int64:
                if __name__ == "dep":
                    return 11
                if __name__ == "__main__":
                    return 99
                return 0

            def main() -> int64:
                return 100
        """)
        user_source = textwrap.dedent("""
            from dep import module_name_value

            def main() -> int64:
                return module_name_value()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(dep_path, "w") as f:
                f.write(dep_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            ir = compile_file(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertEqual(jit_execute(link_support_into_module(ir), "imported_module_name"), 11)

    def test_top_level_main_guard_is_rejected(self):
        source = textwrap.dedent("""
            def run() -> int64:
                return 7

            if __name__ == "__main__":
                return run()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "top_level_guard.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Parse error", str(err.exception))

    def test_main_guard_inside_explicit_main_executes_as_normal_if(self):
        source = textwrap.dedent("""
            def run() -> int64:
                return 7

            def main() -> int64:
                if __name__ == "__main__":
                    return run()
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "main_guard_in_main.cy")
            with open(path, "w") as f:
                f.write(source)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn('define i64 @"main"', ir)
        self.assertEqual(jit_execute(link_support_into_module(ir), "main_guard_in_main"), 7)

    def test_top_level_return_is_rejected(self):
        source = textwrap.dedent("""
            def run() -> int64:
                return 13

            return run()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "top_level_return.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Parse error", str(err.exception))

    def test_top_level_expr_stmt_is_rejected(self):
        source = textwrap.dedent("""
            g: int64 = 1

            def bump() -> int64:
                global g
                g = g + 5
                return g

            bump()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "top_level_expr_stmt.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Parse error", str(err.exception))

    def test_top_level_executable_statement_is_rejected(self):
        source = textwrap.dedent("""
            pass

            def later() -> int64:
                return 1
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "top_level_later_decl.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Parse error", str(err.exception))

    def test_imported_module_main_guard_inside_function_is_false(self):
        dep_source = textwrap.dedent("""
            def value() -> int64:
                if __name__ == "__main__":
                    return 99
                return 11
        """)
        user_source = textwrap.dedent("""
            from dep import value

            def main() -> int64:
                if __name__ == "__main__":
                    return value()
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(dep_path, "w") as f:
                f.write(dep_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            ir = compile_file(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertEqual(jit_execute(link_support_into_module(ir), "imported_func_guard"), 11)

    def test_from_dotted_submodule_imports_file_path(self):
        sub_source = textwrap.dedent("""
            def value() -> int64:
                if __name__ == "utils.string_utils":
                    return 21
                return 0
        """)
        user_source = textwrap.dedent("""
            from utils.string_utils import value

            def main() -> int64:
                return value()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            utils_dir = os.path.join(tmpdir, "utils")
            os.makedirs(utils_dir)
            sub_path = os.path.join(utils_dir, "string_utils.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(sub_path, "w") as f:
                f.write(sub_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            ir = compile_file(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertEqual(jit_execute(link_support_into_module(ir), "dotted_submodule_import"), 21)

    def test_package_namespace_import_uses_init_file(self):
        init_source = textwrap.dedent("""
            def value() -> int64:
                if __name__ == "utils":
                    return 31
                return 0
        """)
        user_source = textwrap.dedent("""
            import utils

            def main() -> int64:
                return utils.value()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            utils_dir = os.path.join(tmpdir, "utils")
            os.makedirs(utils_dir)
            init_path = os.path.join(utils_dir, "__init__.cy")
            user_path = os.path.join(tmpdir, "user.cy")
            with open(init_path, "w") as f:
                f.write(init_source)
            with open(user_path, "w") as f:
                f.write(user_source)

            ir = compile_file(user_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertEqual(jit_execute(link_support_into_module(ir), "package_init_import"), 31)

    def test_global_statement_writes_module_global(self):
        source = textwrap.dedent("""
            g: int64 = 1

            def setg():
                global g
                g = 50

            def main() -> int64:
                setg()
                return g
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "global_write.cy")
            with open(path, "w") as f:
                f.write(source)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            self.assertEqual(jit_execute(link_support_into_module(ir), "global_write"), 50)

    def test_global_statement_requires_existing_module_variable(self):
        source = textwrap.dedent("""
            def setg():
                global missing
                missing = 1

            def main() -> int64:
                setg()
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "global_missing.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    include_entry_declarations=True,
                )
        self.assertIn("global variable missing is not defined at module level", str(err.exception))

    def test_imported_function_reads_own_module_global(self):
        dep = textwrap.dedent("""
            x: int64 = 40

            def get() -> int64:
                return x + 2
        """)
        main = textwrap.dedent("""
            from dep import get

            def main() -> int64:
                return get()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            path = os.path.join(tmpdir, "main.cy")
            with open(dep_path, "w") as f:
                f.write(dep)
            with open(path, "w") as f:
                f.write(main)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            self.assertIn('@"dep__x" = internal global i64 0', ir)
            self.assertEqual(jit_execute(link_support_into_module(ir), "main"), 42)

    def test_imported_and_current_module_globals_do_not_collide(self):
        dep = textwrap.dedent("""
            x: int64 = 40

            def get() -> int64:
                return x
        """)
        main = textwrap.dedent("""
            from dep import get

            x: int64 = 2

            def main() -> int64:
                return get() + x
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            path = os.path.join(tmpdir, "main.cy")
            with open(dep_path, "w") as f:
                f.write(dep)
            with open(path, "w") as f:
                f.write(main)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            self.assertIn('@"dep__x" = internal global i64 0', ir)
            self.assertIn('@"main__x" = internal global i64 0', ir)
            self.assertEqual(jit_execute(link_support_into_module(ir), "main"), 42)

    def test_imported_global_initializer_can_call_imported_module_function(self):
        dep = textwrap.dedent("""
            x: int64 = value()

            def value() -> int64:
                return 9

            def get() -> int64:
                return x
        """)
        main = textwrap.dedent("""
            from dep import get

            def main() -> int64:
                return get()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            path = os.path.join(tmpdir, "main.cy")
            with open(dep_path, "w") as f:
                f.write(dep)
            with open(path, "w") as f:
                f.write(main)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            self.assertEqual(jit_execute(link_support_into_module(ir), "main"), 9)

    def test_imported_global_initializer_collects_transitive_global_refs(self):
        dep = textwrap.dedent("""
            base: int64 = 5
            x: int64 = base + 4

            def get() -> int64:
                return x
        """)
        main = textwrap.dedent("""
            from dep import get

            def main() -> int64:
                return get()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            path = os.path.join(tmpdir, "main.cy")
            with open(dep_path, "w") as f:
                f.write(dep)
            with open(path, "w") as f:
                f.write(main)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            self.assertIn('@"dep__base" = internal global i64 0', ir)
            self.assertIn('@"dep__x" = internal global i64 0', ir)
            self.assertEqual(jit_execute(link_support_into_module(ir), "main"), 9)

    def test_imported_function_can_use_imported_class_value_global(self):
        dep = textwrap.dedent("""
            destroyed: int64 = 0

            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            g: Box = Box(7)

            def get() -> int64:
                return g.value + destroyed
        """)
        main = textwrap.dedent("""
            from dep import get

            def main() -> int64:
                return get()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            path = os.path.join(tmpdir, "main.cy")
            with open(dep_path, "w") as f:
                f.write(dep)
            with open(path, "w") as f:
                f.write(main)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            self.assertIn('@"dep__g" = internal global {i64} zeroinitializer', ir)
            self.assertIn('invoke void @"Box____init__"({i64}* @"dep__g", i64 7', ir)
            self.assertIn('call void @"Box____del__"({i64}* @"dep__g")', ir)
            self.assertNotIn("__cy_legacy_exc_state", ir_function(ir, "__cy_module_init"))
            self.assertEqual(jit_execute(link_support_into_module(ir), "main"), 7)

    def test_imported_class_value_global_type_annotation_provides_class_metadata(self):
        dep = textwrap.dedent("""
            class Box:
                value: int64

            g: Box

            def init_and_get() -> int64:
                global g
                g.value = 13
                return g.value
        """)
        main = textwrap.dedent("""
            from dep import init_and_get

            def main() -> int64:
                return init_and_get()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            path = os.path.join(tmpdir, "main.cy")
            with open(dep_path, "w") as f:
                f.write(dep)
            with open(path, "w") as f:
                f.write(main)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            self.assertIn('@"dep__g" = internal global {i64} zeroinitializer', ir)
            self.assertEqual(jit_execute(link_support_into_module(ir), "main"), 13)

    def test_imported_global_nested_type_annotation_provides_class_metadata(self):
        dep = textwrap.dedent("""
            class Box:
                value: int64

            slot: tuple[Box, int64]

            def get() -> int64:
                return slot[0].value + slot[1]
        """)
        main = textwrap.dedent("""
            from dep import get

            def main() -> int64:
                return get()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            path = os.path.join(tmpdir, "main.cy")
            with open(dep_path, "w") as f:
                f.write(dep)
            with open(path, "w") as f:
                f.write(main)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            self.assertIn('@"dep__slot" = internal global {{i64}, i64} zeroinitializer', ir)
            self.assertEqual(jit_execute(link_support_into_module(ir), "main"), 0)

    def test_imported_class_value_global_rolls_back_on_later_initializer_exception(self):
        dep = textwrap.dedent("""
            class Box:
                def __init__(self, value: int64):
                    if value == 2:
                        raise ValueError("bad")
                    self.value = value

                def __del__(self):
                    self.value = self.value + 10

            first: Box = Box(1)
            second: Box = Box(2)

            def get() -> int64:
                return first.value + second.value
        """)
        main = textwrap.dedent("""
            from dep import get

            def main() -> int64:
                return get()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            path = os.path.join(tmpdir, "main.cy")
            with open(dep_path, "w") as f:
                f.write(dep)
            with open(path, "w") as f:
                f.write(main)

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})
            init_start = ir.index('define void @"__cy_module_init"()')
            init_end = ir.index('\ndefine void @"__cy_module_fini"()', init_start)
            init_ir = ir[init_start:init_end]
            cleanup_start = init_ir.index("module_global_ctor_cleanup_landing_1:")
            cleanup_end = init_ir.index("\ninvoke_normal_1:", cleanup_start)
            cleanup_ir = init_ir[cleanup_start:cleanup_end]
            self.assertIn('define void @"__cy_module_init"() personality', init_ir)
            self.assertIn('invoke void @"Box____init__"({i64}* @"dep__first", i64 1)', init_ir)
            self.assertIn('invoke void @"Box____init__"({i64}* @"dep__second", i64 2)', init_ir)
            self.assertIn('call void @"Box____del__"({i64}* @"dep__first")', cleanup_ir)
            self.assertNotIn('call void @"Box____del__"({i64}* @"dep__second")', cleanup_ir)
            self.assertIn("resume {i8*, i32}", cleanup_ir)
            self.assertNotIn('call void @"cy_panic_null_ref"()', cleanup_ir)
            self.assertNotIn("__cy_legacy_exc_state", init_ir)

    def test_const_type_annotation_marks_const_and_is_evaluated(self):
        source = textwrap.dedent("""
            x: const[int64] = 1 + 2

            def main() -> int64:
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "const_type.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        const_x = next(decl for decl in module.declarations if getattr(decl, "name", None) == "x")
        self.assertTrue(const_x.is_const)
        self.assertEqual(getattr(const_x, "const_value", None), 3)

    def test_const_type_annotation_rejects_runtime_initializer(self):
        source = textwrap.dedent("""
            x: const[int64] = value()

            def value() -> int64:
                return 1

            def main() -> int64:
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "const_runtime.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError):
                load_semantic_hir(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    include_entry_declarations=True,
                )

    def test_local_const_type_annotation_is_evaluated_by_semantic_loader(self):
        source = textwrap.dedent("""
            def main() -> int64:
                x: const[int64] = 1 + 2
                return x
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "local_const.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        main = next(decl for decl in module.declarations if getattr(decl, "name", None) == "main")
        const_x = next(stmt for stmt in main.body if getattr(stmt, "name", None) == "x")
        self.assertTrue(const_x.is_const)
        self.assertEqual(getattr(const_x, "const_value", None), 3)

    def test_const_eval_supports_pure_comparison_and_boolean_expressions(self):
        source = textwrap.dedent("""
            BASE: const[int64] = 2 ** 3
            FLAG: const[bool] = (BASE == 8) and not False

            def main() -> int64:
                local: const[bool] = FLAG or (BASE < 0)
                if local:
                    return BASE
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "const_bool.cy")
            with open(path, "w") as f:
                f.write(source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        base = next(decl for decl in module.declarations if getattr(decl, "name", None) == "BASE")
        flag = next(decl for decl in module.declarations if getattr(decl, "name", None) == "FLAG")
        main = next(decl for decl in module.declarations if getattr(decl, "name", None) == "main")
        local = next(stmt for stmt in main.body if getattr(stmt, "name", None) == "local")
        self.assertEqual(getattr(base, "const_value", None), 8)
        self.assertEqual(getattr(flag, "const_value", None), True)
        self.assertEqual(getattr(local, "const_value", None), True)

    def test_nested_local_const_rejects_runtime_initializer(self):
        source = textwrap.dedent("""
            def value() -> int64:
                return 1

            def main() -> int64:
                if True:
                    x: const[int64] = value()
                    return x
                return 0
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "nested_const_runtime.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError):
                load_semantic_hir(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    include_entry_declarations=True,
                )

    def test_const_rejects_reassignment(self):
        source = textwrap.dedent("""
            def main() -> int64:
                x: const[int64] = 1
                x = 2
                return x
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "const_reassign.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError):
                load_semantic_hir(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    include_entry_declarations=True,
                )

    def test_local_const_rejects_redefinition(self):
        source = textwrap.dedent("""
            def main() -> int64:
                x: const[int64] = 1
                x: int64 = 2
                return x
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "local_const_redefine.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError):
                load_semantic_hir(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    include_entry_declarations=True,
                )

    def test_top_level_const_rejects_redefinition(self):
        source = textwrap.dedent("""
            x: const[int64] = 1
            x: int64 = 2

            def main() -> int64:
                return x
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "top_level_const_redefine.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError):
                load_semantic_hir(
                    path,
                    search_paths=[tmpdir, ROOT],
                    compiled={},
                    include_entry_declarations=True,
                )

    def test_module_import_can_appear_between_definitions_and_affect_overload_order(self):
        source = textwrap.dedent("""
            def value() -> int64:
                return 1

            @overload
            from other import value

            def main() -> int64:
                return value(1)
        """)
        other_source = textwrap.dedent("""
            def value(x: int64) -> int64:
                return 2
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "import_after_def.cy")
            other_path = os.path.join(tmpdir, "other.cy")
            with open(path, "w") as f:
                f.write(source)
            with open(other_path, "w") as f:
                f.write(other_source)

            module = load_semantic_hir(
                path,
                search_paths=[tmpdir, ROOT],
                compiled={},
                include_entry_declarations=True,
            )

        call = next(stmt.value for stmt in function(module, "main").body if isinstance(stmt, HirReturn))
        self.assertEqual(call.resolved_func.name, "other__value")

    def test_module_main_must_be_last(self):
        source = textwrap.dedent("""
            def main() -> int64:
                return 0

            def later() -> int64:
                return 1
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "bad_main_order.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("cannot appear after main", str(err.exception))

    def test_explicit_main_rejects_later_top_level_executable_statement(self):
        source = textwrap.dedent("""
            def main() -> int64:
                return 0

            pass
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "main_then_top_level_stmt.cy")
            with open(path, "w") as f:
                f.write(source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Parse error", str(err.exception))

    def test_import_cycle_allows_declaration_cycle(self):
        a_source = textwrap.dedent("""
            import b

            def fa() -> int64:
                return 1

            def use_b() -> int64:
                return b.fb()
        """)
        b_source = textwrap.dedent("""
            import a

            def fb() -> int64:
                return a.fa()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            a_path = os.path.join(tmpdir, "a.cy")
            b_path = os.path.join(tmpdir, "b.cy")
            with open(a_path, "w") as f:
                f.write(a_source)
            with open(b_path, "w") as f:
                f.write(b_source)

            module = load_semantic_hir(a_path, search_paths=[tmpdir, ROOT], compiled={})

        use_b = function(module, "use_b")
        call = returned_call(use_b)
        self.assertEqual(call.resolved_func.source_name, "fb")

    def test_import_cycle_demo_compiles_to_ir(self):
        ir = compile_file(IMPORT_CYCLE_A, search_paths=[os.path.dirname(IMPORT_CYCLE_A), ROOT], compiled={})
        self.assertIn('call i64 @"fb"', ir)
        self.assertIn('call i64 @"fa"', ir)

    def test_import_cycle_rejects_global_initialization_cycle(self):
        a_source = textwrap.dedent("""
            import b

            x: int64 = b.y

            def fa() -> int64:
                return 1
        """)
        b_source = textwrap.dedent("""
            import a

            y: int64 = a.fa()
        """)

        with tempfile.TemporaryDirectory() as tmpdir:
            a_path = os.path.join(tmpdir, "a.cy")
            b_path = os.path.join(tmpdir, "b.cy")
            with open(a_path, "w") as f:
                f.write(a_source)
            with open(b_path, "w") as f:
                f.write(b_source)

            with self.assertRaises(ModuleLoadError) as err:
                load_semantic_hir(a_path, search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("Initialization cycle", str(err.exception))


if __name__ == "__main__":
    unittest.main()
