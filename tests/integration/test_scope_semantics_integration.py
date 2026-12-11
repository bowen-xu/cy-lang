import os
import re
import tempfile
import textwrap
import unittest
from functools import partial

from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.support import jit_execute, link_support_into_module
from tests.integration.lljit_execution_helpers import run_linked_main_value
from tests.integration.ref_model_helpers import ROOT
from tests.integration.ref_model_helpers import compile_source as _compile_source
from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider


# Scope suite both executes programs and pins typed-pointer lowering details.
compile_source = partial(
    _compile_source,
    ir_backend_provider=create_test_ir_backend_provider(),
)


def load_source(source: str):
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "case.cy")
        with open(path, "w") as f:
            f.write(textwrap.dedent(source).lstrip())
        return load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={}, include_entry_declarations=True)


def linked_main_value(ir: str) -> int:
    return run_linked_main_value(ir, module_name="scope_semantics_value")


class ScopeSemanticsIntegrationTests(unittest.TestCase):
    def test_static_varargs_call_expands_for_loop_body(self):
        module, ir = compile_source("""
            def sum_all(*xs: int64) -> int64:
                total = 0
                for x in xs:
                    total = total + x
                return total

            def main() -> int64:
                return sum_all(1, 2, 3)
        """)

        self.assertIn('define i64 @"sum_all__va_3_int64_int64_int64"', ir)
        self.assertIn('i64 %"_xs_0", i64 %"_xs_1", i64 %"_xs_2"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_varargs_call"), 6)

    def test_tuple_call_unpack_expands_positional_args(self):
        module, ir = compile_source("""
            def combine(a: int64, b: int64, c: int64) -> int64:
                return a * 100 + b * 10 + c

            def main() -> int64:
                dat = (4, 2)
                return combine(1, *dat)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_call_unpack"), 142)

    def test_tuple_literal_call_unpack_expands_positional_args(self):
        module, ir = compile_source("""
            def combine(a: int64, b: int64, c: int64) -> int64:
                return a * 100 + b * 10 + c

            def main() -> int64:
                return combine(*(1, 4), 2)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_literal_call_unpack"), 142)

    def test_tuple_call_unpack_materializes_function_result_once(self):
        module, ir = compile_source("""
            calls: int64 = 0

            def pair() -> tuple[int64, int64]:
                global calls
                calls = calls + 1
                return 4, 2

            def combine(a: int64, b: int64, c: int64) -> int64:
                return a * 100 + b * 10 + c

            def main() -> int64:
                return combine(1, *pair()) + calls
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "tuple_call_unpack_function_result"), 143)

    def test_static_kwargs_catchall_specializes_keyword_values(self):
        module, ir = compile_source("""
            def score(**kw: int64) -> int64:
                return kw["left"] * 10 + kw["right"]

            def main() -> int64:
                return score(left=4, right=2)
        """)

        self.assertIn('i64 %"_kw_left", i64 %"_kw_right"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_kwargs_catchall"), 42)

    def test_static_kwargs_catchall_rejects_missing_literal_key(self):
        with self.assertRaisesRegex(ModuleLoadError, "Missing keyword argument right"):
            compile_source("""
                def score(**kw: int64) -> int64:
                    return kw["left"] + kw["right"]

                def main() -> int64:
                    return score(left=1)
            """)

    def test_static_kwargs_catchall_rejects_dynamic_key_access(self):
        with self.assertRaisesRegex(ModuleLoadError, "string literal key"):
            compile_source("""
                def score(**kw: int64) -> int64:
                    key = "left"
                    return kw[key]

                def main() -> int64:
                    return score(left=42)
            """)

    def test_call_kwargs_unpack_dict_literal_expands_keywords(self):
        module, ir = compile_source("""
            def score(left: int64, right: int64) -> int64:
                return left * 10 + right

            def main() -> int64:
                return score(**{"left": 4, "right": 2})
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_dict_literal"), 42)

    def test_call_kwargs_unpack_name_bound_to_dict_literal_expands_keywords(self):
        module, ir = compile_source("""
            def score(left: int64, right: int64) -> int64:
                return left * 10 + right

            def main() -> int64:
                kw = {"left": 4, "right": 2}
                return score(**kw)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_name_bound_dict_literal"), 42)

    def test_call_keyword_named_like_internal_unpack_storage_is_normal_keyword(self):
        module, ir = compile_source("""
            def score(__cy_kw_unpack_args__: int64) -> int64:
                return __cy_kw_unpack_args__

            def main() -> int64:
                return score(__cy_kw_unpack_args__=42)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_keyword_named_like_internal_unpack_storage"), 42)

    def test_call_kwargs_unpack_rejects_duplicate_keyword(self):
        with self.assertRaisesRegex(ModuleLoadError, "Keyword argument left passed multiple times"):
            compile_source("""
                def score(left: int64, right: int64) -> int64:
                    return left * 10 + right

                def main() -> int64:
                    return score(left=1, **{"left": 4, "right": 2})
            """)

    def test_call_kwargs_unpack_rejects_non_string_key(self):
        with self.assertRaisesRegex(ModuleLoadError, "requires string literal keys"):
            compile_source("""
                def score(left: int64) -> int64:
                    return left

                def main() -> int64:
                    return score(**{1: 42})
            """)

    def test_call_kwargs_unpack_rejects_non_dict_runtime_source(self):
        with self.assertRaisesRegex(ModuleLoadError, "requires a dict literal|No overload of score matches call"):
            compile_source("""
                def make() -> int64:
                    return 42

                def score(left: int64) -> int64:
                    return left

                def main() -> int64:
                    return score(**make())
            """)

    def test_call_kwargs_unpack_runtime_dict_expands_known_function_params(self):
        module, ir = compile_source("""
            def make() -> dict[str, int64]:
                return {"left": 4, "right": 2}

            def score(left: int64, right: int64) -> int64:
                return left * 10 + right

            def main() -> int64:
                return score(**make())
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_runtime_dict"), 42)

    def test_call_kwargs_unpack_runtime_dict_expands_single_overload_candidate(self):
        module, ir = compile_source("""
            def make() -> dict[str, int64]:
                return {"left": 4, "right": 2}

            @overload
            def score(left: int64, right: int64) -> int64:
                return left * 10 + right

            def main() -> int64:
                return score(**make())
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_runtime_dict_single_overload"), 42)

    def test_call_kwargs_unpack_runtime_dict_expands_single_method_overload_candidate(self):
        module, ir = compile_source("""
            def make() -> dict[str, int64]:
                return {"left": 4, "right": 2}

            class Box:
                @overload
                def score(self, left: int64, right: int64) -> int64:
                    return left * 10 + right

            def main() -> int64:
                box = Box()
                return box.score(**make())
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_runtime_dict_single_method_overload"), 42)

    def test_call_kwargs_unpack_runtime_dict_expands_module_function(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dep_path = os.path.join(tmpdir, "dep.cy")
            main_path = os.path.join(tmpdir, "case.cy")
            with open(dep_path, "w") as f:
                f.write(textwrap.dedent("""
                    def score(left: int64, right: int64) -> int64:
                        return left * 10 + right
                """).lstrip())
            with open(main_path, "w") as f:
                f.write(textwrap.dedent("""
                    import dep

                    def make() -> dict[str, int64]:
                        return {"left": 4, "right": 2}

                    def main() -> int64:
                        return dep.score(**make())
                """).lstrip())

            module = load_semantic_hir(main_path, search_paths=[tmpdir, ROOT], compiled={}, include_entry_declarations=True)
            self.assertIsNotNone(module)
            from cyc.compiler import compile_file
            ir = compile_file(main_path, search_paths=[tmpdir, ROOT], compiled={})

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_runtime_dict_module_function"), 42)

    def test_call_kwargs_unpack_runtime_dict_rejects_multiple_overload_candidates(self):
        with self.assertRaisesRegex(ModuleLoadError, "requires a single overload candidate"):
            compile_source("""
                def make() -> dict[str, int64]:
                    return {"left": 4, "right": 2}

                @overload
                def score(left: int64, right: int64) -> int64:
                    return left * 10 + right

                @overload
                def score(left: str, right: str) -> int64:
                    return 0

                def main() -> int64:
                    return score(**make())
            """)

    def test_call_kwargs_unpack_runtime_dict_feeds_kwargs_catchall(self):
        module, ir = compile_source("""
            def make() -> dict[str, int64]:
                return {"left": 4, "right": 2}

            def score(**kw: int64) -> int64:
                return kw["left"] * 10 + kw["right"]

            def main() -> int64:
                return score(**make())
        """)

        self.assertIn("_kw_runtime_dict", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_runtime_dict_kwargs"), 42)

    def test_call_kwargs_unpack_runtime_dict_kwargs_prefers_explicit_keyword(self):
        module, ir = compile_source("""
            def make() -> dict[str, int64]:
                return {"left": 9, "right": 2}

            def score(**kw: int64) -> int64:
                return kw["left"] * 10 + kw["right"]

            def main() -> int64:
                return score(left=4, **make())
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_runtime_dict_kwargs_explicit"), 42)

    def test_call_kwargs_unpack_runtime_dict_kwargs_rejects_dynamic_key_access(self):
        with self.assertRaisesRegex(ModuleLoadError, "string literal key"):
            compile_source("""
                def make() -> dict[str, int64]:
                    return {"left": 42}

                def score(**kw: int64) -> int64:
                    key = "left"
                    return kw[key]

                def main() -> int64:
                    return score(**make())
            """)

    def test_call_kwargs_unpack_runtime_dict_kwargs_checks_value_type(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign"):
            compile_source("""
                def make() -> dict[str, str]:
                    return {"left": "4"}

                def score(**kw: int64) -> int64:
                    return kw["left"]

                def main() -> int64:
                    return score(**make())
            """)

    def test_call_kwargs_unpack_runtime_dict_keeps_explicit_and_positional_args(self):
        module, ir = compile_source("""
            def make() -> dict[str, int64]:
                return {"right": 32}

            def score(left: int64, right: int64) -> int64:
                return left + right

            def main() -> int64:
                return score(10, **make())
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_runtime_dict_positional"), 42)

    def test_call_kwargs_unpack_runtime_dict_supports_constructor(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, left: int64, right: int64):
                    self.value = left * 10 + right

            def make() -> dict[str, int64]:
                return {"left": 4, "right": 2}

            def main() -> int64:
                box = Box(**make())
                return box.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_runtime_dict_ctor"), 42)

    def test_call_kwargs_unpack_runtime_dict_supports_new_constructor(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, left: int64, right: int64):
                    self.value = left * 10 + right

            def make() -> dict[str, int64]:
                return {"left": 4, "right": 2}

            def main() -> int64:
                box: ref[Box] = new Box(**make())
                value = box.value
                del box
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_runtime_dict_new_ctor"), 42)

    def test_call_kwargs_unpack_runtime_dict_supports_placement_new_constructor(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, left: int64, right: int64):
                    self.value = left * 10 + right

            def make() -> dict[str, int64]:
                return {"left": 4, "right": 2}

            def main() -> int64:
                box = Box(0, 0)
                ptr: ref[Box] = new (box) Box(**make())
                return ptr.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "call_kwargs_unpack_runtime_dict_placement_new_ctor"), 42)

    def test_class_without_init_uses_noop_default_constructor_for_local_value(self):
        module, ir = compile_source("""
            class Box:
                def score(self) -> int64:
                    return 42

            def main() -> int64:
                box = Box()
                return box.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_without_init_local_default_ctor"), 42)

    def test_class_without_init_uses_noop_default_constructor_for_new_object(self):
        module, ir = compile_source("""
            class Box:
                def score(self) -> int64:
                    return 42

            def main() -> int64:
                box: ref[Box] = new Box()
                value = box.score()
                del box
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_without_init_new_default_ctor"), 42)

    def test_class_without_init_uses_noop_default_constructor_for_placement_new(self):
        module, ir = compile_source("""
            class Empty:
                def score(self) -> int64:
                    return 42

            def main() -> int64:
                item = Empty()
                ptr: ref[Empty] = new (item) Empty()
                return ptr.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_without_init_placement_default_ctor"), 42)

    def test_class_body_field_declaration_supports_field_access(self):
        module, ir = compile_source("""
            class Point:
                x: int64
                y: int64

                def __init__(self):
                    self.x = 20
                    self.y = 22

            def main() -> int64:
                p = Point()
                return p.x + p.y
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_body_field_declaration"), 42)

    def test_class_body_field_declaration_participates_in_multiple_base_layout(self):
        module, ir = compile_source("""
            class A:
                a: int64

                def __init__(self):
                    self.a = 10

            class B:
                b: int64

                def __init__(self):
                    self.b = 20

            class C(A, B):
                c: int64

                def __init__(self):
                    self.a = 1
                    self.b = 2
                    self.c = 39

            def main() -> int64:
                v = C()
                return v.a + v.b + v.c
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_body_field_multiple_base_layout"), 42)

    def test_multiple_nominal_bases_can_mix_protocol_entry_without_layout_slot(self):
        module, ir = compile_source("""
            class Scored(Protocol):
                @interface
                def score(self) -> int64: ...

            class A:
                a: int64

                def __init__(self):
                    self.a = 10

            class B:
                b: int64

                def __init__(self):
                    self.b = 20

            class C(A, B, Scored):
                c: int64

                def __init__(self):
                    self.a = 1
                    self.b = 2
                    self.c = 39

                def score(self) -> int64:
                    return self.a + self.b + self.c

            def take(x: Scored) -> int64:
                return x.score()

            def main() -> int64:
                v = C()
                return v.a + v.b + take(v) - 3
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "multiple_bases_protocol_mix"), 42)

    def test_class_body_field_declaration_rejects_incompatible_assignment(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign str to int64"):
            load_source("""
                class Bad:
                    x: int64

                    def __init__(self):
                        self.x = "no"

                def main() -> int64:
                    value = Bad()
                    return 0
            """)

    def test_class_body_field_union_declaration_uses_variant_storage(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 1

                def score(self) -> int64:
                    return self.value

            class B:
                def __init__(self):
                    self.value = 2

                def score(self) -> int64:
                    return self.value + 40

            class Holder:
                item: A | B

                def __init__(self):
                    self.item = A()

                def set_b(self):
                    self.item = B()

                def score(self) -> int64:
                    return self.item.score()

            def main() -> int64:
                holder = Holder()
                holder.set_b()
                return holder.score()
        """)

        self.assertIn("variant_member_addr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_body_field_union_variant_storage"), 42)

    def test_class_body_field_initializer_creates_default_constructor(self):
        module, ir = compile_source("""
            class Point:
                x: int64 = 20
                y: int64 = 22

            def main() -> int64:
                p = Point()
                return p.x + p.y
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_body_field_initializer_default_ctor"), 42)

    def test_class_body_field_initializer_runs_for_new_object(self):
        module, ir = compile_source("""
            class Point:
                x: int64 = 19
                y: int64 = 23

            def main() -> int64:
                p: ref[Point] = new Point()
                result = p.x + p.y
                del p
                return result
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_body_field_initializer_new"), 42)

    def test_class_body_field_initializer_runs_for_placement_new(self):
        module, ir = compile_source("""
            class Point:
                x: int64 = 19
                y: int64 = 23

            def main() -> int64:
                p = Point()
                p.x = 0
                p.y = 0
                new (p) Point()
                return p.x + p.y
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_body_field_initializer_placement_new"), 42)

    def test_class_body_field_initializer_runs_for_inherited_fields(self):
        module, ir = compile_source("""
            class Base:
                a: int64 = 19

            class Child(Base):
                b: int64 = 23

            def main() -> int64:
                value = Child()
                return value.a + value.b
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_body_field_initializer_inherited"), 42)

    def test_class_body_field_initializer_runs_before_user_init(self):
        module, ir = compile_source("""
            class Box:
                value: int64 = 10

                def __init__(self):
                    self.value = self.value + 32

            def main() -> int64:
                box = Box()
                return box.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_body_field_initializer_before_init"), 42)

    def test_class_body_field_initializer_overwrite_cleans_initialized_old_value_once(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Item:
                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            class Holder:
                item: Item = Item(10)

                def __init__(self):
                    self.item = Item(32)

            def main() -> int64:
                holder = Holder()
                return destroyed + holder.item.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_body_field_initializer_overwrite_cleanup"), 42)

    def test_user_init_first_field_assignment_does_not_cleanup_uninitialized_slot(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Item:
                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + self.value

            class Holder:
                item: Item

                def __init__(self):
                    self.item = Item(10)

            def main() -> int64:
                holder = Holder()
                return destroyed + holder.item.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_init_first_field_assignment_no_cleanup"), 10)

    def test_class_body_field_initializer_uses_variant_storage(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 1

                def score(self) -> int64:
                    return self.value

            class B:
                def __init__(self):
                    self.value = 42

                def score(self) -> int64:
                    return self.value

            class Holder:
                item: A | B = B()

                def score(self) -> int64:
                    return self.item.score()

            def main() -> int64:
                holder = Holder()
                return holder.score()
        """)

        self.assertIn("variant_member_addr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_body_field_initializer_variant"), 42)

    def test_class_body_field_initializer_rejects_incompatible_type(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign str to int64"):
            load_source("""
                class Bad:
                    x: int64 = "no"

                def main() -> int64:
                    value = Bad()
                    return 0
            """)

    def test_match_literal_and_wildcard_cases(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 2
                result = 0
                match value:
                    case 1:
                        result = 10
                    case 2:
                        result = 20
                    case _:
                        result = 30
                return result
        """)

        self.assertIn("match_case0", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_literal_wildcard"), 20)

    def test_match_literal_case_compares_variant_active_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64 | str = 41
                match value:
                    case 41 as item:
                        if isinstance(item, int64):
                            return item + 1
                        return 0
                    case _:
                        return -1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_literal_variant_member"), 42)

    def test_match_literal_case_rejects_inactive_variant_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64 | str = "41"
                match value:
                    case 41:
                        return 0
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_literal_variant_inactive"), 42)

    def test_match_none_literal_case_matches_variant_tag_without_payload(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: NoneType | int64 = None
                match value:
                    case None as item:
                        if isinstance(item, NoneType):
                            return 42
                        return 0
                    case _:
                        return -1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_none_literal_variant"), 42)

    def test_match_none_literal_case_rejects_non_none_variant_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: NoneType | int64 = 7
                match value:
                    case None:
                        return 0
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_none_literal_variant_inactive"), 42)

    def test_match_tuple_literal_subpattern_compares_variant_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: tuple[int64 | str] = (41,)
                match value:
                    case (41,):
                        return 42
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_variant_literal"), 42)

    def test_match_tuple_literal_subpattern_rejects_inactive_variant_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: tuple[int64 | str] = ("41",)
                match value:
                    case (41,):
                        return 0
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_variant_literal_inactive"), 42)

    def test_match_tuple_type_subpattern_unwraps_variant_member_binding(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: tuple[int64 | str] = (41,)
                match value:
                    case (int64 as item,):
                        return item + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_variant_type_binding"), 42)

    def test_match_tuple_type_subpattern_rejects_inactive_variant_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: tuple[int64 | str] = ("41",)
                match value:
                    case (int64 as item,):
                        return item
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_variant_type_inactive"), 42)

    def test_match_class_field_literal_subpattern_compares_variant_member(self):
        module, ir = compile_source("""
            class Box:
                value: int64 | str

                def __init__(self):
                    self.value = 41

            def main() -> int64:
                box = Box()
                match box:
                    case Box(value: 41):
                        return 42
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_field_variant_literal"), 42)

    def test_match_class_field_literal_subpattern_rejects_inactive_variant_member(self):
        module, ir = compile_source("""
            class Box:
                value: int64 | str

                def __init__(self):
                    self.value = "41"

            def main() -> int64:
                box = Box()
                match box:
                    case Box(value: 41):
                        return 0
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_field_variant_literal_inactive"), 42)

    def test_match_class_field_type_subpattern_unwraps_variant_member_binding(self):
        module, ir = compile_source("""
            class Box:
                value: int64 | str

                def __init__(self):
                    self.value = 41

            def main() -> int64:
                box = Box()
                match box:
                    case Box(value: int64 as item):
                        return item + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_field_variant_type_binding"), 42)

    def test_match_class_field_type_subpattern_rejects_inactive_variant_member(self):
        module, ir = compile_source("""
            class Box:
                value: int64 | str

                def __init__(self):
                    self.value = "41"

            def main() -> int64:
                box = Box()
                match box:
                    case Box(value: int64 as item):
                        return item
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_field_variant_type_inactive"), 42)

    def test_match_tuple_nested_tuple_subpattern_matches_variant_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: tuple[tuple[int64] | str] = ((41,),)
                match value:
                    case ((int64 as item,),):
                        return item + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_nested_tuple_variant_member"), 42)

    def test_match_tuple_nested_tuple_subpattern_rejects_inactive_variant_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: tuple[tuple[int64] | str] = ("41",)
                match value:
                    case ((int64 as item,),):
                        return item
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_nested_tuple_variant_inactive"), 42)

    def test_match_class_nested_class_subpattern_matches_variant_member(self):
        module, ir = compile_source("""
            class Cell:
                value: int64

                def __init__(self):
                    self.value = 41

            class Box:
                cell: Cell | str

                def __init__(self):
                    self.cell = Cell()

            def main() -> int64:
                box = Box()
                match box:
                    case Box(cell: Cell(value as item)):
                        return item + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_nested_class_variant_member"), 42)

    def test_match_class_nested_class_subpattern_rejects_inactive_variant_member(self):
        module, ir = compile_source("""
            class Cell:
                value: int64

                def __init__(self):
                    self.value = 0

            class Box:
                cell: Cell | str

                def __init__(self):
                    self.cell = "41"

            def main() -> int64:
                box = Box()
                match box:
                    case Box(cell: Cell(value as item)):
                        return item
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_nested_class_variant_inactive"), 42)

    def test_match_tuple_class_subpattern_matches_class_element(self):
        module, ir = compile_source("""
            class Cell:
                value: int64

                def __init__(self):
                    self.value = 41

            def main() -> int64:
                value = (Cell(),)
                match value:
                    case (Cell(value as item),):
                        return item + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_class_subpattern"), 42)

    def test_match_tuple_class_subpattern_matches_variant_member(self):
        module, ir = compile_source("""
            class Cell:
                value: int64

                def __init__(self):
                    self.value = 41

            def main() -> int64:
                value: tuple[Cell | str] = (Cell(),)
                match value:
                    case (Cell(value as item),):
                        return item + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_class_variant_member"), 42)

    def test_match_tuple_class_subpattern_rejects_inactive_variant_member(self):
        module, ir = compile_source("""
            class Cell:
                value: int64

                def __init__(self):
                    self.value = 0

            def main() -> int64:
                value: tuple[Cell | str] = ("41",)
                match value:
                    case (Cell(value as item),):
                        return item
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_class_variant_inactive"), 42)

    def test_match_tuple_none_literal_subpattern_uses_variant_tag_only(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: tuple[NoneType | int64] = (None,)
                match value:
                    case (None,):
                        return 42
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_none_variant_literal"), 42)

    def test_match_type_case_uses_variant_tag(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64 | str = "cy"
                result = 0
                match value:
                    case int64:
                        result = 1
                    case str:
                        result = 2
                    case _:
                        result = 3
                return result
        """)

        self.assertIn("variant_tag", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_variant"), 2)

    def test_match_union_type_case_matches_any_variant_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64 | str | bool = "cy"
                result = 0
                match value:
                    case int64 | str:
                        result = 42
                    case _:
                        result = 7
                return result
        """)

        self.assertIn("variant_tag", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_union_type_case"), 42)

    def test_match_class_union_type_case_matches_any_class_variant_member(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    pass

            class B:
                def __init__(self):
                    pass

            class C:
                def __init__(self):
                    pass

            def main() -> int64:
                value: A | B | C = B()
                match value:
                    case A | B:
                        return 42
                    case _:
                        return 7
        """)

        self.assertIn("variant_tag", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_union_type_case"), 42)

    def test_match_union_type_case_binding_keeps_whole_subject_variant(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64 | str | bool = "cy"
                match value:
                    case int64 | str as item:
                        if isinstance(item, str):
                            return 42
                        return 7
                    case _:
                        return 0
        """)

        self.assertIn("variant_tag", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_union_type_binding_subject"), 42)

    def test_isinstance_narrows_named_variant_in_then_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                item: int64 | str = 41
                if isinstance(item, int64):
                    return item + 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "isinstance_narrows_named_variant"), 42)

    def test_match_union_binding_can_be_narrowed_by_isinstance(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64 | str = 41
                match value:
                    case int64 | str as item:
                        if isinstance(item, int64):
                            return item + 1
                        return 0
                return -1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_union_binding_isinstance_narrows"), 42)

    def test_isinstance_narrows_named_class_variant_in_then_body(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 42

                def score(self) -> int64:
                    return self.value

            class Other:
                def __init__(self):
                    pass

            def main() -> int64:
                item: variant[Box, Other] = Box()
                if isinstance(item, Box):
                    return item.score()
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "isinstance_narrows_named_class_variant"), 42)

    def test_match_type_case_narrows_named_variant_subject_in_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64 | str = 41
                match value:
                    case int64:
                        return value + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_named_variant"), 42)

    def test_match_type_case_narrows_named_class_variant_subject_in_body(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 6

                def score(self) -> int64:
                    return self.value

            class Other:
                def __init__(self):
                    pass

            def main() -> int64:
                value: variant[Box, Other] = Box()
                match value:
                    case Box:
                        return value.score()
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_named_class_variant"), 6)

    def test_match_type_case_narrows_direct_class_subject_as_alias(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 1

                def bump(self):
                    self.value = self.value + 8

                def score(self) -> int64:
                    return self.value

            def main() -> int64:
                box = Box()
                match box:
                    case Box:
                        box.bump()
                return box.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_direct_class_alias"), 9)

    def test_match_type_case_narrows_attr_variant_subject_in_body(self):
        module, ir = compile_source("""
            class Holder:
                def __init__(self):
                    self.value = variant[int64, str](41)

            def main() -> int64:
                holder = Holder()
                match holder.value:
                    case int64:
                        return holder.value + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_attr_variant"), 42)

    def test_match_type_case_narrows_attr_class_variant_subject_in_body(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 4

                def score(self) -> int64:
                    return self.value

            class Other:
                def __init__(self):
                    pass

            class Holder:
                def __init__(self):
                    self.value = variant[Box, Other](Box())

            def main() -> int64:
                holder = Holder()
                match holder.value:
                    case Box:
                        return holder.value.score()
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_attr_class_variant"), 4)

    def test_match_type_case_narrows_attr_chain_variant_subject_in_body(self):
        module, ir = compile_source("""
            class Inner:
                def __init__(self):
                    self.value = variant[int64, str](51)

            class Outer:
                def __init__(self):
                    self.inner = Inner()

            def main() -> int64:
                outer = Outer()
                match outer.inner.value:
                    case int64:
                        return outer.inner.value + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_attr_chain_variant"), 52)

    def test_match_type_case_narrows_attr_chain_class_variant_subject_in_body(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 5

                def score(self) -> int64:
                    return self.value

            class Other:
                def __init__(self):
                    pass

            class Inner:
                def __init__(self):
                    self.value = variant[Box, Other](Box())

            class Outer:
                def __init__(self):
                    self.inner = Inner()

            def main() -> int64:
                outer = Outer()
                match outer.inner.value:
                    case Box:
                        return outer.inner.value.score()
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_attr_chain_class_variant"), 5)

    def test_match_type_case_narrows_array_subscript_variant_subject_in_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[variant[int64, str], 1] = array[variant[int64, str], 1]([variant[int64, str](61)])
                match values[0]:
                    case int64:
                        return values[0] + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_array_subscript_variant"), 62)

    def test_match_type_case_narrows_list_subscript_variant_subject_in_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[variant[int64, str]] = [variant[int64, str](71)]
                match values[0]:
                    case int64:
                        return values[0] + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_list_subscript_variant"), 72)

    def test_match_type_case_narrows_dict_subscript_variant_subject_in_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: dict[str, variant[int64, str]] = {"answer": variant[int64, str](81)}
                match values["answer"]:
                    case int64:
                        return values["answer"] + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_dict_subscript_variant"), 82)

    def test_match_type_case_narrows_dynamic_array_subscript_variant_subject_in_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: array[variant[int64, str], 2] = array[variant[int64, str], 2]([
                    variant[int64, str]("skip"),
                    variant[int64, str](91),
                ])
                i = 1
                match values[i]:
                    case int64:
                        return values[i] + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_dynamic_array_subscript_variant"), 92)

    def test_match_type_case_narrows_dynamic_list_subscript_variant_subject_in_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                values: list[variant[int64, str]] = [
                    variant[int64, str]("skip"),
                    variant[int64, str](101),
                ]
                i = 1
                match values[i]:
                    case int64:
                        return values[i] + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_dynamic_list_subscript_variant"), 102)

    def test_match_type_case_narrows_dynamic_list_subscript_class_variant_subject_in_body(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def bump(self):
                    self.value = self.value + 1

                def score(self) -> int64:
                    return self.value

            class Other:
                def __init__(self):
                    pass

            def main() -> int64:
                values: list[variant[Box, Other]] = [
                    variant[Box, Other](Other()),
                    variant[Box, Other](Box(41)),
                ]
                i = 1
                match values[i]:
                    case Box:
                        values[i].bump()
                        return values[i].score()
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_dynamic_list_subscript_class_variant"), 42)

    def test_match_type_case_narrows_dynamic_dict_subscript_variant_subject_in_body(self):
        module, ir = compile_source("""
            class Holder:
                def __init__(self):
                    self.key = "answer"

            def main() -> int64:
                holder = Holder()
                values: dict[str, variant[int64, str]] = {"answer": variant[int64, str](111)}
                match values[holder.key]:
                    case int64:
                        return values[holder.key] + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_narrows_dynamic_dict_subscript_variant"), 112)

    def test_match_tuple_pattern_binds_typed_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (21, 2)
                match value:
                    case (int64 as left, int64 as right):
                        return left * right
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_pattern_bind"), 42)

    def test_match_tuple_pattern_can_match_variant_tuple_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: variant[tuple[int64, int64], str] = (20, 2)
                match value:
                    case (int64 as left, int64 as right):
                        return left + right
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_pattern_variant_member"), 22)

    def test_match_tuple_pattern_arity_mismatch_continues(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (1, 2, 3)
                match value:
                    case (int64 as left, int64 as right):
                        return 99
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_pattern_arity_mismatch"), 42)

    def test_match_static_tuple_arity_mismatch_skips_unreachable_body_inference(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (1, 2)
                match value:
                    case (int64 as n,):
                        return n
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_arity_mismatch_skips_body"), 42)

    def test_match_tuple_rest_wildcard_matches_prefix_and_suffix(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (1, 2, 3, 4)
                match value:
                    case (1, *_, int64 as tail):
                        return tail + 38
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_rest_wildcard"), 42)

    def test_match_tuple_rest_binding_creates_middle_tuple(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (10, 20, 12, 5)
                match value:
                    case (int64 as head, *middle, int64 as tail):
                        return head + middle[0] + middle[1] - tail
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_rest_binding"), 37)

    def test_match_tuple_rest_binding_can_be_empty_tuple(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (20, 22)
                match value:
                    case (int64 as left, *middle, int64 as right):
                        return left + right + len(middle)
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_rest_empty_binding"), 42)

    def test_match_tuple_rest_arity_too_small_skips_unreachable_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (42,)
                match value:
                    case (int64 as left, *middle, int64 as right):
                        return left + middle[0] + right
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_rest_arity_too_small"), 42)

    def test_match_tuple_rest_can_match_unique_variant_tuple_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: variant[tuple[int64], tuple[int64, int64, int64]] = (10, 20, 12)
                match value:
                    case (int64 as head, *middle, int64 as tail):
                        return head + middle[0] + tail
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_rest_unique_variant_member"), 42)

    def test_match_tuple_rest_rejects_ambiguous_variant_tuple_members(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: variant[tuple[int64], tuple[int64, int64, int64]] = (1, 2, 3)
                    match value:
                        case (int64 as head, *tail):
                            return head + len(tail)
                        case _:
                            return 0
            """)

    def test_match_variant_tuple_arity_mismatch_does_not_skip_possible_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: variant[tuple[int64], tuple[int64, int64]] = (41,)
                match value:
                    case (int64 as n,):
                        return n + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_variant_tuple_arity_possible_member"), 42)

    def test_match_tuple_pattern_literal_element_filters(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (1, 41)
                match value:
                    case (2, int64 as n):
                        return 0
                    case (1, int64 as n):
                        return n + 1
                    case _:
                        return 99
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_pattern_literal_filter"), 42)

    def test_match_nested_tuple_pattern_binds_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (10, (20, 12))
                match value:
                    case (int64 as a, (int64 as b, int64 as c)):
                        return a + b + c
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_nested_tuple_pattern_bind"), 42)

    def test_match_nested_tuple_pattern_literal_filters(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (1, (2, 40))
                match value:
                    case (1, (3, int64 as n)):
                        return 0
                    case (1, (2, int64 as n)):
                        return n + 2
                    case _:
                        return 99
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_nested_tuple_pattern_literal_filter"), 42)

    def test_match_nested_tuple_pattern_arity_mismatch_continues(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (1, (2, 3, 4))
                match value:
                    case (int64 as a, (int64 as b, int64 as c)):
                        return 0
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_nested_tuple_pattern_arity_mismatch"), 42)

    def test_match_tuple_pattern_can_bind_whole_tuple(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (20, 22)
                match value:
                    case (int64, int64) as whole:
                        return whole[0] + whole[1]
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_pattern_bind_whole"), 42)

    def test_match_tuple_pattern_can_bind_variant_tuple_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: variant[tuple[int64, int64], str] = (30, 12)
                match value:
                    case (int64, int64) as whole:
                        return whole[0] + whole[1]
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_pattern_bind_variant_whole"), 42)

    def test_match_tuple_pattern_can_bind_whole_and_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (10, (20, 12))
                match value:
                    case (int64 as a, (int64 as b, int64 as c)) as whole:
                        return whole[0] + a + b + c - 10
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_tuple_pattern_bind_whole_and_elements"), 42)

    def test_match_tuple_pattern_whole_binding_requires_definite_assignment(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = (1, 2)
                    match value:
                        case (int64, int64) as whole:
                            pass
                    return whole[0]
            """)

    def test_match_nested_tuple_pattern_can_bind_nested_tuple_element(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (10, (20, 12))
                match value:
                    case (int64, (int64, int64) as pair):
                        return pair[0] + pair[1] + 10
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_nested_tuple_pattern_bind_nested_tuple"), 42)

    def test_match_nested_tuple_pattern_can_bind_nested_tuple_and_elements(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (1, (20, 2))
                match value:
                    case (int64 as a, (int64 as b, int64 as c) as pair):
                        return pair[0] + pair[1] + a + b - c + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_nested_tuple_pattern_bind_nested_and_elements"), 42)

    def test_match_single_element_tuple_pattern_binds_element(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (41,)
                match value:
                    case (int64 as n,):
                        return n + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_single_tuple_pattern_bind"), 42)

    def test_match_single_element_tuple_pattern_can_bind_variant_member(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: variant[tuple[int64], str] = (40,)
                match value:
                    case (int64 as n,):
                        return n + 2
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_single_tuple_pattern_variant"), 42)

    def test_match_single_element_tuple_pattern_can_bind_whole_tuple(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (42,)
                match value:
                    case (int64,) as whole:
                        return whole[0]
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_single_tuple_pattern_whole"), 42)

    def test_match_single_element_tuple_pattern_arity_mismatch_continues(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = (1, 2)
                match value:
                    case (int64 as n,):
                        return 0
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_single_tuple_pattern_arity_mismatch"), 42)

    def test_match_class_pattern_binds_named_fields(self):
        module, ir = compile_source("""
            class Point:
                def __init__(self, x: int64, y: int64):
                    self.x = x
                    self.y = y

            def main() -> int64:
                point = Point(20, 22)
                match point:
                    case Point(x as x, y as y):
                        return x + y
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_fields"), 42)

    def test_match_class_pattern_literal_field_filters(self):
        module, ir = compile_source("""
            class Point:
                def __init__(self, x: int64, y: int64):
                    self.x = x
                    self.y = y

            def main() -> int64:
                point = Point(1, 41)
                match point:
                    case Point(x: 2, y as y):
                        return 0
                    case Point(x: 1, y as y):
                        return y + 1
                    case _:
                        return 99
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_literal_filter"), 42)

    def test_match_class_pattern_can_match_variant_member(self):
        module, ir = compile_source("""
            class Point:
                def __init__(self, x: int64, y: int64):
                    self.x = x
                    self.y = y

            def main() -> int64:
                value: variant[Point, str] = Point(30, 12)
                match value:
                    case Point(x as x, y as y):
                        return x + y
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_variant_member"), 42)

    def test_match_class_pattern_class_field_binding_copies_original_field(self):
        module, ir = compile_source("""
            class Cell:
                def __init__(self, value: int64):
                    self.value = value

                def bump(self):
                    self.value = self.value + 5

            class Box:
                def __init__(self):
                    self.cell = Cell(37)

            def main() -> int64:
                box = Box()
                match box:
                    case Box(cell as cell):
                        cell.bump()
                        return cell.value * 100 + box.cell.value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_field_copy"), 4237)

    def test_match_class_pattern_whole_binding_copies_subject(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 37

                def bump(self):
                    self.value = self.value + 5

            def main() -> int64:
                box = Box()
                match box:
                    case Box(value as value) as item:
                        item.bump()
                        return item.value * 100 + value + box.value - 37
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_whole_copy"), 4237)

    def test_match_class_pattern_can_nest_class_pattern(self):
        module, ir = compile_source("""
            class Cell:
                def __init__(self, value: int64):
                    self.value = value

            class Box:
                def __init__(self):
                    self.cell = Cell(42)

            def main() -> int64:
                box = Box()
                match box:
                    case Box(cell: Cell(value as value)):
                        return value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_nested"), 42)

    def test_match_class_pattern_can_destructure_ref_subject(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

            def main() -> int64:
                box = Box(42)
                ptr: ref[Box] = ref(box)
                match ptr:
                    case Box(value as value):
                        return value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_ref_subject"), 42)

    def test_match_class_pattern_can_destructure_cref_subject(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

            def main() -> int64:
                box = Box(42)
                ptr: cref[Box] = box
                match ptr:
                    case Box(value as value):
                        return value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_cref_subject"), 42)

    def test_match_class_pattern_ref_subject_class_field_binding_copies_original_field(self):
        module, ir = compile_source("""
            class Cell:
                def __init__(self, value: int64):
                    self.value = value

                def bump(self):
                    self.value = self.value + 5

            class Box:
                def __init__(self):
                    self.cell = Cell(37)

            def main() -> int64:
                box = Box()
                ptr: ref[Box] = ref(box)
                match ptr:
                    case Box(cell as cell):
                        cell.bump()
                        return cell.value * 100 + box.cell.value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_ref_subject_field_copy"), 4237)

    def test_match_class_pattern_can_destructure_vref_subject(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

            def main() -> int64:
                box = Box(42)
                ptr: vref[Box] = vref[Box](box)
                match ptr:
                    case Box(value as value):
                        return value
                    case _:
                        return 0
        """)

        self.assertIn("vref_cast_table", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_vref_subject"), 42)

    def test_match_class_pattern_vref_whole_binding_copies_original_object(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self, value: int64):
                    self.value = value

                def bump(self):
                    self.value = self.value + 5

            def main() -> int64:
                box = Box(37)
                ptr: vref[Box] = vref[Box](box)
                match ptr:
                    case Box(value as value) as item:
                        item.bump()
                        return item.value * 100 + box.value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_vref_whole_copy"), 4237)

    def test_match_class_pattern_can_destructure_vref_runtime_subclass_subject(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base = 1

            class Child(Base):
                def __init__(self):
                    self.base = 40
                    self.child = 2

            def main() -> int64:
                child = Child()
                ptr: vref[Base] = vref[Base](child)
                match ptr:
                    case Child(base as base, child as child_value):
                        return base + child_value
                    case _:
                        return 0
        """)

        self.assertIn("vref_cast_type_id", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_vref_runtime_subclass_pattern"), 42)

    def test_match_class_pattern_vref_runtime_subclass_mismatch_falls_through(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base = 1

            class Child(Base):
                def __init__(self):
                    self.base = 40
                    self.child = 2

            class Other(Base):
                def __init__(self):
                    self.base = 5

            def main() -> int64:
                other = Other()
                ptr: vref[Base] = vref[Base](other)
                match ptr:
                    case Child(child as value):
                        return value
                    case _:
                        return 42
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_vref_runtime_subclass_mismatch"), 42)

    def test_match_class_pattern_vref_runtime_subclass_literal_field_filters(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base = 0

            class Child(Base):
                def __init__(self):
                    self.base = 40
                    self.child = 2

            def main() -> int64:
                child = Child()
                ptr: vref[Base] = vref[Base](child)
                match ptr:
                    case Child(base: 41, child as child_value):
                        return child_value
                    case Child(base: 40, child as child_value):
                        return child_value + 40
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_vref_runtime_subclass_literal_filter"), 42)

    def test_match_class_pattern_vref_runtime_subclass_nested_field_pattern(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base = 0

            class Cell:
                def __init__(self, value: int64):
                    self.value = value

            class Child(Base):
                def __init__(self):
                    self.base = 1
                    self.cell = Cell(42)

            def main() -> int64:
                child = Child()
                ptr: vref[Base] = vref[Base](child)
                match ptr:
                    case Child(cell: Cell(value as value)):
                        return value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_vref_runtime_subclass_nested_pattern"), 42)

    def test_match_class_pattern_vref_runtime_subclass_mixed_fields(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base = 0

            class Child(Base):
                def __init__(self):
                    self.base = 20
                    self.middle = 1
                    self.child = 22

            def main() -> int64:
                child = Child()
                ptr: vref[Base] = vref[Base](child)
                match ptr:
                    case Child(int64 as base, child: int64 as child_value):
                        return base + child_value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_vref_runtime_subclass_mixed_fields"), 42)

    def test_match_class_pattern_can_bind_positional_fields(self):
        module, ir = compile_source("""
            class Point:
                def __init__(self, x: int64, y: int64):
                    self.x = x
                    self.y = y

            def main() -> int64:
                point = Point(20, 22)
                match point:
                    case Point(int64 as x, int64 as y):
                        return x + y
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_positional_fields"), 42)

    def test_match_class_pattern_can_mix_positional_and_named_fields(self):
        module, ir = compile_source("""
            class Point:
                def __init__(self, x: int64, y: int64, z: int64):
                    self.x = x
                    self.y = y
                    self.z = z

            def main() -> int64:
                point = Point(20, 1, 22)
                match point:
                    case Point(int64 as x, z: int64 as z):
                        return x + z
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_mixed_fields"), 42)

    def test_match_class_pattern_rejects_duplicate_positional_and_named_field(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Point:
                    def __init__(self, x: int64, y: int64):
                        self.x = x
                        self.y = y

                def main() -> int64:
                    point = Point(1, 2)
                    match point:
                        case Point(int64 as x, x: int64 as again):
                            return x + again
                        case _:
                            return 0
            """)

    def test_match_class_pattern_positional_literal_filters(self):
        module, ir = compile_source("""
            class Point:
                def __init__(self, x: int64, y: int64):
                    self.x = x
                    self.y = y

            def main() -> int64:
                point = Point(1, 41)
                match point:
                    case Point(2, int64 as y):
                        return 0
                    case Point(1, int64 as y):
                        return y + 1
                    case _:
                        return 99
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_positional_literal"), 42)

    def test_match_class_pattern_can_nest_positional_class_pattern(self):
        module, ir = compile_source("""
            class Cell:
                def __init__(self, value: int64):
                    self.value = value

            class Box:
                def __init__(self):
                    self.cell = Cell(40)
                    self.extra = 2

            def main() -> int64:
                box = Box()
                match box:
                    case Box(Cell(int64 as value), int64 as extra):
                        return value + extra
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_positional_nested"), 42)

    def test_match_class_pattern_can_destructure_ref_subject_with_positional_fields(self):
        module, ir = compile_source("""
            class Point:
                def __init__(self, x: int64, y: int64):
                    self.x = x
                    self.y = y

            def main() -> int64:
                point = Point(19, 23)
                ptr: ref[Point] = ref(point)
                match ptr:
                    case Point(int64 as x, int64 as y):
                        return x + y
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_positional_ref_subject"), 42)

    def test_match_class_pattern_rejects_too_many_positional_fields(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Point:
                    def __init__(self, x: int64):
                        self.x = x

                def main() -> int64:
                    point = Point(1)
                    match point:
                        case Point(int64, int64):
                            return 1
                        case _:
                            return 0
            """)

    def test_derived_class_can_access_inherited_field_layout(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 0

            class Child(Base):
                def __init__(self):
                    self.base_value = 19
                    self.child_value = 23

            def main() -> int64:
                child = Child()
                return child.base_value + child.child_value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "derived_class_inherited_field_access"), 42)

    def test_match_class_pattern_can_bind_inherited_named_fields(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 0

            class Child(Base):
                def __init__(self):
                    self.base_value = 20
                    self.child_value = 22

            def main() -> int64:
                child = Child()
                match child:
                    case Child(base_value as base, child_value as child_value):
                        return base + child_value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_inherited_named"), 42)

    def test_match_class_pattern_positional_fields_use_base_first_layout(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 0

            class Child(Base):
                def __init__(self):
                    self.base_value = 21
                    self.child_value = 21

            def main() -> int64:
                child = Child()
                match child:
                    case Child(int64 as base, int64 as child_value):
                        return base + child_value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_pattern_inherited_positional"), 42)

    def test_match_base_class_pattern_can_destructure_child_subject(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 0

            class Child(Base):
                def __init__(self):
                    self.base_value = 42
                    self.child_value = 1

            def main() -> int64:
                child = Child()
                match child:
                    case Base(base_value as value):
                        return value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_base_pattern_child_subject"), 42)

    def test_match_nonfirst_base_class_pattern_adjusts_child_subject(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.left = 0

            class Right:
                def __init__(self):
                    self.right = 0

            class Child(Left, Right):
                def __init__(self):
                    self.left = 1
                    self.right = 42
                    self.child = 99

            def main() -> int64:
                child = Child()
                match child:
                    case Right(right as value):
                        return value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_nonfirst_base_pattern_child_subject"), 42)

    def test_nonfirst_base_method_call_adjusts_child_receiver(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.left = 0

            class Right:
                def __init__(self):
                    self.right = 0

                def score(self) -> int64:
                    return self.right

            class Child(Left, Right):
                def __init__(self):
                    self.left = 1
                    self.right = 42
                    self.child = 99

            def main() -> int64:
                child = Child()
                return child.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nonfirst_base_method_receiver"), 42)

    def test_ref_to_nonfirst_base_adjusts_child_pointer(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.left = 0

            class Right:
                def __init__(self):
                    self.right = 0

            class Child(Left, Right):
                def __init__(self):
                    self.left = 1
                    self.right = 42
                    self.child = 99

            def read(ptr: ref[Right]) -> int64:
                return ptr().right

            def main() -> int64:
                child = Child()
                return read(ref(child))
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_to_nonfirst_base_adjusts_child_pointer"), 42)

    def test_vref_to_nonfirst_base_adjusts_child_pointer(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.left = 0

            class Right:
                def __init__(self):
                    self.right = 0

                @interface
                def score(self) -> int64:
                    return self.right

            class Child(Left, Right):
                def __init__(self):
                    self.left = 1
                    self.right = 42
                    self.child = 99

            def main() -> int64:
                child = Child()
                ptr: vref[Right] = vref[Right](child)
                return ptr.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_to_nonfirst_base_adjusts_child_pointer"), 42)

    def test_match_base_class_pattern_can_destructure_child_ref_subject(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 0

            class Child(Base):
                def __init__(self):
                    self.base_value = 41
                    self.child_value = 1

            def main() -> int64:
                child = Child()
                ptr: ref[Child] = ref(child)
                match ptr:
                    case Base(base_value as value):
                        return value + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_base_pattern_child_ref_subject"), 42)

    def test_match_nonfirst_base_class_pattern_adjusts_child_ref_subject(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.left = 0

            class Right:
                def __init__(self):
                    self.right = 0

            class Child(Left, Right):
                def __init__(self):
                    self.left = 1
                    self.right = 41
                    self.child = 99

            def main() -> int64:
                child = Child()
                ptr: ref[Child] = ref(child)
                match ptr:
                    case Right(right as value):
                        return value + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_nonfirst_base_pattern_child_ref_subject"), 42)

    def test_match_base_class_pattern_can_destructure_child_cref_subject(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 0

            class Child(Base):
                def __init__(self):
                    self.base_value = 42
                    self.child_value = 1

            def main() -> int64:
                child = Child()
                ptr: cref[Child] = child
                match ptr:
                    case Base(base_value as value):
                        return value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_base_pattern_child_cref_subject"), 42)

    def test_match_nonfirst_base_class_pattern_adjusts_child_cref_subject(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.left = 0

            class Right:
                def __init__(self):
                    self.right = 0

            class Child(Left, Right):
                def __init__(self):
                    self.left = 1
                    self.right = 42
                    self.child = 99

            def main() -> int64:
                child = Child()
                ptr: cref[Child] = child
                match ptr:
                    case Right(right as value):
                        return value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_nonfirst_base_pattern_child_cref_subject"), 42)

    def test_match_base_class_pattern_can_destructure_child_vref_subject(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 0

            class Child(Base):
                def __init__(self):
                    self.base_value = 40
                    self.child_value = 2

            def main() -> int64:
                child = Child()
                ptr: vref[Child] = vref[Child](child)
                match ptr:
                    case Base(base_value as value):
                        return value + child.child_value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_base_pattern_child_vref_subject"), 42)

    def test_match_nonfirst_base_class_pattern_adjusts_child_vref_subject(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.left = 0

            class Right:
                def __init__(self):
                    self.right = 0

            class Child(Left, Right):
                def __init__(self):
                    self.left = 1
                    self.right = 42
                    self.child = 99

            def main() -> int64:
                child = Child()
                ptr: vref[Child] = vref[Child](child)
                match ptr:
                    case Right(right as value):
                        return value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_nonfirst_base_pattern_child_vref_subject"), 42)

    def test_match_nonfirst_base_class_pattern_adjusts_child_vref_literal_condition(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.left = 0

            class Right:
                def __init__(self):
                    self.right = 0

            class Child(Left, Right):
                def __init__(self):
                    self.left = 1
                    self.right = 41
                    self.child = 99

            def main() -> int64:
                child = Child()
                ptr: vref[Child] = vref[Child](child)
                match ptr:
                    case Right(right: 41):
                        return 42
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_nonfirst_base_pattern_child_vref_literal"), 42)

    def test_match_base_class_pattern_positional_fields_use_base_layout_prefix(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 0

            class Child(Base):
                def __init__(self):
                    self.base_value = 42
                    self.child_value = 1

            def main() -> int64:
                child = Child()
                match child:
                    case Base(int64 as value):
                        return value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_base_pattern_child_positional"), 42)

    def test_match_base_class_pattern_can_match_unique_child_variant_member(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 0

            class Child(Base):
                def __init__(self):
                    self.base_value = 42
                    self.child_value = 1

            def main() -> int64:
                value: variant[Child, str] = Child()
                match value:
                    case Base(base_value as base_value):
                        return base_value
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_base_pattern_child_variant_member"), 42)

    def test_match_nonfirst_base_class_pattern_adjusts_child_variant_member(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.left = 0

            class Right:
                def __init__(self):
                    self.right = 0

            class Child(Left, Right):
                def __init__(self):
                    self.left = 1
                    self.right = 42
                    self.child = 99

            def main() -> int64:
                value: variant[Child, str] = Child()
                match value:
                    case Right(right as right):
                        return right
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_nonfirst_base_pattern_child_variant_member"), 42)

    def test_match_base_class_pattern_rejects_ambiguous_child_variant_members(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Base:
                    def __init__(self):
                        self.base_value = 0

                class Left(Base):
                    def __init__(self):
                        self.base_value = 1

                class Right(Base):
                    def __init__(self):
                        self.base_value = 2

                def main() -> int64:
                    value: variant[Left, Right] = Left()
                    match value:
                        case Base(base_value as value):
                            return value
                        case _:
                            return 0
            """)

    def test_match_case_guard_filters_after_pattern_match(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 2
                result = 0
                match value:
                    case 2 if False:
                        result = 10
                    case 2 if True:
                        result = 20
                    case _:
                        result = 30
                return result
        """)

        self.assertIn("match_case0_guard", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_guard_filters"), 20)

    def test_match_case_guard_runs_only_after_pattern_match(self):
        module, ir = compile_source("""
            def boom() -> bool:
                raise RuntimeError("guard")
                return True

            def main() -> int64:
                value = 2
                try:
                    match value:
                        case 1 if boom():
                            return 10
                        case 2:
                            return 20
                        case _:
                            return 30
                except RuntimeError as e:
                    return len(e.message)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_guard_pattern_first"), 20)

    def test_match_type_binding_unwraps_variant_member_in_case_scope(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64 | str = 41
                result = 0
                match value:
                    case int64 as n:
                        result = n + 1
                    case _:
                        result = 3
                return result
        """)

        self.assertIn("match_bind", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_binding"), 42)

    def test_match_type_binding_unwraps_call_subject_once(self):
        module, ir = compile_source("""
            calls: int64 = 0

            def next_value() -> int64 | str:
                global calls
                calls = calls + 1
                return 41

            def main() -> int64:
                match next_value():
                    case int64 as n:
                        return n + calls
                    case _:
                        return 0
        """)

        self.assertEqual(sum(1 for line in ir.splitlines() if line.strip().startswith('%"call') and '@"next_value"' in line), 1)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_binding_call_subject_once"), 42)

    def test_match_type_binding_copies_call_subject_class_variant_member(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 37

                def bump(self):
                    self.value = self.value + 5

                def score(self) -> int64:
                    return self.value

            class B:
                def __init__(self):
                    pass

            def make_value() -> variant[A, B]:
                return A()

            def main() -> int64:
                match make_value():
                    case A as item:
                        item.bump()
                        return item.score()
                    case _:
                        return 0
        """)

        self.assertEqual(sum(1 for line in ir.splitlines() if line.strip().startswith('%"call') and '@"make_value"' in line), 1)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_value_binding_call_subject"), 42)

    def test_match_type_binding_requires_definite_assignment(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64 | str = 1
                    match value:
                        case int64 as n:
                            pass
                        case _:
                            pass
                    return n
            """)

    def test_match_literal_binding_binds_subject_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 1
                match value:
                    case 1 as n:
                        return n + 41
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_literal_binding"), 42)

    def test_match_literal_binding_requires_definite_assignment(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = 1
                    match value:
                        case 1 as n:
                            pass
                    return n
            """)

    def test_match_literal_binding_guard_false_continues(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 1
                match value:
                    case 1 as n if False:
                        return n
                    case 1:
                        return 42
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_literal_binding_guard_false"), 42)

    def test_match_type_binding_reads_class_value_variant_member(self):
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
                value: variant[A, B] = A()
                match value:
                    case A as item:
                        return item.score()
                    case _:
                        return 0
        """)

        self.assertIn("variant_member_addr", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_value_binding_read"), 3)

    def test_match_type_binding_copies_class_value_variant_member(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.value = 3

                def bump(self):
                    self.value = self.value + 4

                def score(self) -> int64:
                    return self.value

            class B:
                def __init__(self):
                    self.value = 5

                def score(self) -> int64:
                    return self.value

            def main() -> int64:
                value: variant[A, B] = A()
                match value:
                    case A as item:
                        item.bump()
                        return item.score() * 10 + value.score()
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_value_binding_copy"), 73)

    def test_match_type_binding_class_value_destroys_subject_and_binding_once_each(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class A:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class B:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 10

            def run(use_a: bool):
                value: variant[A, B]
                if use_a:
                    value = A()
                else:
                    value = B()
                match value:
                    case A as item:
                        pass
                    case _:
                        pass

            def main() -> int64:
                run(True)
                run(False)
                return destroyed
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_class_value_binding_dtor"), 12)

    def test_match_type_binding_copies_direct_class_value_subject(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 2

                def bump(self):
                    self.value = self.value + 5

                def score(self) -> int64:
                    return self.value

            def main() -> int64:
                box = Box()
                match box:
                    case Box as item:
                        item.bump()
                        return item.score() * 10 + box.score()
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_direct_class_type_binding_copy"), 72)

    def test_match_type_binding_direct_class_value_destroys_subject_and_binding_once_each(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Box:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def run():
                box = Box()
                match box:
                    case Box as item:
                        pass

            def main() -> int64:
                run()
                return destroyed
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_direct_class_type_binding_dtor"), 2)

    def test_match_wildcard_binding_binds_subject_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 41
                match value:
                    case _ as item:
                        return item + 1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_wildcard_binding_value"), 42)

    def test_match_wildcard_binding_survives_after_match(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 41
                match value:
                    case _ as item:
                        pass
                return item + 1
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_wildcard_binding_survives"), 42)

    def test_match_wildcard_binding_copies_class_value_subject(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 2

                def bump(self):
                    self.value = self.value + 5

                def score(self) -> int64:
                    return self.value

            def main() -> int64:
                box = Box()
                match box:
                    case _ as item:
                        item.bump()
                return item.score() * 10 + box.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_wildcard_binding_class_copy"), 72)

    def test_match_subject_is_evaluated_once(self):
        module, ir = compile_source("""
            def next_value() -> int64:
                return 2

            def main() -> int64:
                result = 0
                match next_value():
                    case 1:
                        result = 10
                    case 2:
                        result = 20
                    case _:
                        result = 30
                return result
        """)

        self.assertEqual(len(re.findall(r'(?:call|invoke) i64 @"next_value"\(', ir)), 1)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_subject_once"), 20)

    def test_match_type_case_narrows_repeated_call_subject_in_body(self):
        module, ir = compile_source("""
            def choose() -> int64 | str:
                return 41

            def main() -> int64:
                match choose():
                    case int64:
                        return choose() + 1
                    case _:
                        return 0
        """)

        self.assertEqual(len(re.findall(r'(?:call|invoke) \{i64, \[16 x i8\]\} @"choose"\(', ir)), 1)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_repeated_call_subject_narrows"), 42)

    def test_match_type_case_narrows_repeated_callable_subscript_subject_in_body(self):
        module, ir = compile_source("""
            calls: int64 = 0

            def value(x: int64) -> int64 | str:
                global calls
                calls = calls + 1
                return x

            def main() -> int64:
                funcs: list[callable[[int64], variant[int64, str]]] = [value]
                i = 0
                match funcs[i](41):
                    case int64:
                        return funcs[i](41) + calls
                    case _:
                        return 0
        """)

        callable_invocations = (
            ir.count('call {i64, [16 x i8]} %"callable_code"')
            + ir.count('invoke {i64, [16 x i8]} %"invoke_callable_code"')
        )
        self.assertEqual(callable_invocations, 1)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_repeated_callable_subscript_subject_narrows"), 42)

    def test_match_type_case_narrows_repeated_ternary_subject_in_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                left: variant[int64, str] = 41
                right: variant[int64, str] = "no"
                use_left = True
                match left if use_left else right:
                    case int64:
                        return (left if use_left else right) + 1
                    case _:
                        return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_repeated_ternary_subject_narrows"), 42)

    def test_match_without_wildcard_does_not_definitely_assign(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = 3
                    result: int64
                    match value:
                        case 1:
                            result = 10
                    return result
            """)

    def test_match_return_case_does_not_block_fallthrough_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 2
                result: int64
                match value:
                    case 1:
                        return 0
                    case _:
                        result = 42
                return result
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_return_case_definite_assignment"), 42)

    def test_unreachable_after_all_match_cases_return_does_not_require_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 1
                result: int64
                match value:
                    case 1:
                        return 4
                    case _:
                        return 5
                return result
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "all_match_cases_return_unreachable_assignment"), 4)

    def test_match_without_wildcard_keeps_implicit_fallthrough_after_return_case(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value = 1
                    result: int64
                    match value:
                        case 1:
                            return 4
                        case 2:
                            result = 42
                    return result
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

    def test_if_false_elif_true_assignment_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                if False:
                    value = 1
                elif True:
                    value = 2
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "elif_true_definite_assignment"), 2)

    def test_if_false_elif_false_without_else_does_not_assign_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    if False:
                        value = 1
                    elif False:
                        value = 2
                    return value
            """)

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

    def test_static_isinstance_and_const_bool_condition_guides_definite_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                subject = 1
                value: int64
                if isinstance(subject, int64) and True:
                    value = 4
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "isinstance_and_bool_definite_assignment"), 4)

    def test_static_isinstance_or_const_bool_condition_guides_definite_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                subject = 1
                value: int64
                if isinstance(subject, float64) or True:
                    value = 5
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "isinstance_or_bool_definite_assignment"), 5)

    def test_static_false_boolean_condition_skips_unreachable_branch_lowering(self):
        module, ir = compile_source("""
            def main() -> int64:
                subject = 1
                value: int64
                if isinstance(subject, float64) and True:
                    return subject + True
                else:
                    value = 6
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_false_bool_condition_skips_branch"), 6)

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

    def test_while_false_body_assignment_does_not_definitely_assign_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    while False:
                        value = 1
                    return value
            """)

    def test_static_false_boolean_while_condition_skips_body_lowering(self):
        module, ir = compile_source("""
            def main() -> int64:
                subject = 1
                while isinstance(subject, float64) and True:
                    return subject + True
                return 7
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_false_bool_while_skips_body"), 7)

    def test_while_true_without_break_assignment_does_not_definitely_assign_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    while True:
                        value = 1
                    return value
            """)

    def test_while_true_break_path_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                while True:
                    value = 7
                    break
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "while_true_break_definite_assignment"), 7)

    def test_static_true_boolean_while_condition_lowers_as_loop(self):
        module, ir = compile_source("""
            def main() -> int64:
                subject = 1
                value: int64
                while isinstance(subject, int64) and True:
                    value = 8
                    break
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_true_bool_while_break"), 8)

    def test_while_true_if_break_path_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                while True:
                    if True:
                        value = 9
                        break
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "while_true_if_break_definite_assignment"), 9)

    def test_while_true_match_break_path_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                while True:
                    match 1:
                        case 1:
                            value = 10
                            break
                        case _:
                            value = 0
                            break
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "while_true_match_break_definite_assignment"), 10)

    def test_while_true_match_without_wildcard_break_path_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    while True:
                        match 1:
                            case 1:
                                value = 10
                                break
                        break
                    return value
            """)

    def test_while_true_try_finally_break_path_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                while True:
                    try:
                        break
                    finally:
                        value = 12
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "while_true_try_finally_break_assignment"), 12)

    def test_while_true_try_finally_read_checks_break_path_assignment(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    while True:
                        try:
                            break
                        finally:
                            value = value + 1
                    return value
            """)

    def test_while_true_except_break_path_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                while True:
                    try:
                        raise RuntimeError
                    except RuntimeError:
                        value = 14
                        break
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "while_true_except_break_assignment"), 14)

    def test_while_true_unassigned_break_path_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main(flag: bool) -> int64:
                    value: int64
                    while True:
                        if flag:
                            break
                        value = 1
                        break
                    return value
            """)

    def test_unreachable_after_while_true_return_does_not_require_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                while True:
                    return 17
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "while_true_return_unreachable_assignment"), 17)

    def test_unreachable_after_while_true_if_return_does_not_require_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                while True:
                    if True:
                        return 19
                    else:
                        return 0
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "while_true_if_return_unreachable_assignment"), 19)

    def test_dynamic_while_body_assignment_does_not_definitely_assign_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main(flag: bool) -> int64:
                    value: int64
                    while flag:
                        value = 1
                    return value
            """)

    def test_for_body_assignment_does_not_definitely_assign_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    for item in range(0, 3):
                        value = item
                    return value
            """)

    def test_specialized_default_type_object_is_not_an_outer_read(self) -> None:
        _, ir = compile_source("""
            U: int64 = 3
            class Box[T]:
                value: T
                def __init__(self, value: T):
                    self.value = value
            def zero[U](seed: U, value: U = U()) -> U:
                return value
            def work(flag: bool) -> int64:
                if flag:
                    return Box[int64](zero(1)).value + 42
                else:
                    U = 40
                return U + 2
            def main() -> int64:
                return work(True)
        """)
        self.assertEqual(linked_main_value(ir), 42)

    def test_default_argument_definition_scope_is_not_caller_read(self) -> None:
        _, ir = compile_source("""
            offset: int64 = 42
            class Box[T]:
                value: T
                def __init__(self, value: T):
                    self.value = value
            def zero(seed: int64, value: int64 = offset) -> int64:
                return value
            def work(flag: bool) -> int64:
                if flag:
                    return Box[int64](zero(1)).value
                else:
                    offset = 40
                    return offset
            def main() -> int64:
                return work(True)
        """)
        self.assertEqual(linked_main_value(ir), 42)

    def test_branch_outer_read_and_local_write_of_same_name_is_ambiguous(self):
        with self.assertRaisesRegex(ModuleLoadError, "ambiguous|shadow|outer|local"):
            compile_source("""
                outer: int64 = 1

                def main() -> int64:
                    flag = True
                    if flag:
                        y = outer
                    else:
                        outer = 2
                    return outer
            """)

    def test_sequential_outer_read_then_local_write_of_same_name_is_ambiguous(self):
        with self.assertRaisesRegex(ModuleLoadError, "ambiguous|outer|local"):
            compile_source("""
                outer: int64 = 1

                def main() -> int64:
                    y = outer
                    outer = 2
                    return y
            """)

    def test_sequential_outer_read_then_local_destructure_write_is_ambiguous(self):
        with self.assertRaisesRegex(ModuleLoadError, "ambiguous|outer|local"):
            compile_source("""
                outer: int64 = 1

                def pair() -> tuple[int64, int64]:
                    return 2, 3

                def main() -> int64:
                    y = outer
                    outer, other = pair()
                    return y
            """)

    def test_global_declaration_resolves_branch_outer_read_write_ambiguity(self):
        module, ir = compile_source("""
            outer: int64 = 1

            def main() -> int64:
                global outer
                flag = True
                if flag:
                    y = outer
                else:
                    outer = 2
                return outer
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "global_branch_disambiguates"), 1)

    def test_global_declaration_resolves_sequential_outer_read_write_ambiguity(self):
        module, ir = compile_source("""
            outer: int64 = 1

            def main() -> int64:
                global outer
                y = outer
                outer = 2
                return y
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "global_sequential_disambiguates"), 1)

    def test_nonlocal_declaration_resolves_branch_outer_read_write_ambiguity(self):
        module, ir = compile_source("""
            def main() -> int64:
                outer = 1
                def inner() -> int64:
                    nonlocal outer
                    flag = True
                    if flag:
                        y = outer
                    else:
                        outer = 2
                    return outer
                return inner()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nonlocal_branch_disambiguates"), 1)

    def test_branch_destructure_local_write_of_outer_name_is_ambiguous(self):
        with self.assertRaisesRegex(ModuleLoadError, "ambiguous|outer|local"):
            compile_source("""
                outer: int64 = 1

                def pair() -> tuple[int64, int64]:
                    return 2, 3

                def main() -> int64:
                    flag = True
                    if flag:
                        y = outer
                    else:
                        outer, other = pair()
                    return outer
            """)

    def test_unreachable_else_does_not_trigger_outer_read_local_write_ambiguity(self):
        module = load_source("""
            outer: int64 = 1

            def main() -> int64:
                if True:
                    y = outer
                else:
                    outer = 2
                return y
        """)

        self.assertIsNotNone(module)

    def test_unreachable_then_does_not_trigger_outer_read_local_write_ambiguity(self):
        module = load_source("""
            outer: int64 = 1

            def main() -> int64:
                outer: int64
                if False:
                    y = outer
                else:
                    outer = 2
                return outer
        """)

        self.assertIsNotNone(module)

    def test_const_true_unreachable_else_does_not_trigger_outer_read_local_write_ambiguity(self):
        module = load_source("""
            outer: int64 = 1

            def main() -> int64:
                FLAG: const[bool] = True
                if FLAG:
                    y = outer
                else:
                    outer = 2
                return y
        """)

        self.assertIsNotNone(module)

    def test_const_false_unreachable_then_does_not_trigger_outer_read_local_write_ambiguity(self):
        module = load_source("""
            outer: int64 = 1

            def main() -> int64:
                FLAG: const[bool] = False
                outer: int64
                if FLAG:
                    y = outer
                else:
                    outer = 2
                return outer
        """)

        self.assertIsNotNone(module)

    def test_static_isinstance_true_unreachable_else_does_not_trigger_outer_read_local_write_ambiguity(self):
        module = load_source("""
            outer: int64 = 1

            def main() -> int64:
                subject: int64 = 1
                if isinstance(subject, int64):
                    y = outer
                else:
                    outer = 2
                return y
        """)

        self.assertIsNotNone(module)

    def test_static_isinstance_subclass_unreachable_else_does_not_trigger_outer_read_local_write_ambiguity(self):
        module = load_source("""
            class Base:
                def __init__(self):
                    pass

            class Child(Base):
                def __init__(self):
                    pass

            outer: int64 = 1

            def main() -> int64:
                subject = Child()
                if isinstance(subject, Base):
                    y = outer
                else:
                    outer = 2
                return y
        """)

        self.assertIsNotNone(module)

    def test_static_isinstance_unrelated_class_unreachable_then_does_not_trigger_outer_read_local_write_ambiguity(self):
        module = load_source("""
            class Base:
                def __init__(self):
                    pass

            class Other:
                def __init__(self):
                    pass

            outer: int64 = 1

            def main() -> int64:
                subject = Other()
                outer: int64
                if isinstance(subject, Base):
                    y = outer
                else:
                    outer = 2
                return outer
        """)

        self.assertIsNotNone(module)

    def test_static_isinstance_class_interface_unreachable_else_does_not_trigger_outer_read_local_write_ambiguity(self):
        module = load_source("""
            class Scored:
                @interface
                def score(self) -> int64: ...

            class Box:
                def __init__(self):
                    pass

                def score(self) -> int64:
                    return 1

            outer: int64 = 1

            def main() -> int64:
                subject = Box()
                if isinstance(subject, Scored):
                    y = outer
                else:
                    outer = 2
                return y
        """)

        self.assertIsNotNone(module)

    def test_static_isinstance_class_interface_unreachable_then_does_not_trigger_outer_read_local_write_ambiguity(self):
        module = load_source("""
            class Scored:
                @interface
                def score(self) -> int64: ...

            class Rock:
                def __init__(self):
                    pass

            outer: int64 = 1

            def main() -> int64:
                subject = Rock()
                outer: int64
                if isinstance(subject, Scored):
                    y = outer
                else:
                    outer = 2
                return outer
        """)

        self.assertIsNotNone(module)

    def test_static_boolean_unreachable_then_does_not_trigger_outer_read_local_write_ambiguity(self):
        module = load_source("""
            outer: int64 = 1

            def main() -> int64:
                subject: int64 = 1
                outer: int64
                if isinstance(subject, float64) and True:
                    y = outer
                else:
                    outer = 2
                return outer
        """)

        self.assertIsNotNone(module)

    def test_predeclared_local_resolves_branch_outer_read_write_ambiguity(self):
        module, ir = compile_source("""
            outer: int64 = 9

            def main() -> int64:
                outer: int64
                flag = True
                if flag:
                    outer = 1
                else:
                    outer = 2
                return outer
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_predecl_branch_disambiguates"), 1)

    def test_predeclared_local_resolves_sequential_outer_read_write_ambiguity(self):
        module, ir = compile_source("""
            outer: int64 = 1

            def main() -> int64:
                outer: int64
                outer = 2
                return outer
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_predecl_sequential_disambiguates"), 2)

    def test_unreachable_after_return_does_not_trigger_sequential_outer_read_local_write_ambiguity(self):
        module, ir = compile_source("""
            outer: int64 = 1

            def main() -> int64:
                y = outer
                return y
                outer = 2
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "return_unreachable_outer_write"), 1)

    def test_unreachable_after_while_true_return_does_not_trigger_sequential_outer_read_local_write_ambiguity(self):
        module, ir = compile_source("""
            outer: int64 = 1

            def main() -> int64:
                while True:
                    y = outer
                    return y
                outer = 2
                return 3
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "while_true_return_unreachable_outer_write"), 1)

    def test_try_except_outer_read_and_local_write_of_same_name_is_ambiguous(self):
        with self.assertRaisesRegex(ModuleLoadError, "ambiguous|outer|local"):
            compile_source("""
                outer: int64 = 1

                def main() -> int64:
                    try:
                        y = outer
                    except RuntimeError:
                        outer = 2
                    return outer
            """)

    def test_try_finally_outer_read_then_local_write_of_same_name_is_ambiguous(self):
        with self.assertRaisesRegex(ModuleLoadError, "ambiguous|outer|local"):
            compile_source("""
                outer: int64 = 1

                def main() -> int64:
                    try:
                        y = outer
                    finally:
                        outer = 2
                    return y
            """)

    def test_global_declaration_resolves_try_except_outer_read_write_ambiguity(self):
        module, ir = compile_source("""
            outer: int64 = 1

            def main() -> int64:
                global outer
                try:
                    y = outer
                except RuntimeError:
                    outer = 2
                return outer
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "global_try_disambiguates"), 1)

    def test_nonlocal_declaration_resolves_try_except_outer_read_write_ambiguity(self):
        module, ir = compile_source("""
            def main() -> int64:
                outer = 1
                def inner() -> int64:
                    nonlocal outer
                    try:
                        y = outer
                    except RuntimeError:
                        outer = 2
                    return outer
                return inner()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nonlocal_try_disambiguates"), 1)

    def test_try_assignment_must_reach_all_paths_before_use(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    try:
                        value = 1
                    except RuntimeError:
                        pass
                    return value
            """)

    def test_try_except_assignment_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                try:
                    value = 1
                except RuntimeError:
                    value = 2
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_except_definite_assignment"), 1)

    def test_finally_assignment_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                try:
                    pass
                finally:
                    value = 7
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "finally_definite_assignment"), 7)

    def test_try_except_finally_assignment_definitely_assigns_value(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                try:
                    raise RuntimeError
                except RuntimeError:
                    pass
                finally:
                    value = 9
                return value
        """)

        self.assertEqual(linked_main_value(ir), 9)

    def test_unreachable_after_finally_return_does_not_require_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                try:
                    pass
                finally:
                    return 5
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "finally_return_unreachable_assignment"), 5)

    def test_unreachable_after_return_does_not_require_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                return 3
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "return_unreachable_assignment"), 3)

    def test_if_return_branch_does_not_block_fallthrough_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                flag = True
                if flag:
                    value = 11
                else:
                    return 0
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_return_branch_definite_assignment"), 11)

    def test_unreachable_after_all_if_branches_return_does_not_require_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                flag = True
                if flag:
                    return 4
                else:
                    return 5
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "all_if_return_unreachable_assignment"), 4)

    def test_try_except_return_branch_does_not_block_fallthrough_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                try:
                    value = 13
                except RuntimeError:
                    return 0
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_except_return_branch_definite_assignment"), 13)

    def test_unreachable_after_all_try_except_paths_return_does_not_require_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                try:
                    raise RuntimeError
                except RuntimeError:
                    return 6
                return value
        """)

        self.assertEqual(linked_main_value(ir), 6)

    def test_unreachable_after_try_return_with_fallthrough_finally_does_not_require_assignment(self):
        module, ir = compile_source("""
            def main() -> int64:
                value: int64
                try:
                    return 8
                finally:
                    pass
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_return_finally_unreachable_assignment"), 8)
