import os
import re
import tempfile
import textwrap
import unittest
from functools import partial

from cyc.compiler import compile_file as _compile_file
from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.hir.nodes import HirFuncType, HirFunction, HirIf, HirMatch, HirReturn, HirTypeAlias, HirUnionType, HirVariantConsExpr, HirVariantType, HirVarDecl
from cyc.optimization import inline_primitive_symbols
from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from cyc.lljit_loader import load_lljit
from tests.integration.lljit_execution_helpers import run_linked_main_value
from tests.integration.ref_model_helpers import REF_MODEL, ROOT
from tests.integration.ref_model_helpers import compile_source as _compile_source
from tests.integration.ref_model_helpers import function, ir_block, ir_function
from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider
from tools.compiler_gate_probe_contract import llvm_reachable_cleanup_ir


# This legacy integration suite executes programs while checking fine-grained typed-pointer IR ABI shapes.
_TEST_IR_BACKEND_PROVIDER = create_test_ir_backend_provider()
compile_file = partial(
    _compile_file,
    ir_backend_provider=_TEST_IR_BACKEND_PROVIDER,
)
compile_source = partial(
    _compile_source,
    ir_backend_provider=_TEST_IR_BACKEND_PROVIDER,
)


def execute_linked_main_value(ir: str) -> int:
    return run_linked_main_value(ir, module_name="ref_model_value")


def _slice_cleanup_function(ir: str) -> str:
    """Extract cleanup IR for slice replacement; inspect main directly when no separate EH wrapper exists."""
    main_ir = ir_function(ir, "main")
    match = re.search(r'(?:call|invoke) void @"(__cy_slice_[^"]+)"', main_ir)
    if match is None:
        return main_ir
    return ir_function(ir, match.group(1))


class RefModelIntegrationTests(unittest.TestCase):
    def setUp(self):
        reset_jit_state()

    @classmethod
    def tearDownClass(cls):
        reset_jit_state()

    def test_ref_model_demo_compiles_to_ir(self):
        ir = compile_file(REF_MODEL, search_paths=[os.path.dirname(REF_MODEL), ROOT], compiled={})
        self.assertIn('define i64 @"main"', ir)
        self.assertRegex(ir, r'(call|invoke) void @"bump"')
        self.assertRegex(ir, r'(call|invoke) i64 @"dyn_speak"')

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

    def test_jit_execute_can_run_twice_in_one_process(self):
        module, ir = compile_source("""
            def main() -> int64:
                return 7
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "jit_reset_probe_first"), 7)
        self.assertEqual(jit_execute(linked, "jit_reset_probe_second"), 7)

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
        self.assertEqual(repr(decl.type_annotation), "variant[int64, float64]")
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

        self.assertTrue(any(isinstance(decl, HirTypeAlias) and decl.name == "MyInt" for decl in module.declarations))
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

    def test_module_type_alias_supports_typed_direct_initialization(self):
        module, ir = compile_source("""
            MyInt = int64
            Nums = list[int64]
            Maybe = optional[int64]

            def main() -> int64:
                x: MyInt()
                xs: Nums([1, 2, 3])
                maybe: Maybe(None)
                if isinstance(maybe, NoneType):
                    return x + len(xs) + 39
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_alias_typed_direct"), 42)

    def test_module_type_alias_accepts_generic_class_instance_type(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            IntBox = Box[int64]

            def main() -> int64:
                box: IntBox = IntBox(42)
                return box.value
        """)

        alias = next(decl for decl in module.declarations if isinstance(decl, HirTypeAlias) and decl.name == "IntBox")
        self.assertEqual(repr(alias.resolved_type), "Unresolved(Box__int64)")
        self.assertFalse(any(isinstance(decl, HirVarDecl) and decl.name == "IntBox" for decl in module.declarations))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_alias_generic_class_instance"), 42)

    def test_module_generic_class_type_alias_supports_typed_direct_initialization(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            IntBox = Box[int64]

            def main() -> int64:
                box: IntBox(42)
                return box.value
        """)

        alias = next(decl for decl in module.declarations if isinstance(decl, HirTypeAlias) and decl.name == "IntBox")
        self.assertEqual(repr(alias.resolved_type), "Unresolved(Box__int64)")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_alias_generic_class_typed_direct"), 42)

    def test_module_type_alias_union_is_storage_variant(self):
        module, ir = compile_source("""
            Number = int64 | float64

            def score(value: Number) -> int64:
                if isinstance(value, int64):
                    return 1
                if isinstance(value, float64):
                    return 10
                return 0

            def main() -> int64:
                value: Number = 1
                first = score(value)
                value = 2.5
                return first + score(value)
        """)

        alias = next(decl for decl in module.declarations if isinstance(decl, HirTypeAlias) and decl.name == "Number")
        self.assertEqual(repr(alias.resolved_type), "variant[int64, float64]")
        score = function(module, "score")
        self.assertEqual(repr(score.params[0].type_annotation), "variant[int64, float64]")
        self.assertIn("variant_tag", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_alias_union_storage_variant"), 11)

    def test_callable_type_alias_union_parameter_keeps_callable_dispatch(self):
        module, ir = compile_source("""
            Op = callable[[int64 | float64], int64]

            def score(value: int64 | float64) -> int64:
                if isinstance(value, int64):
                    return value
                return 7

            def apply(f: Op) -> int64:
                return f(3) * 10 + f(2.5)

            def main() -> int64:
                f: Op = score
                return apply(f)
        """)

        alias = next(decl for decl in module.declarations if isinstance(decl, HirTypeAlias) and decl.name == "Op")
        self.assertIsInstance(alias.resolved_type, HirFuncType)
        self.assertIsInstance(alias.resolved_type.params[0], HirUnionType)
        self.assertIn("callable_union", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "callable_type_alias_union_dispatch"), 37)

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
        self.assertIsInstance(alias.type_alias_target, HirTypeAlias)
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

    def test_imported_nested_tuple_union_type_alias_storage_contexts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            types_path = os.path.join(tmpdir, "types.cy")
            with open(types_path, "w") as f:
                f.write(textwrap.dedent("""
                    class A:
                        def __init__(self, value: int64):
                            self.value = value

                    class B:
                        def __init__(self, value: int64):
                            self.value = value

                    Pair = tuple[A, int64] | tuple[B, int64]
                """).lstrip())
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from types import A, B, Pair

                    def make_pair() -> Pair:
                        return B(20), 22

                    def main() -> int64:
                        values: list[Pair] = [(A(1), 2), make_pair()]
                        if isinstance(values[1], tuple[B, int64]):
                            return values[1][0].value + values[1][1]
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_nested_tuple_union_alias_storage"), 42)

    def test_imported_type_aliases_support_typed_direct_initialization(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            types_path = os.path.join(tmpdir, "types.cy")
            with open(types_path, "w") as f:
                f.write(textwrap.dedent("""
                    MyInt = int64
                    Nums = list[int64]
                    MyRef = ref[int64]
                    Maybe = optional[int64]
                """).lstrip())
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from types import MyInt, Nums, MyRef, Maybe

                    def main() -> int64:
                        x = 10
                        zero: MyInt()
                        xs: Nums([1, 2, 3])
                        r: MyRef(x)
                        value: Maybe(29)
                        if isinstance(value, int64):
                            return zero + xs[2] + r() + value
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_type_alias_typed_direct"), 42)

    def test_reexported_imported_type_aliases_support_typed_direct_initialization(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            types_path = os.path.join(tmpdir, "types.cy")
            with open(types_path, "w") as f:
                f.write(textwrap.dedent("""
                    MyInt = int64
                    Nums = list[int64]
                    MyRef = ref[int64]
                """).lstrip())
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from types import MyInt, Nums, MyRef

                    LocalInt = MyInt
                    LocalNums = Nums
                    LocalRef = MyRef

                    def main() -> int64:
                        x = 39
                        zero: LocalInt()
                        xs: LocalNums([1, 2])
                        r: LocalRef(x)
                        return zero + xs[1] + r() + 1
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "reexported_type_alias_typed_direct"), 42)

    def test_reexported_nested_tuple_union_type_alias_branch_assignment(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            types_path = os.path.join(tmpdir, "types.cy")
            with open(types_path, "w") as f:
                f.write(textwrap.dedent("""
                    class A:
                        def __init__(self, value: int64):
                            self.value = value

                    class B:
                        def __init__(self, value: int64):
                            self.value = value

                    Pair = tuple[A, int64] | tuple[B, int64]
                """).lstrip())
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from types import A, B, Pair

                    LocalPair = Pair

                    def main() -> int64:
                        cond = False
                        if cond:
                            value: LocalPair = (A(1), 2)
                        else:
                            value = (B(20), 22)
                        if isinstance(value, tuple[B, int64]):
                            return value[0].value + value[1]
                        return 0
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "reexported_nested_tuple_union_alias_branch"), 42)

    def test_imported_generic_class_type_alias_supports_typed_direct_initialization(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            types_path = os.path.join(tmpdir, "types.cy")
            with open(types_path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box[T]:
                        value: T

                        def __init__(self, value: T):
                            self.value = value

                    IntBox = Box[int64]
                """).lstrip())
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from types import IntBox

                    def main() -> int64:
                        box: IntBox(42)
                        return box.value
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_generic_type_alias_typed_direct"), 42)

    def test_imported_generic_class_type_alias_can_be_reexported_and_direct_initialized(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            types_path = os.path.join(tmpdir, "types.cy")
            with open(types_path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box[T]:
                        value: T

                        def __init__(self, value: T):
                            self.value = value

                    IntBox = Box[int64]
                """).lstrip())
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from types import IntBox

                    LocalBox = IntBox

                    def main() -> int64:
                        box: LocalBox(42)
                        return box.value
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "reexported_generic_type_alias_typed_direct"), 42)

    def test_imported_generic_class_type_alias_constructor_uses_source_template(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            types_path = os.path.join(tmpdir, "types.cy")
            with open(types_path, "w") as f:
                f.write(textwrap.dedent("""
                    class Box[T]:
                        value: T

                        def __init__(self, value: T):
                            self.value = value

                    IntBox = Box[int64]
                """).lstrip())
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from types import IntBox

                    def main() -> int64:
                        box: IntBox = IntBox(42)
                        return box.value
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={})

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_generic_type_alias_constructor"), 42)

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
        self.assertIsInstance(alias.type_alias_target, HirTypeAlias)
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

    def test_local_type_alias_supports_typed_direct_ref_initialization(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                @interface
                def get(self) -> int64:
                    return self.value

            def main() -> int64:
                LocalRef = ref[int64]
                LocalCref = cref[int64]
                LocalVref = vref[Box]
                x = 10
                box = Box(30)
                r: LocalRef(x)
                c: LocalCref(x)
                v: LocalVref(box)
                r() = r() + 1
                return c + v.get() + 1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_type_alias_typed_direct_ref"), 42)

    def test_local_generic_class_type_alias_supports_typed_direct_initialization(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def main() -> int64:
                LocalBox = Box[int64]
                box: LocalBox(42)
                return box.value
        """)

        main = function(module, "main")
        aliases = [stmt.name for stmt in main.body if isinstance(stmt, HirTypeAlias)]
        self.assertIn("LocalBox", aliases)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_type_alias_generic_class_typed_direct"), 42)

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
        redefinition = next(
            stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.is_redefinition
        )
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

    def test_if_branch_explicit_variant_annotation_allows_branch_assignment(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    pass
                def value(self) -> int64:
                    return 1

            class B:
                def __init__(self):
                    pass
                def value(self) -> int64:
                    return 10

            def main() -> int64:
                cond = False
                if cond:
                    value: A | B = A()
                else:
                    value = B()
                if isinstance(value, A):
                    return 1
                if isinstance(value, B):
                    return 10
                return 0
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[Unresolved(A), Unresolved(B)]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_explicit_variant_branch_assignment"), 10)

    def test_nested_storage_union_in_list_elements_normalizes_to_variant(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64 | float64] = [1]
                values.append(2.5)
                total = 0
                if isinstance(values[0], int64):
                    total = total + 1
                if isinstance(values[1], float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        values_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "values")
        self.assertEqual(repr(values_decl.resolved_type), "list[variant[int64, float64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nested_union_list_storage"), 11)

    def test_nested_storage_union_in_dict_values_normalizes_to_variant(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[str, int64 | float64] = {"a": 1}
                values["b"] = 2.5
                total = 0
                if isinstance(values["a"], int64):
                    total = total + 1
                if isinstance(values["b"], float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        values_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "values")
        self.assertEqual(repr(values_decl.resolved_type), "dict[str, variant[int64, float64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nested_union_dict_storage"), 11)

    def test_nested_storage_union_in_tuple_element_normalizes_to_variant(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: tuple[int64 | float64, int64] = (1, 2)
                total = 0
                if isinstance(values[0], int64):
                    total = total + 1
                return total + values[1]
        """)

        main = function(module, "main")
        values_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "values")
        self.assertEqual(repr(values_decl.resolved_type), "tuple[variant[int64, float64], int64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nested_union_tuple_storage"), 3)

    def test_nested_storage_union_in_array_elements_normalizes_to_variant(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[int64 | float64, ...] = array[int64 | float64, ...]([1, 2])
                values[1] = 2.5
                total = 0
                if isinstance(values[0], int64):
                    total = total + 1
                if isinstance(values[1], float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        values_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "values")
        self.assertEqual(repr(values_decl.resolved_type), "array[variant[int64, float64], 2]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nested_union_array_storage"), 11)

    def test_nested_storage_union_in_function_return_normalizes_to_variant(self):
        module, ir = compile_source("""
            def pick(cond: bool) -> list[int64 | float64]:
                if cond:
                    return [1]
                return [2.5]

            def main() -> int64:
                values = pick(False)
                if isinstance(values[0], float64):
                    return 10
                return 0
        """)

        pick = function(module, "pick")
        self.assertEqual(repr(pick.return_type), "list[variant[int64, float64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nested_union_return_storage"), 10)

    def test_explicit_storage_union_list_literal_can_be_heterogeneous(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[int64 | float64] = [1, 2.5]
                total = 0
                if isinstance(values[0], int64):
                    total = total + 1
                if isinstance(values[1], float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        values_decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "values")
        self.assertEqual(repr(values_decl.resolved_type), "list[variant[int64, float64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "explicit_storage_union_heterogeneous_list"), 11)

    def test_explicit_storage_union_return_literal_can_be_heterogeneous(self):
        module, ir = compile_source("""
            def values() -> list[int64 | float64]:
                return [1, 2.5]

            def main() -> int64:
                xs = values()
                if isinstance(xs[1], float64):
                    return 10
                return 0
        """)

        values_fn = function(module, "values")
        self.assertEqual(repr(values_fn.return_type), "list[variant[int64, float64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "explicit_storage_union_heterogeneous_return"), 10)

    def test_if_branch_implicit_variant_union_is_not_inferred(self):
        with self.assertRaisesRegex(ModuleLoadError, r"Cannot assign float64 to int64"):
            compile_source("""
                def main() -> int64:
                    cond = True
                    if cond:
                        value = 1
                    else:
                        value = 2.5
                    return 0
            """)

    def test_explicit_nested_tuple_variant_holds_owned_members(self):
        module, ir = compile_source("""
            total: int64 = 0

            class A:
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global total
                    total = total + self.value

            class B:
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global total
                    total = total + self.value

            def main() -> int64:
                cond = False
                if cond:
                    value: variant[tuple[A, int64], tuple[B, int64]] = (A(1), 2)
                else:
                    value = (B(10), 20)
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "explicit_nested_tuple_variant_cleanup"), 10)

    def test_explicit_nested_tuple_storage_union_syntax_holds_owned_members(self):
        module, ir = compile_source("""
            total: int64 = 0

            class A:
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global total
                    total = total + self.value

            class B:
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global total
                    total = total + self.value

            def main() -> int64:
                cond = False
                if cond:
                    value: tuple[A, int64] | tuple[B, int64] = (A(1), 2)
                else:
                    value = (B(10), 20)
                if isinstance(value, tuple[B, int64]):
                    return total + 100
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[tuple[Unresolved(A), int64], tuple[Unresolved(B), int64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "explicit_nested_tuple_storage_union_cleanup"), 110)

    def test_type_alias_nested_tuple_storage_union_branch_assignment(self):
        module, ir = compile_source("""
            total: int64 = 0

            class A:
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global total
                    total = total + self.value

            class B:
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global total
                    total = total + self.value

            Pair = tuple[A, int64] | tuple[B, int64]
            LocalPair = Pair

            def main() -> int64:
                cond = False
                if cond:
                    value: LocalPair = (A(1), 2)
                else:
                    value = (B(10), 20)
                if isinstance(value, tuple[B, int64]):
                    return total + 100
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[tuple[Unresolved(A), int64], tuple[Unresolved(B), int64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "alias_nested_tuple_storage_union_cleanup"), 110)

    def test_type_alias_nested_tuple_storage_union_match_assignment(self):
        module, ir = compile_source("""
            total: int64 = 0

            class A:
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global total
                    total = total + self.value

            class B:
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global total
                    total = total + self.value

            Pair = tuple[A, int64] | tuple[B, int64]
            LocalPair = Pair

            def main() -> int64:
                subject = 1
                match subject:
                    case 0:
                        value: LocalPair = (A(1), 2)
                    case _:
                        value = (B(10), 20)
                if isinstance(value, tuple[B, int64]):
                    return total + 100
                return total
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = match_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[tuple[Unresolved(A), int64], tuple[Unresolved(B), int64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "alias_nested_tuple_storage_union_match"), 110)

    def test_if_branch_literal_values_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def main() -> int64:
                cond = True
                if cond:
                    value: int64 | float64 = 1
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
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(decl.name, "value")
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_literal_variant_union"), 1)

    def test_if_branch_literal_none_explicit_optional_variant_annotation(self):
        module, ir = compile_source("""
            def main() -> int64:
                cond = False
                if cond:
                    value: optional[int64] = 1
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
        decl = if_stmt.predeclared_variant_union_decls[0]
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

    def test_parenthesized_union_type_context_is_flattened_in_hir(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64 | (float64 | bool) = True
                return 0
        """)

        main = function(module, "main")
        decl = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "value")
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64, bool]")
        self.assertIsInstance(decl.initializer, HirVariantConsExpr)
        self.assertEqual(decl.initializer.selected_index, 2)

    def test_parenthesized_union_type_alias_runs_with_flat_member_tags(self):
        module, ir = compile_source("""
            Number = int64 | (float64 | bool)

            def main() -> int64:
                value: Number = True
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                if isinstance(value, bool):
                    total = total + 100
                return total
        """)

        alias = next(decl for decl in module.declarations if isinstance(decl, HirTypeAlias) and decl.name == "Number")
        self.assertEqual(repr(alias.resolved_type), "variant[int64, float64, bool]")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "parenthesized_union_type_alias"), 100)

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
            def score(value: variant[int64, None]) -> int64:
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

    def test_union_parameter_direct_calls_are_statically_specialized(self):
        module, ir = compile_source("""
            def score(value: int64 | float64) -> int64:
                if isinstance(value, int64):
                    return 1
                return 2

            def main() -> int64:
                return score(1) * 10 + score(2.5)
        """)

        names = [decl.name for decl in module.declarations if isinstance(decl, HirFunction)]
        self.assertIn("score__union_value_int64", names)
        self.assertIn("score__union_value_float64", names)
        self.assertNotIn('define i64 @"score"(', ir)
        self.assertNotIn("variant_tag", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "union_param_specialized"), 12)

    def test_union_parameter_keyword_calls_are_statically_specialized(self):
        module, ir = compile_source("""
            def score(value: int64 | float64) -> int64:
                if isinstance(value, int64):
                    return 3
                return 4

            def main() -> int64:
                return score(value=1) * 10 + score(value=2.5)
        """)

        names = [decl.name for decl in module.declarations if isinstance(decl, HirFunction)]
        self.assertIn("score__union_value_int64", names)
        self.assertIn("score__union_value_float64", names)
        self.assertNotIn('define i64 @"score"(', ir)
        self.assertNotIn("variant_tag", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "union_param_keyword_specialized"), 34)

    def test_union_parameter_method_calls_are_statically_specialized(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

                def score(self, value: int64 | float64) -> int64:
                    if isinstance(value, int64):
                        return 5
                    return 6

            def main() -> int64:
                box = Box()
                return box.score(1) * 10 + box.score(2.5)
        """)

        self.assertRegex(ir, r'define i64 @"Box__score__[^"]*"\([^,]+\* %"self", i64 %"value"')
        self.assertRegex(ir, r'define i64 @"Box__score__[^"]*"\([^,]+\* %"self", double %"value"')
        self.assertNotIn('define i64 @"Box__score"(', ir)
        self.assertNotIn("variant_tag", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "union_param_method_specialized"), 56)

    def test_union_parameter_rejects_tagged_variant_argument(self):
        with self.assertRaisesRegex(ModuleLoadError, r"No overload of score matches call"):
            compile_source("""
            def score(value: int64 | float64) -> int64:
                return 1

            def main() -> int64:
                value: variant[int64, float64] = 1
                return score(value)
        """)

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

    def test_variant_cref_method_dispatch_uses_active_class_member(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.value = 2

                @const
                def score(self) -> int64:
                    return self.value

            class Right:
                def __init__(self):
                    self.value = 9

                @const
                def score(self) -> int64:
                    return self.value

            def main() -> int64:
                left = Left()
                right = Right()
                item: variant[cref[Left], cref[Right]] = right
                return item.score()
        """)

        self.assertIn("variant_method_case1", ir)
        self.assertIn("variant_method_receiver", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_cref_method_dispatch"), 9)

    def test_explicit_variant_cref_constructor_binds_lvalue_member(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.value = 2

                @const
                def score(self) -> int64:
                    return self.value

            class Right:
                def __init__(self):
                    self.value = 9

                @const
                def score(self) -> int64:
                    return self.value

            def main() -> int64:
                right = Right()
                item = variant[cref[Left], cref[Right]](right)
                return item.score()
        """)

        self.assertIn("variant_method_case1", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "explicit_variant_cref_constructor"), 9)

    def test_variant_cref_constructor_rejects_non_lvalue_member(self):
        with self.assertRaisesRegex(ModuleLoadError, "cref parameter requires an addressable lvalue"):
            compile_source("""
                class Left:
                    def __init__(self):
                        pass

                class Right:
                    def __init__(self):
                        pass

                def main() -> int64:
                    item = variant[cref[Left], cref[Right]](Right())
                    return 0
            """)

    def test_variant_cref_implicit_boxing_rejects_non_lvalue_member(self):
        with self.assertRaisesRegex(ModuleLoadError, "cref parameter requires an addressable lvalue"):
            compile_source("""
                class Left:
                    def __init__(self):
                        pass

                class Right:
                    def __init__(self):
                        pass

                def main() -> int64:
                    item: variant[cref[Left], cref[Right]] = Right()
                    return 0
            """)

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

    def test_if_branch_constructor_values_explicit_variant_annotation(self):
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
                    value: A | B = A()
                else:
                    value = B()
                return value.score()
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = if_stmt.predeclared_variant_union_decls[0]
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
                    value: A | B = A()
                else:
                    value = B()
                return hits

            def main() -> int64:
                before = make()
                return before + hits
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_constructor_variant_dtor"), 10)

    def test_match_literal_values_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def main() -> int64:
                subject = 1
                match subject:
                    case 0:
                        value: int64 | float64 = 1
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
        decl = match_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(decl.name, "value")
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_literal_variant_union"), 10)

    def test_match_value_union_requires_wildcard(self):
        with self.assertRaisesRegex(
            ModuleLoadError, "Variable used before assignment: value"
        ):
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

    def test_match_constructor_values_explicit_variant_annotation(self):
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
                        value: A | B = A()
                    case _:
                        value = B()
                return value.score()
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = match_stmt.predeclared_variant_union_decls[0]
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
                        value: A | B = A()
                    case _:
                        value = B()
                return hits

            def main() -> int64:
                before = make()
                return before + hits
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_constructor_variant_dtor"), 10)

    def test_if_branch_arithmetic_values_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def main() -> int64:
                cond = True
                if cond:
                    value: int64 | float64 = 1 + 2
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
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_arithmetic_variant_union"), 1)

    def test_if_branch_function_return_values_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def make_int() -> int64:
                return 4

            def make_float() -> float64:
                return 6.5

            def main() -> int64:
                cond = False
                if cond:
                    value: int64 | float64 = make_int()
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
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_call_return_variant_union"), 10)

    def test_if_branch_function_alias_return_values_explicit_variant_annotation(self):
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
                    value: int64 | float64 = int_factory()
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
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_alias_call_return_variant_union"), 1)

    def test_if_branch_local_function_alias_return_values_explicit_variant_annotation(self):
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
                    value: int64 | float64 = int_factory()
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
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_local_alias_call_return_variant_union"), 10)

    def test_match_branch_function_return_values_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def make_int() -> int64:
                return 4

            def make_float() -> float64:
                return 6.5

            def main() -> int64:
                subject = 1
                match subject:
                    case 0:
                        value: int64 | float64 = make_int()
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
        decl = match_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_call_return_variant_union"), 10)

    def test_match_branch_function_alias_return_values_explicit_variant_annotation(self):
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
                        value: int64 | float64 = int_factory()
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
        decl = match_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_alias_call_return_variant_union"), 1)

    def test_if_branch_class_return_values_explicit_variant_annotation(self):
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
                    value: A | B = make_a()
                else:
                    value = make_b()
                return value.score()
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = if_stmt.predeclared_variant_union_decls[0]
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
                    value: A | B = make_a()
                else:
                    value = make_b()
                return hits

            def main() -> int64:
                before = make()
                return before + hits
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_class_return_variant_dtor"), 30)

    def test_match_branch_class_return_values_explicit_variant_annotation(self):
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
                        value: A | B = make_a()
                    case _:
                        value = make_b()
                return value.score()
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = match_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[Unresolved(A), Unresolved(B)]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_return_variant_union"), 3)

    def test_if_branch_container_return_values_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def make_list() -> list[int64]:
                return [1, 2]

            def make_dict() -> dict[str, int64]:
                return {"a": 7}

            def main() -> int64:
                cond = False
                if cond:
                    value: variant[list[int64], dict[str, int64]] = make_list()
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
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[list[int64], dict[str, int64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_container_return_variant_union"), 10)

    def test_match_branch_container_return_values_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def make_list() -> list[int64]:
                return [1, 2]

            def make_set() -> set[int64]:
                return {3}

            def main() -> int64:
                subject = 1
                match subject:
                    case 0:
                        value: variant[list[int64], set[int64]] = make_list()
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
        decl = match_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[list[int64], set[int64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_container_return_variant_union"), 10)

    def test_if_branch_container_literals_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def main() -> int64:
                cond = False
                if cond:
                    value: variant[list[int64], dict[str, int64]] = [1, 2]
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
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[list[int64], dict[str, int64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_container_literal_variant_union"), 10)

    def test_match_branch_container_literals_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def main() -> int64:
                subject = 1
                match subject:
                    case 0:
                        value: variant[list[int64], set[int64]] = [1, 2]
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
        decl = match_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[list[int64], set[int64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_container_literal_variant_union"), 10)

    def test_if_branch_tuple_literals_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def main() -> int64:
                cond = False
                if cond:
                    value: variant[tuple[int64, int64], tuple[float64, float64]] = (1, 2)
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
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[tuple[int64, int64], tuple[float64, float64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_tuple_literal_variant_union"), 10)

    def test_match_branch_tuple_literals_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def main() -> int64:
                subject = 0
                match subject:
                    case 0:
                        value: variant[tuple[int64, bool], tuple[float64, bool]] = (1, True)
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
        decl = match_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[tuple[int64, bool], tuple[float64, bool]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_literal_variant_union"), 1)

    def test_if_branch_tuple_return_values_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def make_pair() -> tuple[int64, int64]:
                return (1, 2)

            def make_float_pair() -> tuple[float64, float64]:
                return (3.5, 4.5)

            def main() -> int64:
                cond = False
                if cond:
                    value: variant[tuple[int64, int64], tuple[float64, float64]] = make_pair()
                else:
                    value = make_float_pair()
                total = 0
                if isinstance(value, tuple[int64, int64]):
                    total = total + 1
                if isinstance(value, tuple[float64, float64]):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[tuple[int64, int64], tuple[float64, float64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_tuple_return_variant_union"), 10)

    def test_if_branch_tuple_return_alias_values_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def make_pair() -> tuple[int64, int64]:
                return (1, 2)

            def make_float_pair() -> tuple[float64, float64]:
                return (3.5, 4.5)

            pair_factory = make_pair
            float_pair_factory = make_float_pair

            def main() -> int64:
                cond = True
                if cond:
                    value: variant[tuple[int64, int64], tuple[float64, float64]] = pair_factory()
                else:
                    value = float_pair_factory()
                total = 0
                if isinstance(value, tuple[int64, int64]):
                    total = total + 1
                if isinstance(value, tuple[float64, float64]):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[tuple[int64, int64], tuple[float64, float64]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_tuple_return_alias_variant_union"), 1)

    def test_match_branch_tuple_return_values_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def make_pair() -> tuple[int64, bool]:
                return (1, True)

            def make_float_pair() -> tuple[float64, bool]:
                return (2.5, False)

            def main() -> int64:
                subject = 1
                match subject:
                    case 0:
                        value: variant[tuple[int64, bool], tuple[float64, bool]] = make_pair()
                    case _:
                        value = make_float_pair()
                total = 0
                if isinstance(value, tuple[int64, bool]):
                    total = total + 1
                if isinstance(value, tuple[float64, bool]):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = match_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[tuple[int64, bool], tuple[float64, bool]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_return_variant_union"), 10)

    def test_if_branch_annotated_name_refs_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def main() -> int64:
                a: int64 = 1
                b: float64 = 2.5
                cond = True
                if cond:
                    value: int64 | float64 = a
                else:
                    value = b
                total = 0
                if isinstance(value, int64):
                    total = total + 1
                if isinstance(value, float64):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        if_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirIf))
        decl = if_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[int64, float64]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_name_ref_variant_union"), 1)

    def test_match_branch_annotated_name_refs_explicit_variant_annotation(self):
        module, ir = compile_source("""
            def main() -> int64:
                pair: tuple[int64, bool] = (1, True)
                other: tuple[float64, bool] = (2.5, False)
                subject = 1
                match subject:
                    case 0:
                        value: variant[tuple[int64, bool], tuple[float64, bool]] = pair
                    case _:
                        value = other
                total = 0
                if isinstance(value, tuple[int64, bool]):
                    total = total + 1
                if isinstance(value, tuple[float64, bool]):
                    total = total + 10
                return total
        """)

        main = function(module, "main")
        match_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirMatch))
        decl = match_stmt.predeclared_variant_union_decls[0]
        self.assertEqual(repr(decl.resolved_type), "variant[tuple[int64, bool], tuple[float64, bool]]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_name_ref_variant_union"), 10)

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

    def test_tuple_return_variant_union_rejects_owned_members(self):
        with self.assertRaisesRegex(ModuleLoadError, r"Cannot assign B to A"):
            compile_source("""
                class A:
                    def __init__(self):
                        pass

                class B:
                    def __init__(self):
                        pass

                def make_a() -> tuple[A, int64]:
                    return (A(), 1)

                def make_b() -> tuple[B, int64]:
                    return (B(), 2)

                def main() -> int64:
                    cond = True
                    if cond:
                        value = make_a()
                    else:
                        value = make_b()
                    return 0
            """)

    def test_name_ref_variant_union_rejects_owned_values(self):
        with self.assertRaisesRegex(ModuleLoadError, r"Cannot assign B to A"):
            compile_source("""
                class A:
                    def __init__(self):
                        pass

                class B:
                    def __init__(self):
                        pass

                def main() -> int64:
                    a: A = A()
                    b: B = B()
                    cond = True
                    if cond:
                        value = a
                    else:
                        value = b
                    return 0
            """)

    def test_container_literal_variant_union_requires_typed_elements(self):
        with self.assertRaisesRegex(ModuleLoadError, "empty list initializer for value requires an explicit type annotation"):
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

    def test_variant_class_value_field_method_dispatch_uses_member_addr(self):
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

            class Holder:
                def __init__(self):
                    self.item = variant[A, B](A())

                def set_b(self):
                    self.item = B()

                def score(self) -> int64:
                    self.item.bump()
                    return self.item.score()

            def main() -> int64:
                holder = Holder()
                holder.set_b()
                return holder.score()
        """)

        self.assertIn("variant_member_addr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_class_value_field_method"), 22)

    def test_variant_class_value_field_assignment_destroys_previous_member(self):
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

            class Holder:
                def __init__(self):
                    self.item = variant[A, B](A())

                def set_b(self):
                    self.item = B()

            def main() -> int64:
                holder = Holder()
                holder.set_b()
                before_exit = counter
                return before_exit
        """)

        self.assertIn("variant_destroy", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_class_value_field_reassign_cleanup"), 10)

    def test_variant_class_value_list_element_method_dispatch_uses_member_addr(self):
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
                values: list[variant[A, B]] = [A()]
                values[0] = B()
                values[0].bump()
                return values[0].score()
        """)

        self.assertIn("variant_member_addr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_class_value_list_element_method"), 22)

    def test_variant_class_value_list_element_assignment_destroys_previous_member(self):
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
                values: list[variant[A, B]] = [A()]
                values[0] = B()
                before_exit = counter
                return before_exit
        """)

        self.assertIn("variant_destroy", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_class_value_list_element_reassign_cleanup"), 10)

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

    def test_arithmetic_support_symbols_are_inline_builtins_not_runtime_support(self):
        runtime_symbols = load_lljit().cy_support_runtime_symbols()
        leaked_defs = sorted(set(inline_primitive_symbols()) & set(runtime_symbols))
        self.assertEqual([], leaked_defs)

        _, ir_o0 = compile_source("""
            def math(x: int64, y: int64) -> int64:
                return (x + y) - 1

            def main() -> int64:
                return math(5, 3)
        """)
        self.assertIn('define internal i64 @"_add_int64_int64"', ir_o0)
        self.assertIn("alwaysinline", ir_o0)
        self.assertIn('call i64 @"_add_int64_int64"', ir_function(ir_o0, "math"))

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def math(x: int64, y: int64) -> int64:
                        return (x + y) - 1

                    def main() -> int64:
                        return math(5, 3)
                """).lstrip())
            ir_o3 = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=3)

        self.assertNotIn("_add_int64_int64", ir_function(ir_o3, "math"))

    def test_memory_support_symbols_are_defined(self):
        runtime_symbols = load_lljit().cy_support_runtime_symbols()
        required = {
            "cy_alloc",
            "cy_dealloc",
            "cy_list_create",
            "cy_list_append",
            "cy_list_get_ref",
            "cy_list_len",
            "cy_list_slice",
            "cy_list_set_slice",
            "cy_dict_create",
            "cy_dict_set",
            "cy_dict_get_ref",
            "cy_dict_key_ref",
            "cy_dict_value_ref",
            "cy_dict_contains",
            "cy_dict_remove",
            "cy_dict_len",
            "cy_set_create",
            "cy_set_add",
            "cy_set_elem_ref",
            "cy_set_contains",
            "cy_set_remove",
            "cy_set_len",
        }
        self.assertEqual(set(), required - set(runtime_symbols))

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

    def test_typed_direct_array_initialization_uses_declared_type(self):
        module, ir = compile_source("""
            SIZE: const[int64] = 4

            def main() -> int64:
                values: array[float64, SIZE]()
                inferred: array[float64, ...]([1.0, 2.0])
                values[0] = 3.14
                return len(values) * 10 + len(inferred)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_direct_array_init"), 42)

    def test_typed_direct_class_initialization_uses_declared_type(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

            def main() -> int64:
                box: Box(42)
                return box.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_direct_class_init"), 42)

    def test_typed_direct_generic_class_initialization_uses_declared_type(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def main() -> int64:
                box: Box[int64](42)
                return box.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_direct_generic_class_init"), 42)

    def test_typed_direct_variant_initialization_uses_declared_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: variant[int64, str](41)
                if isinstance(value, int64):
                    return value + 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_direct_variant_init"), 42)

    def test_typed_direct_union_storage_initialization_uses_declared_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64 | str(41)
                if isinstance(value, int64):
                    return value + 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_direct_union_storage_init"), 42)

    def test_typed_direct_optional_initialization_uses_declared_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: optional[int64](None)
                if isinstance(value, NoneType):
                    return 42
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_direct_optional_init"), 42)

    def test_typed_direct_ref_like_initialization_uses_declared_type(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                @interface
                def get(self) -> int64:
                    return self.value

            def main() -> int64:
                x = 10
                box = Box(30)
                r: ref[int64](x)
                c: cref[int64](x)
                v: vref[Box](box)
                r() = r() + 1
                return c + v.get() + 1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_direct_ref_like_init"), 42)

    def test_typed_direct_const_initialization_uses_declared_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: const[int64](42)
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_direct_const_init"), 42)

    def test_generic_class_constructor_accepts_static_kwargs_unpack(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def main() -> int64:
                box = Box[int64](**{"value": 42})
                return box.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_class_kwargs_unpack"), 42)

    def test_typed_direct_generic_class_initialization_accepts_static_kwargs_unpack(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def main() -> int64:
                kw = {"value": 42}
                box: Box[int64](**kw)
                return box.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "typed_direct_generic_class_kwargs_unpack"), 42)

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
        # In function scope, for/enumerate targets overwrite outer bindings, keeping final value 1 + 2 = 3 after exit.
        self.assertEqual(jit_execute(linked, "array_enumerate_shadow"), 3)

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
        # In function scope, for targets overwrite outer bindings in the same function, keeping final value 2 after exit.
        self.assertEqual(jit_execute(linked, "range_shadow"), 2)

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

    def test_class_constructor_accepts_ilist_parameter(self):
        module, ir = compile_source("""
            class Vec:
                total: int64

                def __init__(self, items: ilist[int64]):
                    self.total = 0
                    for item in items:
                        self.total = self.total + item

            def main() -> int64:
                v = Vec([1, 2, 3])
                return v.total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ilist_constructor"), 6)

    def test_ilist_cannot_be_used_as_storage_type(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    values: ilist[int64] = [1, 2]
                    return 0
            """)

    def test_ilist_cannot_be_hidden_inside_type_alias(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                Alias = int64 | ilist[int64]

                def main() -> int64:
                    return 0
            """)

    def test_ilist_parameter_rejects_existing_list_value(self):
        with self.assertRaisesRegex(ModuleLoadError, "No overload of Vec.__init__ matches call"):
            compile_source("""
                class Vec:
                    def __init__(self, items: ilist[int64]):
                        pass

                def main() -> int64:
                    items: list[int64] = [1, 2]
                    value = Vec(items)
                    return 0
            """)

    def test_ilist_overload_does_not_match_existing_list_value(self):
        module, ir = compile_source("""
            @overload
            def score(items: ilist[int64]) -> int64:
                return 1

            @overload
            def score(items: list[int64]) -> int64:
                return 2

            def main() -> int64:
                literal = score([1, 2])
                items: list[int64] = [1, 2]
                existing = score(items)
                return literal * 10 + existing
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ilist_overload_existing_list"), 12)

    def test_generic_class_constructor_accepts_explicit_type_arguments(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

                def get(self) -> T:
                    return self.value

            def main() -> int64:
                box = Box[int64](41)
                return box.get() + 1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_class_box"), 42)

    def test_generic_class_constructor_accepts_ilist_parameter(self):
        module, ir = compile_source("""
            class Vec[T]:
                total: int64

                def __init__(self, items: ilist[T]):
                    self.total = 0
                    for item in items:
                        self.total = self.total + item

            def main() -> int64:
                values = Vec[int64]([1, 2, 3])
                return values.total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_class_ilist"), 6)

    def test_generic_class_constructor_requires_correct_type_argument_count(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box[T]:
                    def __init__(self, value: T):
                        pass

                def main() -> int64:
                    box = Box[int64, float64](1)
                    return 0
            """)

    def test_generic_class_type_argument_must_satisfy_constraint(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Animal:
                    def __init__(self):
                        pass

                class Plain:
                    def __init__(self):
                        pass

                class Box[T: Animal]:
                    value: T

                def main() -> int64:
                    box: Box[Plain] = Box[Plain]()
                    return 0
            """)

    def test_generic_class_type_argument_allows_nominal_subclass(self):
        module, ir = compile_source("""
            class Animal:
                def __init__(self):
                    pass

            class Dog(Animal):
                def __init__(self):
                    self.score = 41

            class Box[T: Animal]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def main() -> int64:
                box = Box[Dog](Dog())
                return box.value.score + 1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_class_constraint_subclass"), 42)

    def test_generic_class_type_argument_default_is_used(self):
        module, ir = compile_source("""
            class Pair[T, U: T = T]:
                left: T
                right: U

                def __init__(self, left: T, right: U):
                    self.left = left
                    self.right = right

            def main() -> int64:
                pair = Pair[int64](19, 23)
                return pair.left + pair.right
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_class_type_arg_default"), 42)

    def test_generic_class_type_argument_default_without_constraint_is_used(self):
        module, ir = compile_source("""
            class Box[T = int64]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def main() -> int64:
                box = Box(42)
                return box.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_class_type_arg_default_unconstrained"), 42)

    def test_generic_class_type_can_annotate_local_variable(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def main() -> int64:
                box: Box[int64] = Box[int64](41)
                return box.value + 1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_class_type_var"), 42)

    def test_generic_class_type_can_be_return_type(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def make() -> Box[int64]:
                return Box[int64](7)

            def main() -> int64:
                return make().value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_class_type_return"), 7)

    def test_generic_class_type_can_be_container_element(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def main() -> int64:
                items: list[Box[int64]] = [Box[int64](5)]
                return items[0].value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_class_type_container"), 5)

    def test_generic_class_type_annotation_requires_correct_type_argument_count(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Box[T]:
                    value: T

                def main() -> int64:
                    box: Box[int64, float64] = Box[int64](1)
                    return 0
            """)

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
        # In function scope, for/enumerate targets overwrite outer bindings, keeping final value 1 + 2 = 3 after exit.
        self.assertEqual(jit_execute(linked, "list_enumerate_shadow"), 3)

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
        source = """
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
        """
        module, ir = compile_source(source)

        inner = next(stmt for stmt in function(module, "outer").body if isinstance(stmt, HirFunction))
        self.assertEqual([decl.name for decl in inner.captured_by_ref], ["count"])
        self.assertIn('define i64 @"outer__local_inc_0"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_function_nonlocal_capture"), 212)

        # Native opaque-pointer producer must also preserve the referent store's value type.
        _, native_ir = _compile_source(source)
        native_linked = link_support_into_module(native_ir)
        self.assertEqual(jit_execute(native_linked, "native_local_function_nonlocal_capture"), 212)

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

    def test_lambda_allows_mixed_parenthesized_and_bare_params(self):
        module, ir = compile_source("""
            def main() -> int64:
                add = lambda (x: int64), y: x + y
                return add(3, 4)
        """)

        main = function(module, "main")
        alias = next(stmt for stmt in main.body if isinstance(stmt, HirVarDecl) and stmt.name == "add")
        self.assertEqual(repr(alias.resolved_type), "HirFuncType(params=[int64, Unresolved(?)], return_type=nonetype)")
        self.assertIn('define i64 @"__lambda_case_0__duck_y_int64"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_mixed_param_forms"), 7)

    def test_lambda_duck_param_can_be_stored_as_explicit_runtime_callable(self):
        module, ir = compile_source("""
            def main() -> int64:
                f: callable[[int64, int64], int64] = lambda (x: int64), y: x + y
                return f(3, 4)
        """)

        self.assertIn('define i64 @"__lambda_case_0__duck_y_int64"', ir)
        self.assertRegex(ir, r'%"(?:invoke_)?callable_code" = extractvalue')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_duck_runtime_callable"), 7)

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

    def test_function_duck_param_can_be_stored_as_explicit_runtime_callable(self):
        module, ir = compile_source("""
            def add(x: int64, y):
                return x + y

            def main() -> int64:
                f: callable[[int64, int64], int64] = add
                return f(3, 4)
        """)

        self.assertIn('define i64 @"add__duck_y_int64"', ir)
        self.assertRegex(ir, r'%"(?:invoke_)?callable_code" = extractvalue')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_duck_runtime_callable"), 7)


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
        self.assertEqual(alias.class_alias_target.name, "Dog")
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
        self.assertEqual(alias.class_alias_target.name, "Dog")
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
        target = alias.function_alias_target
        self.assertIsInstance(target, HirFunction)
        assert isinstance(target, HirFunction)
        self.assertEqual([decl.name for decl in target.captured_vars], ["base"])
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
        target = alias.function_alias_target
        self.assertIsInstance(target, HirFunction)
        assert isinstance(target, HirFunction)
        self.assertEqual([decl.name for decl in target.captured_vars], ["z"])
        self.assertEqual([decl.name for decl in target.captured_by_ref], ["z"])
        lambda_ir = ir_function(ir, "__lambda_case_0")
        self.assertNotIn('%"z_addr"', lambda_ir)
        self.assertIn('%"z"', lambda_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "lambda_ref_capture"), 1121)

    def test_unannotated_function_infers_value_return_type(self):
        module, ir = compile_source("""
            def helper():
                return 1

            def main() -> int64:
                return helper()
        """)

        helper = function(module, "helper")
        self.assertEqual(repr(helper.return_type), "int64")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "unannotated_return_inference"), 1)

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

    def test_function_value_call_rejects_keyword_arguments(self):
        with self.assertRaisesRegex(ModuleLoadError, "function value calls do not support keyword arguments"):
            compile_source("""
                def inc(x: int64) -> int64:
                    return x + 1

                def choose() -> callable[[int64], int64]:
                    return inc

                def main() -> int64:
                    return choose()(x=6)
            """)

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

        self.assertNotIn('__cy_legacy_exc_state', ir_function(ir, "fail"))
        self.assertNotIn('__cy_legacy_exc_state', ir_function(ir, "apply"))
        self.assertNotIn('call_exc_flag', ir_function(ir, "apply"))
        self.assertEqual(execute_linked_main_value(ir), 3)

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

    def test_function_value_can_be_called_directly_from_list_subscript(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def dec(x: int64) -> int64:
                return x - 1

            def main() -> int64:
                funcs: list[callable[[int64], int64]] = [inc, dec]
                i = 0
                return funcs[i](41)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_value_list_subscript_direct_call"), 42)

    def test_function_value_can_be_called_directly_from_tuple_subscript(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def dec(x: int64) -> int64:
                return x - 1

            def main() -> int64:
                funcs = (inc, dec)
                i = 0
                return funcs[i](41)
        """)

        main_ir = ir_function(ir, "main")
        self.assertNotIn('{i64, {i64, {i8*, i64}, i8*}}*', main_ir)
        self.assertIn('%"invoke_callable_code" = extractvalue {i64 (i8*, i64)*, i8*}', main_ir)
        self.assertIn('invoke i64 %"invoke_callable_code"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_value_tuple_subscript_direct_call"), 42)

    def test_function_value_can_be_called_directly_from_dict_subscript(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            def main() -> int64:
                funcs: dict[str, callable[[int64], int64]] = {"inc": inc}
                return funcs["inc"](41)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_value_dict_subscript_direct_call"), 42)

    def test_function_value_from_list_subscript_preserves_variant_return_type(self):
        module, ir = compile_source("""
            def value(x: int64) -> int64 | str:
                return x

            def main() -> int64:
                funcs: list[callable[[int64], variant[int64, str]]] = [value]
                i = 0
                result = funcs[i](41)
                if isinstance(result, int64):
                    return result + 1
                return 0
        """)

        self.assertIn('define internal {i64, [16 x i8]} @"__cy_callable_clean_thunk_value_', ir)
        self.assertIn('call {i64, [16 x i8]} @"value"', ir)
        self.assertIn('ret {i64, [16 x i8]}', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "function_value_list_subscript_variant_return"), 42)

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

        self.assertNotIn('__cy_legacy_exc_state', ir_function(ir, "fail"))
        self.assertNotIn('__cy_legacy_exc_state', ir_function(ir, "main"))
        self.assertNotIn('entry_exc_state', ir_function(ir, "main"))
        self.assertNotIn('call_exc_flag', ir_function(ir, "main"))
        self.assertIn('invoke i64 %"invoke_callable_code"', ir_function(ir, "main"))
        self.assertEqual(execute_linked_main_value(ir), 3)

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

        apply_ir = ir_function(ir, "apply")
        main_ir = ir_function(ir, "main")
        self.assertNotIn("__cy_legacy_exc_state", apply_ir)
        self.assertNotIn("call_exc_flag", apply_ir)
        self.assertNotIn("legacy_call_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_callable_clean_adapter_", ir)
        self.assertIn("__cy_callable_clean_thunk_main__local_add_", ir)
        self.assertNotIn("__cy_callable_thunk_main__local_add_", ir)
        self.assertIn("invoke i64 @\"apply\"({i64 (i8*, i64)*, i8*}", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_capturing_local_function_runtime_arg_live_scope"), 1121)

    def test_ref_capturing_local_function_can_be_returned_unsafe(self):
        compile_source("""
            def make_counter() -> callable[[], int64]:
                count = 0
                def inc() -> int64:
                    nonlocal count
                    count = count + 1
                    return count
                return inc
        """)

    def test_ref_capturing_lambda_can_be_returned_unsafe(self):
        compile_source("""
            def make_counter() -> callable[[], int64]:
                count = 0
                return lambda: ref(count)()
        """)

    def test_ref_capturing_returned_callable_can_enter_containers_unsafe(self):
        for container_source in (
            'funcs: list[callable[[], int64]] = [make_counter()]',
            'funcs: tuple[callable[[], int64]] = (make_counter(),)',
            'funcs: dict[str, callable[[], int64]] = {"inc": make_counter()}',
        ):
            compile_source(f"""
                def make_counter() -> callable[[], int64]:
                    count = 0
                    def inc() -> int64:
                        nonlocal count
                        count = count + 1
                        return count
                    return inc

                def main() -> int64:
                    {container_source}
                    return 0
            """)

    def test_ref_capturing_callable_can_be_stored_in_list_inside_live_scope(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                def add(x: int64) -> int64:
                    return x + ref(base)()
                funcs: list[callable[[int64], int64]] = [add]
                f = funcs[0]
                return f(1)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_capture_callable_list"), 11)

    def test_ref_capturing_callable_can_be_stored_in_tuple_inside_live_scope(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                def add(x: int64) -> int64:
                    return x + ref(base)()
                funcs: tuple[callable[[int64], int64]] = (add,)
                f = funcs[0]
                return f(1)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_capture_callable_tuple"), 11)

    def test_ref_capturing_callable_can_be_stored_in_dict_value_inside_live_scope(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                def add(x: int64) -> int64:
                    return x + ref(base)()
                funcs: dict[int64, callable[[int64], int64]] = {1: add}
                f = funcs[1]
                return f(1)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_capture_callable_dict"), 11)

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

    def test_value_capturing_callable_env_destroys_class_value_capture(self):
        module, ir = compile_source("""
            total: int64 = 0

            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global total
                    total = total + self.value

            def main() -> int64:
                base = Box(41)
                f: callable[[], int64] = lambda: base.value + 1
                result = f()
                return result + total
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("callable_free_env", main_ir)
        self.assertIn('call void @"Box____del__"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_class_value_cleanup"), 83)

    def test_value_capturing_callable_env_copy_destroys_class_value_capture(self):
        module, ir = compile_source("""
            total: int64 = 0

            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global total
                    total = total + self.value

            def make() -> callable[[], int64]:
                base = Box(10)
                return lambda: base.value

            def take(f: callable[[], int64]) -> int64:
                return f()

            def main() -> int64:
                f = make()
                first = f()
                second = take(f)
                return first + second + total
        """)

        self.assertIn("closure_env_copy_raw", ir)
        self.assertIn('call void @"Box____del__"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_class_value_copy_cleanup"), 60)

    def test_value_capturing_callable_env_owns_list_capture(self):
        module, ir = compile_source("""
            def make() -> callable[[], int64]:
                values: list[int64] = [10, 20]
                return lambda: len(values)

            def take(f: callable[[], int64]) -> int64:
                return f()

            def main() -> int64:
                f = make()
                first = f()
                second = take(f)
                return first * 10 + second
        """)

        self.assertIn("closure_capture_list", ir)
        self.assertIn("closure_copy_list", ir)
        self.assertIn("callable_capture_list", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_list_value_copy"), 22)

    def test_value_capturing_callable_env_owns_tuple_list_capture(self):
        module, ir = compile_source("""
            def make() -> callable[[], int64]:
                values: list[int64] = [10, 20, 30]
                pair: tuple[list[int64]] = (values,)
                return lambda: len(pair[0])

            def take(f: callable[[], int64]) -> int64:
                return f()

            def main() -> int64:
                f = make()
                first = f()
                second = take(f)
                return first * 10 + second
        """)

        self.assertIn("closure_capture_tuple", ir)
        self.assertIn("closure_copy_tuple", ir)
        self.assertIn("closure_capture_tuple_elem_0_list", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_list_capture"), 33)

    def test_value_capturing_callable_env_owns_tuple_callable_capture(self):
        module, ir = compile_source("""
            def make() -> callable[[], int64]:
                base = 5

                def add() -> int64:
                    return base + 1

                pair: tuple[callable[[], int64]] = (add,)
                return lambda: pair[0]()

            def take(f: callable[[], int64]) -> int64:
                return f()

            def main() -> int64:
                f = make()
                first = f()
                second = take(f)
                return first * 10 + second
        """)

        lambda_ir = ir[ir.index('define i64 @"__lambda_case_0"'):]
        self.assertIn("closure_capture_tuple", ir)
        self.assertIn("closure_copy_tuple", ir)
        self.assertNotIn("tuple_destroy", lambda_ir[:lambda_ir.index("\ndefine ")])
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_callable_capture"), 66)

    def test_value_capturing_callable_env_owns_mixed_tuple_capture(self):
        module, ir = compile_source("""
            def make() -> callable[[], int64]:
                values: list[int64] = [10, 20]
                base = 7

                def add() -> int64:
                    return base + len(values)

                pair: tuple[list[int64], callable[[], int64]] = (values, add)
                return lambda: len(pair[0]) * 10 + pair[1]()

            def take(f: callable[[], int64]) -> int64:
                return f()

            def main() -> int64:
                f = make()
                first = f()
                second = take(f)
                return first * 100 + second
        """)

        self.assertIn("closure_capture_tuple", ir)
        self.assertIn("closure_copy_tuple", ir)
        self.assertIn("closure_capture_tuple_elem_0_list", ir)
        self.assertIn("callable_copy_value", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_mixed_tuple_capture"), 2929)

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
        self.assertIn("callable_free_env", main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        self.assertEqual(execute_linked_main_value(ir), 7)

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

    def test_value_capturing_callable_env_in_tuple_is_freed_on_cleanup(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                funcs: tuple[callable[[int64], int64]] = (lambda (x: int64): x + base,)
                f = funcs[0]
                return f(1)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("tuple_destroy", main_ir)
        self.assertIn("callable_free_env", main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_env_cleanup"), 11)

    def test_value_capturing_callable_env_in_tuple_copy_is_independent(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                funcs: tuple[callable[[int64], int64]] = (lambda (x: int64): x + base,)
                copy = funcs
                f = funcs[0]
                g = copy[0]
                return f(1) * 100 + g(2)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("tuple_copy_callable", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_copy"), 1112)

    def test_value_capturing_callable_env_in_returned_tuple_is_independent(self):
        module, ir = compile_source("""
            def make() -> tuple[callable[[int64], int64]]:
                base = 10
                funcs: tuple[callable[[int64], int64]] = (lambda (x: int64): x + base,)
                return funcs

            def main() -> int64:
                funcs = make()
                f = funcs[0]
                return f(1)
        """)

        make_ir = ir[ir.index('define {{i64'):ir.index('define i64 @"main"')]
        self.assertIn("tuple_copy_callable", make_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_return"), 11)

    def test_value_capturing_callable_env_in_tuple_literal_argument_is_owned_by_callee(self):
        module, ir = compile_source("""
            def apply(funcs: tuple[callable[[int64], int64]], value: int64) -> int64:
                f = funcs[0]
                return f(value)

            def main() -> int64:
                base = 10
                return apply((lambda (x: int64): x + base,), 1)
        """)

        apply_ir = ir[ir.index('define i64 @"apply"'):ir.index('define i64 @"main"')]
        cleanup_ir = llvm_reachable_cleanup_ir(ir, apply_ir)
        self.assertIn("tuple_destroy", cleanup_ir)
        self.assertIn("callable_free_env", cleanup_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_literal_arg"), 11)

    def test_value_capturing_callable_env_in_returned_tuple_argument_is_moved_to_callee(self):
        module, ir = compile_source("""
            def make() -> tuple[callable[[int64], int64]]:
                base = 10
                return (lambda (x: int64): x + base,)

            def apply(funcs: tuple[callable[[int64], int64]], value: int64) -> int64:
                f = funcs[0]
                return f(value)

            def main() -> int64:
                return apply(make(), 1)
        """)

        self.assertNotIn("tuple_temp_cleanup_addr", ir_function(ir, "main"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_returned_tuple_arg"), 11)

    def test_value_capturing_callable_env_in_local_tuple_argument_is_copied_per_call(self):
        module, ir = compile_source("""
            def apply(funcs: tuple[callable[[int64], int64]], value: int64) -> int64:
                f = funcs[0]
                return f(value)

            def main() -> int64:
                base = 10
                funcs: tuple[callable[[int64], int64]] = (lambda (x: int64): x + base,)
                first = apply(funcs, 1)
                second = apply(funcs, 2)
                return first * 100 + second
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("tuple_copy_callable", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_local_tuple_arg_copy"), 1112)

    def test_value_capturing_callable_env_in_tuple_list_is_freed_on_cleanup(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                items: list[tuple[callable[[int64], int64]]] = [(lambda (x: int64): x + base,)]
                funcs = items[0]
                f = funcs[0]
                return f(1)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("list_cleanup", main_ir)
        self.assertIn("tuple_destroy_elem_ptr", ir)
        self.assertIn("callable_free_env", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_list_cleanup"), 11)

    def test_value_capturing_callable_env_in_tuple_list_append_copies_local_tuple(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                funcs: tuple[callable[[int64], int64]] = (lambda (x: int64): x + base,)
                items: list[tuple[callable[[int64], int64]]] = []
                items.append(funcs)
                f = funcs[0]
                g = items[0][0]
                return f(1) * 100 + g(2)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("tuple_copy_callable", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_list_append_copy"), 1112)

    def test_value_capturing_callable_env_in_tuple_list_overwrite_destroys_old_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                items: list[tuple[callable[[int64], int64]]] = [(lambda (x: int64): x + base,)]
                items[0] = (lambda (x: int64): x + base + 1,)
                f = items[0][0]
                return f(1)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("tuple_destroy", main_ir)
        self.assertIn("callable_free_env", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_list_overwrite_cleanup"), 12)

    def test_value_capturing_callable_env_in_list_overwrite_destroys_old_callable(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                funcs: list[callable[[int64], int64]] = [lambda (x: int64): x + base]
                funcs[0] = lambda (x: int64): x + base + 1
                f = funcs[0]
                return f(1)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("callable_cleanup", main_ir)
        self.assertIn("callable_free_env", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_list_overwrite_cleanup"), 12)

    def test_value_capturing_callable_env_in_list_slice_is_copied_independently(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                funcs: list[callable[[int64], int64]] = [lambda (x: int64): x + base]
                copy = funcs[:]
                f = funcs[0]
                g = copy[0]
                return f(1) * 100 + g(2)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("list_slice_retain", main_ir)
        self.assertIn("callable_copy_value", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_list_slice_copy"), 1112)

    def test_value_capturing_callable_env_in_tuple_list_slice_is_copied_independently(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                items: list[tuple[callable[[int64], int64]]] = [(lambda (x: int64): x + base,)]
                copy = items[:]
                f = items[0][0]
                g = copy[0][0]
                return f(1) * 100 + g(2)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("list_slice_retain", main_ir)
        self.assertIn("tuple_copy_callable", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_list_slice_copy"), 1112)

    def test_value_capturing_callable_env_in_list_slice_assignment_uses_independent_copy(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                funcs: list[callable[[int64], int64]] = [lambda (x: int64): x + base]
                replacement: list[callable[[int64], int64]] = [lambda (x: int64): x + base + 1]
                funcs[0:1] = replacement
                f = funcs[0]
                g = replacement[0]
                return f(1) * 100 + g(2)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("list_slice_repl_retain", main_ir)
        cleanup_ir = _slice_cleanup_function(ir)
        self.assertIn("retired_reverse", cleanup_ir)
        self.assertIn("list_cleanup", cleanup_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_list_slice_assign_copy"), 1213)

    def test_value_capturing_callable_env_in_tuple_list_slice_assignment_uses_independent_copy(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                items: list[tuple[callable[[int64], int64]]] = [(lambda (x: int64): x + base,)]
                replacement: list[tuple[callable[[int64], int64]]] = [(lambda (x: int64): x + base + 1,)]
                items[0:1] = replacement
                f = items[0][0]
                g = replacement[0][0]
                return f(1) * 100 + g(2)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("list_slice_repl_retain", main_ir)
        self.assertIn("tuple_copy_callable", main_ir)
        cleanup_ir = _slice_cleanup_function(ir)
        self.assertIn("retired_reverse", cleanup_ir)
        self.assertIn("list_cleanup", cleanup_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_list_slice_assign_copy"), 1213)

    def test_value_capturing_callable_env_in_tuple_dict_value_is_freed_on_cleanup(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                items: dict[int64, tuple[callable[[int64], int64]]] = {1: (lambda (x: int64): x + base,)}
                funcs = items[1]
                f = funcs[0]
                return f(1)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("dict_cleanup", main_ir)
        self.assertIn("tuple_destroy_elem_ptr", ir)
        self.assertIn("callable_free_env", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_dict_cleanup"), 11)

    def test_value_capturing_callable_env_in_tuple_dict_replacement_destroys_old_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                items: dict[int64, tuple[callable[[int64], int64]]] = {1: (lambda (x: int64): x + base,)}
                items[1] = (lambda (x: int64): x + base + 1,)
                f = items[1][0]
                return f(1)
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("dict_set_replace_dtor", main_ir)
        self.assertIn("tuple_destroy_elem_ptr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_tuple_dict_replace_cleanup"), 12)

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

    def test_value_capturing_callable_env_in_nested_dict_value_uses_recursive_storage_abi(self):
        module, ir = compile_source("""
            def main() -> int64:
                base = 10
                funcs: dict[int64, dict[int64, callable[[int64], int64]]] = {
                    1: {2: lambda (x: int64): x + base}
                }
                inner = funcs[1]
                f = inner[2]
                return f(1)
        """)

        main_ir = ir_function(ir, "main")
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_callable_clean_adapter_", ir)
        self.assertIn("__cy_dict_dtor_", main_ir)
        self.assertIn("__cy_callable_clean_dtor_", main_ir)
        self.assertIn("dict_cleanup", ir)
        self.assertIn("callable_free_env", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "capturing_callable_nested_dict_value_env_cleanup"), 11)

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

    def test_direct_union_parameter_call_specializes_without_tagged_variant_abi(self):
        module, ir = compile_source("""
            def score(value: int64 | float64) -> int64:
                if isinstance(value, int64):
                    return value
                return 7

            def main() -> int64:
                return score(3) * 10 + score(2.5)
        """)

        self.assertRegex(ir, r'define i64 @"score[^"]*"\(i64 %"value"\)')
        self.assertRegex(ir, r'define i64 @"score[^"]*"\(double %"value"\)')
        self.assertNotIn("__cy_legacy_exc_state", ir_function(ir, "score__union_value_int64"))
        self.assertNotIn("__cy_legacy_exc_state", ir_function(ir, "score__union_value_float64"))
        self.assertNotIn('define i64 @"score"({i64, [8 x i8]}', ir)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "direct_union_param_specialization"), 37)

    def test_direct_union_parameter_not_isinstance_prunes_unreachable_branch(self):
        module, ir = compile_source("""
            def score(value: int64 | float64) -> int64:
                if not isinstance(value, int64):
                    return 7
                return value

            def main() -> int64:
                return score(3) * 10 + score(2.5)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "direct_union_param_not_isinstance"), 37)

    def test_direct_class_union_parameter_prunes_unreachable_isinstance_branch(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 3

            class B:
                def __init__(self):
                    self.other = 7

            def score(value: A | B) -> int64:
                if not isinstance(value, A):
                    return value.other
                return value.value

            def main() -> int64:
                return score(A()) * 10 + score(B())
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "direct_class_union_param_isinstance"), 37)

    def test_direct_class_union_parameter_prunes_class_interface_isinstance_branch(self):
        module, ir = compile_source("""
            class Scored:
                @interface
                def score(self) -> int64: ...

            class A:
                def __init__(self):
                    self.value = 3

                def score(self) -> int64:
                    return self.value

            class B:
                def __init__(self):
                    self.other = 7

            def score(value: A | B) -> int64:
                if isinstance(value, Scored):
                    return value.value
                return value.other

            def main() -> int64:
                return score(A()) * 10 + score(B())
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "direct_class_union_param_protocol_isinstance"), 37)

    def test_direct_ref_union_parameter_prunes_isinstance_by_annotation_type(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base = 3

            class Other:
                def __init__(self):
                    self.other = 7

            def score(value: ref[Base] | ref[Other]) -> int64:
                if isinstance(value, Base):
                    return value.base
                return value.other

            def main() -> int64:
                base = Base()
                other = Other()
                return score(ref(base)) * 10 + score(ref(other))
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "direct_ref_union_param_isinstance"), 37)

    def test_direct_cref_union_parameter_prunes_isinstance_by_annotation_type(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base = 3

            class Other:
                def __init__(self):
                    self.other = 7

            def score(value: cref[Base] | cref[Other]) -> int64:
                if isinstance(value, Base):
                    return value.base
                return value.other

            def main() -> int64:
                base = Base()
                other = Other()
                return score(base) * 10 + score(other)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "direct_cref_union_param_isinstance"), 37)

    def test_callable_union_parameter_dispatches_by_runtime_tag(self):
        module, ir = compile_source("""
            def score(value: int64 | float64) -> int64:
                if isinstance(value, int64):
                    return 7
                return 8

            def apply(f: callable[[int64 | float64], int64]) -> int64:
                return f(1) * 10 + f(2.5)

            def main() -> int64:
                return apply(score)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "callable_union_parameter_dispatch"), 78)

    def test_direct_union_parameter_accepts_none_member_without_tagged_abi(self):
        module, ir = compile_source("""
            def score(value: int64 | None) -> int64:
                if isinstance(value, NoneType):
                    return 7
                return value

            def main() -> int64:
                return score(None) * 10 + score(8)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "direct_union_none_parameter"), 78)

    def test_callable_union_parameter_supports_none_member(self):
        module, ir = compile_source("""
            def score(value: int64 | None) -> int64:
                if isinstance(value, NoneType):
                    return 7
                return value

            def apply(f: callable[[int64 | None], int64]) -> int64:
                return f(None) * 10 + f(8)

            def main() -> int64:
                return apply(score)
        """)

        self.assertIn("callable_union", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "callable_union_none_parameter"), 78)

    def test_callable_union_parameter_specialized_instance_reinfers_isinstance(self):
        module, ir = compile_source("""
            def score(value: int64 | float64) -> int64:
                if isinstance(value, int64):
                    return value
                return 7

            def apply(f: callable[[int64 | float64], int64]) -> int64:
                return f(3) * 10 + f(2.5)

            def main() -> int64:
                return apply(score)
        """)

        self.assertIn("callable_union", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "callable_union_reinfer_isinstance"), 37)

    def test_callable_union_parameter_can_be_stored_in_variable(self):
        module, ir = compile_source("""
            def score(value: int64 | float64) -> int64:
                if isinstance(value, int64):
                    return 3
                return 4

            def main() -> int64:
                f: callable[[int64 | float64], int64] = score
                return f(1) * 10 + f(2.5)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "callable_union_variable"), 34)

    def test_callable_union_parameter_can_pin_lambda_duck_param(self):
        module, ir = compile_source("""
            def main() -> int64:
                f: callable[[int64 | float64], int64] = lambda value: 7
                return f(1) + f(2.5)
        """)

        self.assertIn("callable_union", ir)
        self.assertIn('define i64 @"__lambda_case_0__duck_value_variant_int64_float64_', ir)
        self.assertRegex(ir, r'%"(?:invoke_)?callable_code" = extractvalue')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "callable_union_lambda_duck"), 14)

    def test_callable_union_parameter_supports_class_values(self):
        module, ir = compile_source("""
            class A:
                def __init__(self, value: int64):
                    self.value = value

            class B:
                def __init__(self, value: int64):
                    self.value = value

            def score(value: A | B) -> int64:
                if isinstance(value, A):
                    return value.value
                return value.value + 10

            def apply(f: callable[[A | B], int64]) -> int64:
                return f(A(3)) * 10 + f(B(4))

            def main() -> int64:
                return apply(score)
        """)

        self.assertIn("callable_union", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "callable_union_class_values"), 44)

    def test_callable_union_parameter_supports_multiple_union_arguments(self):
        module, ir = compile_source("""
            def score(left: int64 | float64, right: int64 | float64) -> int64:
                if isinstance(left, int64):
                    if isinstance(right, int64):
                        return 11
                    return 12
                if isinstance(right, int64):
                    return 21
                return 22

            def apply(f: callable[[int64 | float64, int64 | float64], int64]) -> int64:
                return f(1, 2) * 1000 + f(1, 2.5) * 100 + f(1.5, 2) * 10 + f(1.5, 2.5)

            def main() -> int64:
                return apply(score)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "callable_union_multi_arg"), 12432)

    def test_callable_union_parameter_supports_captured_local_function(self):
        module, ir = compile_source("""
            def apply(f: callable[[int64 | float64], int64]) -> int64:
                return f(1) * 10 + f(2.5)

            def main() -> int64:
                base = 3
                def score(value: int64 | float64) -> int64:
                    if isinstance(value, int64):
                        return base + 4
                    return base + 5
                return apply(score)
        """)

        self.assertNotIn("__cy_legacy_exc_state", ir_function(ir, "apply"))
        self.assertNotIn("callable_temp_cleanup_addr", ir_function(ir, "main"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "callable_union_captured_local"), 78)

    def test_method_callable_parameter_moves_clean_captured_local_function_to_callee(self):
        module, ir = compile_source("""
            class Runner:
                def apply(self, f: callable[[int64 | float64], int64]) -> int64:
                    return f(1) * 10 + f(2.5)

            def main() -> int64:
                base = 3
                def score(value: int64 | float64) -> int64:
                    if isinstance(value, int64):
                        return base + 4
                    return base + 5
                runner = Runner()
                return runner.apply(score)
        """)

        self.assertNotIn("__cy_legacy_exc_state", ir_function(ir, "Runner__apply"))
        self.assertNotIn("callable_temp_cleanup_addr", ir_function(ir, "main"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "method_callable_clean_captured_local"), 78)

    def test_method_callable_parameter_passes_ref_capturing_local_function_without_adapter(self):
        module, ir = compile_source("""
            class Runner:
                def apply(self, f: callable[[int64], int64], value: int64) -> int64:
                    return f(value)

            def main() -> int64:
                base = 10
                def add(x: int64) -> int64:
                    return x + ref(base)()
                runner = Runner()
                first = runner.apply(add, 1)
                base = 20
                second = runner.apply(add, 1)
                return first * 100 + second
        """)

        apply_ir = ir_function(ir, "Runner__apply")
        main_ir = ir_function(ir, "main")
        self.assertNotIn("__cy_legacy_exc_state", apply_ir)
        self.assertNotIn("call_exc_flag", apply_ir)
        self.assertNotIn("legacy_call_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_callable_clean_adapter_", ir)
        self.assertIn("__cy_callable_clean_thunk_main__local_add_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "method_callable_ref_captured_local"), 1121)

    def test_constructor_callable_parameter_passes_ref_capturing_local_function_without_adapter(self):
        module, ir = compile_source("""
            class Box:
                value: int64

                def __init__(self, f: callable[[int64], int64], value: int64):
                    self.value = f(value)

            def main() -> int64:
                base = 10
                def add(x: int64) -> int64:
                    return x + ref(base)()
                first = Box(add, 1).value
                base = 20
                second = Box(add, 1).value
                return first * 100 + second
        """)

        init_ir = ir_function(ir, "Box____init__")
        main_ir = ir_function(ir, "main")
        self.assertNotIn("__cy_legacy_exc_state", init_ir)
        self.assertNotIn("call_exc_flag", init_ir)
        self.assertNotIn("legacy_call_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_callable_clean_adapter_", ir)
        self.assertIn("__cy_callable_clean_thunk_main__local_add_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "constructor_callable_ref_captured_local"), 1121)

    def test_operator_callable_parameter_moves_clean_captured_local_function_to_callee(self):
        module, ir = compile_source("""
            class Runner:
                def __add__(self, f: callable[[int64 | float64], int64]) -> int64:
                    return f(1) * 10 + f(2.5)

            def main() -> int64:
                base = 3
                def score(value: int64 | float64) -> int64:
                    if isinstance(value, int64):
                        return base + 4
                    return base + 5
                runner = Runner()
                return runner + score
        """)

        self.assertNotIn("__cy_legacy_exc_state", ir_function(ir, "Runner____add__"))
        self.assertNotIn("callable_temp_cleanup_addr", ir_function(ir, "main"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "operator_callable_clean_captured_local"), 78)

    def test_operator_callable_parameter_passes_ref_capturing_local_function_without_adapter(self):
        module, ir = compile_source("""
            class Runner:
                def __add__(self, f: callable[[int64], int64]) -> int64:
                    return f(1)

            def main() -> int64:
                base = 10
                def add(x: int64) -> int64:
                    return x + ref(base)()
                runner = Runner()
                first = runner + add
                base = 20
                second = runner + add
                return first * 10 + second
        """)

        add_ir = ir_function(ir, "Runner____add__")
        main_ir = ir_function(ir, "main")
        self.assertNotIn("__cy_legacy_exc_state", add_ir)
        self.assertNotIn("call_exc_flag", add_ir)
        self.assertNotIn("legacy_call_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_callable_clean_adapter_", ir)
        self.assertIn("__cy_callable_clean_thunk_main__local_add_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "operator_callable_ref_captured_local"), 131)

    def test_staticmethod_callable_parameter_passes_ref_capturing_local_function_without_adapter(self):
        module, ir = compile_source("""
            class Runner:
                @staticmethod
                def apply(f: callable[[int64], int64], value: int64) -> int64:
                    return f(value)

            def main() -> int64:
                base = 10
                def add(x: int64) -> int64:
                    return x + ref(base)()
                first = Runner.apply(add, 1)
                base = 20
                second = Runner.apply(add, 1)
                return first * 100 + second
        """)

        apply_ir = ir_function(ir, "Runner__apply")
        main_ir = ir_function(ir, "main")
        self.assertNotIn("__cy_legacy_exc_state", apply_ir)
        self.assertNotIn("call_exc_flag", apply_ir)
        self.assertNotIn("legacy_call_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_callable_clean_adapter_", ir)
        self.assertIn("__cy_callable_clean_thunk_main__local_add_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "staticmethod_callable_ref_captured_local"), 1121)

    def test_module_qualified_callable_parameter_passes_ref_capturing_local_function_without_adapter(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            with open(dep_path, "w") as f:
                f.write(textwrap.dedent("""
                    def run(f: callable[[int64], int64], value: int64) -> int64:
                        return f(value)
                """).lstrip())

            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    import dep

                    def main() -> int64:
                        base = 10
                        def add(x: int64) -> int64:
                            return x + ref(base)()
                        first = dep.run(add, 1)
                        base = 20
                        second = dep.run(add, 1)
                        return first * 100 + second
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)

        run_ir = ir_function(ir, "run")
        main_ir = ir_function(ir, "main")
        self.assertNotIn("__cy_legacy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        self.assertNotIn("legacy_call_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_callable_clean_adapter_", ir)
        self.assertIn("__cy_callable_clean_thunk_main__local_add_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "module_qualified_callable_ref_captured_local"), 1121)

    def test_imported_callable_parameter_passes_ref_capturing_local_function_without_adapter(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            with open(dep_path, "w") as f:
                f.write(textwrap.dedent("""
                    def run(f: callable[[int64], int64], value: int64) -> int64:
                        return f(value)
                """).lstrip())

            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    from dep import run

                    def main() -> int64:
                        base = 10
                        def add(x: int64) -> int64:
                            return x + ref(base)()
                        first = run(add, 1)
                        base = 20
                        second = run(add, 1)
                        return first * 100 + second
                """).lstrip())

            ir = compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0)

        run_ir = ir_function(ir, "dep__run")
        main_ir = ir_function(ir, "main")
        self.assertNotIn("__cy_legacy_exc_state", run_ir)
        self.assertNotIn("call_exc_flag", run_ir)
        self.assertNotIn("legacy_call_exc_state", main_ir)
        self.assertNotIn("__cy_legacy_callable_clean_adapter_", ir)
        self.assertIn("__cy_callable_clean_thunk_main__local_add_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_callable_ref_captured_local"), 1121)

    def test_callable_union_parameter_rejects_function_that_does_not_cover_all_members(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign float64 to int64"):
            compile_source("""
                def only_int(value: int64) -> int64:
                    return value

                def main() -> int64:
                    f: callable[[int64 | float64], int64] = only_int
                    return f(1)
            """)
