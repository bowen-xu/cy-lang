import os
import tempfile
import textwrap
import unittest
from functools import partial

from cyc.compiler import compile_file as _compile_file
from cyc.hir.modules import ModuleLoadError
from cyc.interface_abi import collect_interface_abi_manifests
from cyc.support import jit_execute, link_support_into_module
from cyc.vref_abi import abi_identity_hash
from tests.integration.ref_model_helpers import ROOT
from tests.integration.ref_model_helpers import compile_source as _compile_source
from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider


# Reflection/ABI tests intentionally cover both handwritten opaque IR and the
# legacy typed-pointer producer shape. Fix generated fixtures to the test-only
# provider while leaving handwritten opaque modules unchanged.
_TEST_IR_BACKEND_PROVIDER = create_test_ir_backend_provider()
compile_file = partial(
    _compile_file,
    ir_backend_provider=_TEST_IR_BACKEND_PROVIDER,
)
compile_source = partial(
    _compile_source,
    ir_backend_provider=_TEST_IR_BACKEND_PROVIDER,
)


class ReflectionIntegrationTests(unittest.TestCase):
    def test_support_link_can_link_dependency_ir_module(self):
        main_ir = '''
declare i64 @"dep_value"()

define i64 @"main"() {
entry:
  %"value" = call i64 @"dep_value"()
  ret i64 %"value"
}
'''
        dependency_ir = '''
define i64 @"dep_value"() {
entry:
  ret i64 73
}
'''

        linked = link_support_into_module(main_ir, dependency_ir_modules=[dependency_ir])
        self.assertEqual(jit_execute(linked, "dependency_ir_module"), 73)

    def test_support_link_exposes_type_object_owned_result_helpers(self):
        main_ir = '''
declare ptr @"cy_type_object_owned_result_alloc"(ptr, ptr)
declare void @"cy_type_object_owned_result_destroy"(ptr)

@"drop_count" = global i64 0
@"layout" = constant {i64, i64, i64, i64, ptr} {i64 1, i64 777, i64 8, i64 64, ptr @"drop_owned"}

define void @"drop_owned"(ptr %".1") {
entry:
  %"value" = load i64, ptr %".1"
  store i64 %"value", ptr @"drop_count"
  ret void
}

define i64 @"main"() {
entry:
  %"result" = alloca {i64, ptr, ptr}
  %"data" = call ptr @"cy_type_object_owned_result_alloc"(ptr %"result", ptr @"layout")
  %"data_addr" = ptrtoint ptr %"data" to i64
  %"alignment_mod" = urem i64 %"data_addr", 64
  store i64 5, ptr %"data"
  store i64 777, ptr %"result"
  %"actual_type_id" = load i64, ptr %"result"
  call void @"cy_type_object_owned_result_destroy"(ptr %"result")
  %"dropped" = load i64, ptr @"drop_count"
  %"subtotal" = add i64 %"actual_type_id", %"dropped"
  %"sum" = add i64 %"subtotal", %"alignment_mod"
  ret i64 %"sum"
}
'''

        linked = link_support_into_module(main_ir)
        self.assertEqual(jit_execute(linked, "type_object_owned_result_helpers"), 782)

    def test_type_object_owned_result_alloc_rejects_unsupported_layout_version(self):
        main_ir = '''
declare ptr @"cy_type_object_owned_result_alloc"(ptr, ptr)

@"bad_layout" = constant {i64, i64, i64, i64, ptr} {i64 99, i64 777, i64 8, i64 8, ptr null}

define i64 @"main"() {
entry:
  %"result" = alloca {i64, ptr, ptr}
  store i64 123, ptr %"result"
  %"data_field" = getelementptr inbounds {i64, ptr, ptr}, ptr %"result", i32 0, i32 1
  store ptr @"bad_layout", ptr %"data_field"
  %"layout_field" = getelementptr inbounds {i64, ptr, ptr}, ptr %"result", i32 0, i32 2
  store ptr @"bad_layout", ptr %"layout_field"
  %"data" = call ptr @"cy_type_object_owned_result_alloc"(ptr %"result", ptr @"bad_layout")
  %"is_null" = icmp eq ptr %"data", null
  %"actual_type_id" = load i64, ptr %"result"
  %"stored_data" = load ptr, ptr %"data_field"
  %"stored_layout" = load ptr, ptr %"layout_field"
  %"data_cleared" = icmp eq ptr %"stored_data", null
  %"layout_cleared" = icmp eq ptr %"stored_layout", null
  %"null_score" = zext i1 %"is_null" to i64
  %"data_score" = zext i1 %"data_cleared" to i64
  %"layout_score" = zext i1 %"layout_cleared" to i64
  %"score1" = add i64 %"null_score", %"data_score"
  %"score2" = add i64 %"score1", %"layout_score"
  %"score" = add i64 %"score2", %"actual_type_id"
  ret i64 %"score"
}
'''

        linked = link_support_into_module(main_ir)
        self.assertEqual(jit_execute(linked, "type_object_owned_result_bad_layout_version"), 3)

    def test_codegen_declares_type_object_owned_result_helpers(self):
        module, ir = compile_source("""
            def main() -> int64:
                return 0
        """)

        self.assertIn('declare i8* @"cy_type_object_owned_result_alloc"', ir)
        self.assertIn('declare void @"cy_type_object_owned_result_destroy"', ir)

    def _dependency_static_type_object_ir(self):
        main_ir = '''
define i64 @"A__version"(i64 %"x") {
entry:
  %"result" = add i64 %"x", 1
  ret i64 %"result"
}

define i64 @"call_version"(i64 %"type_id", i64 %"x") {
entry:
  %"table" = load {i64, i64, i64, i64, i8*}, {i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_Versioned_version_0"
  %"entry_count" = extractvalue {i64, i64, i64, i64, i8*} %"table", 3
  %"entries_raw" = extractvalue {i64, i64, i64, i64, i8*} %"table", 4
  %"entries" = bitcast i8* %"entries_raw" to {i64, i8*}*
  br label %"scan"
scan:
  %"index" = phi i64 [0, %"entry"], [%"next_index", %"next"]
  %"has_entry" = icmp ult i64 %"index", %"entry_count"
  br i1 %"has_entry", label %"check", label %"missing"
check:
  %"entry_ptr" = getelementptr {i64, i8*}, {i64, i8*}* %"entries", i64 %"index"
  %"entry_value" = load {i64, i8*}, {i64, i8*}* %"entry_ptr"
  %"actual_type_id" = extractvalue {i64, i8*} %"entry_value", 0
  %"function_raw" = extractvalue {i64, i8*} %"entry_value", 1
  %"match" = icmp eq i64 %"type_id", %"actual_type_id"
  br i1 %"match", label %"call", label %"next"
next:
  %"next_index" = add i64 %"index", 1
  br label %"scan"
call:
  %"fn" = bitcast i8* %"function_raw" to i64 (i64)*
  %"result" = call i64 %"fn"(i64 %"x")
  ret i64 %"result"
missing:
  ret i64 -1
}

define i64 @"main"() {
entry:
  %"result" = call i64 @"call_version"(i64 202, i64 5)
  ret i64 %"result"
}

@"__cy_type_object_static_witness_Versioned_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 101, i8* bitcast (i64 (i64)* @"A__version" to i8*)}]
@"__cy_type_object_static_witness_Versioned_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_Versioned_version_0_entries" to i8*)}
@"__cy_module_main_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_Versioned_version_0"]
@"__cy_module_main_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_main_type_object_static_witness_tables" to i8*), i64 0, i8* null}
'''
        dependency_ir = '''
define i64 @"B__version"(i64 %"x") {
entry:
  %"result" = add i64 %"x", 7
  ret i64 %"result"
}

@"__cy_type_object_static_witness_DepVersioned_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 202, i8* bitcast (i64 (i64)* @"B__version" to i8*)}]
@"__cy_type_object_static_witness_DepVersioned_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_DepVersioned_version_0_entries" to i8*)}
@"__cy_module_dep_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_DepVersioned_version_0"]
@"__cy_module_dep_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_dep_type_object_static_witness_tables" to i8*), i64 0, i8* null}
'''
        return main_ir, dependency_ir

    def test_support_link_materializes_dependency_static_type_object_entries(self):
        main_ir, dependency_ir = self._dependency_static_type_object_ir()
        linked = link_support_into_module(main_ir, dependency_ir_modules=[dependency_ir])
        self.assertEqual(jit_execute(linked, "dependency_static_type_object_entries"), 12)

    def test_support_link_does_not_materialize_abi_only_static_type_object_entries(self):
        main_ir, dependency_ir = self._dependency_static_type_object_ir()
        linked = link_support_into_module(main_ir, interface_abi_ir_modules=[dependency_ir])
        self.assertEqual(jit_execute(linked, "abi_only_static_type_object_entries"), -1)

    def test_support_link_materializes_sidecar_static_type_object_entries_without_linking_body(self):
        main_ir, dependency_ir = self._dependency_static_type_object_ir()
        linked = link_support_into_module(
            main_ir,
            interface_abi_materialization_ir_modules=[dependency_ir],
        )

        self.assertNotIn("define i64 @B__version(i64", linked)
        self.assertIn('{ i64, ptr } { i64 202, ptr @B__version }', linked)
        self.assertIn('i64 2, ptr @__cy_type_object_static_witness_Versioned_version_0_entries', linked)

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

    def test_class_type_object_value_can_be_stored_passed_and_returned(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self):
                    pass

            def identity(t: type[Dog]) -> type[Dog]:
                return t

            def make() -> type[Dog]:
                return Dog

            def main() -> int64:
                t: type[Dog] = Dog
                if t != type(Dog):
                    return 0
                if identity(t) != type(Dog):
                    return 0
                if make() == t:
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_type_object_value"), 1)

    def test_generic_class_type_object_value_can_be_stored_and_construct(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def identity(t: type[Box[int64]]) -> type[Box[int64]]:
                return t

            def main() -> int64:
                t: type[Box[int64]] = Box[int64]
                box = identity(t)(42)
                return box.value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_class_type_object_value"), 42)

    def test_class_alias_can_initialize_type_object_value_with_annotation(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self):
                    pass

            DogAlias = Dog

            def main() -> int64:
                t: type[Dog] = DogAlias
                if t == type(DogAlias):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_alias_type_object_value"), 1)

    def test_soft_interface_type_object_preserves_actual_class_identity(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 3

            def identity(t: type[Speaker]) -> type[Speaker]:
                return t

            def main() -> int64:
                t: type[Speaker] = Dog
                total = 0
                if t == type(Speaker):
                    total = total + 1
                if t == type(Dog):
                    total = total + 10
                if identity(t) == type(Dog):
                    total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "soft_interface_type_object_identity"), 110)

    def test_hard_protocol_type_object_preserves_actual_class_identity(self):
        module, ir = compile_source("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class Dog(Speaker):
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 3

            def main() -> int64:
                t: type[Speaker] = Dog
                if t == type(Dog):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_type_object_identity"), 1)

    def test_hard_protocol_type_object_static_requirement_dispatches_by_actual_class(self):
        module, ir = compile_source("""
            class Versioned(Protocol):
                @staticmethod
                @interface
                def version() -> int64: ...

            class Dog(Versioned):
                @staticmethod
                def version() -> int64:
                    return 3

            class Cat(Versioned):
                @staticmethod
                def version() -> int64:
                    return 4

            def call(t: type[Versioned]) -> int64:
                return t.version()

            def main() -> int64:
                t: type[Versioned] = Dog
                first = call(t)
                t = Cat
                return first + call(t)
        """)

        self.assertIn("type_object_static_call_fn", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_type_object_static_dispatch"), 7)

    def test_soft_interface_type_object_static_requirement_dispatches_by_actual_class(self):
        module, ir = compile_source("""
            class Versioned:
                @staticmethod
                @interface
                def version() -> int64: ...

            class Dog:
                @staticmethod
                def version() -> int64:
                    return 3

            class Cat:
                @staticmethod
                def version() -> int64:
                    return 4

            def call(t: type[Versioned]) -> int64:
                return t.version()

            def main() -> int64:
                t: type[Versioned] = Dog
                first = call(t)
                t = Cat
                return first + call(t)
        """)

        self.assertIn("__cy_type_object_static_witness_Versioned_version_0", ir)
        self.assertIn("type_object_dispatch_entries_raw", ir)
        self.assertIn("type_object_dispatch_entry_count", ir)
        self.assertIn("type_object_dispatch_entry_type", ir)
        self.assertIn("type_object_dispatch_entry_function", ir)
        self.assertRegex(ir, r'bitcast i8\* %"type_object_dispatch_entries_raw" to \{i64, i8\*\}\*')
        self.assertRegex(
            ir,
            r'@"__cy_type_object_static_witness_Versioned_version_0_entries" = internal constant '
            r'\[2 x \{i64, i8\*\}\] \['
            r'\{i64, i8\*\} \{i64 -?\d+, i8\* bitcast \(i64 \(\)\* @"Cat__version[^"]*" to i8\*\)\}, '
            r'\{i64, i8\*\} \{i64 -?\d+, i8\* bitcast \(i64 \(\)\* @"Dog__version[^"]*" to i8\*\)\}\]',
        )
        self.assertRegex(
            ir,
            r'@"__cy_type_object_static_witness_Versioned_version_0" = internal constant '
            r'\{i64, i64, i64, i64, i8\*\} \{i64 1, i64 \d+, i64 \d+, i64 2, i8\* bitcast '
            r'\(\[2 x \{i64, i8\*\}\]\* @"__cy_type_object_static_witness_Versioned_version_0_entries" to i8\*\)\}',
        )
        self.assertIn('@"__cy_type_object_static_witness_table_count" = internal constant i64 1', ir)
        self.assertIn('@"__cy_module_case_type_object_static_witness_table_count" = constant i64 1', ir)
        self.assertRegex(
            ir,
            r'@"__cy_type_object_static_witness_tables" = internal constant '
            r'\[1 x \{i64, i64, i64, i64, i8\*\}\*\] \['
            r'\{i64, i64, i64, i64, i8\*\}\* @"__cy_type_object_static_witness_Versioned_version_0"\]',
        )
        self.assertRegex(
            ir,
            r'@"__cy_module_case_type_object_static_witness_tables" = constant '
            r'\[1 x \{i64, i64, i64, i64, i8\*\}\*\] \['
            r'\{i64, i64, i64, i64, i8\*\}\* @"__cy_type_object_static_witness_Versioned_version_0"\]',
        )
        self.assertRegex(
            ir,
            r'@"__cy_module_case_interface_abi_manifest" = constant '
            r'\{i64, i64, i64, i8\*, i64, i8\*, i64, i8\*\} '
            r'\{i64 1, i64 \d+, i64 0, i8\* null, i64 1, i8\* bitcast '
            r'\(\[1 x \{i64, i64, i64, i64, i8\*\}\*\]\* @"__cy_module_case_type_object_static_witness_tables" to i8\*\), '
            r'i64 0, i8\* null\}',
        )
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "soft_interface_type_object_static_dispatch"), 7)

    def test_type_object_static_witness_direct_call_passes_closed_args(self):
        module, ir = compile_source("""
            class Scaler:
                @staticmethod
                @interface
                def bump(x: int64) -> int64: ...

            class Dog:
                @staticmethod
                def bump(x: int64) -> int64:
                    return x + 3

            class Cat:
                @staticmethod
                def bump(x: int64) -> int64:
                    return x + 4

            def call(t: type[Scaler], x: int64) -> int64:
                return t.bump(x)

            def main() -> int64:
                t: type[Scaler] = Dog
                first = call(t, 4)
                t = Cat
                return first + call(t, 5)
        """)

        self.assertIn("type_object_static_call_fn", ir)
        self.assertRegex(ir, r'bitcast i8\* %"type_object_dispatch_entry_function" to i64 \(i64\)\*')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_object_static_witness_direct_call_args"), 16)

    def test_imported_type_object_static_dispatch_sees_hidden_actual_class(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "iface.cy": """
                    class Versioned:
                        @staticmethod
                        @interface
                        def version() -> int64: ...
                """,
                "impls.cy": """
                    from iface import Versioned

                    class Tool:
                        @staticmethod
                        def version() -> int64:
                            return 13

                    def choose() -> type[Versioned]:
                        t: type[Versioned] = Tool
                        return t
                """,
                "main.cy": """
                    from iface import Versioned
                    from impls import choose

                    def call(t: type[Versioned]) -> int64:
                        return t.version()

                    def main() -> int64:
                        return call(choose())
                """,
            }
            for name, source in files.items():
                with open(os.path.join(tmpdir, name), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            ir = compile_file(os.path.join(tmpdir, "main.cy"), search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("type_object_static_call_fn", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_type_object_static_dispatch"), 13)

    def test_imported_type_object_dynamic_construction_sees_hidden_actual_class(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "iface.cy": """
                    class Speaker:
                        @interface
                        def speak(self) -> int64: ...
                """,
                "impls.cy": """
                    from iface import Speaker

                    class Dog:
                        def __init__(self):
                            self.value = 19

                        def speak(self) -> int64:
                            return self.value

                    def choose() -> type[Speaker]:
                        t: type[Speaker] = Dog
                        return t
                """,
                "main.cy": """
                    from iface import Speaker
                    from impls import choose

                    def call(t: type[Speaker]) -> int64:
                        item = t()
                        if type(item) == t:
                            return 19
                        return 0

                    def main() -> int64:
                        return call(choose())
                """,
            }
            for name, source in files.items():
                with open(os.path.join(tmpdir, name), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            ir = compile_file(os.path.join(tmpdir, "main.cy"), search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("type_object_ctor_box_fn", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_type_object_dynamic_construction"), 19)

    def test_transitive_imported_type_object_dynamic_construction_sees_hidden_actual_class(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "iface.cy": """
                    class Speaker:
                        @interface
                        def speak(self) -> int64: ...
                """,
                "impls.cy": """
                    from iface import Speaker

                    class Dog:
                        def __init__(self):
                            self.value = 41

                        def speak(self) -> int64:
                            return self.value

                    def choose_impl() -> type[Speaker]:
                        t: type[Speaker] = Dog
                        return t
                """,
                "factory.cy": """
                    from iface import Speaker
                    from impls import choose_impl

                    def choose() -> type[Speaker]:
                        return choose_impl()
                """,
                "main.cy": """
                    from iface import Speaker
                    from factory import choose

                    def call(t: type[Speaker]) -> int64:
                        item = t()
                        if type(item) == t:
                            return 41
                        return 0

                    def main() -> int64:
                        return call(choose())
                """,
            }
            for name, source in files.items():
                with open(os.path.join(tmpdir, name), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            ir = compile_file(os.path.join(tmpdir, "main.cy"), search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("type_object_ctor_box_fn", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "transitive_imported_type_object_dynamic_construction"), 41)

    def test_namespace_imported_type_object_dynamic_construction_sees_hidden_actual_class(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "iface.cy": """
                    class Speaker:
                        @interface
                        def speak(self) -> int64: ...
                """,
                "impls.cy": """
                    from iface import Speaker

                    class Dog:
                        def __init__(self):
                            self.value = 43

                        def speak(self) -> int64:
                            return self.value

                    def choose_impl() -> type[Speaker]:
                        t: type[Speaker] = Dog
                        return t
                """,
                "factory.cy": """
                    from iface import Speaker
                    from impls import choose_impl

                    def choose() -> type[Speaker]:
                        return choose_impl()
                """,
                "main.cy": """
                    from iface import Speaker
                    import factory

                    def call(t: type[Speaker]) -> int64:
                        item = t()
                        if type(item) == t:
                            return 43
                        return 0

                    def main() -> int64:
                        return call(factory.choose())
                """,
            }
            for name, source in files.items():
                with open(os.path.join(tmpdir, name), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            ir = compile_file(os.path.join(tmpdir, "main.cy"), search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("type_object_ctor_box_fn", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "namespace_imported_type_object_dynamic_construction"), 43)

    def test_imported_hard_protocol_type_object_static_dispatch_sees_hidden_actual_class(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "iface.cy": """
                    class Versioned(Protocol):
                        @staticmethod
                        @interface
                        def version() -> int64: ...
                """,
                "impls.cy": """
                    from iface import Versioned

                    class Tool(Versioned):
                        @staticmethod
                        def version() -> int64:
                            return 17

                    def choose() -> type[Versioned]:
                        t: type[Versioned] = Tool
                        return t
                """,
                "main.cy": """
                    from iface import Versioned
                    from impls import choose

                    def call(t: type[Versioned]) -> int64:
                        return t.version()

                    def main() -> int64:
                        return call(choose())
                """,
            }
            for name, source in files.items():
                with open(os.path.join(tmpdir, name), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            ir = compile_file(os.path.join(tmpdir, "main.cy"), search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("type_object_static_call_fn", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_hard_protocol_type_object_static_dispatch"), 17)

    def test_imported_hard_protocol_type_object_dynamic_construction_sees_hidden_actual_class(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "iface.cy": """
                    class Speaker(Protocol):
                        @interface
                        def speak(self) -> int64: ...
                """,
                "impls.cy": """
                    from iface import Speaker

                    class Dog(Speaker):
                        def __init__(self):
                            self.value = 29

                        def speak(self) -> int64:
                            return self.value

                    def choose() -> type[Speaker]:
                        t: type[Speaker] = Dog
                        return t
                """,
                "main.cy": """
                    from iface import Speaker
                    from impls import choose

                    def call(t: type[Speaker]) -> int64:
                        item = t()
                        return item.speak()

                    def main() -> int64:
                        return call(choose())
                """,
            }
            for name, source in files.items():
                with open(os.path.join(tmpdir, name), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            ir = compile_file(os.path.join(tmpdir, "main.cy"), search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("type_object_ctor_box_fn", ir)
        self.assertNotIn("Speaker_ctor", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_hard_protocol_type_object_dynamic_construction"), 29)

    def test_imported_constrained_type_object_static_dispatch_sees_hidden_actual_class(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "iface.cy": """
                    class Provider:
                        type Item

                        @staticmethod
                        @interface
                        def zero() -> Item: ...
                """,
                "impls.cy": """
                    from iface import Provider

                    class IntProvider:
                        type Item = int64

                        @staticmethod
                        def zero() -> int64:
                            return 21

                    class StrProvider:
                        type Item = str

                        @staticmethod
                        def zero() -> str:
                            return "bad"

                    def choose() -> type[Provider[Item = int64]]:
                        t: type[Provider[Item = int64]] = IntProvider
                        return t
                """,
                "main.cy": """
                    from iface import Provider
                    from impls import choose

                    def call(t: type[Provider[Item = int64]]) -> int64:
                        return t.zero()

                    def main() -> int64:
                        return call(choose())
                """,
            }
            for name, source in files.items():
                with open(os.path.join(tmpdir, name), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            ir = compile_file(os.path.join(tmpdir, "main.cy"), search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("type_object_static_call_fn", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_constrained_type_object_static_dispatch"), 21)

    def test_imported_constrained_type_object_dynamic_construction_sees_hidden_actual_class(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "iface.cy": """
                    class Readable:
                        type Item

                        @interface
                        def get(self) -> Item: ...
                """,
                "impls.cy": """
                    from iface import Readable

                    class IntBox(Readable[Item = int64]):
                        def __init__(self):
                            self.value = 33

                        def get(self) -> int64:
                            return self.value

                    class StrBox(Readable[Item = str]):
                        def __init__(self):
                            self.value = "bad"

                        def get(self) -> str:
                            return self.value

                    def choose() -> type[Readable[Item = int64]]:
                        t: type[Readable[Item = int64]] = IntBox
                        return t
                """,
                "main.cy": """
                    from iface import Readable
                    from impls import choose

                    def call(t: type[Readable[Item = int64]]) -> int64:
                        item = t()
                        return item.get()

                    def main() -> int64:
                        return call(choose())
                """,
            }
            for name, source in files.items():
                with open(os.path.join(tmpdir, name), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            ir = compile_file(os.path.join(tmpdir, "main.cy"), search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("type_object_ctor_box_fn", ir)
        self.assertNotIn("StrBox_ctor", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_constrained_type_object_dynamic_construction"), 33)

    def test_imported_constrained_hard_protocol_type_object_static_dispatch_sees_hidden_actual_class(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "iface.cy": """
                    class Provider(Protocol):
                        type Item

                        @staticmethod
                        @interface
                        def zero() -> Item: ...
                """,
                "impls.cy": """
                    from iface import Provider

                    class IntProvider(Provider):
                        type Item = int64

                        @staticmethod
                        def zero() -> int64:
                            return 23

                    class StrProvider(Provider):
                        type Item = str

                        @staticmethod
                        def zero() -> str:
                            return "bad"

                    def choose() -> type[Provider[Item = int64]]:
                        t: type[Provider[Item = int64]] = IntProvider
                        return t
                """,
                "main.cy": """
                    from iface import Provider
                    from impls import choose

                    def call(t: type[Provider[Item = int64]]) -> int64:
                        return t.zero()

                    def main() -> int64:
                        return call(choose())
                """,
            }
            for name, source in files.items():
                with open(os.path.join(tmpdir, name), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            ir = compile_file(os.path.join(tmpdir, "main.cy"), search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("type_object_static_call_fn", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "imported_constrained_hard_protocol_type_object_static_dispatch"), 23)

    def test_transitive_imported_type_object_static_dispatch_sees_hidden_actual_class(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "iface.cy": """
                    class Versioned:
                        @staticmethod
                        @interface
                        def version() -> int64: ...
                """,
                "impls.cy": """
                    from iface import Versioned

                    class Tool:
                        @staticmethod
                        def version() -> int64:
                            return 31

                    def choose_impl() -> type[Versioned]:
                        t: type[Versioned] = Tool
                        return t
                """,
                "factory.cy": """
                    from iface import Versioned
                    from impls import choose_impl

                    def choose() -> type[Versioned]:
                        return choose_impl()
                """,
                "main.cy": """
                    from iface import Versioned
                    from factory import choose

                    def call(t: type[Versioned]) -> int64:
                        return t.version()

                    def main() -> int64:
                        return call(choose())
                """,
            }
            for name, source in files.items():
                with open(os.path.join(tmpdir, name), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            ir = compile_file(os.path.join(tmpdir, "main.cy"), search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("type_object_static_call_fn", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "transitive_imported_type_object_static_dispatch"), 31)

    def test_namespace_imported_type_object_static_dispatch_sees_hidden_actual_class(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            files = {
                "iface.cy": """
                    class Versioned:
                        @staticmethod
                        @interface
                        def version() -> int64: ...
                """,
                "impls.cy": """
                    from iface import Versioned

                    class Tool:
                        @staticmethod
                        def version() -> int64:
                            return 37

                    def choose_impl() -> type[Versioned]:
                        t: type[Versioned] = Tool
                        return t
                """,
                "factory.cy": """
                    from iface import Versioned
                    from impls import choose_impl

                    def choose() -> type[Versioned]:
                        return choose_impl()
                """,
                "main.cy": """
                    from iface import Versioned
                    import factory

                    def call(t: type[Versioned]) -> int64:
                        return t.version()

                    def main() -> int64:
                        return call(factory.choose())
                """,
            }
            for name, source in files.items():
                with open(os.path.join(tmpdir, name), "w") as f:
                    f.write(textwrap.dedent(source).lstrip())
            ir = compile_file(os.path.join(tmpdir, "main.cy"), search_paths=[tmpdir, ROOT], compiled={})

        self.assertIn("type_object_static_call_fn", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "namespace_imported_type_object_static_dispatch"), 37)

    def test_soft_interface_type_object_static_requirement_rejects_missing_actual(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign .*Silent.* to interface Versioned"):
            compile_source("""
                class Versioned:
                    @staticmethod
                    @interface
                    def version() -> int64: ...

                class Silent:
                    def __init__(self):
                        pass

                def main() -> int64:
                    t: type[Versioned] = Silent
                    return t.version()
            """)

    def test_hard_protocol_type_object_static_dispatch_uses_closed_abi(self):
        with self.assertRaisesRegex(ModuleLoadError, "by-value class interface parameters require exact class storage"):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Tool(Protocol):
                    @staticmethod
                    @interface
                    def use(x: Base) -> int64: ...

                class Impl(Tool):
                    @staticmethod
                    def use(x: Base) -> int64:
                        return 1

                def call(t: type[Tool], d: Derived) -> int64:
                    return t.use(d)

                def main() -> int64:
                    t: type[Tool] = Impl
                    return call(t, Derived())
            """)

    def test_constrained_hard_protocol_type_object_static_dispatch_uses_binding(self):
        module, ir = compile_source("""
            class Provider(Protocol):
                type Item

                @staticmethod
                @interface
                def zero() -> Item: ...

            class IntProvider(Provider):
                type Item = int64

                @staticmethod
                def zero() -> int64:
                    return 5

            class StrProvider(Provider):
                type Item = str

                @staticmethod
                def zero() -> str:
                    return "bad"

            def main() -> int64:
                t: type[Provider[Item = int64]] = IntProvider
                return t.zero()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "constrained_type_object_static_dispatch"), 5)

    def test_constrained_soft_interface_type_object_static_dispatch_uses_binding(self):
        module, ir = compile_source("""
            class Provider:
                type Item

                @staticmethod
                @interface
                def zero() -> Item: ...

            class IntProvider:
                type Item = int64

                @staticmethod
                def zero() -> int64:
                    return 5

            class StrProvider:
                type Item = str

                @staticmethod
                def zero() -> str:
                    return "bad"

            def main() -> int64:
                t: type[Provider[Item = int64]] = IntProvider
                return t.zero()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "constrained_soft_type_object_static_dispatch"), 5)

    def test_constrained_interface_type_object_filters_actual_class(self):
        module, ir = compile_source("""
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

            def main() -> int64:
                t: type[Readable[Item = int64]] = IntBox
                if t == type(IntBox):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "constrained_interface_type_object"), 1)

    def test_constrained_interface_type_object_rejects_wrong_associated_binding(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign .*StrBox.* to interface Readable"):
            compile_source("""
            class Readable:
                type Item

                @interface
                def get(self) -> Item: ...

            class StrBox:
                type Item = str

                def __init__(self):
                    pass

                def get(self) -> str:
                    return "ok"

            def main() -> int64:
                t: type[Readable[Item = int64]] = StrBox
                return 0
        """)

    def test_interface_type_object_variable_can_construct_dynamic_actual(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 3

            def make(t: type[Speaker]) -> variant[Dog]:
                return t()

            def main() -> int64:
                t: type[Speaker] = Dog
                value = make(t)
                if isinstance(value, Dog):
                    return value.speak()
                return 0
        """)

        self.assertIn("type_object_ctor_box_fn", ir)
        self.assertIn("__cy_type_object_constructor_witness_Speaker_0", ir)
        self.assertIn("type_object_dispatch_entries_raw", ir)
        self.assertIn("type_object_dispatch_entry_count", ir)
        self.assertIn("type_object_dispatch_entry_type", ir)
        self.assertIn("type_object_dispatch_entry_result_index", ir)
        self.assertIn("type_object_dispatch_entry_constructor", ir)
        self.assertIn("type_object_ctor_box_fn", ir)
        self.assertIn("type_object_ctor_variant_tag", ir)
        self.assertRegex(ir, r'bitcast i8\* %"type_object_dispatch_entry_constructor" to void \(i64\*, i8\*, i64\)\*')
        self.assertRegex(ir, r'bitcast i8\* %"type_object_dispatch_entries_raw" to \{i64, i64, i8\*\}\*')
        self.assertRegex(
            ir,
            r'@"__cy_type_object_constructor_witness_Speaker_0_entries" = internal constant '
            r'\[1 x \{i64, i64, i8\*\}\] \['
            r'\{i64, i64, i8\*\} \{i64 -?\d+, i64 0, i8\* bitcast '
            r'\(void \(i64\*, i8\*, i64\)\* @"__cy_type_object_constructor_box_case_Dog_noargs" to i8\*\)\}\]',
        )
        self.assertIn('define void @"__cy_type_object_constructor_box_case_Dog_noargs"', ir)
        self.assertNotIn('define internal void @"__cy_type_object_constructor_box_case_Dog_noargs"', ir)
        self.assertRegex(
            ir,
            r'@"__cy_type_object_constructor_witness_Speaker_0" = internal constant '
            r'\{i64, i64, i64, i64, i8\*\} \{i64 1, i64 \d+, i64 0, i64 1, i8\* bitcast '
            r'\(\[1 x \{i64, i64, i8\*\}\]\* @"__cy_type_object_constructor_witness_Speaker_0_entries" to i8\*\)\}',
        )
        self.assertIn('@"__cy_type_object_constructor_table_count" = internal constant i64 1', ir)
        self.assertIn('@"__cy_module_case_type_object_constructor_table_count" = constant i64 1', ir)
        self.assertRegex(
            ir,
            r'@"__cy_type_object_constructor_tables" = internal constant '
            r'\[1 x \{i64, i64, i64, i64, i8\*\}\*\] \['
            r'\{i64, i64, i64, i64, i8\*\}\* @"__cy_type_object_constructor_witness_Speaker_0"\]',
        )
        self.assertRegex(
            ir,
            r'@"__cy_module_case_type_object_constructor_tables" = constant '
            r'\[1 x \{i64, i64, i64, i64, i8\*\}\*\] \['
            r'\{i64, i64, i64, i64, i8\*\}\* @"__cy_type_object_constructor_witness_Speaker_0"\]',
        )
        self.assertRegex(
            ir,
            r'@"__cy_module_case_interface_abi_manifest" = constant '
            r'\{i64, i64, i64, i8\*, i64, i8\*, i64, i8\*\} '
            r'\{i64 1, i64 \d+, i64 0, i8\* null, i64 0, i8\* null, i64 1, i8\* bitcast '
            r'\(\[1 x \{i64, i64, i64, i64, i8\*\}\*\]\* @"__cy_module_case_type_object_constructor_tables" to i8\*\)\}',
        )
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_type_object_dynamic_construct"), 3)

    def test_interface_type_object_dynamic_construction_uses_keyword_constructor_table(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self, value: int64):
                    self.value = value

                def speak(self) -> int64:
                    return self.value + 1

            def make(t: type[Speaker]) -> variant[Dog]:
                return t(value=41)

            def main() -> int64:
                t: type[Speaker] = Dog
                value = make(t)
                if isinstance(value, Dog):
                    return value.speak()
                return 0
        """)

        self.assertIn("type_object_ctor_box_fn", ir)
        self.assertIn("__cy_type_object_constructor_witness_Speaker_0", ir)
        self.assertRegex(ir, r'bitcast i8\* %"type_object_dispatch_entry_constructor" to void \(i64\*, i8\*, i64, i64\)\*')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_type_object_dynamic_keyword_construct"), 42)

    def test_interface_type_object_dynamic_construction_uses_single_case_default_constructor_table(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self, value: int64 = 41):
                    self.value = value

                def speak(self) -> int64:
                    return self.value + 1

            def make(t: type[Speaker]) -> variant[Dog]:
                return t()

            def main() -> int64:
                t: type[Speaker] = Dog
                value = make(t)
                if isinstance(value, Dog):
                    return value.speak()
                return 0
        """)

        self.assertIn("type_object_ctor_box_fn", ir)
        self.assertIn("__cy_type_object_constructor_witness_Speaker_0", ir)
        self.assertRegex(ir, r'bitcast i8\* %"type_object_dispatch_entry_constructor" to void \(i64\*, i8\*, i64, i64\)\*')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_type_object_dynamic_default_construct"), 42)

    def test_interface_type_object_dynamic_construction_uses_shared_literal_default_constructor_table(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self, value: int64 = 40):
                    self.value = value

                def speak(self) -> int64:
                    return self.value + 1

            class Cat:
                def __init__(self, value: int64 = 40):
                    self.value = value

                def speak(self) -> int64:
                    return self.value + 2

            def make(t: type[Speaker]) -> variant[Cat, Dog]:
                return t()

            def main() -> int64:
                t: type[Speaker] = Cat
                value = make(t)
                if isinstance(value, Cat):
                    return value.speak()
                return 0
        """)

        self.assertIn("type_object_ctor_box_fn", ir)
        self.assertIn("__cy_type_object_constructor_witness_Speaker_0", ir)
        self.assertRegex(ir, r'bitcast i8\* %"type_object_dispatch_entry_constructor" to void \(i64\*, i8\*, i64, i64\)\*')
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_type_object_dynamic_shared_default_construct"), 42)

    def test_repeated_interface_type_object_constructors_share_boxed_helper_identity(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog(Speaker):
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 3

            def make_a(t: type[Speaker]):
                return t()

            def make_b(t: type[Speaker]):
                return t()

            def main() -> int64:
                t: type[Speaker] = Dog
                a = make_a(t)
                b = make_b(t)
                return 0
        """)
        collection = collect_interface_abi_manifests([ir])

        self.assertEqual(collection.constructor_count, 2)
        self.assertEqual(len(collection.merged_constructor_tables), 1)
        helpers = [
            entry.boxed_constructor_helper_symbol
            for entry in collection.merged_constructor_tables[0].entries
        ]
        self.assertEqual(helpers, ["__cy_type_object_constructor_box_case_Dog_noargs"])

    def test_interface_abi_manifest_indexes_vref_static_and_constructor_tables(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Versioned:
                @staticmethod
                @interface
                def version() -> int64: ...

            class Dog:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 3

                @staticmethod
                def version() -> int64:
                    return 5

            def speak_dyn(speaker: vref[Speaker]) -> int64:
                return speaker.speak()

            def version_dyn(t: type[Versioned]) -> int64:
                return t.version()

            def make_dyn(t: type[Speaker]) -> variant[Dog]:
                return t()

            def main() -> int64:
                speaker_type: type[Speaker] = Dog
                versioned_type: type[Versioned] = Dog
                made = make_dyn(speaker_type)
                total = speak_dyn(vref[Speaker](Dog())) + version_dyn(versioned_type)
                if isinstance(made, Dog):
                    total = total + made.speak()
                return total
        """)

        self.assertIn('@"__cy_module_case_vref_witness_descriptor_count" = constant i64 1', ir)
        self.assertIn('@"__cy_module_case_type_object_static_witness_table_count" = constant i64 1', ir)
        self.assertIn('@"__cy_module_case_type_object_constructor_table_count" = constant i64 1', ir)
        self.assertIn('@"__cy_type_object_result_layout_count" = internal constant i64 1', ir)
        self.assertIn('@"__cy_module_case_type_object_result_layout_count" = constant i64 1', ir)
        self.assertRegex(
            ir,
            r'@"__cy_type_object_result_layout_case_Dog" = internal constant '
            r'\{i64, i64, i64, i64, i8\*\} '
            r'\{i64 1, i64 \d+, i64 8, i64 8, i8\* bitcast '
            r'\(void \(i8\*\)\* @"__cy_type_object_result_drop_case_Dog" to i8\*\)\}',
        )
        self.assertRegex(
            ir,
            r'@"__cy_module_case_type_object_result_layouts" = constant '
            r'\[1 x \{i64, i64, i64, i64, i8\*\}\*\] \['
            r'\{i64, i64, i64, i64, i8\*\}\* @"__cy_type_object_result_layout_case_Dog"\]',
        )
        self.assertRegex(
            ir,
            r'@"__cy_module_case_interface_abi_manifest" = constant '
            r'\{i64, i64, i64, i8\*, i64, i8\*, i64, i8\*\} '
            r'\{i64 1, i64 \d+, i64 1, i8\* bitcast '
            r'\(\[1 x \{i64, i64, i64, i64, i8\*\*, i8\*\*, \{i8\*\*, i8\*\*, i64, i64\}\*\}\*\]\* @"__cy_module_case_vref_witness_descriptors" to i8\*\), '
            r'i64 1, i8\* bitcast '
            r'\(\[1 x \{i64, i64, i64, i64, i8\*\}\*\]\* @"__cy_module_case_type_object_static_witness_tables" to i8\*\), '
            r'i64 1, i8\* bitcast '
            r'\(\[1 x \{i64, i64, i64, i64, i8\*\}\*\]\* @"__cy_module_case_type_object_constructor_tables" to i8\*\)\}',
        )
        self.assertIn('@"__cy_interface_abi_manifest_count" = internal constant i64 1', ir)
        self.assertIn('@"__cy_module_case_interface_abi_manifest_count" = constant i64 1', ir)
        self.assertRegex(
            ir,
            r'@"__cy_interface_abi_manifests" = internal constant '
            r'\[1 x \{i64, i64, i64, i8\*, i64, i8\*, i64, i8\*\}\*\] '
            r'\[\{i64, i64, i64, i8\*, i64, i8\*, i64, i8\*\}\* @"__cy_module_case_interface_abi_manifest"\]',
        )
        self.assertRegex(
            ir,
            r'@"__cy_module_case_interface_abi_manifests" = constant '
            r'\[1 x \{i64, i64, i64, i8\*, i64, i8\*, i64, i8\*\}\*\] '
            r'\[\{i64, i64, i64, i8\*, i64, i8\*, i64, i8\*\}\* @"__cy_module_case_interface_abi_manifest"\]',
        )
        collection = collect_interface_abi_manifests([ir])
        self.assertEqual(len(collection.manifests), 1)
        self.assertEqual(collection.vref_count, 1)
        self.assertEqual(collection.static_count, 1)
        self.assertEqual(collection.constructor_count, 1)
        self.assertEqual(collection.manifests[0].module_component, "case")
        self.assertEqual(collection.vref_descriptors, ("__cy_vtable_Dog_as_Speaker_descriptor",))
        self.assertEqual(collection.static_tables, ("__cy_type_object_static_witness_Versioned_version_0",))
        self.assertEqual(collection.constructor_tables, ("__cy_type_object_constructor_witness_Speaker_0",))
        self.assertEqual(collection.result_layouts, (
            "__cy_type_object_result_layout_case_Dog",
        ))
        self.assertEqual(collection.vref_descriptor_headers[0].slot_count, 1)
        self.assertEqual(collection.vref_descriptor_headers[0].target_key_hash, abi_identity_hash("Speaker"))
        self.assertGreater(collection.vref_descriptor_headers[0].actual_type_id, 0)
        self.assertEqual(collection.vref_descriptor_headers[0].abi_version, 3)
        self.assertIsNotNone(collection.vref_descriptor_headers[0].vtable_handle_symbol)
        self.assertIsNotNone(collection.vref_descriptor_headers[0].vtable_handle_external_pointer_ir)
        self.assertEqual(collection.static_table_headers[0].entry_count, 1)
        self.assertGreater(collection.static_table_headers[0].member_key_hash, 0)
        self.assertEqual(collection.constructor_table_headers[0].entry_count, 1)
        self.assertEqual(collection.constructor_table_headers[0].member_key_hash, 0)
        self.assertEqual(len(collection.merged_static_tables), 1)
        self.assertEqual(
            collection.merged_static_tables[0].target_key_hash,
            collection.static_table_headers[0].target_key_hash,
        )
        self.assertEqual(
            collection.merged_static_tables[0].member_key_hash,
            collection.static_table_headers[0].member_key_hash,
        )
        self.assertEqual(len(collection.merged_static_tables[0].entries), 1)
        self.assertEqual(len(collection.merged_constructor_tables), 1)
        self.assertEqual(
            collection.merged_constructor_tables[0].target_key_hash,
            collection.constructor_table_headers[0].target_key_hash,
        )
        self.assertEqual(len(collection.merged_constructor_tables[0].entries), 1)
        self.assertEqual(len(collection.static_entries), 1)
        self.assertTrue(collection.static_entries[0].function_symbol.startswith("Dog__version"))
        self.assertEqual(len(collection.constructor_entries), 1)
        constructor_symbols = [
            entry.boxed_constructor_helper_symbol
            for entry in collection.constructor_entries
        ]
        self.assertTrue(constructor_symbols[0].startswith("__cy_type_object_constructor_box_"))
        self.assertEqual(constructor_symbols[0], "__cy_type_object_constructor_box_case_Dog_noargs")
        self.assertEqual(
            [entry.result_index for entry in collection.constructor_entries],
            [0],
        )
        self.assertEqual(
            [
                (layout.size, layout.align, layout.drop_helper_symbol)
                for layout in collection.result_layout_headers
            ],
            [
                (8, 8, "__cy_type_object_result_drop_case_Dog"),
            ],
        )
        self.assertEqual(
            [
                (layout.size, layout.align, layout.drop_helper_symbol, layout.symbols)
                for layout in collection.merged_result_layouts
            ],
            [
                (
                    8,
                    8,
                    "__cy_type_object_result_drop_case_Dog",
                    ("__cy_type_object_result_layout_case_Dog",),
                ),
            ],
        )
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_abi_manifest_combined"), 11)

    def test_static_class_type_object_value_can_construct_objects(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

            def choose() -> type[Dog]:
                return Dog

            def build(t: type[Dog], score: int64) -> Dog:
                return t(score)

            def main() -> int64:
                local_type: type[Dog] = Dog
                first = local_type(10)
                second = build(local_type, 20)
                third = choose()(30)
                return first.score + second.score + third.score
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_type_object_construct"), 60)

    def test_variant_type_object_can_store_and_reassign_class_type_values(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self):
                    pass

            class Cat:
                def __init__(self):
                    pass

            def main() -> int64:
                t: variant[type[Dog], type[Cat]] = Dog
                total = 0
                if isinstance(t, type[Dog]):
                    total = total + 1
                t = Cat
                if isinstance(t, type[Cat]):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_type_object_store"), 11)

    def test_variant_type_object_value_can_dynamically_construct_variant_objects(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 100

                def value(self) -> int64:
                    return self.score

            def main() -> int64:
                t: variant[type[Dog], type[Cat]] = Dog
                first = t(5)
                total = first.value()
                t = Cat
                second = t(7)
                return total + second.value()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_type_object_dynamic_construct"), 112)

    def test_variant_type_object_static_interface_dispatch(self):
        module, ir = compile_source("""
            class Dog:
                @staticmethod
                @interface
                def version() -> int64:
                    return 3

            class Cat:
                @staticmethod
                @interface
                def version() -> int64:
                    return 4

            def call(t: variant[type[Dog], type[Cat]]) -> int64:
                return t.version()

            def main() -> int64:
                t: variant[type[Dog], type[Cat]] = Dog
                first = call(t)
                t = Cat
                return first + call(t)
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_type_object_static_interface_dispatch"), 7)

    def test_variant_type_object_static_interface_dispatch_uses_closed_abi(self):
        with self.assertRaisesRegex(ModuleLoadError, "by-value class interface parameters require exact class storage"):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Dog:
                    @staticmethod
                    @interface
                    def use(x: Base) -> int64:
                        return 1

                class Cat:
                    @staticmethod
                    @interface
                    def use(x: Base) -> int64:
                        return 2

                def call(t: variant[type[Dog], type[Cat]], d: Derived) -> int64:
                    return t.use(d)

                def main() -> int64:
                    d = Derived()
                    t: variant[type[Dog], type[Cat]] = Dog
                    return call(t, d)
            """)

    def test_generic_variant_type_object_value_can_dynamically_construct_variant_objects(self):
        module, ir = compile_source("""
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def main() -> int64:
                t: variant[type[Box[int64]], type[Box[float64]]] = Box[int64]
                first = t(42)
                if isinstance(first, Box[int64]):
                    return first.value
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_variant_type_object_dynamic_construct"), 42)

    def test_variant_type_object_dynamic_construct_accepts_class_alias_values(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 100

                def value(self) -> int64:
                    return self.score

            DogAlias = Dog
            CatAlias = Cat

            def main() -> int64:
                T: variant[type[Dog], type[Cat]] = DogAlias
                first = T(3)
                T = CatAlias
                second = T(4)
                return first.value() + second.value()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_type_object_alias_construct"), 107)

    def test_if_else_class_type_objects_require_explicit_variant_type_object_for_dynamic_construct(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 10

                def value(self) -> int64:
                    return self.score

            def main() -> int64:
                cond = False
                if cond:
                    T: variant[type[Dog], type[Cat]] = Dog
                else:
                    T = Cat
                obj = T(5)
                return obj.value()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_else_type_object_union_construct"), 15)

    def test_type_alias_type_object_variant_if_assignment(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 80

                def value(self) -> int64:
                    return self.score

            TypeChoice = variant[type[Dog], type[Cat]]
            LocalChoice = TypeChoice

            def main() -> int64:
                cond = False
                if cond:
                    T: LocalChoice = Dog
                else:
                    T = Cat
                obj = T(8)
                return obj.value()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "alias_type_object_union_if"), 88)

    def test_if_elif_else_class_type_objects_require_explicit_variant_type_object_union(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 10

                def value(self) -> int64:
                    return self.score

            class Fox:
                def __init__(self, score: int64):
                    self.score = score + 100

                def value(self) -> int64:
                    return self.score

            def main() -> int64:
                a = False
                b = True
                if a:
                    T: variant[type[Dog], type[Cat], type[Fox]] = Dog
                elif b:
                    T = Cat
                else:
                    T = Fox
                obj = T(7)
                return obj.value()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_elif_type_object_union_construct"), 17)

    def test_if_class_type_object_union_allows_other_branch_statements(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 20

                def value(self) -> int64:
                    return self.score

            def main() -> int64:
                cond = True
                offset = 0
                T: variant[type[Dog], type[Cat]]
                if cond:
                    offset = 1
                    T = Dog
                else:
                    T = Cat
                    offset = 10
                obj = T(6)
                return obj.value() + offset
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "if_type_object_union_extra_stmts"), 7)

    def test_if_class_type_object_union_without_else_keeps_unassigned_path(self):
        with self.assertRaisesRegex(ModuleLoadError, "Variable used before assignment: T"):
            compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score

            def main() -> int64:
                cond = False
                if cond:
                    T = Dog
                obj = T(6)
                return 0
        """)

    def test_nested_if_class_type_object_union_can_feed_outer_union(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 20

                def value(self) -> int64:
                    return self.score

            class Fox:
                def __init__(self, score: int64):
                    self.score = score + 100

                def value(self) -> int64:
                    return self.score

            def main() -> int64:
                outer = True
                inner = False
                T: variant[type[Dog], type[Cat], type[Fox]]
                if outer:
                    if inner:
                        T = Dog
                    else:
                        T = Cat
                else:
                    T = Fox
                obj = T(4)
                return obj.value()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nested_if_type_object_union"), 24)

    def test_nested_if_type_object_union_requires_complete_inner_paths(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign .*Cat.*Dog"):
            compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score

            def main() -> int64:
                outer = True
                inner = False
                if outer:
                    if inner:
                        T = Dog
                else:
                    T = Cat
                obj = T(4)
                return 0
        """)

    def test_nested_if_type_object_union_ignores_unshared_alias_writes(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 30

                def value(self) -> int64:
                    return self.score

            class Fox:
                def __init__(self, score: int64):
                    self.score = score + 100

                def value(self) -> int64:
                    return self.score

            def main() -> int64:
                outer = True
                inner = True
                Other = Dog
                T: variant[type[Dog], type[Cat], type[Fox]]
                if outer:
                    if inner:
                        T = Dog
                    else:
                        T = Cat
                else:
                    T = Fox
                obj = T(3)
                other = Other(5)
                return obj.value() + other.value()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nested_if_type_object_union_extra_alias"), 8)

    def test_nested_if_same_class_writes_can_feed_outer_union(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 40

                def value(self) -> int64:
                    return self.score

            def main() -> int64:
                outer = False
                inner = True
                T: variant[type[Dog], type[Cat]]
                if outer:
                    if inner:
                        T = Dog
                    else:
                        T = Dog
                else:
                    T = Cat
                obj = T(2)
                return obj.value()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "nested_if_same_class_type_object_union"), 42)

    def test_match_class_type_objects_require_explicit_variant_type_object_union(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 50

                def value(self) -> int64:
                    return self.score

            def main() -> int64:
                tag = 1
                match tag:
                    case 0:
                        T: variant[type[Dog], type[Cat]] = Dog
                    case _:
                        T = Cat
                obj = T(8)
                return obj.value()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_object_union_construct"), 58)

    def test_type_alias_type_object_variant_match_assignment(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 70

                def value(self) -> int64:
                    return self.score

            TypeChoice = variant[type[Dog], type[Cat]]
            LocalChoice = TypeChoice

            def main() -> int64:
                tag = 1
                match tag:
                    case 0:
                        T: LocalChoice = Dog
                    case _:
                        T = Cat
                obj = T(8)
                return obj.value()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "alias_type_object_union_match"), 78)

    def test_match_type_object_union_requires_wildcard_coverage(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score

            def main() -> int64:
                tag = 1
                match tag:
                    case 0:
                        T = Dog
                    case 1:
                        T = Cat
                obj = T(8)
                return 0
        """)

    def test_match_type_object_union_allows_guarded_cases_with_wildcard(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

                def value(self) -> int64:
                    return self.score

            class Cat:
                def __init__(self, score: int64):
                    self.score = score + 60

                def value(self) -> int64:
                    return self.score

            def main() -> int64:
                tag = 1
                match tag:
                    case 0 if tag == 0:
                        T: variant[type[Dog], type[Cat]] = Dog
                    case _:
                        T = Cat
                obj = T(8)
                return obj.value()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "match_type_object_union_guarded"), 68)

    def test_class_type_object_value_rejects_different_class(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign Cat to Dog"):
            compile_source("""
            class Dog:
                def __init__(self):
                    pass

            class Cat:
                def __init__(self):
                    pass

            def main() -> int64:
                t: type[Dog] = Cat
                return 0
        """)

    def test_variant_type_object_rejects_non_member_class(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot construct variant\\[.*Dog.*Cat.*\\] from type\\[.*Rock.*\\]"):
            compile_source("""
            class Dog:
                def __init__(self):
                    pass

            class Cat:
                def __init__(self):
                    pass

            class Rock:
                def __init__(self):
                    pass

            def main() -> int64:
                t: variant[type[Dog], type[Cat]] = Rock
                return 0
        """)

    def test_variant_type_object_dynamic_constructor_requires_all_members_to_match(self):
        with self.assertRaisesRegex(ModuleLoadError, "No overload of Cat.__init__ matches call"):
            compile_source("""
            class Dog:
                def __init__(self, score: int64):
                    self.score = score

            class Cat:
                def __init__(self):
                    pass

            def main() -> int64:
                t: variant[type[Dog], type[Cat]] = Dog
                value = t(5)
                return 0
        """)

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

    def test_unknown_field_access_reports_object_type(self):
        with self.assertRaisesRegex(ModuleLoadError, "Box has no field missing"):
            compile_source("""
                class Box:
                    def __init__(self):
                        self.value = 1

                def main() -> int64:
                    box = Box()
                    return box.missing
            """)

    def test_primitive_unknown_field_access_reports_object_type(self):
        with self.assertRaisesRegex(ModuleLoadError, "float64 has no field missing"):
            compile_source("""
                def main() -> int64:
                    value = 1.5
                    return value.missing
            """)

    def test_non_callable_value_call_reports_type(self):
        with self.assertRaisesRegex(ModuleLoadError, "int64 is not callable"):
            compile_source("""
                def main() -> int64:
                    value = 1
                    return value()
            """)

    def test_primitive_unknown_method_call_reports_object_type(self):
        with self.assertRaisesRegex(ModuleLoadError, "int64 has no method missing"):
            compile_source("""
                def main() -> int64:
                    value = 1
                    return value.missing()
            """)

    def test_static_hasattr_sees_class_body_declared_fields(self):
        module, ir = compile_source("""
            class Base:
                base_value: int64 = 1

            class Child(Base):
                child_value: int64 = 2

            def main() -> int64:
                value = Child()
                total = 0
                if hasattr(value, "base_value"):
                    total = total + 1
                if hasattr(value, "child_value"):
                    total = total + 2
                if hasattr(value, "missing"):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hasattr_class_body_fields"), 3)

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

    def test_hasattr_uses_protocol_vref_interface_surface(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    self.child_value = 7

                def speak(self) -> int64:
                    return 1

            def main() -> int64:
                dog = Dog()
                s: vref[Speaker] = vref[Speaker](dog)
                v: vref[Speaker] = vref[Speaker](dog)
                total = 0
                if hasattr(s, "speak"):
                    total = total + 1
                if hasattr(v, "speak"):
                    total = total + 2
                if hasattr(s, "child_value"):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hasattr_protocol_vref_surface"), 3)

    def test_hasattr_uses_constrained_protocol_vref_interface_surface(self):
        module, ir = compile_source("""
            class Readable:
                type Item

                @interface
                def get(self) -> Item: ...

            class Box:
                type Item = int64

                def __init__(self):
                    self.value = 7

                def get(self) -> int64:
                    return self.value

            def main() -> int64:
                box = Box()
                view: vref[Readable[Item = int64]] = vref[Readable[Item = int64]](box)
                total = 0
                if hasattr(view, "get"):
                    total = total + 1
                if hasattr(view, "value"):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hasattr_constrained_protocol_surface"), 1)

    def test_static_hasattr_sees_str_builtin_methods(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "hello"
                total = 0
                if hasattr(value, "__str__"):
                    total = total + 1
                if hasattr(value, "byte_at"):
                    total = total + 10
                if hasattr(value, "byte_slice"):
                    total = total + 100
                if hasattr(value, "codepoint_at"):
                    total = total + 1000
                if hasattr(value, "codepoint_len"):
                    total = total + 10000
                if hasattr(value, "append"):
                    total = total + 100000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hasattr_str_methods"), 11111)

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

    def test_type_expr_accepts_class_alias_type_object(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self):
                    pass

            DogAlias = Dog

            def main() -> int64:
                dog = DogAlias()
                if type(dog) == type(DogAlias):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_alias_type_object"), 1)

    def test_type_expr_accepts_local_class_alias_type_object(self):
        module, ir = compile_source("""
            class Dog:
                def __init__(self):
                    pass

            def main() -> int64:
                DogAlias = Dog
                dog = DogAlias()
                if type(dog) == type(DogAlias):
                    return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "local_class_alias_type_object"), 1)

    def test_type_expr_uses_vref_runtime_object_type(self):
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
        self.assertEqual(jit_execute(linked, "type_vref_annotation"), 1011)

    def test_class_interface_vref_reflection_uses_runtime_object_type(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            class Cat:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 2

            def main() -> int64:
                dog = Dog()
                cat = Cat()
                speaker = vref[Speaker](dog)
                total = 0
                if isinstance(speaker, Dog):
                    total = total + 1
                if isinstance(speaker, Cat):
                    total = total + 10
                if type(speaker) == type(dog):
                    total = total + 100
                if type(speaker) == type(cat):
                    total = total + 1000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_vref_runtime_reflection"), 101)

    def test_isinstance_accepts_class_interface_target_for_static_and_vref_values(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            class Rock:
                def __init__(self):
                    pass

            def main() -> int64:
                dog = Dog()
                rock = Rock()
                speaker = vref[Speaker](dog)
                total = 0
                if isinstance(dog, Speaker):
                    total = total + 1
                if isinstance(rock, Speaker):
                    total = total + 10
                if isinstance(speaker, Speaker):
                    total = total + 100
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_target_isinstance"), 101)

    def test_isinstance_class_interface_target_uses_inherited_requirements(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class LoudSpeaker(Speaker):
                @interface
                def volume(self) -> int64: ...

            class Dog:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

                def volume(self) -> int64:
                    return 2

            class Quiet:
                def __init__(self):
                    pass

                def volume(self) -> int64:
                    return 3

            def main() -> int64:
                dog = Dog()
                quiet = Quiet()
                total = 0
                if isinstance(dog, LoudSpeaker):
                    total = total + 1
                if isinstance(quiet, LoudSpeaker):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_inherited_target_isinstance"), 1)

    def test_variant_isinstance_accepts_class_interface_target(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            class Rock:
                def __init__(self):
                    pass

            def main() -> int64:
                value: variant[Dog, Rock] = Dog()
                total = 0
                if isinstance(value, Speaker):
                    total = total + 1
                value = Rock()
                if isinstance(value, Speaker):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_protocol_target_isinstance"), 1)

    def test_isinstance_accepts_class_interface_target_for_static_vref_and_variant_values(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            class Rock:
                def __init__(self):
                    pass

            def main() -> int64:
                dog = Dog()
                rock = Rock()
                dog_ref: vref[Speaker] = vref[Speaker](dog)
                rock_ref: vref[Speaker] = vref[Speaker](rock)
                value: variant[Dog, Rock] = Dog()
                total = 0
                if isinstance(dog, Speaker):
                    total = total + 1
                if isinstance(rock, Speaker):
                    total = total + 10
                if isinstance(dog_ref, Speaker):
                    total = total + 100
                if isinstance(rock_ref, Speaker):
                    total = total + 1000
                if isinstance(value, Speaker):
                    total = total + 10000
                value = Rock()
                if isinstance(value, Speaker):
                    total = total + 100000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_interface_target_isinstance"), 10101)

    def test_isinstance_filters_constrained_class_interface_associated_type_targets(self):
        module, ir = compile_source("""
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

            def check_str(x: Readable[Item = str]) -> int64:
                if isinstance(x, Readable[Item = int64]):
                    return 1
                return 2

            def check_int(x: Readable[Item = int64]) -> int64:
                if isinstance(x, Readable[Item = int64]):
                    return 10
                return 20

            def check_dyn(x: vref[Readable[Item = int64]]) -> int64:
                if isinstance(x, Readable[Item = int64]):
                    return 100
                return 200

            def variant_str() -> int64:
                value: variant[IntBox, StrBox] = StrBox()
                if isinstance(value, Readable[Item = int64]):
                    return 1000
                return 2000

            def variant_int() -> int64:
                value: variant[IntBox, StrBox] = IntBox()
                if isinstance(value, Readable[Item = int64]):
                    return 10000
                return 20000

            def main() -> int64:
                int_box = IntBox()
                str_box = StrBox()
                a = check_str(str_box)
                b = check_int(int_box)
                c = check_dyn(vref[Readable[Item = int64]](int_box))
                d = variant_str()
                e = variant_int()
                return a + b + c + d + e
        """)

        self.assertIn("__cy_vtable_IntBox_as_Readable__Item_int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_interface_associated_isinstance"), 12112)

    def test_constrained_class_interface_isinstance_preserves_variant_branch_flow_state(self):
        module, ir = compile_source("""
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

            def main() -> int64:
                value: variant[IntBox, StrBox] = StrBox()
                total = 0
                if isinstance(value, Readable[Item = int64]):
                    total = total + 1000
                total = total + 2
                value = IntBox()
                if isinstance(value, Readable[Item = int64]):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_interface_associated_flow"), 12)

    def test_constrained_class_interface_isinstance_narrows_variant_member(self):
        module, ir = compile_source("""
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

            def main() -> int64:
                value: variant[IntBox, StrBox] = IntBox()
                if isinstance(value, Readable[Item = int64]):
                    return value.get()
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_interface_associated_narrow"), 7)

    def test_hard_protocol_associated_isinstance_narrows_variant_member(self):
        module, ir = compile_source("""
            class Readable(Protocol):
                type Item

                @interface
                def get(self) -> Item: ...

            class IntBox(Readable):
                type Item = int64

                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            class StrBox(Readable):
                type Item = str

                def __init__(self):
                    pass

                def get(self) -> str:
                    return "ok"

            def main() -> int64:
                value: variant[IntBox, StrBox] = IntBox()
                if isinstance(value, Readable[Item = int64]):
                    return value.get()
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_associated_narrow"), 7)

    def test_type_expr_accepts_class_interface_type_object(self):
        module, ir = compile_source("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 1

            def main() -> int64:
                total = 0
                if type(Speaker) == type(Speaker):
                    total = total + 1
                if type(Speaker) != type(Dog):
                    total = total + 10
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_type_object"), 11)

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

    def test_variant_hasattr_checks_active_str_builtin_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    self.value = 1

                def read(self) -> int64:
                    return self.value

            def main() -> int64:
                value: variant[str, Box] = "hello"
                total = 0
                if hasattr(value, "byte_at"):
                    total = total + 1
                if hasattr(value, "read"):
                    total = total + 10
                value = Box()
                if hasattr(value, "byte_at"):
                    total = total + 100
                if hasattr(value, "read"):
                    total = total + 1000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_hasattr_str_method"), 1001)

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

    def test_variant_cref_reflection_uses_member_annotation_type(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.base_value = 1

                def ping(self) -> int64:
                    return self.base_value

            class Child(Base):
                def __init__(self):
                    self.child_value = 2

            class Other:
                def __init__(self):
                    pass

            def main() -> int64:
                child = Child()
                value: variant[cref[Child], cref[Other]] = child
                total = 0
                if isinstance(value, Base):
                    total = total + 1
                if isinstance(value, Child):
                    total = total + 10
                if isinstance(value, Other):
                    total = total + 100
                if type(value) == type(child):
                    total = total + 1000
                if hasattr(value, "ping"):
                    total = total + 10000
                if hasattr(value, "missing"):
                    total = total + 100000
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_cref_reflection"), 11011)
