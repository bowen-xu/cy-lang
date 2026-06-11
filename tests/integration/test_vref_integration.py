import unittest

from cyc.hir.modules import ModuleLoadError
from cyc.hir.nodes import HirCall, HirReturn, HirVrefType
from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source, function, ir_block


class VrefIntegrationTests(unittest.TestCase):
    def setUp(self):
        reset_jit_state()

    def tearDown(self):
        reset_jit_state()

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

    def test_vref_unsafe_cast_to_base_ref_accepts_runtime_subclass(self):
        module, ir = compile_source("""
            class Animal:
                def __init__(self, base: int64 = 5):
                    self.base = base

                def value(self) -> int64:
                    return self.base

            class Dog(Animal):
                def __init__(self):
                    self.base = 17
                    self.extra = 23

                def value(self) -> int64:
                    return self.base + self.extra

            def main() -> int64:
                d = Dog()
                v: vref[Animal] = vref[Animal](d)
                restored: ref[Animal] = ref[Animal].unsafe_cast(v)
                return restored.value()
        """)

        self.assertIn('vref_cast_type_match_any', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_cast_subclass_to_base_ref"), 17)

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
                except ValueError:
                    return 7
                return 0
        """)

        self.assertIn('__cy_vref_wrap_Child_as_Base_', ir)
        self.assertIn('{i64, {i64, {i8*, i64}, i8*}}* %"__cy_exc_state"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_exception_except"), 7)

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
                except RuntimeError:
                    return 11
                except ValueError:
                    return 22
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_exception_skip"), 11)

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
                except ValueError:
                    return destroyed
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup_1")
        self.assertIn('call void @"Animal____del__"', cleanup_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_temp_cross_exception_cleanup"), 1)

    def test_vref_temporary_is_cleaned_when_dynamic_method_raises(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Animal:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

                def fail(self) -> int64:
                    raise ValueError
                    return 0

            def main() -> int64:
                try:
                    vref[Animal](Animal()).fail()
                    return 100
                except ValueError:
                    return destroyed
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup")
        self.assertIn('call void @"Animal____del__"', cleanup_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_temp_method_exception_cleanup"), 1)

    def test_vref_protocol_dispatches_to_structural_implementation(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

            class Dog:
                def __init__(self):
                    self.value = 41

                def speak(self) -> int64:
                    return self.value + 1

            def dyn(x: vref[Speaker]) -> int64:
                return x.speak()

            def main() -> int64:
                d = Dog()
                s: vref[Speaker] = vref[Speaker](d)
                return dyn(s)
        """)

        self.assertIsNotNone(function(module, "dyn"))
        self.assertIn('__cy_vtable_Dog_as_Speaker', ir)
        self.assertIn('__cy_vref_wrap_Dog_as_Speaker_', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_protocol_dispatch"), 42)

    def test_vref_protocol_requires_structural_implementation(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                protocol Speaker:
                    def speak(self) -> int64

                class Cat:
                    def __init__(self):
                        pass

                def main() -> int64:
                    c = Cat()
                    s: vref[Speaker] = vref[Speaker](c)
                    return 0
            """)

    def test_protocol_default_method_satisfies_structural_requirement(self):
        module, ir = compile_source("""
            protocol Scored:
                def score(self) -> int64:
                    return 7

            class Entry:
                def __init__(self):
                    pass

            def main() -> int64:
                e = Entry()
                s: Scored = e
                return s.score()
        """)

        self.assertIn('define i64 @"cy_protocol_default_Scored_score"', ir)
        self.assertIn('__cy_vtable_Entry_as_Scored', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_default_method"), 7)

    def test_protocol_default_method_uses_class_override_when_present(self):
        module, ir = compile_source("""
            protocol Scored:
                def score(self) -> int64:
                    return 7

            class Entry:
                def __init__(self):
                    pass

                def score(self) -> int64:
                    return 11

            def main() -> int64:
                e = Entry()
                s: Scored = e
                return s.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_default_override"), 11)

    def test_protocol_default_method_can_call_other_protocol_requirement(self):
        module, ir = compile_source("""
            protocol Scored:
                def base(self) -> int64

                def score(self) -> int64:
                    return self.base() + 5

            class Entry:
                def __init__(self):
                    pass

                def base(self) -> int64:
                    return 8

            def main() -> int64:
                e = Entry()
                s: Scored = e
                return s.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_default_calls_requirement"), 13)

    def test_protocol_can_extend_parent_protocol_requirements(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

            protocol LoudSpeaker(Speaker):
                def volume(self) -> int64

            class Dog:
                def __init__(self):
                    self.value = 40

                def speak(self) -> int64:
                    return self.value + 1

                def volume(self) -> int64:
                    return 2

            def dyn(x: LoudSpeaker) -> int64:
                return x.speak() + x.volume()

            def main() -> int64:
                d = Dog()
                return dyn(d)
        """)

        self.assertIn('__cy_vtable_Dog_as_LoudSpeaker', ir)
        self.assertIn('__cy_vref_wrap_Dog_as_LoudSpeaker_LoudSpeaker__speak', ir)
        self.assertIn('__cy_vref_wrap_Dog_as_LoudSpeaker_LoudSpeaker__volume', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_inherits_parent_requirements"), 43)

    def test_protocol_can_extend_multiple_parent_protocols(self):
        module, ir = compile_source("""
            protocol Named:
                def name_len(self) -> int64

            protocol Scored:
                def score(self) -> int64

            protocol Ranked(Named, Scored):
                def rank(self) -> int64

            class Entry:
                def __init__(self):
                    self.base = 10

                def name_len(self) -> int64:
                    return 3

                def score(self) -> int64:
                    return self.base + 4

                def rank(self) -> int64:
                    return 5

            def total(x: Ranked) -> int64:
                return x.name_len() + x.score() + x.rank()

            def main() -> int64:
                e = Entry()
                return total(e)
        """)

        self.assertIn('__cy_vtable_Entry_as_Ranked', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_multiple_parents"), 22)

    def test_protocol_inherits_default_method_from_parent_protocol(self):
        module, ir = compile_source("""
            protocol Named:
                def name_len(self) -> int64

            protocol Scored:
                def score(self) -> int64:
                    return 9

            protocol Ranked(Named, Scored):
                def rank(self) -> int64

            class Entry:
                def __init__(self):
                    pass

                def name_len(self) -> int64:
                    return 3

                def rank(self) -> int64:
                    return 4

            def main() -> int64:
                e = Entry()
                r: Ranked = e
                return r.name_len() + r.score() + r.rank()
        """)

        self.assertIn('__cy_vtable_Entry_as_Ranked', ir)
        self.assertIn('__cy_vtable_Entry_as_Scored', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_inherited_default"), 16)

    def test_protocol_child_default_overrides_parent_default_method(self):
        module, ir = compile_source("""
            protocol Scored:
                def score(self) -> int64:
                    return 9

            protocol Ranked(Scored):
                def score(self) -> int64:
                    return 40

                def rank(self) -> int64

            class Entry:
                def __init__(self):
                    pass

                def rank(self) -> int64:
                    return 2

            def main() -> int64:
                e = Entry()
                r: Ranked = e
                return r.score() + r.rank()
        """)

        self.assertIn('cy_protocol_default_Ranked_score', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_child_default_override"), 42)

    def test_protocol_associated_type_requirement_is_satisfied_by_class_binding(self):
        module, ir = compile_source("""
            protocol Container:
                type Item

                def value(self) -> int64

            class Box:
                type Item = int64

                def __init__(self):
                    pass

                def value(self) -> int64:
                    return 42

            def dyn(x: Container) -> int64:
                return x.value()

            def main() -> int64:
                box = Box()
                return dyn(box)
        """)

        self.assertIsNotNone(function(module, "dyn"))
        self.assertIn('__cy_vtable_Box_as_Container', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_associated_type_requirement"), 42)

    def test_protocol_associated_type_requirement_rejects_missing_class_binding(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                protocol Container:
                    type Item

                    def value(self) -> int64

                class Box:
                    def __init__(self):
                        pass

                    def value(self) -> int64:
                        return 42

                def dyn(x: Container) -> int64:
                    return x.value()

                def main() -> int64:
                    box = Box()
                    return dyn(box)
            """)

    def test_vref_unknown_method_call_reports_protocol_type(self):
        with self.assertRaisesRegex(ModuleLoadError, "vref\\[Runner\\] has no method missing"):
            compile_source("""
                protocol Runner:
                    def run(self) -> int64

                class Job:
                    def __init__(self):
                        pass

                    def run(self) -> int64:
                        return 1

                def main() -> int64:
                    job = Job()
                    runner: vref[Runner] = job
                    return runner.missing()
            """)

    def test_protocol_inherits_associated_type_requirement(self):
        module, ir = compile_source("""
            protocol Container:
                type Item

            protocol ScoredContainer(Container):
                def score(self) -> int64

            class Box:
                type Item = int64

                def __init__(self):
                    pass

                def score(self) -> int64:
                    return 7

            def dyn(x: ScoredContainer) -> int64:
                return x.score()

            def main() -> int64:
                box = Box()
                return dyn(box)
        """)

        self.assertIn('__cy_vtable_Box_as_ScoredContainer', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_inherited_associated_type"), 7)

    def test_protocol_associated_type_signature_rejects_runtime_vref(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                protocol Readable:
                    type Item

                    def get(self) -> Self.Item

                class Box:
                    type Item = int64

                    def __init__(self):
                        pass

                    def get(self) -> int64:
                        return 7

                def dyn(x: Readable) -> int64:
                    return 0

                def main() -> int64:
                    box = Box()
                    return dyn(box)
            """)

    def test_protocol_associated_type_default_allows_runtime_vref(self):
        module, ir = compile_source("""
            protocol Readable:
                type Item = int64

                def get(self) -> Self.Item

            class Box:
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            def dyn(x: Readable) -> int64:
                return x.get()

            def main() -> int64:
                box = Box()
                return dyn(box)
        """)

        self.assertIn('__cy_vtable_Box_as_Readable', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_associated_type_default_vref"), 7)

    def test_protocol_associated_type_default_runtime_vref_rejects_overridden_binding(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                protocol Readable:
                    type Item = int64

                    def get(self) -> Self.Item

                class Box:
                    type Item = str

                    def __init__(self):
                        pass

                    def get(self) -> str:
                        return "ok"

                def dyn(x: Readable) -> int64:
                    return 0

                def main() -> int64:
                    box = Box()
                    return dyn(box)
            """)

    def test_protocol_associated_type_constraint_allows_runtime_vref_without_default(self):
        module, ir = compile_source("""
            protocol Readable:
                type Item

                def get(self) -> Self.Item

            class Box:
                type Item = int64

                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            def dyn(x: Readable[Item = int64]) -> int64:
                return x.get()

            def main() -> int64:
                box = Box()
                return dyn(box)
        """)

        self.assertIsNotNone(function(module, "dyn"))
        self.assertIn('__cy_vtable_Box_as_Readable__Item_int64', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_associated_type_constrained_vref"), 7)

    def test_protocol_associated_type_constraint_rejects_mismatched_class_binding(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                protocol Readable:
                    type Item

                    def get(self) -> Self.Item

                class Box:
                    type Item = str

                    def __init__(self):
                        pass

                    def get(self) -> str:
                        return "ok"

                def dyn(x: Readable[Item = int64]) -> int64:
                    return 0

                def main() -> int64:
                    box = Box()
                    return dyn(box)
            """)

    def test_protocol_associated_type_constraint_rejects_unknown_binding_name(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                protocol Readable:
                    type Item

                    def get(self) -> Self.Item

                def dyn(x: Readable[Other = int64]) -> int64:
                    return 0

                def main() -> int64:
                    return 0
            """)

    def test_protocol_associated_type_constraint_filters_runtime_isinstance(self):
        module, ir = compile_source("""
            protocol Readable:
                type Item

                def get(self) -> Self.Item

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

            def check(x: Readable[Item = str]) -> int64:
                if isinstance(x, Readable[Item = int64]):
                    return 1
                return 2

            def main() -> int64:
                box = StrBox()
                return check(box)
        """)

        self.assertIn('__cy_vtable_StrBox_as_Readable__Item_str', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_associated_type_constrained_isinstance"), 2)

    def test_protocol_inherited_requirement_is_checked_for_explicit_impl(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                protocol Speaker:
                    def speak(self) -> int64

                protocol LoudSpeaker(Speaker):
                    def volume(self) -> int64

                class Cat(LoudSpeaker):
                    def __init__(self):
                        pass

                    def volume(self) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)

    def test_protocol_base_must_be_protocol(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Animal:
                    def __init__(self):
                        pass

                protocol Speaker(Animal):
                    def speak(self) -> int64

                def main() -> int64:
                    return 0
            """)

    def test_protocol_inheritance_cycle_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                protocol A(B):
                    def a(self) -> int64

                protocol B(A):
                    def b(self) -> int64

                class C:
                    def __init__(self):
                        pass

                    def a(self) -> int64:
                        return 1

                    def b(self) -> int64:
                        return 2

                def main() -> int64:
                    c = C()
                    x: A = c
                    return x.a()
            """)

    def test_protocol_annotation_auto_boxes_class_value_to_vref(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

            class Dog:
                def __init__(self):
                    self.value = 41

                def speak(self) -> int64:
                    return self.value + 1

            def main() -> int64:
                d = Dog()
                s: Speaker = d
                return s.speak()
        """)

        self.assertIn('__cy_vtable_Dog_as_Speaker', ir)
        self.assertIn('__cy_vref_wrap_Dog_as_Speaker_', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_annotation_local"), 42)

    def test_protocol_parameter_auto_boxes_class_value_to_vref(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

            class Dog:
                def __init__(self):
                    self.value = 41

                def speak(self) -> int64:
                    return self.value + 1

            def call(x: Speaker) -> int64:
                return x.speak()

            def main() -> int64:
                d = Dog()
                return call(d)
        """)

        self.assertIn('define i64 @"call"({i8*, {i8**, i64, i64}*}', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_annotation_param"), 42)

    def test_protocol_variable_can_rebind_to_another_structural_class(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

            class Dog:
                def __init__(self):
                    self.value = 41

                def speak(self) -> int64:
                    return self.value + 1

            class Cat:
                def __init__(self):
                    self.value = 10

                def speak(self) -> int64:
                    return self.value + 2

            def main() -> int64:
                d = Dog()
                c = Cat()
                s: Speaker = d
                s = c
                return s.speak()
        """)

        self.assertIn('__cy_vtable_Cat_as_Speaker', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_annotation_rebind"), 12)

    def test_protocol_annotation_rejects_non_structural_class(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                protocol Speaker:
                    def speak(self) -> int64

                class Cat:
                    def __init__(self):
                        pass

                def main() -> int64:
                    c = Cat()
                    s: Speaker = c
                    return 0
            """)

    def test_class_can_explicitly_implement_protocol(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

            class Dog(Speaker):
                def __init__(self):
                    self.value = 41

                def speak(self) -> int64:
                    return self.value + 1

            def main() -> int64:
                d = Dog()
                s: Speaker = d
                return s.speak()
        """)

        self.assertIn('__cy_vtable_Dog_as_Speaker', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "explicit_protocol_impl"), 42)

    def test_explicit_protocol_implementation_is_checked(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                protocol Speaker:
                    def speak(self) -> int64

                class Cat(Speaker):
                    def __init__(self):
                        pass

                def main() -> int64:
                    return 0
            """)

    def test_class_can_inherit_base_and_explicitly_implement_protocol(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

            class Animal:
                def __init__(self):
                    self.base = 10

                def value(self) -> int64:
                    return self.base

            class Dog(Animal, Speaker):
                def __init__(self):
                    self.base = 20
                    self.extra = 22

                def speak(self) -> int64:
                    return self.value() + self.extra

            def main() -> int64:
                d = Dog()
                s: Speaker = d
                a: ref[Animal] = ref[Animal].unsafe_cast(vref[Animal](d))
                return s.speak() + a.value()
        """)

        self.assertIn('__cy_vtable_Dog_as_Speaker', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "explicit_protocol_with_base"), 62)

    def test_class_can_inherit_multiple_bases_and_explicitly_implement_protocol(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

            class Animal:
                def __init__(self):
                    self.base = 10

            class Tagged:
                def __init__(self):
                    self.tag = 20

            class Dog(Animal, Tagged, Speaker):
                def __init__(self):
                    self.base = 1
                    self.tag = 2
                    self.voice = 39

                def speak(self) -> int64:
                    return self.base + self.tag + self.voice

            def main() -> int64:
                d = Dog()
                s: Speaker = d
                return s.speak()
        """)

        self.assertIn('__cy_vtable_Dog_as_Speaker', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "explicit_protocol_with_multiple_bases"), 42)

    def test_class_supports_multiple_nominal_bases(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.a = 1

                def va(self) -> int64:
                    return self.a

            class B:
                def __init__(self):
                    self.b = 10

                def vb(self) -> int64:
                    return self.b

            class C(A, B):
                def __init__(self):
                    self.a = 2
                    self.b = 20
                    self.c = 100

            def main() -> int64:
                x = C()
                return x.va() + x.vb() + x.c
        """)

        self.assertIn('call i64 @"A__va"', ir)
        self.assertIn('call i64 @"B__vb"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "multiple_nominal_bases"), 122)

    def test_vref_to_second_nominal_base_adjusts_receiver(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.a = 1

            class B:
                def __init__(self):
                    self.b = 10

                def vb(self) -> int64:
                    return self.b

            class C(A, B):
                def __init__(self):
                    self.a = 2
                    self.b = 20

            def dyn(x: vref[B]) -> int64:
                return x.vb()

            def main() -> int64:
                c = C()
                return dyn(vref[B](c))
        """)

        self.assertIn('__cy_vref_wrap_C_as_B_', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_second_nominal_base"), 20)

    def test_vref_unsafe_cast_to_second_nominal_base_ref_adjusts_pointer(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.a = 1

            class B:
                def __init__(self):
                    self.b = 10

                def vb(self) -> int64:
                    return self.b

            class C(A, B):
                def __init__(self):
                    self.a = 2
                    self.b = 20

            def main() -> int64:
                c = C()
                v: vref[B] = vref[B](c)
                b: ref[B] = ref[B].unsafe_cast(v)
                return b().vb()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_cast_second_nominal_base"), 20)

    def test_ref_to_second_nominal_base_adjusts_pointer(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.a = 1

            class B:
                def __init__(self):
                    self.b = 10

                def vb(self) -> int64:
                    return self.b

            class C(A, B):
                def __init__(self):
                    self.a = 2
                    self.b = 20

            def main() -> int64:
                c = C()
                b: ref[B] = ref(c)
                return b().vb()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ref_second_nominal_base"), 20)

    def test_cref_to_second_nominal_base_adjusts_pointer(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.a = 1

            class B:
                def __init__(self):
                    self.b = 10

                @const
                def vb(self) -> int64:
                    return self.b

            class C(A, B):
                def __init__(self):
                    self.a = 2
                    self.b = 20

            def read(value: cref[B]) -> int64:
                return value.vb()

            def main() -> int64:
                c = C()
                direct: cref[B] = c
                return read(c) + direct.vb()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cref_second_nominal_base"), 40)

    def test_variant_ref_to_second_nominal_base_adjusts_pointer(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.a = 1

            class B:
                def __init__(self):
                    self.b = 10

                def vb(self) -> int64:
                    return self.b

            class C(A, B):
                def __init__(self):
                    self.a = 2
                    self.b = 20

            def main() -> int64:
                c = C()
                value: variant[ref[B], None] = ref(c)
                explicit: variant[ref[B], None] = variant[ref[B], None](ref(c))
                total = 0
                match value:
                    case ref[B] as b:
                        total = total + b().vb()
                    case _:
                        total = total + 0
                match explicit:
                    case ref[B] as b:
                        total = total + b().vb()
                    case _:
                        total = total + 0
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "variant_ref_second_nominal_base"), 40)

    def test_class_rejects_duplicate_fields_from_multiple_bases(self):
        with self.assertRaisesRegex(ModuleLoadError, "inherits field value from both A and B"):
            compile_source("""
                class A:
                    def __init__(self):
                        self.value = 1

                class B:
                    def __init__(self):
                        self.value = 2

                class C(A, B):
                    def __init__(self):
                        pass

                def main() -> int64:
                    return 0
            """)

    def test_class_rejects_repeated_direct_nominal_base(self):
        with self.assertRaisesRegex(ModuleLoadError, "inherit base class A more than once"):
            compile_source("""
                class A:
                    def __init__(self):
                        self.value = 1

                class C(A, A):
                    def __init__(self):
                        self.value = 2

                def main() -> int64:
                    return 0
            """)

    def test_class_rejects_shared_ancestor_from_multiple_bases(self):
        with self.assertRaisesRegex(ModuleLoadError, "shared ancestor Base"):
            compile_source("""
                class Base:
                    def __init__(self):
                        self.base = 1

                class Left(Base):
                    def __init__(self):
                        self.base = 2
                        self.left = 10

                class Right(Base):
                    def __init__(self):
                        self.base = 3
                        self.right = 20

                class C(Left, Right):
                    def __init__(self):
                        self.base = 4
                        self.left = 11
                        self.right = 22

                def main() -> int64:
                    return 0
            """)

    def test_class_rejects_direct_and_indirect_repeated_base(self):
        with self.assertRaisesRegex(ModuleLoadError, "inherit base class Base directly and through Left"):
            compile_source("""
                class Base:
                    def __init__(self):
                        self.base = 1

                class Left(Base):
                    def __init__(self):
                        self.base = 2
                        self.left = 10

                class C(Base, Left):
                    def __init__(self):
                        self.base = 3
                        self.left = 11

                def main() -> int64:
                    return 0
            """)

    def test_protocol_return_rejects_automatic_local_class_vref_escape(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                protocol Speaker:
                    def speak(self) -> int64

                class Dog:
                    def __init__(self):
                        pass

                    def speak(self) -> int64:
                        return 1

                def make() -> Speaker:
                    d = Dog()
                    return d

                def main() -> int64:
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
