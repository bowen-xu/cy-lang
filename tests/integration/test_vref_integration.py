import unittest
import re

from cyc.hir.modules import ModuleLoadError
from cyc.hir.nodes import HirCall, HirClass, HirFunction, HirReturn, HirVrefType
from cyc.compiler import CompileError
from cyc.hir.class_layout import class_base_field_offset, is_interface_only_class
from cyc.support import execute_linked_ir, jit_execute, link_support_into_module, reset_jit_state
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source, function, ir_block, ir_function


def execute_linked_main_returncode(ir: str) -> int:
    return run_linked_main_result_isolated(ir, module_name="vref_integration").returncode


def class_decl(module, name: str) -> HirClass:
    for decl in module.declarations:
        if isinstance(decl, HirClass) and decl.name == name:
            return decl
    raise AssertionError(f"missing class {name}")


def llvm_symbol_pattern(name: str) -> str:
    return rf'@"?{re.escape(name)}"?'


def llvm_function_ir(ir: str, name: str, return_type: str = "i64") -> str:
    match = re.search(rf'define\s+{re.escape(return_type)}\s+{llvm_symbol_pattern(name)}\b', ir)
    if not match:
        raise AssertionError(f"missing LLVM function {name!r}")
    return ir[match.start():]


def llvm_define_pattern(name: str, return_type: str = "i64", *, internal: bool = False) -> str:
    linkage = r"internal\s+" if internal else r""
    return rf"define\s+{linkage}{re.escape(return_type)}\s+{llvm_symbol_pattern(name)}\b"


def llvm_call_pattern(name: str, return_type: str = "i64", *, invoke: bool = False) -> str:
    op = r"(?:call|invoke)" if invoke else r"call"
    return rf"{op}\s+{re.escape(return_type)}\s+{llvm_symbol_pattern(name)}\("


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

                @interface
                def speak(self) -> int64:
                    return 1

            class Dog(Animal):
                def __init__(self):
                    pass

                def speak(self) -> int64:
                    return 2

            def dyn(x: vref[Animal]) -> int64:
                return x.speak()

            def dyn_dog(x: vref[Dog]) -> int64:
                return x.speak()

            def main() -> int64:
                d = Dog()
                return dyn(vref[Animal](d)) + dyn_dog(vref[Dog](d))
        """)

        dyn = function(module, "dyn")
        self.assertIsInstance(dyn.params[0].type_annotation, HirVrefType)
        ret = next(stmt for stmt in dyn.body if isinstance(stmt, HirReturn))
        self.assertIsInstance(ret.value, HirCall)
        self.assertEqual(ret.value.resolved_func.source_name, "speak")
        self.assertIn('__cy_vtable_Dog_as_Animal', ir)
        self.assertIn('__cy_vtable_Dog_as_Dog', ir)
        self.assertRegex(ir, llvm_define_pattern("Dog__speak"))
        self.assertRegex(ir, llvm_define_pattern("__cy_vref_clean_wrap_Dog_as_Animal_Animal__speak", internal=True))
        self.assertRegex(ir, llvm_call_pattern("Dog__speak"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_annotation_controls_method_surface"), 4)

    def test_soft_class_ellipsis_method_uses_vref_trap_slot(self):
        module, ir = compile_source("""
            class Drawable:
                @interface
                def draw(self) -> int64: ...

            class Button(Drawable):
                def __init__(self):
                    pass

            def dyn(x: vref[Drawable]) -> int64:
                return x.draw()

            def main() -> int64:
                b = Button()
                return dyn(vref[Drawable](b))
        """)

        dyn = function(module, "dyn")
        ret = next(stmt for stmt in dyn.body if isinstance(stmt, HirReturn))
        self.assertTrue(ret.value.resolved_func.is_ellipsis_body)
        self.assertIn('__cy_vtable_Button_as_Drawable', ir)
        self.assertIn('__cy_clean_unimplemented_Button_as_Drawable_draw', ir)
        self.assertNotEqual(execute_linked_main_returncode(ir), 0)

    def test_soft_interface_signature_mismatch_uses_trap_slot(self):
        module, ir = compile_source("""
            class Formatter:
                @interface
                def format(self, x: int64) -> int64: ...

            class TextFormatter:
                def __init__(self):
                    pass

                def format(self, x: str) -> int64:
                    return len(x)

            def main() -> int64:
                formatter = TextFormatter()
                return vref[Formatter](formatter).format(1)
        """)

        self.assertIn("__cy_clean_unimplemented_TextFormatter_as_Formatter_format", ir)
        self.assertNotEqual(execute_linked_main_returncode(ir), 0)

    def test_direct_interface_ellipsis_method_requires_concrete_implementation(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method Button.draw is signature-only and has no direct implementation",
        ):
            compile_source("""
                class Drawable:
                    @interface
                    def draw(self) -> int64: ...

                class Button(Drawable):
                    def __init__(self):
                        pass

                def main() -> int64:
                    b = Button()
                    return b.draw()
            """)

        module, ir = compile_source("""
            class Drawable:
                @interface
                def draw(self) -> int64: ...

            class Button(Drawable):
                def __init__(self):
                    pass

                def draw(self) -> int64:
                    return 42

            def main() -> int64:
                b = Button()
                return b.draw()
        """)

        self.assertRegex(ir, llvm_define_pattern("Button__draw"))
        self.assertNotRegex(ir, llvm_call_pattern("Drawable__draw"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "direct_interface_ellipsis_override"), 42)

    def test_interface_default_arguments_are_call_site_sugar_not_slot_shape(self):
        module, ir = compile_source("""
            class Counter:
                @interface
                def add(self, x: int64 = 41) -> int64:
                    return x + 1

            class NarrowCounter:
                @interface
                def add(self) -> int64: ...

            class Impl:
                def __init__(self):
                    pass

                def add(self, x: int64 = 41) -> int64:
                    return x + 1

            def interface_default_arguments() -> int64:
                counter = Counter()
                impl = Impl()
                dyn = vref[Counter](counter)
                return dyn.add() + dyn.add(1) + vref[NarrowCounter](impl).add()

            def main() -> int64:
                return interface_default_arguments()
        """)

        self.assertIn("__cy_vtable_Counter_as_Counter", ir)
        self.assertIn("__cy_vtable_Impl_as_NarrowCounter", ir)
        self.assertIn("__cy_vtable_Counter_as_Counter_descriptor", ir)
        self.assertIn("__cy_vtable_Impl_as_NarrowCounter_descriptor", ir)
        self.assertRegex(ir, llvm_symbol_pattern("__cy_vref_witness_lookup_entry_count") + r" = internal constant i64 2")
        self.assertRegex(ir, llvm_symbol_pattern("__cy_vref_witness_descriptor_count") + r" = internal constant i64 2")
        self.assertRegex(ir, llvm_symbol_pattern("__cy_module_case_vref_witness_descriptor_count") + r" = constant i64 2")
        self.assertRegex(
            ir,
            llvm_symbol_pattern("__cy_vref_witness_descriptors")
            + r" = internal constant \[2 x ptr\] \[ptr "
            + llvm_symbol_pattern("__cy_vtable_Counter_as_Counter_descriptor")
            + r", ptr "
            + llvm_symbol_pattern("__cy_vtable_Impl_as_NarrowCounter_descriptor")
            + r"\]",
        )
        self.assertRegex(
            ir,
            llvm_symbol_pattern("__cy_module_case_vref_witness_descriptors")
            + r" = constant \[2 x ptr\] \[ptr "
            + llvm_symbol_pattern("__cy_vtable_Counter_as_Counter_descriptor")
            + r", ptr "
            + llvm_symbol_pattern("__cy_vtable_Impl_as_NarrowCounter_descriptor")
            + r"\]",
        )
        self.assertRegex(
            ir,
            llvm_symbol_pattern("__cy_module_case_interface_abi_manifest")
            + r" = constant \{ i64, i64, i64, ptr, i64, ptr, i64, ptr \} "
            + r"\{ i64 1, i64 \d+, i64 2, ptr "
            + llvm_symbol_pattern("__cy_module_case_vref_witness_descriptors")
            + r", i64 0, ptr null, i64 0, ptr null \}",
        )
        self.assertRegex(
            ir,
            llvm_symbol_pattern("__cy_vtable_Counter_as_Counter_descriptor")
            + r" = internal constant \{ i64, i64, i64, i64, ptr, ptr, ptr \} "
            + r"\{ i64 3, i64 \d+, i64 1, i64 -?\d+,",
        )
        counter_add_ir = ir_function(ir, "Counter__add")
        caller_ir = ir_function(ir, "interface_default_arguments")
        self.assertNotIn("__cy_legacy_exc_state", counter_add_ir)
        self.assertNotIn("call_exc_flag", counter_add_ir)
        self.assertNotIn("__cy_legacy_exc_state", caller_ir)
        self.assertNotIn("call_exc_flag", caller_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_default_arguments"), 86)

    def test_interface_default_argument_implementation_requires_closed_extra_parameters(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Impl does not implement hard interface requirement\\(s\\) run",
        ):
            compile_source("""
                class Runner(Protocol):
                    @interface
                    def run(self) -> int64: ...

                class Impl:
                    def __init__(self):
                        pass

                    def run(self, mode: int64 | str = 0) -> int64:
                        return 42

                def main() -> int64:
                    impl = Impl()
                    return vref[Runner](impl).run()
            """)

        module, ir = compile_source("""
            class Runner:
                @interface
                def run(self) -> int64: ...

            class Impl:
                def __init__(self):
                    pass

                def run(self, mode: int64 | str = 0) -> int64:
                    return 42

            def main() -> int64:
                impl = Impl()
                item: vref[Runner] = vref[Runner](impl)
                return 0
        """)

        self.assertIsNotNone(function(module, "main"))
        self.assertIn("__cy_clean_unimplemented_Impl_as_Runner_run", ir)
        self.assertNotIn("__cy_vref_wrap_Impl_as_Impl_run", ir)

    def test_interface_extra_default_argument_closes_actual_associated_type(self):
        module, ir = compile_source("""
            class Runner:
                @interface
                def run(self) -> int64: ...

            class Impl:
                type Item = int64

                def __init__(self):
                    pass

                def run(self, mode: Item = 41) -> int64:
                    return mode + 1

            def actual_associated_extra_default() -> int64:
                impl = Impl()
                return vref[Runner](impl).run()

            def main() -> int64:
                return actual_associated_extra_default()
        """)

        self.assertIn("__cy_vtable_Impl_as_Runner", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "actual_associated_extra_default"), 42)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign int64 to str"):
            compile_source("""
                class Runner:
                    @interface
                    def run(self) -> int64: ...

                class Impl:
                    type Item = str

                    def __init__(self):
                        pass

                    def run(self, mode: Item = 41) -> int64:
                        return len(mode)

                def main() -> int64:
                    impl = Impl()
                    return vref[Runner](impl).run()
            """)

    def test_direct_class_ellipsis_method_lowers_to_trap(self):
        module, ir = compile_source("""
            class Drawable:
                def draw(self) -> int64: ...

            class Button(Drawable):
                def __init__(self):
                    pass

            def main() -> int64:
                b = Button()
                return b.draw()
        """)

        self.assertIsNotNone(function(module, "main"))
        self.assertRegex(ir, llvm_define_pattern("Drawable__draw"))
        self.assertRegex(ir, llvm_call_pattern("cy_panic_null_ref", "void"))

    def test_bare_ellipsis_does_not_enter_vref_surface(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Drawable:
                    def draw(self) -> int64: ...

                class Button:
                    def __init__(self):
                        pass

                def dyn(x: vref[Drawable]) -> int64:
                    return x.draw()

                def main() -> int64:
                    b = Button()
                    return dyn(vref[Drawable](b))
            """)

    def test_plain_class_method_is_not_runtime_vref_surface_method(self):
        module, ir = compile_source("""
            class Tool:
                @interface
                def ping(self) -> int64:
                    return 42

                def fail(self) -> int64:
                    raise ValueError
                    return 0

            def main() -> int64:
                tool = Tool()
                return vref[Tool](tool).ping()
        """)

        fail_ir = ir_function(ir, "Tool__fail")
        self.assertRegex(fail_ir, llvm_define_pattern("Tool__fail"))
        self.assertNotIn("__cy_legacy_exc_state", fail_ir)
        self.assertNotIn("call_exc_flag", fail_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "plain_method_not_vref_surface"), 42)

    def test_interface_staticmethod_is_not_instance_vtable_slot(self):
        module, ir = compile_source("""
            class Utility:
                @staticmethod
                @interface
                def answer() -> int64:
                    return 42

            class ReverseUtility:
                @interface
                @staticmethod
                def answer() -> int64:
                    return 21

            def main() -> int64:
                return Utility.answer() + ReverseUtility.answer()
        """)

        self.assertIsNotNone(function(module, "main"))
        self.assertNotIn("__cy_vtable_Utility_as_Utility", ir)
        self.assertNotIn("__cy_vtable_ReverseUtility_as_ReverseUtility", ir)
        self.assertRegex(ir, llvm_define_pattern("Utility__answer"))
        self.assertRegex(ir, llvm_define_pattern("ReverseUtility__answer"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 63)

    def test_static_interface_default_arguments_are_call_site_sugar(self):
        module, ir = compile_source("""
            class Tool:
                @staticmethod
                @interface
                def add(x: int64 = 41) -> int64:
                    return x + 1

            def static_interface_default_arguments() -> int64:
                t: type[Tool] = Tool
                return Tool.add() + Tool.add(1) + t.add()

            def main() -> int64:
                return static_interface_default_arguments()
        """)

        self.assertNotIn("__cy_vtable_Tool_as_Tool", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_interface_default_arguments"), 86)

    def test_staticmethod_generic_allowed_but_static_interface_generic_rejected(self):
        module, ir = compile_source("""
            class Tool:
                @staticmethod
                def id[T](x: T) -> T:
                    return x

            def static_generic_method_call() -> int64:
                return Tool.id(42)

            def main() -> int64:
                return static_generic_method_call()
        """)

        self.assertRegex(ir, llvm_define_pattern("Tool__id_int64"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_generic_method_call"), 42)

        with self.assertRaisesRegex(ModuleLoadError, "@interface cannot decorate generic function f"):
            compile_source("""
                class Bad:
                    @staticmethod
                    @interface
                    def f[T](x: T) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)

    def test_static_interface_call_uses_closed_class_param(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class Utility:
                @staticmethod
                @interface
                def use(x: Base) -> int64:
                    return 7

            def static_interface_closed_param() -> int64:
                base = Base()
                return Utility.use(base)

            def main() -> int64:
                return static_interface_closed_param()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_interface_closed_param"), 7)

        with self.assertRaisesRegex(ModuleLoadError, "by-value class interface parameters require exact class storage"):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Utility:
                    @staticmethod
                    @interface
                    def use(x: Base) -> int64:
                        return 7

                def main() -> int64:
                    derived = Derived()
                    return Utility.use(derived)
            """)

    def test_static_interface_return_uses_closed_storage(self):
        with self.assertRaisesRegex(ModuleLoadError, "by-value class interface values require exact class storage"):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Factory:
                    @staticmethod
                    @interface
                    def make() -> Base:
                        return Derived()

                def main() -> int64:
                    Factory.make()
                    return 0
            """)

    def test_static_interface_class_generic_binding_is_closed_abi(self):
        module, ir = compile_source("""
            class Tool[T]:
                @staticmethod
                @interface
                def id(x: T) -> T:
                    return x

            def static_interface_generic_class_binding() -> int64:
                t: type[Tool[int64]] = Tool[int64]
                return Tool[int64].id(20) + t.id(22)

            def main() -> int64:
                return static_interface_generic_class_binding()
        """)

        self.assertRegex(ir, llvm_define_pattern("Tool__int64__id"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_interface_generic_class_binding"), 42)

        with self.assertRaisesRegex(ModuleLoadError, "No overload of Tool.id matches call"):
            compile_source("""
                class Tool[T]:
                    @staticmethod
                    @interface
                    def id(x: T) -> T:
                        return x

                def main() -> int64:
                    return Tool.id(41)
            """)

        with self.assertRaisesRegex(ModuleLoadError, "by-value class interface parameters require exact class storage"):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Tool[T]:
                    @staticmethod
                    @interface
                    def use(x: T) -> int64:
                        return 1

                def main() -> int64:
                    d = Derived()
                    return Tool[Base].use(d)
            """)

    def test_direct_instance_interface_call_uses_closed_class_param(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.value = 7

            class Derived(Base):
                def __init__(self):
                    self.value = 9

            class Formatter:
                @interface
                def format(self, x: Base) -> int64:
                    return x.value

            def direct_instance_interface_closed_param() -> int64:
                fmt = Formatter()
                base = Base()
                return fmt.format(base)

            def main() -> int64:
                return direct_instance_interface_closed_param()
        """)

        self.assertRegex(ir, llvm_call_pattern("Formatter__format"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "direct_instance_interface_closed_param"), 7)

        with self.assertRaisesRegex(ModuleLoadError, "by-value class interface parameters require exact class storage"):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Formatter:
                    @interface
                    def format(self, x: Base) -> int64:
                        return 1

                def main() -> int64:
                    fmt = Formatter()
                    derived = Derived()
                    return fmt.format(derived)
            """)

    def test_direct_instance_interface_return_uses_closed_storage(self):
        with self.assertRaisesRegex(ModuleLoadError, "by-value class interface values require exact class storage"):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Factory:
                    @interface
                    def make(self) -> Base:
                        return Derived()

                def main() -> int64:
                    factory = Factory()
                    factory.make()
                    return 0
            """)

    def test_type_object_static_interface_call_uses_closed_abi(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class Tool:
                @staticmethod
                @interface
                def use(x: Base) -> int64:
                    return 11

            def call(t: type[Tool], value: Base) -> int64:
                return t.use(value)

            def type_object_static_interface_call() -> int64:
                base = Base()
                return call(Tool, base)

            def main() -> int64:
                return type_object_static_interface_call()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "type_object_static_interface_call"), 11)

        with self.assertRaisesRegex(ModuleLoadError, "by-value class interface parameters require exact class storage"):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Tool:
                    @staticmethod
                    @interface
                    def use(x: Base) -> int64:
                        return 11

                def call(t: type[Tool], value: Derived) -> int64:
                    return t.use(value)

                def main() -> int64:
                    derived = Derived()
                    return call(Tool, derived)
            """)

    def test_interface_type_object_dynamic_construction_dispatches_to_actual_class(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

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

            def make(t: type[Speaker]) -> variant[Cat, Dog]:
                return t()

            def main() -> int64:
                t: type[Speaker] = Dog
                item = make(t)
                if isinstance(item, Dog):
                    return item.speak()
                return 0
        """)

        self.assertIn("__cy_type_object_constructor_box_case_Dog_noargs", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_interface_type_object_dynamic_construction_respects_associated_binding(self):
        module, ir = compile_source("""
            class Readable:
                type Item

                @interface
                def get(self) -> Self.Item: ...

            class IntBox(Readable[Item = int64]):
                def __init__(self):
                    self.value = 7

                def get(self) -> int64:
                    return self.value

            class StrBox(Readable[Item = str]):
                def __init__(self):
                    self.value = "no"

                def get(self) -> str:
                    return self.value

            def make(t: type[Readable[Item = int64]]) -> variant[IntBox]:
                return t()

            def main() -> int64:
                t: type[Readable[Item = int64]] = IntBox
                item = make(t)
                return item.get()
        """)

        self.assertIn("__cy_type_object_constructor_box_case_IntBox_noargs", ir)
        self.assertNotIn("StrBox_ctor", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 7)

    def test_interface_type_object_construction_can_feed_owned_vref_view(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def speak(self) -> int64:
                    return 42

            def main() -> int64:
                t: type[Speaker] = Dog
                item = vref[Speaker](t())
                return item.speak()
        """)

        self.assertIn("cy_type_object_owned_result_alloc", ir)
        self.assertIn("cy_type_object_owned_result_destroy", ir)
        self.assertIn("__cy_vref_witness_lookup_entries", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_interface_type_object_owned_vref_view_supports_clean_constructor_args(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self, value: int64):
                    self.value = value

                def speak(self) -> int64:
                    return self.value + 1

            def main() -> int64:
                t: type[Speaker] = Dog
                item = vref[Speaker](t(41))
                return item.speak()
        """)

        self.assertIn("cy_type_object_owned_result_alloc", ir)
        self.assertIn("cy_type_object_owned_result_destroy", ir)
        self.assertIn("__cy_type_object_constructor_box_case_Dog_args_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_interface_type_object_owned_vref_view_supports_keyword_constructor_args(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self, value: int64):
                    self.value = value

                def speak(self) -> int64:
                    return self.value + 1

            def main() -> int64:
                t: type[Speaker] = Dog
                item = vref[Speaker](t(value=41))
                return item.speak()
        """)

        self.assertIn("cy_type_object_owned_result_alloc", ir)
        self.assertIn("cy_type_object_owned_result_destroy", ir)
        self.assertIn("__cy_type_object_constructor_box_case_Dog_args_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_interface_type_object_owned_vref_view_supports_single_case_default_constructor_arg(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self, value: int64 = 41):
                    self.value = value

                def speak(self) -> int64:
                    return self.value + 1

            def main() -> int64:
                t: type[Speaker] = Dog
                item = vref[Speaker](t())
                return item.speak()
        """)

        self.assertIn("cy_type_object_owned_result_alloc", ir)
        self.assertIn("cy_type_object_owned_result_destroy", ir)
        self.assertIn("__cy_type_object_constructor_box_case_Dog_args_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_interface_type_object_owned_vref_view_supports_shared_literal_default_constructor_arg(self):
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

            def choose(flag: bool) -> type[Speaker]:
                selected: type[Speaker] = Dog
                if flag:
                    selected = Cat
                return selected

            def main() -> int64:
                t = choose(True)
                item = vref[Speaker](t())
                return item.speak()
        """)

        self.assertIn("cy_type_object_owned_result_alloc", ir)
        self.assertIn("cy_type_object_owned_result_destroy", ir)
        self.assertIn("__cy_type_object_constructor_box_case_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_interface_type_object_owned_vref_rejects_multi_actual_nonliteral_default_constructor_arg(self):
        with self.assertRaisesRegex(
            CompileError,
            "multi-actual default arguments are supported only when every default is the same literal",
        ):
            compile_source("""
                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    def __init__(self, value: int64 = 40 + 0):
                        self.value = value

                    def speak(self) -> int64:
                        return self.value + 1

                class Cat:
                    def __init__(self, value: int64 = 40 + 0):
                        self.value = value

                    def speak(self) -> int64:
                        return self.value + 2

                def choose(flag: bool) -> type[Speaker]:
                    selected: type[Speaker] = Dog
                    if flag:
                        selected = Cat
                    return selected

                def main() -> int64:
                    t = choose(True)
                    item = vref[Speaker](t())
                    return item.speak()
            """)

    def test_interface_type_object_owned_vref_supports_throwing_constructor_success_path(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self, fail: bool):
                    if fail:
                        raise ValueError("bad dog")
                    self.value = 41

                def speak(self) -> int64:
                    return self.value + 1

            def main() -> int64:
                t: type[Speaker] = Dog
                try:
                    item = vref[Speaker](t(False))
                    return item.speak()
                except ValueError:
                    return 0
                return 0
        """)

        main_ir = llvm_function_ir(ir, "main")
        self.assertRegex(main_ir, r"(?:call|invoke) void %type_object_dispatch_entry_constructor")
        linked = link_support_into_module(ir)
        self.assertEqual(execute_linked_ir(linked, "owned_result_vref_throwing_ctor_success"), 42)

    def test_interface_type_object_owned_vref_cleans_uninitialized_result_when_constructor_raises(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self, fail: bool):
                    if fail:
                        raise ValueError("bad dog")
                    self.value = 41

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

                def speak(self) -> int64:
                    return self.value + 1

            def main() -> int64:
                t: type[Speaker] = Dog
                try:
                    item = vref[Speaker](t(True))
                    return item.speak()
                except ValueError:
                    return destroyed
                return 100
        """)

        main_ir = llvm_function_ir(ir, "main")
        self.assertRegex(main_ir, r"(?:call|invoke) void %type_object_dispatch_entry_constructor")
        linked = link_support_into_module(ir)
        self.assertEqual(execute_linked_ir(linked, "owned_result_vref_throwing_ctor_cleanup"), 0)

    def test_interface_type_object_owned_vref_cleans_owned_constructor_arg_when_constructor_raises(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self, values: list[int64], fail: bool):
                    if fail:
                        raise ValueError("bad dog")
                    self.value = len(values)

                def speak(self) -> int64:
                    return self.value

            def main() -> int64:
                t: type[Speaker] = Dog
                try:
                    item = vref[Speaker](t([1, 2], True))
                    return item.speak()
                except ValueError:
                    return 42
                return 0
        """)

        main_ir = llvm_function_ir(ir, "main")
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup")
        self.assertIn("cy_type_object_owned_result_destroy", cleanup_ir)
        self.assertLess(cleanup_ir.index("cy_type_object_owned_result_destroy"), cleanup_ir.index("cy_rethrow"))
        ctor_ir = ir_function(ir, "Dog____init__")
        self.assertIn("cy_list_free", ctor_ir)
        self.assertLess(ctor_ir.index("cy_list_free"), ctor_ir.index("cy_throw"))
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(execute_linked_ir(linked, "owned_result_vref_throwing_ctor_arg_cleanup"), 42)

    def test_catch_body_type_object_owned_vref_constructor_cleans_user_payload_before_outer_handler(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self, values: list[int64], fail: bool):
                    if fail:
                        raise RuntimeError("bad dog")
                    self.value = len(values)

                def speak(self) -> int64:
                    return self.value

            def handle() -> int64:
                global destroyed
                t: type[Speaker] = Dog
                destroyed = 0
                try:
                    try:
                        raise MyError
                    except MyError:
                        return vref[Speaker](t([1, 2], True)).speak()
                except RuntimeError:
                    return destroyed
                return 99

            def main() -> int64:
                return handle()
        """)

        handle_ir = ir_function(ir, "handle")
        cleanup_ir = ir_block(handle_ir, "call_exception_cleanup")
        self.assertIn("cy_type_object_owned_result_destroy", cleanup_ir)
        self.assertLess(cleanup_ir.index("cy_type_object_owned_result_destroy"), cleanup_ir.index("cy_rethrow"))
        ctor_ir = ir_function(ir, "Dog____init__")
        self.assertIn("cy_list_free", ctor_ir)
        self.assertLess(ctor_ir.index("cy_list_free"), ctor_ir.index("cy_throw"))
        self.assertRegex(handle_ir, llvm_call_pattern("MyError____del__", "void"))
        self.assertNotIn("__cy_legacy_exc_state", handle_ir)
        self.assertNotIn("call_exc_flag", handle_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(execute_linked_ir(linked, "catch_body_type_object_ctor_payload_cleanup"), 1)

    def test_interface_type_object_owned_vref_cleans_hidden_result_when_method_raises(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Speaker:
                @interface
                def fail(self) -> int64: ...

            class Dog:
                def __init__(self, value: int64):
                    self.value = value

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

                def fail(self) -> int64:
                    raise ValueError("boom")

            def main() -> int64:
                t: type[Speaker] = Dog
                try:
                    vref[Speaker](t(41)).fail()
                    return 100
                except ValueError:
                    return destroyed
                return 0
        """)

        main_ir = llvm_function_ir(ir, "main")
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup")
        self.assertIn("cy_type_object_owned_result_destroy", cleanup_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(execute_linked_ir(linked, "owned_result_vref_cleanup"), 1)

    def test_hard_protocol_type_object_dynamic_construction_uses_concrete_cases(self):
        module, ir = compile_source("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class Dog(Speaker):
                def __init__(self):
                    self.value = 5

                def speak(self) -> int64:
                    return self.value

            def make(t: type[Speaker]) -> variant[Dog]:
                return t()

            def main() -> int64:
                t: type[Speaker] = Dog
                item = make(t)
                return item.speak()
        """)

        self.assertIn("__cy_type_object_constructor_box_case_Dog_noargs", ir)
        self.assertNotIn("Speaker_ctor", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 5)

    def test_const_interface_method_enters_instance_vtable_slot(self):
        module, ir = compile_source("""
            class Inspectable:
                def __init__(self):
                    self.value = 5

                @const
                @interface
                def label(self) -> int64:
                    return self.value

            class ReverseInspectable:
                def __init__(self):
                    self.value = 7

                @interface
                @const
                def label(self) -> int64:
                    return self.value

            def main() -> int64:
                item = Inspectable()
                other = ReverseInspectable()
                return vref[Inspectable](item).label() + vref[ReverseInspectable](other).label()
        """)

        self.assertIn("__cy_vtable_Inspectable_as_Inspectable", ir)
        self.assertIn("__cy_vtable_ReverseInspectable_as_ReverseInspectable", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 12)

    def test_const_receiver_participates_in_interface_slot_key(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Inspectable interface method label overload must be marked @overload",
        ):
            compile_source("""
                class Inspectable:
                    @const
                    @interface
                    def label(self) -> int64:
                        return 1

                    @interface
                    def label(self) -> int64:
                        return 2

                def main() -> int64:
                    return 0
            """)

        module, ir = compile_source("""
            class Inspectable:
                def __init__(self):
                    self.value = 5

                @const
                @interface
                def label(self) -> int64:
                    return self.value

                @interface
                @overload
                def label(self) -> int64:
                    return self.value + 10

            def const_receiver_slot_key() -> int64:
                item = Inspectable()
                return vref[Inspectable](item).label()

            def main() -> int64:
                return const_receiver_slot_key()
        """)

        self.assertRegex(
            ir,
            llvm_symbol_pattern("__cy_vtable_Inspectable_as_Inspectable")
            + r" = internal constant \{ ptr, ptr, i64, i64 \} \{ ptr "
            + llvm_symbol_pattern("__cy_vtable_Inspectable_as_Inspectable_slots"),
        )
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "const_receiver_slot_key"), 15)

    def test_hard_protocol_const_interface_requirement_matches_const_method(self):
        module, ir = compile_source("""
            class Readable(Protocol):
                @const
                @interface
                def value(self) -> int64: ...

            class Box(Readable):
                def __init__(self):
                    self.x = 42

                @const
                def value(self) -> int64:
                    return self.x

            def hard_protocol_const_requirement() -> int64:
                box = Box()
                return vref[Readable](box).value()

            def main() -> int64:
                return hard_protocol_const_requirement()
        """)

        self.assertIn("__cy_vtable_Box_as_Readable", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_const_requirement"), 42)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Box has unimplemented hard protocol requirement\\(s\\) for constructor call: value",
        ):
            compile_source("""
                class Readable(Protocol):
                    @const
                    @interface
                    def value(self) -> int64: ...

                class Box(Readable):
                    def __init__(self):
                        self.x = 42

                    def value(self) -> int64:
                        return self.x

                def main() -> int64:
                    box = Box()
                    return vref[Readable](box).value()
            """)

    def test_interface_surface_uses_base_order_and_appends_derived_overloads(self):
        module, ir = compile_source("""
            class Left:
                @interface
                def pick(self, x: int64) -> int64: ...

            class Right:
                @interface
                def name(self) -> int64: ...

            class Child(Left, Right):
                def __init__(self):
                    self.base = 40

                def pick(self, x: int64) -> int64:
                    return self.base + x

                def name(self) -> int64:
                    return 2

                @interface
                @overload
                def pick(self, x: str) -> int64:
                    return len(x)

            def interface_surface_base_order() -> int64:
                child = Child()
                view = vref[Child](child)
                return view.pick(1) + view.name() + view.pick("abc")

            def main() -> int64:
                return interface_surface_base_order()
        """)

        self.assertRegex(
            ir,
            llvm_symbol_pattern("__cy_vtable_Child_as_Child")
            + r" = internal constant \{ ptr, ptr, i64, i64 \} \{ ptr "
            + llvm_symbol_pattern("__cy_vtable_Child_as_Child_slots"),
        )
        slots_line = next(
            line for line in ir.splitlines()
            if re.match(llvm_symbol_pattern("__cy_vtable_Child_as_Child_clean_slots"), line)
        )
        self.assertLess(slots_line.index("__cy_vref_clean_wrap_Child_as_Left_pick"), slots_line.index("__cy_vref_clean_wrap_Child_as_Right_name"))
        self.assertLess(slots_line.index("__cy_vref_clean_wrap_Child_as_Right_name"), slots_line.index("__cy_vref_clean_wrap_Child_as_Child_Child__pick__ov2"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_surface_base_order"), 46)

    def test_hard_protocol_static_interface_requirement_matches_staticmethod(self):
        module, ir = compile_source("""
            class Versioned(Protocol):
                @staticmethod
                @interface
                def version() -> int64: ...

            class Tool(Versioned):
                @staticmethod
                def version() -> int64:
                    return 7

            def main() -> int64:
                return Tool.version()
        """)

        self.assertIsNotNone(function(module, "main"))
        self.assertNotIn("__cy_vtable_Tool_as_Versioned", ir)

    def test_hard_protocol_static_interface_requirement_allows_default_argument(self):
        module, ir = compile_source("""
            class Versioned(Protocol):
                @staticmethod
                @interface
                def version(x: int64 = 41) -> int64: ...

            class Tool(Versioned):
                @staticmethod
                def version(x: int64 = 41) -> int64:
                    return x + 1

            def hard_protocol_static_default_argument() -> int64:
                t: type[Tool] = Tool
                return Tool.version() + Tool.version(1) + t.version()

            def main() -> int64:
                return hard_protocol_static_default_argument()
        """)

        self.assertNotIn("__cy_vtable_Tool_as_Versioned", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_static_default_argument"), 86)

    def test_hard_protocol_static_default_argument_uses_target_binding(self):
        module, ir = compile_source("""
            class Factory(Protocol):
                type Item

                @staticmethod
                @interface
                def make(x: Item = 41) -> int64: ...

            class Impl:
                type Item = int64

                @staticmethod
                def make(x: int64 = 41) -> int64:
                    return x + 1

                def __init__(self):
                    pass

            def hard_static_associated_default_argument() -> int64:
                impl = Impl()
                dyn = vref[Factory[Item = int64]](impl)
                return Impl.make()

            def main() -> int64:
                return hard_static_associated_default_argument()
        """)

        self.assertIn("__cy_vtable_Impl_as_Factory__Item_int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_static_associated_default_argument"), 42)

        module, ir = compile_source("""
            class Factory[T](Protocol):
                @staticmethod
                @interface
                def make(x: T = 41) -> int64: ...

            class Impl:
                @staticmethod
                def make(x: int64 = 41) -> int64:
                    return x + 1

                def __init__(self):
                    pass

            def hard_static_generic_default_argument() -> int64:
                impl = Impl()
                dyn = vref[Factory[int64]](impl)
                return Impl.make()

            def main() -> int64:
                return hard_static_generic_default_argument()
        """)

        self.assertIn("__cy_vtable_Impl_as_Factory__int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_static_generic_default_argument"), 42)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign int64 to str"):
            compile_source("""
                class Factory(Protocol):
                    type Item

                    @staticmethod
                    @interface
                    def make(x: Item = 41) -> int64: ...

                class Impl:
                    type Item = str

                    @staticmethod
                    def make(x: str = "ok") -> int64:
                        return len(x)

                    def __init__(self):
                        pass

                def main() -> int64:
                    impl = Impl()
                    dyn = vref[Factory[Item = str]](impl)
                    return 0
            """)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign int64 to str"):
            compile_source("""
                class Factory[T](Protocol):
                    @staticmethod
                    @interface
                    def make(x: T = 41) -> int64: ...

                class Impl:
                    @staticmethod
                    def make(x: str = "ok") -> int64:
                        return len(x)

                    def __init__(self):
                        pass

                def main() -> int64:
                    impl = Impl()
                    dyn = vref[Factory[str]](impl)
                    return 0
            """)

    def test_hard_protocol_static_requirement_matches_inherited_static_default(self):
        module, ir = compile_source("""
            class Versioned(Protocol):
                @staticmethod
                @interface
                def version() -> int64: ...

            class VersionDefault:
                @staticmethod
                @interface
                def version() -> int64:
                    return 7

            class Tool(VersionDefault, Versioned):
                def __init__(self):
                    pass

            def main() -> int64:
                return Tool.version()
        """)

        self.assertRegex(ir, llvm_define_pattern("VersionDefault__version"))
        self.assertNotRegex(ir, llvm_call_pattern("Versioned__version"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_inherited_static_default"), 7)

    def test_hard_protocol_static_requirement_uses_associated_type_binding(self):
        module, ir = compile_source("""
            class Factory(Protocol):
                type Item

                @staticmethod
                @interface
                def make() -> Item: ...

            class IntFactory(Factory[Item = int64]):
                @staticmethod
                def make() -> int64:
                    return 42

            def main() -> int64:
                return IntFactory.make()
        """)

        self.assertRegex(ir, llvm_define_pattern("IntFactory__make"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_static_associated_type"), 42)

        module, ir = compile_source("""
            class Factory(Protocol):
                type Item

                @staticmethod
                @interface
                def make() -> Item: ...

            class IntFactory(Factory):
                type Item = int64

                @staticmethod
                def make() -> int64:
                    return 42

            def hard_protocol_static_associated_class_binding() -> int64:
                return IntFactory.make()

            def main() -> int64:
                return hard_protocol_static_associated_class_binding()
        """)

        self.assertRegex(ir, llvm_define_pattern("IntFactory__make"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_static_associated_class_binding"), 42)

        module, ir = compile_source("""
            class Factory(Protocol):
                type Item

                @staticmethod
                @interface
                def make() -> Item: ...

            class IntFactoryProtocol(Factory, Protocol):
                type Item = int64

            class IntFactory(IntFactoryProtocol):
                @staticmethod
                def make() -> int64:
                    return 42

            def hard_protocol_static_associated_subinterface_binding() -> int64:
                return IntFactory.make()

            def main() -> int64:
                return hard_protocol_static_associated_subinterface_binding()
        """)

        self.assertRegex(ir, llvm_define_pattern("IntFactory__make"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_static_associated_subinterface_binding"), 42)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "class BadFactory has unimplemented hard protocol requirement\\(s\\) for constructor call: make",
        ):
            compile_source("""
                class Factory(Protocol):
                    type Item

                    @staticmethod
                    @interface
                    def make() -> Item: ...

                class BadFactory(Factory[Item = int64]):
                    @staticmethod
                    def make() -> str:
                        return "bad"

                def main() -> int64:
                    value = BadFactory()
                    return 0
            """)

    def test_hard_protocol_static_requirement_is_checked_for_structural_vref(self):
        module, ir = compile_source("""
            class Versioned(Protocol):
                @staticmethod
                @interface
                def version() -> int64: ...

            class Tool:
                def __init__(self):
                    pass

                @staticmethod
                def version() -> int64:
                    return 42

            def hard_protocol_static_structural_vref() -> int64:
                tool = Tool()
                vref[Versioned](tool)
                return Tool.version()

            def main() -> int64:
                return hard_protocol_static_structural_vref()
        """)

        self.assertRegex(ir, llvm_symbol_pattern("__cy_vtable_Tool_as_Versioned"))
        self.assertRegex(
            ir,
            llvm_symbol_pattern("__cy_vtable_Tool_as_Versioned_slots")
            + r" = internal constant \[1 x ptr\] (?:\[ptr null\]|zeroinitializer)",
        )
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_static_structural_vref"), 42)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Tool does not implement hard interface requirement\\(s\\) version",
        ):
            compile_source("""
                class Versioned(Protocol):
                    @staticmethod
                    @interface
                    def version() -> int64: ...

                class Tool:
                    def __init__(self):
                        pass

                def main() -> int64:
                    tool = Tool()
                    vref[Versioned](tool)
                    return 0
            """)

    def test_hard_protocol_static_requirement_structural_vref_uses_inherited_default(self):
        module, ir = compile_source("""
            class Versioned(Protocol):
                @staticmethod
                @interface
                def version() -> int64: ...

            class VersionDefault:
                @staticmethod
                @interface
                def version() -> int64:
                    return 42

            class Tool(VersionDefault):
                def __init__(self):
                    pass

            def hard_protocol_static_default_structural_vref() -> int64:
                tool = Tool()
                vref[Versioned](tool)
                return Tool.version()

            def main() -> int64:
                return hard_protocol_static_default_structural_vref()
        """)

        self.assertIn("__cy_vtable_Tool_as_Versioned", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_static_default_structural_vref"), 42)

    def test_hard_protocol_static_associated_type_requirement_is_closed_for_structural_vref(self):
        module, ir = compile_source("""
            class Factory(Protocol):
                type Item

                @staticmethod
                @interface
                def make() -> Item: ...

            class Tool:
                def __init__(self):
                    pass

                @staticmethod
                def make() -> int64:
                    return 42

            def hard_protocol_static_associated_structural_vref() -> int64:
                tool = Tool()
                vref[Factory[Item = int64]](tool)
                return Tool.make()

            def main() -> int64:
                return hard_protocol_static_associated_structural_vref()
        """)

        self.assertIn("__cy_vtable_Tool_as_Factory__Item_int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_static_associated_structural_vref"), 42)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Factory interface uses associated types in method signatures without complete defaults or explicit runtime bindings",
        ):
            compile_source("""
                class Factory(Protocol):
                    type Item

                    @staticmethod
                    @interface
                    def make() -> Item: ...

                class Tool:
                    def __init__(self):
                        pass

                    @staticmethod
                    def make() -> int64:
                        return 42

                def main() -> int64:
                    tool = Tool()
                    vref[Factory](tool)
                    return 0
            """)

    def test_hard_protocol_subinterface_closes_inherited_associated_requirement(self):
        module, ir = compile_source("""
            class Readable(Protocol):
                type Item

                @interface
                def get(self) -> Item: ...

            class IntReadable(Readable, Protocol):
                type Item = int64

            class Box(IntReadable):
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 42

            def hard_subinterface_default_binding() -> int64:
                box = Box()
                return vref[IntReadable](box).get()

            def main() -> int64:
                return hard_subinterface_default_binding()
        """)

        self.assertIn("__cy_vtable_Box_as_IntReadable", ir)
        self.assertIn("__cy_vref_clean_wrap_Box_as_IntReadable_IntReadable__get", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_subinterface_default_binding"), 42)

        module, ir = compile_source("""
            class Readable(Protocol):
                type Item

                @interface
                def get(self) -> Item: ...

            class IntReadable(Readable[Item = int64], Protocol):
                pass

            class Box(IntReadable):
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 42

            def hard_subinterface_base_binding() -> int64:
                box = Box()
                return vref[IntReadable](box).get()

            def main() -> int64:
                return hard_subinterface_base_binding()
        """)

        self.assertIn("__cy_vtable_Box_as_IntReadable", ir)
        self.assertIn("__cy_vref_clean_wrap_Box_as_IntReadable_IntReadable__get", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_subinterface_base_binding"), 42)

    def test_hard_protocol_concrete_class_binding_closes_associated_requirement(self):
        module, ir = compile_source("""
            class Readable(Protocol):
                type Item

                @interface
                def get(self) -> Item: ...

            class Box(Readable):
                type Item = int64

                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 42

            def hard_concrete_class_binding() -> int64:
                box = Box()
                return vref[Readable[Item = int64]](box).get()

            def main() -> int64:
                return hard_concrete_class_binding()
        """)

        self.assertIn("__cy_vtable_Box_as_Readable__Item_int64", ir)
        self.assertIn("__cy_vref_clean_wrap_Box_as_Readable__Item_int64_Readable__Item_int64__get", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_concrete_class_binding"), 42)

    def test_hard_protocol_concrete_class_rejects_missing_associated_binding(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Box has unimplemented hard protocol requirement\\(s\\) for constructor call: Item",
        ):
            compile_source("""
                class Readable(Protocol):
                    type Item

                    @interface
                    def value(self) -> int64: ...

                class Box(Readable):
                    def __init__(self):
                        pass

                    def value(self) -> int64:
                        return 42

                def main() -> int64:
                    box = Box()
                    return box.value()
            """)

    def test_soft_class_interface_required_associated_type_can_be_bound_at_vref_target(self):
        module, ir = compile_source("""
            class Readable:
                type Item

                @interface
                def get(self) -> Item: ...

            class Box(Readable):
                type Item = int64

                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 42

            def soft_class_associated_runtime_binding() -> int64:
                box = Box()
                return vref[Readable[Item = int64]](box).get()

            def main() -> int64:
                return soft_class_associated_runtime_binding()
        """)

        self.assertIn("__cy_vtable_Box_as_Readable__Item_int64", ir)
        self.assertIn("__cy_vref_clean_wrap_Box_as_Readable__Item_int64_Readable__Item_int64__get", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "soft_class_associated_runtime_binding"), 42)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Readable interface uses associated types in method signatures without complete defaults or explicit runtime bindings",
        ):
            compile_source("""
                class Readable:
                    type Item

                    @interface
                    def get(self) -> Item: ...

                class Box(Readable):
                    type Item = int64

                    def __init__(self):
                        pass

                    def get(self) -> int64:
                        return 42

                def main() -> int64:
                    box = Box()
                    return vref[Readable](box).get()
            """)

    def test_soft_class_subinterface_closes_inherited_associated_requirement(self):
        module, ir = compile_source("""
            class Readable:
                type Item

                @interface
                def get(self) -> Item: ...

            class IntReadable(Readable):
                type Item = int64

            class Box(IntReadable):
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 42

            def soft_subinterface_default_binding() -> int64:
                box = Box()
                return vref[IntReadable](box).get()

            def main() -> int64:
                return soft_subinterface_default_binding()
        """)

        self.assertIn("__cy_vtable_Box_as_IntReadable", ir)
        self.assertIn("__cy_vref_clean_wrap_Box_as_IntReadable_IntReadable__get", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "soft_subinterface_default_binding"), 42)

        module, ir = compile_source("""
            class Readable:
                type Item

                @interface
                def get(self) -> Item: ...

            class IntReadable(Readable[Item = int64]):
                pass

            class Box(IntReadable):
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 42

            def soft_subinterface_base_binding() -> int64:
                box = Box()
                return vref[IntReadable](box).get()

            def main() -> int64:
                return soft_subinterface_base_binding()
        """)

        self.assertIn("__cy_vtable_Box_as_IntReadable", ir)
        self.assertIn("__cy_vref_clean_wrap_Box_as_IntReadable_IntReadable__get", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "soft_subinterface_base_binding"), 42)

    def test_concrete_class_rejects_unbound_associated_type_declaration(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Bad associated type Item must define a concrete type",
        ):
            compile_source("""
                class Bad:
                    type Item

                    def __init__(self):
                        self.value = 1

                def main() -> int64:
                    return 0
            """)

    def test_keyed_class_vref_clean_wrapper_calls_exact_clean_actual_method(self):
        module, ir = compile_source("""
            class Runner(Protocol):
                type Item

                @interface
                def run(self, x: Item) -> Item: ...

            class IntRunner(Runner[Item = int64]):
                def __init__(self):
                    pass

                def run(self, x: int64) -> int64:
                    if x == 0:
                        raise ValueError
                    return x

            def handle(runner: vref[Runner[Item = int64]]) -> int64:
                try:
                    return runner.run(0)
                except ValueError:
                    return 42
                return 0

            def main() -> int64:
                runner = IntRunner()
                return handle(vref[Runner[Item = int64]](runner))
        """)

        self.assertIn("__cy_vtable_IntRunner_as_Runner__Item_int64", ir)
        clean_wrapper_ir = ir_function(
            ir,
            "__cy_vref_clean_wrap_IntRunner_as_Runner__Item_int64_Runner__Item_int64__run",
        )
        self.assertNotIn("personality i32", clean_wrapper_ir)
        self.assertNotIn("__cy_legacy_exc_state", clean_wrapper_ir)
        self.assertNotIn("call_exc_flag", clean_wrapper_ir)
        self.assertRegex(clean_wrapper_ir, llvm_call_pattern("IntRunner__run"))
        self.assertEqual(execute_linked_main_returncode(ir), 42)

    def test_static_interface_signature_only_is_not_direct_callable(self):
        with self.assertRaisesRegex(ModuleLoadError, "Versioned.version is not a staticmethod"):
            compile_source("""
                class Versioned(Protocol):
                    @staticmethod
                    @interface
                    def version() -> int64: ...

                def main() -> int64:
                    return Versioned.version()
            """)

    def test_static_interface_signature_only_is_not_type_object_callable(self):
        with self.assertRaisesRegex(ModuleLoadError, "type\\[Versioned\\] has no runtime static method cases for version"):
            compile_source("""
                class Versioned(Protocol):
                    @staticmethod
                    @interface
                    def version() -> int64: ...

                def main() -> int64:
                    t: type[Versioned] = Versioned
                    return t.version()
            """)

    def test_static_interface_signature_only_is_not_variant_type_callable(self):
        with self.assertRaisesRegex(ModuleLoadError, "variant member type\\[Unresolved\\(Versioned\\)\\] has no static method version"):
            compile_source("""
                class Versioned(Protocol):
                    @staticmethod
                    @interface
                    def version() -> int64: ...

                def main() -> int64:
                    t: variant[type[Versioned]] = Versioned
                    return t.version()
            """)

    def test_hard_protocol_static_interface_requirement_rejects_instance_method(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Versioned(Protocol):
                    @staticmethod
                    @interface
                    def version() -> int64: ...

                class Tool(Versioned):
                    def version(self) -> int64:
                        return 7

                def main() -> int64:
                    tool = Tool()
                    return tool.version()
            """)

    def test_interface_rejects_open_or_generic_signature(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Bad:
                    @interface
                    def f(self, x) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)
        with self.assertRaisesRegex(ModuleLoadError, "Interface method f cannot use \\*args or \\*\\*kwargs"):
            compile_source("""
                class Bad:
                    @interface
                    def f(self, *xs: int64) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)
        with self.assertRaisesRegex(ModuleLoadError, "Interface method f cannot use \\*args or \\*\\*kwargs"):
            compile_source("""
                class Bad:
                    @interface
                    def f(self, **xs: int64) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Bad:
                    @interface
                    def f[T](self, x: T) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Bad:
                    @staticmethod
                    @interface
                    def f[T](x: T) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Bad:
                    @interface
                    def f(self, x: int64 | str) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Bad:
                    @interface
                    def f(self) -> int64 | str:
                        return 1

                def main() -> int64:
                    return 0
            """)
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Bad:
                    @interface
                    def f(self, x: list[int64 | str]) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)
        with self.assertRaisesRegex(ModuleLoadError, "generic class Box requires type arguments for closed ABI"):
            compile_source("""
                class Box[T]:
                    def __init__(self, value: T):
                        self.value = value

                class Bad:
                    @interface
                    def f(self, x: Box) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)
        with self.assertRaisesRegex(ModuleLoadError, "generic class Box requires type arguments for closed ABI"):
            compile_source("""
                class Box[T]:
                    def __init__(self, value: T):
                        self.value = value

                class Bad:
                    @interface
                    def f(self, xs: list[Box]) -> int64:
                        return len(xs)

                def main() -> int64:
                    return 0
            """)
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class A:
                    def __init__(self):
                        pass

                class B:
                    def __init__(self):
                        pass

                class Bad:
                    @interface
                    def f(self, t: type[A | B]) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class A:
                    def __init__(self):
                        pass

                class B:
                    def __init__(self):
                        pass

                class Bad:
                    @interface
                    def f(self) -> type[A | B]:
                        return A

                def main() -> int64:
                    return 0
            """)

    def test_interface_signature_closes_bare_generic_class_with_default_type_argument(self):
        module, ir = compile_source("""
            class Box[T = int64]:
                def __init__(self, value: T):
                    self.value = value

            class UseBox:
                @interface
                def use(self, x: Box) -> int64: ...

            class Impl:
                def __init__(self):
                    pass

                def use(self, x: Box[int64]) -> int64:
                    return x.value

            def interface_default_generic_param() -> int64:
                impl = Impl()
                return vref[UseBox](impl).use(Box(42))

            def main() -> int64:
                return interface_default_generic_param()
        """)

        self.assertIn("__cy_vtable_Impl_as_UseBox", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_default_generic_param"), 42)

    def test_interface_signature_closes_nested_bare_generic_class_with_default_type_argument(self):
        module, ir = compile_source("""
            class Box[T = int64]:
                def __init__(self, value: T):
                    self.value = value

            class UseBoxes:
                @interface
                def count(self, xs: list[Box]) -> int64: ...

            class Impl:
                def __init__(self):
                    pass

                def count(self, xs: list[Box[int64]]) -> int64:
                    return len(xs)

            def interface_default_generic_nested_param() -> int64:
                impl = Impl()
                return vref[UseBoxes](impl).count([Box(1), Box(2)])

            def main() -> int64:
                return interface_default_generic_nested_param()
        """)

        self.assertIn("__cy_vtable_Impl_as_UseBoxes", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_default_generic_nested_param"), 2)

    def test_interface_signature_closes_vref_bare_generic_class_with_default_type_argument(self):
        module, ir = compile_source("""
            class Box[T = int64]:
                @interface
                def value(self) -> T: ...

            class IntBox:
                def __init__(self, value: int64):
                    self.value = value

                def value(self) -> int64:
                    return self.value

            class UseBox:
                @interface
                def use(self, x: vref[Box]) -> int64: ...

            class Impl:
                def __init__(self):
                    pass

                def use(self, x: vref[Box[int64]]) -> int64:
                    return x.value()

            def interface_default_generic_vref_param() -> int64:
                impl = Impl()
                box = IntBox(42)
                return vref[UseBox](impl).use(vref[Box](box))

            def main() -> int64:
                return interface_default_generic_vref_param()
        """)

        self.assertIn("__cy_vtable_Impl_as_UseBox", ir)
        self.assertIn("__cy_vtable_IntBox_as_Box__int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_default_generic_vref_param"), 42)

    def test_interface_signature_closes_type_object_bare_generic_class_with_default_type_argument(self):
        module, ir = compile_source("""
            class Box[T = int64]:
                def __init__(self, value: T):
                    self.value = value

            class UseBox:
                @interface
                def make(self, t: type[Box]) -> int64: ...

            class Impl:
                def __init__(self):
                    pass

                def make(self, t: type[Box[int64]]) -> int64:
                    box = t(42)
                    return box.value

            def interface_default_generic_type_object_param() -> int64:
                impl = Impl()
                return vref[UseBox](impl).make(Box)

            def main() -> int64:
                return interface_default_generic_type_object_param()
        """)

        self.assertIn("__cy_vtable_Impl_as_UseBox", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_default_generic_type_object_param"), 42)

    def test_interface_decorator_allows_module_function_closed_abi(self):
        module, ir = compile_source("""
            @interface
            def f(x: int64 = 41) -> int64:
                return x + 1

            def main() -> int64:
                return f() + f(1)
        """)

        self.assertTrue(function(module, "f").is_interface_abi)
        f_ir = ir_function(ir, "f")
        main_ir = ir_function(ir, "main")
        self.assertNotIn("__cy_legacy_exc_state", f_ir)
        self.assertNotIn("call_exc_flag", f_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 44)

    def test_interface_decorator_rejects_non_function_targets_and_arguments(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "@interface decorator is not supported on local function f",
        ):
            compile_source("""
                def main() -> int64:
                    @interface
                    def f() -> int64:
                        return 1
                    return f()
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "@interface decorator is not supported on class Bad",
        ):
            compile_source("""
                @interface
                class Bad:
                    def __init__(self):
                        pass

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "@interface decorator does not accept arguments",
        ):
            compile_source("""
                class Bad:
                    @interface(1)
                    def f(self) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "@interface decorator does not accept arguments",
        ):
            compile_source("""
                class Bad:
                    @interface()
                    def f(self) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "@interface cannot decorate lifecycle method __init__",
        ):
            compile_source("""
                class Bad:
                    @interface
                    def __init__(self):
                        pass

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "@interface cannot decorate lifecycle method __del__",
        ):
            compile_source("""
                class Bad:
                    @interface
                    def __del__(self):
                        pass

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method value must declare self or be marked @staticmethod",
        ):
            compile_source("""
                class Bad:
                    @interface
                    def value() -> int64: ...

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function f has open return type",
        ):
            compile_source("""
                @interface
                def f(x: int64):
                    return x

                def main() -> int64:
                    return f(1)
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method f has open return type",
        ):
            compile_source("""
                class Bad:
                    @interface
                    def f(self):
                        return 1

                def main() -> int64:
                    bad = Bad()
                    return bad.f()
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method version has open return type",
        ):
            compile_source("""
                class Bad:
                    @staticmethod
                    @interface
                    def version():
                        return 1

                def main() -> int64:
                    return Bad.version()
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "@const and @staticmethod cannot be combined on class method f",
        ):
            compile_source("""
                class Bad:
                    @const
                    @staticmethod
                    @interface
                    def f() -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "@const and @staticmethod cannot be combined on class method f",
        ):
            compile_source("""
                class Bad:
                    @staticmethod
                    @const
                    @interface
                    def f() -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)

    def test_module_interface_function_rejects_open_and_signature_only_declarations(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function f has open parameter x",
        ):
            compile_source("""
                @interface
                def f(x) -> int64:
                    return 1

                def main() -> int64:
                    return f(1)
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "@interface cannot decorate generic function f",
        ):
            compile_source("""
                @interface
                def f[T](x: T) -> T:
                    return x

                def main() -> int64:
                    return f(1)
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function f cannot use \\*args or \\*\\*kwargs",
        ):
            compile_source("""
                @interface
                def f(*xs: int64) -> int64:
                    return 0

                def main() -> int64:
                    return f(1)
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function f cannot use \\*args or \\*\\*kwargs",
        ):
            compile_source("""
                @interface
                def f(**xs: int64) -> int64:
                    return 0

                def main() -> int64:
                    return f(x=1)
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function f is signature-only and has no implementation",
        ):
            compile_source("""
                @interface
                def f(x: int64) -> int64: ...

                def main() -> int64:
                    return f(1)
            """)

    def test_module_interface_function_default_argument_must_match_closed_type(self):
        module, ir = compile_source("""
            @interface
            def f(x: int64 = 41) -> int64:
                return x + 1

            def main() -> int64:
                return f()
        """)

        self.assertTrue(function(module, "f").is_interface_abi)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign str to int64"):
            compile_source("""
                @interface
                def f(x: int64 = "bad") -> int64:
                    return x

                def main() -> int64:
                    return 0
            """)

    def test_interface_decorator_rejects_local_function(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "@interface decorator is not supported on local function f",
        ):
            compile_source("""
                def main() -> int64:
                    @interface
                    def f(x: int64) -> int64:
                        return x
                    return f(1)
            """)

    def test_interface_signature_rejects_nested_open_vref_target(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Readable interface uses associated types in method signatures without complete defaults or explicit runtime bindings",
        ):
            compile_source("""
                class Readable:
                    type Item

                    @interface
                    def get(self) -> Item: ...

                class Consumer:
                    @interface
                    def use(self, x: vref[Readable]) -> int64: ...

                def main() -> int64:
                    return 0
            """)

        module, ir = compile_source("""
            class Readable:
                type Item

                @interface
                def get(self) -> Item: ...

            class Consumer:
                @interface
                def use(self, x: vref[Readable[Item = int64]]) -> int64: ...

            def main() -> int64:
                return 0
        """)

        self.assertIsNotNone(function(module, "main"))

    def test_module_interface_function_uses_closed_class_value_abi(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function take parameter x has closed ABI type",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                @interface
                def take(x: Base) -> int64:
                    return 1

                def main() -> int64:
                    return take(Derived())
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function make return type has closed ABI type",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                @interface
                def make() -> Base:
                    return Derived()

                def main() -> int64:
                    return 0
            """)

    def test_module_interface_overload_preserves_closed_abi_and_decorator_order(self):
        module, ir = compile_source("""
            @interface
            def value_a(x: int64) -> int64:
                return x + 1

            @overload
            @interface
            def value_a(x: str) -> int64:
                return len(x) + 40

            @interface
            def value_b(x: int64) -> int64:
                return x + 1

            @interface
            @overload
            def value_b(x: str) -> int64:
                return len(x) + 40

            def main() -> int64:
                return value_a(1) + value_a("x") + value_b(1) + value_b("x")
        """)

        overloads = [
            decl for decl in module.declarations
            if getattr(decl, "source_name", None) in {"value_a", "value_b"}
        ]
        self.assertEqual(len(overloads), 4)
        self.assertTrue(all(getattr(decl, "is_interface_abi", False) for decl in overloads))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 86)

    def test_module_interface_overload_rejects_return_only_signature(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function value cannot overload by return type only",
        ):
            compile_source("""
                @interface
                def value(x: int64) -> int64:
                    return x

                @overload
                @interface
                def value(x: int64) -> str:
                    return "x"

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function value has duplicate closed ABI signature",
        ):
            compile_source("""
                @interface
                def value(x: int64) -> int64:
                    return x

                @overload
                @interface
                def value(x: int64) -> int64:
                    return x + 1

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function value has duplicate closed ABI signature",
        ):
            compile_source("""
                @interface
                def value(x: int64 = 1) -> int64:
                    return x

                @overload
                @interface
                def value(x: int64 = 2) -> int64:
                    return x + 1

                def main() -> int64:
                    return 0
            """)

    def test_module_interface_overload_uses_closed_class_value_abi(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function take parameter x has closed ABI type",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                @interface
                def take(x: Base) -> int64:
                    return 1

                @overload
                @interface
                def take(x: int64) -> int64:
                    return x

                def main() -> int64:
                    return take(Derived())
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface function make return type has closed ABI type",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                @interface
                def make(flag: bool) -> Base:
                    return Derived()

                @overload
                @interface
                def make(x: int64) -> int64:
                    return x

                def main() -> int64:
                    return make(1)
            """)

    def test_module_interface_function_value_rejects_unstable_class_callable_abi(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "by-value class callable parameter Unresolved\\(Base\\) has no stable interface function value ABI",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                @interface
                def take(x: Base) -> int64:
                    return 1

                def main() -> int64:
                    fn: callable[[Base], int64] = take
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "by-value class callable return Unresolved\\(Base\\) has no stable interface function value ABI",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                @interface
                def make() -> Base:
                    return Base()

                def main() -> int64:
                    fn: callable[[], Base] = make
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "ref\\[Unresolved\\(Base\\)\\] callable parameter has no stable interface function value ABI",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                @interface
                def take(x: ref[Base]) -> int64:
                    return 1

                def main() -> int64:
                    fn: callable[[ref[Base]], int64] = take
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "cref\\[Unresolved\\(Base\\)\\] callable parameter has no stable interface function value ABI",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                @interface
                def take(x: cref[Base]) -> int64:
                    return 1

                def main() -> int64:
                    fn: callable[[cref[Base]], int64] = take
                    return 0
            """)

    def test_module_interface_function_value_accepts_primitive_callable_abi(self):
        module, ir = compile_source("""
            @interface
            def inc(x: int64) -> int64:
                return x + 1

            def main() -> int64:
                fn: callable[[int64], int64] = inc
                return fn(41)
        """)

        self.assertTrue(function(module, "inc").is_interface_abi)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_module_interface_function_value_accepts_vref_class_callable_abi(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                @interface
                def value(self) -> int64:
                    return 1

            class Derived(Base):
                def __init__(self):
                    pass

                def value(self) -> int64:
                    return 42

            @interface
            def take(x: vref[Base]) -> int64:
                return x.value()

            def main() -> int64:
                fn: callable[[vref[Base]], int64] = take
                d = Derived()
                return fn(vref[Base](d))
        """)

        self.assertTrue(function(module, "take").is_interface_abi)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_module_interface_function_value_accepts_variant_class_callable_abi(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                def value(self) -> int64:
                    return 41

            @interface
            def take(x: variant[Base, None]) -> int64:
                if isinstance(x, Base):
                    return x.value() + 1
                return 0

            def main() -> int64:
                fn: callable[[variant[Base, None]], int64] = take
                return fn(Base())
        """)

        self.assertTrue(function(module, "take").is_interface_abi)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                def value(self) -> int64:
                    return 41

            @interface
            def make(flag: bool) -> variant[Base, None]:
                if flag:
                    return Base()
                return None

            def main() -> int64:
                fn: callable[[bool], variant[Base, None]] = make
                value = fn(True)
                if isinstance(value, Base):
                    return value.value() + 1
                return 0
        """)

        self.assertTrue(function(module, "make").is_interface_abi)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_vref_interface_accepts_closed_type_object_param_and_return(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class TypeConsumer:
                @interface
                def accept(self, t: type[Base]) -> int64: ...

                @interface
                def provide(self) -> type[Base]: ...

            class Impl:
                def __init__(self):
                    pass

                def accept(self, t: type[Base]) -> int64:
                    return 42

                def provide(self) -> type[Base]:
                    return Base

            def vref_type_object_param() -> int64:
                impl = Impl()
                iface = vref[TypeConsumer](impl)
                t = iface.provide()
                value = t()
                return iface.accept(Base) + 1

            def main() -> int64:
                return vref_type_object_param()
        """)

        self.assertIn("__cy_vtable_Impl_as_TypeConsumer", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_type_object_param"), 43)

    def test_vref_instantiates_duck_actual_method_from_interface_slot(self):
        module, ir = compile_source("""
            class Formatter:
                @interface
                def format(self, x: int64) -> int64: ...

            class Plain:
                def __init__(self):
                    pass

                def format(self, x):
                    return x + 1

            def dyn(x: vref[Formatter]) -> int64:
                return x.format(41)

            def main() -> int64:
                p = Plain()
                return dyn(vref[Formatter](p))
        """)

        self.assertIn("__iface_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_duck_actual_slot"), 42)

    def test_interface_overload_slot_requires_overload_marker(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Formatter interface method value overload must be marked @overload",
        ):
            compile_source("""
                class Formatter:
                    @interface
                    def value(self, x: int64) -> int64: ...

                    @interface
                    def value(self, x: bool) -> int64: ...

                def main() -> int64:
                    return 0
            """)
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Derived interface method value overload must be marked @overload",
        ):
            compile_source("""
                class Base:
                    @interface
                    def value(self, x: int64) -> int64: ...

                class Derived(Base):
                    @interface
                    def value(self, x: bool) -> int64: ...

                def main() -> int64:
                    return 0
            """)
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Both inherited interface method value overload must be marked @overload",
        ):
            compile_source("""
                class Left:
                    @interface
                    def value(self, x: int64) -> int64: ...

                class Right:
                    @interface
                    def value(self, x: str) -> int64: ...

                class Both(Left, Right):
                    def __init__(self):
                        pass

                def main() -> int64:
                    return 0
            """)

        module, ir = compile_source("""
            class Base:
                @interface
                def value(self, x: int64) -> int64: ...

            class Derived(Base):
                @interface
                def value(self, x: int64) -> int64: ...

                @overload
                @interface
                def value(self, x: bool) -> int64: ...

            def main() -> int64:
                return 0
        """)

        self.assertIsNotNone(function(module, "main"))

        module, ir = compile_source("""
            class Left:
                @interface
                def value(self, x: int64) -> int64: ...

            class Right:
                @overload
                @interface
                def value(self, x: str) -> int64: ...

            class Both(Left, Right):
                def __init__(self):
                    pass

                def value(self, x) -> int64:
                    return 21

            def inherited_interface_overload_order() -> int64:
                both = Both()
                dyn = vref[Both](both)
                return dyn.value(1) + dyn.value("x")

            def main() -> int64:
                return inherited_interface_overload_order()
        """)

        self.assertRegex(
            ir,
            llvm_symbol_pattern("__cy_vtable_Both_as_Both_clean_slots")
            + r" = internal constant \[2 x ptr\] "
            + r"\[ptr "
            + llvm_symbol_pattern("__cy_vref_clean_wrap_Both_as_Left_value")
            + r".*, ptr "
            + llvm_symbol_pattern("__cy_vref_clean_wrap_Both_as_Right_value"),
        )
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "inherited_interface_overload_order"), 42)

    def test_derived_interface_same_signature_overrides_slot_without_adding_slot(self):
        module, ir = compile_source("""
            class Base:
                @interface
                def value(self) -> int64:
                    return 1

            class Child(Base):
                @interface
                def value(self) -> int64:
                    return 2

            def main() -> int64:
                item = Child()
                return vref[Child](item).value()
        """)

        self.assertRegex(
            ir,
            llvm_symbol_pattern("__cy_vtable_Child_as_Child")
            + r" = internal constant \{ ptr, ptr, i64, i64 \} .* i64 1,",
        )
        self.assertIn("__cy_vref_clean_wrap_Child_as_Child_Child__value", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "derived_interface_override_slot"), 2)

    def test_interface_overload_slot_requires_overload_marker_for_static_interface(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class StaticDerived interface method version overload must be marked @overload",
        ):
            compile_source("""
                class StaticBase:
                    @staticmethod
                    @interface
                    def version(x: int64) -> int64:
                        return x

                class StaticDerived(StaticBase):
                    @staticmethod
                    @interface
                    def version(x: bool) -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)

        module, ir = compile_source("""
            class StaticBase:
                @staticmethod
                @interface
                def version(x: int64) -> int64:
                    return x

            class StaticDerived(StaticBase):
                @staticmethod
                @interface
                def version(x: int64) -> int64:
                    return x + 1

                @staticmethod
                @overload
                @interface
                def version(x: bool) -> int64:
                    return 1

            def static_interface_inherited_overload() -> int64:
                return StaticDerived.version(41) + StaticDerived.version(True)

            def main() -> int64:
                return static_interface_inherited_overload()
        """)

        self.assertIsNotNone(function(module, "static_interface_inherited_overload"))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "static_interface_inherited_overload"), 43)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "class ReturnOnly interface method value cannot overload by return type only",
        ):
            compile_source("""
                class ReturnOnly:
                    @interface
                    def value(self, x: int64) -> int64: ...

                    @overload
                    @interface
                    def value(self, x: int64) -> str: ...

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "class ReturnDerived interface method value cannot overload by return type only",
        ):
            compile_source("""
                class ReturnBase:
                    @interface
                    def value(self, x: int64) -> int64: ...

                class ReturnDerived(ReturnBase):
                    @overload
                    @interface
                    def value(self, x: int64) -> str: ...

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Duplicate interface method value has duplicate closed ABI signature",
        ):
            compile_source("""
                class Duplicate:
                    @interface
                    def value(self, x: int64) -> int64: ...

                    @overload
                    @interface
                    def value(self, x: int64) -> int64: ...

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "class DuplicateStatic interface method value has duplicate closed ABI signature",
        ):
            compile_source("""
                class DuplicateStatic:
                    @staticmethod
                    @interface
                    def value(x: int64) -> int64: ...

                    @overload
                    @staticmethod
                    @interface
                    def value(x: int64) -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_vref_instantiates_generic_actual_method_for_overload_slots(self):
        module, ir = compile_source("""
            class Formatter:
                @interface
                def value(self, x: int64) -> int64: ...

                @interface
                @overload
                def value(self, x: bool) -> int64: ...

            class GenericFormatter:
                def __init__(self):
                    pass

                def value[T](self, x: T) -> int64:
                    return 21

            def dyn(x: vref[Formatter]) -> int64:
                return x.value(3) + x.value(True)

            def vref_generic_actual_slot() -> int64:
                f = GenericFormatter()
                return dyn(vref[Formatter](f))

            def main() -> int64:
                return vref_generic_actual_slot()
        """)

        self.assertIn("__iface_", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_generic_actual_slot"), 42)

    def test_soft_interface_overload_slots_fill_independently(self):
        module, ir = compile_source("""
            class Formatter:
                @interface
                def value(self, x: int64) -> int64: ...

                @overload
                @interface
                def value(self, x: bool) -> int64: ...

            class PartialFormatter:
                def __init__(self):
                    pass

                def value(self, x: int64) -> int64:
                    return x + 1

            def soft_interface_partial_overload_slot() -> int64:
                formatter = PartialFormatter()
                return vref[Formatter](formatter).value(41)

            def main() -> int64:
                return soft_interface_partial_overload_slot()
        """)

        self.assertIn("__cy_vtable_PartialFormatter_as_Formatter", ir)
        self.assertIn("__cy_vref_clean_wrap_PartialFormatter_as_Formatter_value", ir)
        self.assertIn("__cy_clean_unimplemented_PartialFormatter_as_Formatter_value_value", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "soft_interface_partial_overload_slot"), 42)

    def test_class_interface_default_is_inherited_not_structural(self):
        module, ir = compile_source("""
            class Named:
                @interface
                def name(self) -> int64:
                    return 7

            class User(Named):
                def __init__(self):
                    pass

            def inherited_interface_default() -> int64:
                user = User()
                return user.name() + vref[Named](user).name()

            def main() -> int64:
                return inherited_interface_default()
        """)

        self.assertIn("__cy_vref_clean_wrap_User_as_Named", ir)
        self.assertRegex(ir, llvm_call_pattern("Named__name"))
        named_ir = ir_function(ir, "Named__name")
        caller_ir = ir_function(ir, "inherited_interface_default")
        self.assertNotIn("__cy_legacy_exc_state", named_ir)
        self.assertNotIn("call_exc_flag", named_ir)
        self.assertNotIn("__cy_legacy_exc_state", caller_ir)
        self.assertNotIn("call_exc_flag", caller_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "inherited_interface_default"), 14)

        module, ir = compile_source("""
            class Named:
                @interface
                def name(self) -> int64:
                    return 7

            class User:
                def __init__(self):
                    pass

            def structural_missing_default() -> int64:
                user = User()
                return vref[Named](user).name()

            def main() -> int64:
                return 0
        """)

        self.assertIn("__cy_clean_unimplemented_User_as_Named_name", ir)

    def test_generic_interface_target_must_be_closed(self):
        module, ir = compile_source("""
            class Consumer[T](Protocol):
                @interface
                def consume(self, x: T) -> int64: ...

            class IntConsumer(Consumer[int64]):
                def __init__(self):
                    pass

                def consume(self, x: int64) -> int64:
                    return x + 1

            def generic_interface_vref() -> int64:
                consumer = IntConsumer()
                return vref[Consumer[int64]](consumer).consume(41)

            def main() -> int64:
                return generic_interface_vref()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_interface_vref"), 42)

        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Consumer[T](Protocol):
                    @interface
                    def consume(self, x: T) -> int64: ...

                class IntConsumer(Consumer[int64]):
                    def __init__(self):
                        pass

                    def consume(self, x: int64) -> int64:
                        return x + 1

                def main() -> int64:
                    consumer = IntConsumer()
                    return vref[Consumer](consumer).consume(41)
            """)
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Consumer[T](Protocol):
                    @interface
                    def consume(self, x: list[T]) -> int64: ...

                class IntConsumer(Consumer[int64]):
                    def __init__(self):
                        pass

                    def consume(self, x: list[int64]) -> int64:
                        return len(x)

                def main() -> int64:
                    consumer = IntConsumer()
                    return vref[Consumer](consumer).consume([1, 2])
            """)

    def test_generic_interface_target_uses_default_type_arguments(self):
        module, ir = compile_source("""
            class Consumer[T = int64](Protocol):
                @interface
                def consume(self, x: list[T]) -> int64: ...

            class IntConsumer(Consumer[int64]):
                def __init__(self):
                    pass

                def consume(self, x: list[int64]) -> int64:
                    return len(x)

            def dyn(x: vref[Consumer]) -> int64:
                return x.consume([1, 2, 3])

            def generic_interface_default_target() -> int64:
                consumer = IntConsumer()
                return dyn(vref[Consumer](consumer))

            def main() -> int64:
                return generic_interface_default_target()
        """)

        self.assertIn("__cy_vtable_IntConsumer_as_Consumer__int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_interface_default_target"), 3)

    def test_associated_type_interface_overload_preserves_keyed_slot_names(self):
        module, ir = compile_source("""
            class Parser(Protocol):
                type Item

                @interface
                def parse(self, x: Item) -> int64: ...

                @overload
                @interface
                def parse(self, x: str) -> int64: ...

            class Impl(Parser[Item = int64]):
                def __init__(self):
                    pass

                def parse(self, x) -> int64:
                    return 21

            def associated_interface_overload() -> int64:
                parser = Impl()
                dyn = vref[Parser[Item = int64]](parser)
                return dyn.parse(1) + dyn.parse("x")

            def main() -> int64:
                return associated_interface_overload()
        """)

        self.assertIn("__cy_vref_clean_wrap_Impl_as_Parser__Item_int64_Parser__Item_int64__parse__ov1", ir)
        self.assertIn("__cy_vref_clean_wrap_Impl_as_Parser__Item_int64_Parser__Item_int64__parse__ov2", ir)
        self.assertRegex(
            ir,
            llvm_symbol_pattern("__cy_vtable_Impl_as_Parser__Item_int64_clean_slots")
            + r" = internal constant \[2 x ptr\] "
            + r"\[ptr "
            + llvm_symbol_pattern("__cy_vref_clean_wrap_Impl_as_Parser__Item_int64_Parser__Item_int64__parse__ov1_slot_39cb5e02bf4ab794")
            + r", ptr "
            + llvm_symbol_pattern("__cy_vref_clean_wrap_Impl_as_Parser__Item_int64_Parser__Item_int64__parse__ov2_slot_3d36b59a2a233cc7"),
        )
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "associated_interface_overload"), 42)

    def test_associated_type_binding_order_does_not_change_vtable_identity(self):
        module, ir = compile_source("""
            class Parser(Protocol):
                type Item
                type Error

                @interface
                def parse(self, x: Item) -> variant[Item, Error]: ...

            class Impl(Parser[Item = int64, Error = str]):
                def __init__(self):
                    pass

                def parse(self, x: int64) -> variant[int64, str]:
                    return x + 1

            def call_item_first(x: vref[Parser[Item = int64, Error = str]]) -> int64:
                value = x.parse(20)
                match value:
                    case int64 as n:
                        return n
                    case str:
                        return 0

            def call_error_first(x: vref[Parser[Error = str, Item = int64]]) -> int64:
                value = x.parse(21)
                match value:
                    case int64 as n:
                        return n
                    case str:
                        return 0

            def main() -> int64:
                impl = Impl()
                return call_item_first(vref[Parser[Item = int64, Error = str]](impl)) + call_error_first(vref[Parser[Error = str, Item = int64]](impl))
        """)

        self.assertIn("__cy_vtable_Impl_as_Parser__Error_str__Item_int64", ir)
        self.assertNotIn("__cy_vtable_Impl_as_Parser__Item_int64__Error_str", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "associated_type_binding_order"), 43)

    def test_interface_by_value_class_param_requires_exact_storage(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class Derived(Base):
                def __init__(self):
                    pass

            class Formatter(Protocol):
                @interface
                def format(self, x: Base) -> int64: ...

            class Impl(Formatter):
                def __init__(self):
                    pass

                def format(self, x: Base) -> int64:
                    return 7

            def exact_interface_class_arg() -> int64:
                fmt = Impl()
                base = Base()
                return vref[Formatter](fmt).format(base)

            def main() -> int64:
                return exact_interface_class_arg()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "exact_interface_class_arg"), 7)

        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Formatter(Protocol):
                    @interface
                    def format(self, x: Base) -> int64: ...

                class Impl(Formatter):
                    def __init__(self):
                        pass

                    def format(self, x: Base) -> int64:
                        return 7

                def main() -> int64:
                    fmt = Impl()
                    derived = Derived()
                    return vref[Formatter](fmt).format(derived)
            """)

    def test_interface_vref_class_param_accepts_explicit_dynamic_derived(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                @interface
                def value(self) -> int64:
                    return 1

            class Derived(Base):
                def __init__(self):
                    pass

                def value(self) -> int64:
                    return 5

            class Formatter(Protocol):
                @interface
                def format(self, x: vref[Base]) -> int64: ...

            class Impl(Formatter):
                def __init__(self):
                    pass

                def format(self, x: vref[Base]) -> int64:
                    return x.value() + 2

            def interface_vref_class_arg() -> int64:
                fmt = Impl()
                item = Derived()
                return vref[Formatter](fmt).format(vref[Base](item))

            def main() -> int64:
                return interface_vref_class_arg()
        """)

        self.assertIn("__cy_vtable_Derived_as_Base", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_vref_class_arg"), 7)

    def test_interface_cref_class_param_accepts_explicit_base_view(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.left = 1

            class Base:
                def __init__(self):
                    self.base = 10

                @const
                def value(self) -> int64:
                    return self.base

            class Derived(Left, Base):
                def __init__(self):
                    self.left = 2
                    self.base = 40

            class Formatter(Protocol):
                @interface
                def format(self, x: cref[Base]) -> int64: ...

            class Impl(Formatter):
                def __init__(self):
                    pass

                def format(self, x: cref[Base]) -> int64:
                    return x.value() + 2

            def interface_cref_class_arg() -> int64:
                fmt = Impl()
                item = Derived()
                return vref[Formatter](fmt).format(item)

            def main() -> int64:
                return interface_cref_class_arg()
        """)

        self.assertIn("__cy_vtable_Impl_as_Formatter", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_cref_class_arg"), 42)

    def test_interface_ref_class_param_accepts_explicit_base_view(self):
        module, ir = compile_source("""
            class Left:
                def __init__(self):
                    self.left = 1

            class Base:
                def __init__(self):
                    self.base = 10

                def value(self) -> int64:
                    return self.base

            class Derived(Left, Base):
                def __init__(self):
                    self.left = 2
                    self.base = 40

            class Formatter(Protocol):
                @interface
                def bump(self, x: ref[Base]) -> int64: ...

            class Impl(Formatter):
                def __init__(self):
                    pass

                def bump(self, x: ref[Base]) -> int64:
                    x.base = x.base + 2
                    return x.value()

            def interface_ref_class_arg() -> int64:
                fmt = Impl()
                item = Derived()
                changed = vref[Formatter](fmt).bump(ref(item))
                return changed + item.value()

            def main() -> int64:
                return interface_ref_class_arg()
        """)

        self.assertIn("__cy_vtable_Impl_as_Formatter", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_ref_class_arg"), 84)

    def test_interface_variant_class_param_uses_exact_closed_member(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.value = 3

            class Derived(Base):
                def __init__(self):
                    self.value = 7

            class Formatter(Protocol):
                @interface
                def format(self, x: variant[Base, Derived]) -> int64: ...

            class Impl(Formatter):
                def __init__(self):
                    pass

                def format(self, x: variant[Base, Derived]) -> int64:
                    if isinstance(x, Derived):
                        return 40
                    return 2

            def interface_variant_class_arg() -> int64:
                impl = Impl()
                item = Derived()
                return vref[Formatter](impl).format(item)

            def main() -> int64:
                return interface_variant_class_arg()
        """)

        self.assertIn("__cy_vtable_Impl_as_Formatter", ir)
        ret = next(stmt for stmt in function(module, "interface_variant_class_arg").body if isinstance(stmt, HirReturn))
        self.assertEqual(ret.value.args[0].selected_index, 1)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_variant_class_arg"), 40)

    def test_interface_variant_class_param_rejects_derived_slicing(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "variant interface parameters require the selected member to have exact closed storage",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Other:
                    def __init__(self):
                        pass

                class Formatter(Protocol):
                    @interface
                    def format(self, x: variant[Base, Other]) -> int64: ...

                class Impl(Formatter):
                    def __init__(self):
                        pass

                    def format(self, x: variant[Base, Other]) -> int64:
                        return 1

                def main() -> int64:
                    impl = Impl()
                    item = Derived()
                    return vref[Formatter](impl).format(item)
            """)

    def test_interface_variant_class_return_uses_exact_closed_member(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    self.value = 3

            class Derived(Base):
                def __init__(self):
                    self.value = 7

            class Factory:
                @interface
                def make(self) -> variant[Base, Derived]:
                    return Derived()

            def interface_variant_class_return() -> int64:
                factory = Factory()
                value = vref[Factory](factory).make()
                if isinstance(value, Derived):
                    return 40
                return 2

            def main() -> int64:
                return interface_variant_class_return()
        """)

        factory = next(decl for decl in module.declarations if isinstance(decl, HirClass) and decl.name == "Factory")
        make = next(member for member in factory.members if isinstance(member, HirFunction) and member.source_name == "make")
        ret = next(stmt for stmt in make.body if isinstance(stmt, HirReturn))
        self.assertEqual(ret.value.selected_index, 1)
        self.assertIn("__cy_vtable_Factory_as_Factory", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_variant_class_return"), 40)

    def test_interface_variant_class_return_rejects_derived_slicing(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "variant interface values require the selected member to have exact closed storage",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Other:
                    def __init__(self):
                        pass

                class Factory:
                    @interface
                    def make(self) -> variant[Base, Other]:
                        return Derived()

                def main() -> int64:
                    return 0
            """)

    def test_interface_optional_class_return_uses_closed_variant_semantics(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class Maybe:
                @interface
                def make(self, flag: bool) -> optional[Base]: ...

            class Impl:
                def __init__(self):
                    pass

                def make(self, flag: bool) -> optional[Base]:
                    if flag:
                        return Base()
                    return None

            def main() -> int64:
                impl = Impl()
                value = vref[Maybe](impl).make(True)
                if isinstance(value, Base):
                    return 42
                return 0
        """)

        self.assertIn("__cy_vtable_Impl_as_Maybe", ir)
        self.assertIn("Impl__make__iface_", ir)
        self.assertEqual(execute_linked_main_returncode(ir), 42)

    def test_interface_optional_class_return_rejects_derived_slicing(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

            class Derived(Base):
                def __init__(self):
                    pass

            class Maybe:
                @interface
                def make(self) -> optional[Base]: ...

            class Impl:
                def __init__(self):
                    pass

                def make(self) -> optional[Base]:
                    return Derived()

            def main() -> int64:
                impl = Impl()
                value = vref[Maybe](impl).make()
                return 0
        """)

        self.assertIn("__cy_clean_unimplemented_Impl_as_Maybe_make", ir)
        self.assertNotEqual(execute_linked_main_returncode(ir), 0)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Impl has unimplemented hard protocol requirement\\(s\\) for constructor call: make",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Maybe(Protocol):
                    @interface
                    def make(self) -> optional[Base]: ...

                class Impl(Maybe):
                    def make(self) -> optional[Base]:
                        return Derived()

                def main() -> int64:
                    impl = Impl()
                    value = vref[Maybe](impl).make()
                    return 0
            """)

    def test_interface_array_param_uses_closed_value_abi(self):
        module, ir = compile_source("""
            class Sum:
                @interface
                def total(self, xs: array[int64, 3]) -> int64: ...

            class Impl:
                def __init__(self):
                    pass

                def total(self, xs: array[int64, 3]) -> int64:
                    return xs[0] + xs[1] + xs[2]

            def main() -> int64:
                impl = Impl()
                xs: array[int64, 3] = array[int64, 3]([10, 20, 12])
                return vref[Sum](impl).total(xs)
        """)

        self.assertIn("__cy_vtable_Impl_as_Sum", ir)
        self.assertIn("Impl__total", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_interface_array_signature_rejects_open_element_type(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method total has open parameter xs: union constraints are not closed ABI types",
        ):
            compile_source("""
                class Bad:
                    @interface
                    def total(self, xs: array[int64 | str, 3]) -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_interface_container_params_use_closed_value_abi(self):
        module, ir = compile_source("""
            class Consumer:
                @interface
                def take_tuple(self, p: tuple[int64, int64]) -> int64: ...

                @interface
                def take_dict(self, d: dict[int64, int64]) -> int64: ...

                @interface
                def take_set(self, s: set[int64]) -> int64: ...

            class Impl:
                def __init__(self):
                    pass

                def take_tuple(self, p: tuple[int64, int64]) -> int64:
                    return p[0] + p[1]

                def take_dict(self, d: dict[int64, int64]) -> int64:
                    return d[1]

                def take_set(self, s: set[int64]) -> int64:
                    return len(s)

            def main() -> int64:
                impl = Impl()
                p: tuple[int64, int64] = (20, 10)
                d: dict[int64, int64] = {1: 9}
                s: set[int64] = {1, 2, 3}
                view = vref[Consumer](impl)
                return view.take_tuple(p) + view.take_dict(d) + view.take_set(s)
        """)

        self.assertIn("__cy_vtable_Impl_as_Consumer", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 42)

    def test_interface_container_signature_rejects_open_element_types(self):
        cases = [
            "tuple[int64 | str, int64]",
            "dict[int64 | str, int64]",
            "dict[int64, int64 | str]",
            "set[int64 | str]",
        ]
        for typ in cases:
            with self.subTest(typ=typ):
                with self.assertRaisesRegex(
                    ModuleLoadError,
                    "Interface method take has open parameter x: union constraints are not closed ABI types",
                ):
                    compile_source(f"""
                        class Bad:
                            @interface
                            def take(self, x: {typ}) -> int64: ...

                        def main() -> int64:
                            return 0
                    """)

    def test_hard_protocol_interface_variant_return_instantiates_closed_slot(self):
        module, ir = compile_source("""
            class Base:
                @interface
                def value(self) -> int64:
                    return 10

            class Derived(Base):
                def value(self) -> int64:
                    return 20

            class Factory(Protocol):
                @interface
                def make(self) -> variant[Base, Derived]: ...

            class Impl(Factory):
                def make(self) -> variant[Base, Derived]:
                    return Derived()

            def hard_protocol_interface_variant_return() -> int64:
                factory = Impl()
                value = vref[Factory](factory).make()
                if isinstance(value, Derived):
                    return value.value()
                return 1

            def main() -> int64:
                return hard_protocol_interface_variant_return()
        """)

        impl = next(decl for decl in module.declarations if isinstance(decl, HirClass) and decl.name == "Impl")
        make = next(
            member for member in impl.members
            if isinstance(member, HirFunction) and getattr(member, "_interface_slot_instance", False)
        )
        ret = next(stmt for stmt in make.body if isinstance(stmt, HirReturn))
        self.assertEqual(ret.value.selected_index, 1)
        self.assertIn("__cy_vtable_Impl_as_Factory", ir)
        clean_wrapper = ir_function(ir, "__cy_vref_clean_wrap_Impl_as_Factory_make")
        self.assertIn("Impl__make__iface_", clean_wrapper)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_interface_variant_return"), 20)

    def test_hard_protocol_interface_variant_return_instantiates_constraint_return(self):
        module, ir = compile_source("""
            class Base:
                @interface
                def value(self) -> int64:
                    return 10

            class Derived(Base):
                def value(self) -> int64:
                    return 20

            class Factory(Protocol):
                @interface
                def make(self) -> variant[Base, Derived]: ...

            class Impl(Factory):
                def make(self) -> Base:
                    return Derived()

            def hard_protocol_interface_constraint_return() -> int64:
                factory = Impl()
                value = vref[Factory](factory).make()
                if isinstance(value, Derived):
                    return value.value()
                return 1

            def main() -> int64:
                return hard_protocol_interface_constraint_return()
        """)

        impl = next(decl for decl in module.declarations if isinstance(decl, HirClass) and decl.name == "Impl")
        make = next(
            member for member in impl.members
            if isinstance(member, HirFunction) and getattr(member, "_interface_slot_instance", False)
        )
        self.assertTrue(getattr(make, "_interface_slot_requires_wrapper", False))
        ret = next(stmt for stmt in make.body if isinstance(stmt, HirReturn))
        self.assertEqual(ret.value.selected_index, 1)
        clean_wrapper = ir_function(ir, "__cy_vref_clean_wrap_Impl_as_Factory_make")
        self.assertIn("Impl__make__iface_", clean_wrapper)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_interface_constraint_return"), 20)

    def test_hard_protocol_interface_variant_return_rejects_derived_slicing(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Impl has unimplemented hard protocol requirement\\(s\\) for constructor call: make",
        ):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Derived(Base):
                    def __init__(self):
                        pass

                class Other:
                    def __init__(self):
                        pass

                class Factory(Protocol):
                    @interface
                    def make(self) -> variant[Base, Other]: ...

                class Impl(Factory):
                    def make(self) -> variant[Base, Other]:
                        return Derived()

                def main() -> int64:
                    factory = Impl()
                    return 0
            """)

    def test_soft_interface_variant_return_instantiates_closed_slot(self):
        module, ir = compile_source("""
            class Base:
                @interface
                def value(self) -> int64:
                    return 10

            class Derived(Base):
                def value(self) -> int64:
                    return 20

            class Factory:
                @interface
                def make(self) -> variant[Base, Derived]: ...

            class Impl:
                def make[T](self) -> T:
                    return Derived()

            def soft_interface_variant_return() -> int64:
                factory = Impl()
                value = vref[Factory](factory).make()
                if isinstance(value, Derived):
                    return value.value()
                return 1

            def main() -> int64:
                return soft_interface_variant_return()
        """)

        self.assertIn("__iface_", ir)
        self.assertIn("__cy_vtable_Impl_as_Factory", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "soft_interface_variant_return"), 20)

    def test_soft_interface_variant_return_mismatch_uses_trap_slot(self):
        module, ir = compile_source("""
            class Base:
                @interface
                def value(self) -> int64:
                    return 10

            class Derived(Base):
                def value(self) -> int64:
                    return 20

            class Other:
                def __init__(self):
                    pass

            class Factory:
                @interface
                def make(self) -> variant[Base, Other]: ...

            class Impl:
                def make(self) -> variant[Base, Other]:
                    return Derived()

            def main() -> int64:
                factory = Impl()
                vref[Factory](factory).make()
                return 0
        """)

        self.assertIn("__cy_clean_unimplemented_Impl_as_Factory_make", ir)
        self.assertNotIn("__cy_vref_wrap_Impl_as_Factory_Factory__make", ir)
        self.assertNotEqual(execute_linked_main_returncode(ir), 0)

    def test_interface_callable_param_uses_closed_runtime_callable_abi(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            class Runner(Protocol):
                @interface
                def run(self, f: callable[[int64], int64]) -> int64: ...

            class Impl(Runner):
                def __init__(self):
                    pass

                def run(self, f: callable[[int64], int64]) -> int64:
                    return f(41)

            def interface_callable_arg() -> int64:
                impl = Impl()
                return vref[Runner](impl).run(inc)

            def main() -> int64:
                return interface_callable_arg()
        """)

        self.assertIn("__cy_vtable_Impl_as_Runner", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_callable_arg"), 42)

    def test_interface_callable_param_rejects_open_union_parameter(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method run has open parameter f: union constraints are not closed ABI types",
        ):
            compile_source("""
                class Runner(Protocol):
                    @interface
                    def run(self, f: callable[[int64 | float64], int64]) -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_interface_callable_param_rejects_open_generic_class_value_parameter(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method run has open parameter f: generic class Box requires type arguments for closed ABI",
        ):
            compile_source("""
                class Box[T]:
                    def __init__(self, value: T):
                        self.value = value

                class Runner(Protocol):
                    @interface
                    def run(self, f: callable[[Box], int64]) -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_interface_callable_param_rejects_by_value_class_callable_abi(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method run has open parameter f: callable by-value class parameters do not have a stable closed interface ABI yet",
        ):
            compile_source("""
                class Box[T = int64]:
                    def __init__(self, value: T):
                        self.value = value

                class Runner(Protocol):
                    @interface
                    def run(self, f: callable[[Box], int64]) -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_interface_callable_param_rejects_ref_class_callable_wrapper_abi(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method run has open parameter f: callable ref/cref class parameters do not have a stable closed interface wrapper ABI yet",
        ):
            compile_source("""
                class Box[T = int64]:
                    def __init__(self, value: T):
                        self.value = value

                class Runner(Protocol):
                    @interface
                    def run(self, f: callable[[ref[Box]], int64]) -> int64: ...

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method run has open parameter f: callable ref/cref class parameters do not have a stable closed interface wrapper ABI yet",
        ):
            compile_source("""
                class Box[T = int64]:
                    def __init__(self, value: T):
                        self.value = value

                class Runner(Protocol):
                    @interface
                    def run(self, f: callable[[cref[Box]], int64]) -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_interface_callable_param_accepts_vref_class_callable_abi(self):
        module, ir = compile_source("""
            class Box[T = int64]:
                @interface
                def value(self) -> T: ...

            class IntBox:
                def __init__(self, value: int64):
                    self.value = value

                def value(self) -> int64:
                    return self.value

            def read(box: vref[Box[int64]]) -> int64:
                return box.value() + 1

            class Runner(Protocol):
                @interface
                def run(self, f: callable[[vref[Box]], int64]) -> int64: ...

            class Impl(Runner):
                def __init__(self):
                    pass

                def run(self, f: callable[[vref[Box[int64]]], int64]) -> int64:
                    return f(vref[Box](IntBox(41)))

            def interface_callable_vref_class_param() -> int64:
                impl = Impl()
                return vref[Runner](impl).run(read)

            def main() -> int64:
                return interface_callable_vref_class_param()
        """)

        self.assertIn("__cy_vtable_Impl_as_Runner", ir)
        self.assertIn("__cy_vtable_IntBox_as_Box__int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_callable_vref_class_param"), 42)

    def test_interface_callable_param_accepts_variant_class_callable_abi(self):
        module, ir = compile_source("""
            class Box[T = int64]:
                def __init__(self, value: T):
                    self.value = value

            def read(box: variant[Box[int64], None]) -> int64:
                match box:
                    case Box[int64] as value:
                        return value.value + 1
                    case None:
                        return 0

            class Runner(Protocol):
                @interface
                def run(self, f: callable[[variant[Box, None]], int64]) -> int64: ...

            class Impl(Runner):
                def __init__(self):
                    pass

                def run(self, f: callable[[variant[Box[int64], None]], int64]) -> int64:
                    return f(Box[int64](41))

            def interface_callable_variant_class_param() -> int64:
                impl = Impl()
                return vref[Runner](impl).run(read)

            def main() -> int64:
                return interface_callable_variant_class_param()
        """)

        self.assertIn("__cy_vtable_Impl_as_Runner", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_callable_variant_class_param"), 42)

    def test_interface_callable_return_uses_closed_runtime_callable_abi(self):
        module, ir = compile_source("""
            def inc(x: int64) -> int64:
                return x + 1

            class Provider(Protocol):
                @interface
                def get(self) -> callable[[int64], int64]: ...

            class Impl(Provider):
                def __init__(self):
                    pass

                def get(self) -> callable[[int64], int64]:
                    return inc

            def interface_callable_return() -> int64:
                impl = Impl()
                f = vref[Provider](impl).get()
                return f(41)

            def main() -> int64:
                return interface_callable_return()
        """)

        self.assertIn("__cy_vtable_Impl_as_Provider", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_callable_return"), 42)

    def test_interface_callable_return_rejects_open_union_parameter(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method get has open return type: union constraints are not closed ABI types",
        ):
            compile_source("""
                class Provider(Protocol):
                    @interface
                    def get(self) -> callable[[int64 | float64], int64]: ...

                def main() -> int64:
                    return 0
            """)

    def test_interface_callable_return_rejects_by_value_class_callable_abi(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "Interface method get has open return type: callable by-value class return types do not have a stable closed interface ABI yet",
        ):
            compile_source("""
                class Box[T = int64]:
                    def __init__(self, value: T):
                        self.value = value

                class Provider(Protocol):
                    @interface
                    def get(self) -> callable[[int64], Box]: ...

                def main() -> int64:
                    return 0
            """)

    def test_hard_protocol_class_rejects_default_method(self):
        with self.assertRaisesRegex(ModuleLoadError, "hard protocol class Named method name must be marked @interface"):
            compile_source("""
                class Named(Protocol):
                    def name(self) -> str:
                        return "default"

                def main() -> int64:
                    return 0
            """)
        with self.assertRaisesRegex(ModuleLoadError, "hard protocol class Named method name must be marked @interface"):
            compile_source("""
                class Named(Protocol):
                    def name(self) -> str: ...

                def main() -> int64:
                    return 0
            """)
        with self.assertRaisesRegex(ModuleLoadError, "hard protocol class Named cannot define default method name"):
            compile_source("""
                class Named(Protocol):
                    @interface
                    def name(self) -> str:
                        return "default"

                def main() -> int64:
                    return 0
            """)
        with self.assertRaisesRegex(ModuleLoadError, "hard protocol class Named cannot define default method version"):
            compile_source("""
                class Named(Protocol):
                    @staticmethod
                    @interface
                    def version() -> int64:
                        return 1

                def main() -> int64:
                    return 0
            """)
        with self.assertRaisesRegex(ModuleLoadError, "hard protocol class Named cannot declare field label"):
            compile_source("""
                class Named(Protocol):
                    label: str

                def main() -> int64:
                    return 0
            """)

    def test_hard_protocol_class_only_inherits_hard_protocol_bases(self):
        module, ir = compile_source("""
            class Named(Protocol):
                @interface
                def name(self) -> str: ...

            class Titled(Named, Protocol):
                @interface
                def title(self) -> str: ...

            def main() -> int64:
                return 0
        """)

        self.assertIsNotNone(function(module, "main"))

        with self.assertRaisesRegex(
            ModuleLoadError,
            "hard protocol class Bad cannot inherit non-protocol base DefaultNamed",
        ):
            compile_source("""
                class DefaultNamed:
                    @interface
                    def name(self) -> str:
                        return "default"

                class Bad(DefaultNamed, Protocol):
                    @interface
                    def title(self) -> str: ...

                def main() -> int64:
                    return 0
            """)

    def test_hard_protocol_class_rejects_type_alias_members(self):
        module, ir = compile_source("""
            class Readable(Protocol):
                type Item = int64

                @interface
                def get(self) -> Item: ...

            def main() -> int64:
                return 0
        """)

        self.assertIsNotNone(function(module, "main"))

        with self.assertRaisesRegex(
            ModuleLoadError,
            "hard protocol class Bad cannot declare type alias MyInt",
        ):
            compile_source("""
                class Bad(Protocol):
                    MyInt = int64

                    @interface
                    def value(self) -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_hard_protocol_subclass_can_remain_abstract_until_instantiated(self):
        module, ir = compile_source("""
            class Named(Protocol):
                @interface
                def name(self) -> str: ...

            class MaybeNamed(Named):
                def __init__(self):
                    pass

            def main() -> int64:
                return 0
        """)

        self.assertIsNotNone(function(module, "main"))
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Named(Protocol):
                    @interface
                    def name(self) -> str: ...

                class MaybeNamed(Named):
                    def __init__(self):
                        pass

                def main() -> int64:
                    x = MaybeNamed()
                    return 0
            """)

    def test_hard_protocol_subclass_rejects_new_until_requirements_implemented(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class MaybeNamed has unimplemented hard protocol requirement\\(s\\) for new: name",
        ):
            compile_source("""
                class Named(Protocol):
                    @interface
                    def name(self) -> str: ...

                class MaybeNamed(Named):
                    def __init__(self):
                        pass

                def main() -> int64:
                    value: ref[MaybeNamed] = new MaybeNamed()
                    del value
                    return 0
            """)

    def test_hard_protocol_subclass_rejects_placement_new_until_requirements_implemented(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class MaybeNamed has unimplemented hard protocol requirement\\(s\\) for placement new: name",
        ):
            compile_source("""
                class Named(Protocol):
                    @interface
                    def name(self) -> str: ...

                class MaybeNamed(Named):
                    def __init__(self):
                        pass

                def main() -> int64:
                    erased: uref = None
                    place: ref[MaybeNamed] = ref[MaybeNamed].unsafe_cast(erased)
                    value: ref[MaybeNamed] = new (place) MaybeNamed()
                    return 0
            """)

    def test_hard_protocol_vref_construction_rejects_missing_requirement(self):
        with self.assertRaisesRegex(ModuleLoadError, "Silent does not implement hard interface requirement\\(s\\) name"):
            compile_source("""
                class Named(Protocol):
                    @interface
                    def name(self) -> str: ...

                class Silent:
                    def __init__(self):
                        pass

                def main() -> int64:
                    value = Silent()
                    return len(vref[Named](value).name())
            """)

    def test_hard_protocol_rejects_signature_mismatch_as_missing_requirement(self):
        with self.assertRaisesRegex(
            ModuleLoadError,
            "class Bad has unimplemented hard protocol requirement\\(s\\) for constructor call: format",
        ):
            compile_source("""
                class Formatter(Protocol):
                    @interface
                    def format(self, x: int64) -> int64: ...

                class Bad(Formatter):
                    def __init__(self):
                        pass

                    def format(self, x: str) -> int64:
                        return len(x)

                def main() -> int64:
                    value = Bad()
                    return value.format("x")
            """)

    def test_hard_protocol_concrete_subclass_satisfies_requirement(self):
        module, ir = compile_source("""
            class Named(Protocol):
                @interface
                def name(self) -> str: ...

            class User(Named):
                def __init__(self):
                    pass

                def name(self) -> str:
                    return "cy"

            def main() -> int64:
                u = User()
                return len(u.name())
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_concrete"), 2)

    def test_hard_protocol_interface_requirement_allows_default_argument(self):
        module, ir = compile_source("""
            class Counter(Protocol):
                @interface
                def add(self, x: int64 = 41) -> int64: ...

            class Impl(Counter):
                def __init__(self):
                    pass

                def add(self, x: int64 = 41) -> int64:
                    return x + 1

            def hard_protocol_default_argument() -> int64:
                counter = Impl()
                dyn = vref[Counter](counter)
                return dyn.add() + dyn.add(1)

            def main() -> int64:
                return hard_protocol_default_argument()
        """)

        self.assertIn("__cy_vtable_Impl_as_Counter", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "hard_protocol_default_argument"), 44)

    def test_hard_protocol_interface_requirement_default_argument_must_match_closed_type(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign str to int64"):
            compile_source("""
                class Counter(Protocol):
                    @interface
                    def add(self, x: int64 = "bad") -> int64: ...

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign str to int64"):
            compile_source("""
                class Versioned(Protocol):
                    @staticmethod
                    @interface
                    def version(x: int64 = "bad") -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_soft_interface_signature_default_argument_must_match_closed_type(self):
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign str to int64"):
            compile_source("""
                class Counter:
                    @interface
                    def add(self, x: int64 = "bad") -> int64: ...

                def main() -> int64:
                    return 0
            """)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign str to int64"):
            compile_source("""
                class Versioned:
                    @staticmethod
                    @interface
                    def version(x: int64 = "bad") -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_static_interface_signature_default_argument_uses_target_binding(self):
        module, ir = compile_source("""
            class Factory:
                type Item

                @staticmethod
                @interface
                def make(x: Item = 41) -> int64: ...

            class Impl:
                type Item = int64

                @staticmethod
                def make(x: int64 = 41) -> int64:
                    return x + 1

            def associated_static_default_argument() -> int64:
                factory: type[Factory[Item = int64]] = Impl
                return factory.make()

            def main() -> int64:
                return associated_static_default_argument()
        """)

        self.assertIn("__cy_type_object_static_witness", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "associated_static_default_argument"), 42)

        module, ir = compile_source("""
            class Factory[T]:
                @staticmethod
                @interface
                def make(x: T = 41) -> int64: ...

            class Impl:
                @staticmethod
                def make(x: int64 = 41) -> int64:
                    return x + 1

            def generic_static_default_argument() -> int64:
                factory: type[Factory[int64]] = Impl
                return factory.make()

            def main() -> int64:
                return generic_static_default_argument()
        """)

        self.assertIn("__cy_type_object_static_witness", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_static_default_argument"), 42)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign int64 to str"):
            compile_source("""
                class Factory:
                    type Item

                    @staticmethod
                    @interface
                    def make(x: Item = 41) -> int64: ...

                class Impl:
                    type Item = str

                    @staticmethod
                    def make(x: str = "ok") -> int64:
                        return len(x)

                def main() -> int64:
                    factory: type[Factory[Item = str]] = Impl
                    return factory.make()
            """)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign int64 to str"):
            compile_source("""
                class Factory[T]:
                    @staticmethod
                    @interface
                    def make(x: T = 41) -> int64: ...

                class Impl:
                    @staticmethod
                    def make(x: str = "ok") -> int64:
                        return len(x)

                def main() -> int64:
                    factory: type[Factory[str]] = Impl
                    return factory.make()
            """)

    def test_interface_signature_default_argument_uses_associated_type_binding(self):
        module, ir = compile_source("""
            class Counter:
                type Item = int64

                @interface
                def add(self, x: Item = 41) -> int64: ...

            class Impl(Counter):
                type Item = int64

                def __init__(self):
                    pass

                def add(self, x: int64 = 41) -> int64:
                    return x + 1

            def associated_default_argument() -> int64:
                counter = Impl()
                dyn = vref[Counter](counter)
                return dyn.add() + dyn.add(1)

            def main() -> int64:
                return associated_default_argument()
        """)

        self.assertIn("__cy_vtable_Impl_as_Counter", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "associated_default_argument"), 44)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign str to int64"):
            compile_source("""
                class Counter:
                    type Item = int64

                    @interface
                    def add(self, x: Item = "bad") -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_interface_signature_default_argument_uses_explicit_vref_associated_binding(self):
        module, ir = compile_source("""
            class Counter:
                type Item

                @interface
                def add(self, x: Item = 41) -> int64: ...

            class Impl:
                type Item = int64

                def add(self, x: int64 = 41) -> int64:
                    return x + 1

            def associated_default_argument_target_binding() -> int64:
                impl = Impl()
                dyn = vref[Counter[Item = int64]](impl)
                return dyn.add() + dyn.add(1)

            def main() -> int64:
                return associated_default_argument_target_binding()
        """)

        self.assertIn("__cy_vtable_Impl_as_Counter__Item_int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "associated_default_argument_target_binding"), 44)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign int64 to str"):
            compile_source("""
                class Counter:
                    type Item

                    @interface
                    def add(self, x: Item = 41) -> int64: ...

                class Impl:
                    type Item = str

                    def add(self, x: str = "ok") -> int64:
                        return len(x)

                def main() -> int64:
                    impl = Impl()
                    return vref[Counter[Item = str]](impl).add()
            """)

    def test_interface_signature_default_argument_uses_explicit_vref_generic_binding(self):
        module, ir = compile_source("""
            class Counter[T]:
                @interface
                def add(self, x: T = 41) -> int64: ...

            class Impl:
                def add(self, x: int64 = 41) -> int64:
                    return x + 1

            def generic_default_argument_target_binding() -> int64:
                impl = Impl()
                dyn = vref[Counter[int64]](impl)
                return dyn.add() + dyn.add(1)

            def main() -> int64:
                return generic_default_argument_target_binding()
        """)

        self.assertIn("__cy_vtable_Impl_as_Counter__int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_default_argument_target_binding"), 44)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign int64 to str"):
            compile_source("""
                class Counter[T]:
                    @interface
                    def add(self, x: T = 41) -> int64: ...

                class Impl:
                    def add(self, x: str = "ok") -> int64:
                        return len(x)

                def main() -> int64:
                    impl = Impl()
                    return vref[Counter[str]](impl).add()
            """)

    def test_interface_signature_default_argument_closes_nested_target_bindings(self):
        module, ir = compile_source("""
            class Bag:
                type Item

                @interface
                def take(self, xs: list[Item] = [41]) -> int64: ...

            class Impl:
                type Item = int64

                def take(self, xs: list[int64] = [41]) -> int64:
                    return xs[0] + 1

            def associated_nested_default_argument() -> int64:
                impl = Impl()
                return vref[Bag[Item = int64]](impl).take()

            def main() -> int64:
                return associated_nested_default_argument()
        """)

        self.assertIn("__cy_vtable_Impl_as_Bag__Item_int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "associated_nested_default_argument"), 42)

        module, ir = compile_source("""
            class Bag[T]:
                @interface
                def take(self, xs: list[T] = [41]) -> int64: ...

            class Impl:
                def take(self, xs: list[int64] = [41]) -> int64:
                    return xs[0] + 1

            def generic_nested_default_argument() -> int64:
                impl = Impl()
                return vref[Bag[int64]](impl).take()

            def main() -> int64:
                return generic_nested_default_argument()
        """)

        self.assertIn("__cy_vtable_Impl_as_Bag__int64", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "generic_nested_default_argument"), 42)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign int64 to str"):
            compile_source("""
                class Bag:
                    type Item

                    @interface
                    def take(self, xs: list[Item] = [41]) -> int64: ...

                class Impl:
                    type Item = str

                    def take(self, xs: list[str] = ["ok"]) -> int64:
                        return len(xs[0])

                def main() -> int64:
                    impl = Impl()
                    return vref[Bag[Item = str]](impl).take()
            """)

        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign int64 to str"):
            compile_source("""
                class Bag[T]:
                    @interface
                    def take(self, xs: list[T] = [41]) -> int64: ...

                class Impl:
                    def take(self, xs: list[str] = ["ok"]) -> int64:
                        return len(xs[0])

                def main() -> int64:
                    impl = Impl()
                    return vref[Bag[str]](impl).take()
            """)

    def test_class_protocol_annotation_is_static_constraint_not_vref_storage(self):
        module, ir = compile_source("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class Dog(Speaker):
                def __init__(self):
                    self.value = 41

                def speak(self) -> int64:
                    return self.value + 1

            def call(x: Speaker) -> int64:
                return x.speak()

            def class_protocol_static_constraint() -> int64:
                dog = Dog()
                return call(dog)

            def main() -> int64:
                return class_protocol_static_constraint()
        """)

        self.assertRegex(ir, llvm_define_pattern("call__class_x_Dog") + r"\(ptr")
        self.assertNotIn("__cy_vtable_Dog_as_Speaker", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_protocol_static_constraint"), 42)

    def test_class_protocol_annotation_rejects_unsatisfied_static_constraint(self):
        with self.assertRaisesRegex(ModuleLoadError, "No overload of call matches call"):
            compile_source("""
                class Speaker(Protocol):
                    @interface
                    def speak(self) -> int64: ...

                class Rock:
                    def __init__(self):
                        pass

                def call(x: Speaker) -> int64:
                    return x.speak()

                def main() -> int64:
                    return call(Rock())
            """)

    def test_soft_class_interface_annotation_is_static_constraint_not_vref_storage(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    self.value = 41

                def speak(self) -> int64:
                    return self.value + 1

            def call(x: Speaker) -> int64:
                return x.speak()

            def soft_interface_static_constraint() -> int64:
                dog = Dog()
                return call(dog)

            def main() -> int64:
                return soft_interface_static_constraint()
        """)

        self.assertRegex(ir, llvm_define_pattern("call__class_x_Dog") + r"\(ptr")
        self.assertNotIn("__cy_vtable_Dog_as_Speaker", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "soft_interface_static_constraint"), 42)

    def test_soft_class_interface_annotation_rejects_unsatisfied_static_constraint(self):
        with self.assertRaisesRegex(ModuleLoadError, "No overload of call matches call"):
            compile_source("""
                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Rock:
                    def __init__(self):
                        pass

                def call(x: Speaker) -> int64:
                    return x.speak()

                def main() -> int64:
                    return call(Rock())
            """)

    def test_ordinary_return_annotation_is_constraint_not_closed_storage(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                def value(self) -> int64:
                    return 1

            class Child(Base):
                def __init__(self):
                    self.extra = 41

                def value(self) -> int64:
                    return self.extra + 1

            def make() -> Base:
                return Child()

            def ordinary_return_class_constraint() -> int64:
                value = make()
                return value.value()

            def main() -> int64:
                return ordinary_return_class_constraint()
        """)

        self.assertEqual(getattr(function(module, "make").return_type, "name", None), "Child")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "ordinary_return_class_constraint"), 42)

    def test_interface_return_annotation_is_closed_storage(self):
        with self.assertRaisesRegex(ModuleLoadError, "by-value class interface values require exact class storage"):
            compile_source("""
                class Base:
                    def __init__(self):
                        pass

                class Child(Base):
                    def __init__(self):
                        pass

                class Factory:
                    @interface
                    def make(self) -> Base:
                        return Child()

                def main() -> int64:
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
        self.assertIn("extractvalue { ptr, ptr }", ir)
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
        self.assertRegex(ir, llvm_call_pattern("cy_panic_null_ref", "void"))

    def test_vref_uses_child_override_with_default_argument(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                @interface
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

                @interface
                def value(self, x: int64) -> int64:
                    return 1

                @interface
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

                @interface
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

        self.assertIn('__cy_vref_clean_wrap_Child_as_Base_', ir)
        self.assertIn('__cy_vref_clean_wrap_Child_as_Base_', ir)
        dyn_ir = ir_function(ir, "dyn")
        main_ir = ir_function(ir, "main")
        self.assertNotIn("__cy_legacy_exc_state", dyn_ir)
        self.assertNotIn("call_exc_flag", dyn_ir)
        self.assertNotIn("__cy_legacy_exc_state", main_ir)
        self.assertNotIn("call_exc_flag", main_ir)
        self.assertRegex(main_ir, llvm_call_pattern("dyn", invoke=True))
        self.assertEqual(execute_linked_main_returncode(ir), 7)

    def test_vref_method_exception_skips_caller_statements(self):
        module, ir = compile_source("""
            class Base:
                def __init__(self):
                    pass

                @interface
                def leaf(self) -> int64:
                    return 1

                @interface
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
        self.assertEqual(execute_linked_ir(linked, "vref_exception_skip"), 11)

    def test_vref_temporary_is_registered_for_scope_cleanup(self):
        module, ir = compile_source("""
            class Animal:
                def __init__(self):
                    pass

                @interface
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

        self.assertRegex(ir, llvm_call_pattern("Tracked____del__", "void"))
        main_ir = llvm_function_ir(ir, "main")
        cleanup_match = re.search(llvm_call_pattern("Tracked____del__", "void"), main_ir)
        self.assertIsNotNone(cleanup_match)
        self.assertLess(cleanup_match.start(), main_ir.index('ret i64'))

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

        main_ir = llvm_function_ir(ir, "main")
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup")
        self.assertRegex(cleanup_ir, llvm_call_pattern("Animal____del__", "void"))
        linked = link_support_into_module(ir)
        self.assertEqual(execute_linked_ir(linked, "vref_temp_cross_exception_cleanup"), 1)

    def test_vref_temporary_is_cleaned_when_dynamic_method_raises(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class Animal:
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

                @interface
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

        main_ir = llvm_function_ir(ir, "main")
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup")
        self.assertRegex(cleanup_ir, llvm_call_pattern("Animal____del__", "void"))
        linked = link_support_into_module(ir)
        self.assertEqual(execute_linked_ir(linked, "vref_temp_method_exception_cleanup"), 1)

    def test_vref_protocol_dispatches_to_structural_implementation(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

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
        self.assertIn('__cy_vref_clean_wrap_Dog_as_Speaker_', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_protocol_dispatch"), 42)

    def test_legacy_protocol_declaration_syntax_is_rejected(self):
        with self.assertRaisesRegex(ModuleLoadError, "Parse error"):
            compile_source("""
                protocol Speaker:
                    def speak(self) -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_vref_protocol_requires_structural_implementation(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Speaker(Protocol):
                    @interface
                    def speak(self) -> int64: ...

                class Cat:
                    def __init__(self):
                        pass

                def main() -> int64:
                    c = Cat()
                    s: vref[Speaker] = vref[Speaker](c)
                    return 0
            """)

    def test_class_interface_default_method_satisfies_nominal_implementation(self):
        module, ir = compile_source("""
            class Scored:
                @interface
                def score(self) -> int64:
                    return 7

            class Entry(Scored):
                def __init__(self):
                    pass

            def main() -> int64:
                e = Entry()
                s = vref[Scored](e)
                return s.score()
        """)

        self.assertIn('__cy_vtable_Entry_as_Scored', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_default_method"), 7)

    def test_class_interface_default_method_uses_class_override_when_present(self):
        module, ir = compile_source("""
            class Scored:
                @interface
                def score(self) -> int64:
                    return 7

            class Entry(Scored):
                def __init__(self):
                    pass

                def score(self) -> int64:
                    return 11

            def main() -> int64:
                e = Entry()
                s = vref[Scored](e)
                return s.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_default_override"), 11)

    def test_class_interface_default_method_can_call_concrete_parent_helper(self):
        module, ir = compile_source("""
            class Scored:
                def base(self) -> int64:
                    return 8

                @interface
                def score(self) -> int64:
                    return self.base() + 5

            class Entry(Scored):
                def __init__(self):
                    pass

            def main() -> int64:
                e = Entry()
                s = vref[Scored](e)
                return s.score()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_default_calls_requirement"), 13)

    def test_class_interface_can_extend_parent_requirements(self):
        module, ir = compile_source("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class LoudSpeaker(Speaker):
                @interface
                def volume(self) -> int64: ...

            class Dog:
                def __init__(self):
                    self.value = 40

                def speak(self) -> int64:
                    return self.value + 1

                def volume(self) -> int64:
                    return 2

            def dyn(x: vref[LoudSpeaker]) -> int64:
                return x.speak() + x.volume()

            def main() -> int64:
                d = Dog()
                return dyn(vref[LoudSpeaker](d))
        """)

        self.assertIn('__cy_vtable_Dog_as_LoudSpeaker', ir)
        self.assertIn('__cy_vref_clean_wrap_Dog_as_LoudSpeaker_', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_inherits_parent_requirements"), 43)

    def test_class_interface_can_extend_multiple_parent_requirements(self):
        module, ir = compile_source("""
            class Named(Protocol):
                @interface
                def name_len(self) -> int64: ...

            class Scored(Protocol):
                @interface
                def score(self) -> int64: ...

            class Ranked(Named, Scored):
                @interface
                def rank(self) -> int64: ...

            class Entry:
                def __init__(self):
                    self.base = 10

                def name_len(self) -> int64:
                    return 3

                def score(self) -> int64:
                    return self.base + 4

                def rank(self) -> int64:
                    return 5

            def total(x: vref[Ranked]) -> int64:
                return x.name_len() + x.score() + x.rank()

            def main() -> int64:
                e = Entry()
                return total(vref[Ranked](e))
        """)

        self.assertIn('__cy_vtable_Entry_as_Ranked', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_multiple_parents"), 22)

    def test_class_interface_inherits_default_method_from_parent_interface(self):
        module, ir = compile_source("""
            class Named:
                @interface
                def name_len(self) -> int64: ...

            class Scored:
                @interface
                def score(self) -> int64:
                    return 9

            class Ranked(Named, Scored):
                @interface
                def rank(self) -> int64: ...

            class Entry(Ranked):
                def __init__(self):
                    pass

                def name_len(self) -> int64:
                    return 3

                def rank(self) -> int64:
                    return 4

            def main() -> int64:
                e = Entry()
                r = vref[Ranked](e)
                return r.name_len() + r.score() + r.rank()
        """)

        self.assertIn('__cy_vtable_Entry_as_Ranked', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_inherited_default"), 16)

    def test_class_interface_child_default_overrides_parent_default_method(self):
        module, ir = compile_source("""
            class Scored:
                @interface
                def score(self) -> int64:
                    return 9

            class Ranked(Scored):
                @interface
                def score(self) -> int64:
                    return 40

                @interface
                def rank(self) -> int64: ...

            class Entry(Ranked):
                def __init__(self):
                    pass

                def rank(self) -> int64:
                    return 2

            def main() -> int64:
                e = Entry()
                r = vref[Ranked](e)
                return r.score() + r.rank()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_child_default_override"), 42)

    def test_class_interface_associated_type_requirement_is_satisfied_by_class_binding(self):
        module, ir = compile_source("""
            class Container(Protocol):
                type Item

                @interface
                def value(self) -> int64: ...

            class Box:
                type Item = int64

                def __init__(self):
                    pass

                def value(self) -> int64:
                    return 42

            def dyn(x: vref[Container]) -> int64:
                return x.value()

            def main() -> int64:
                box = Box()
                return dyn(vref[Container](box))
        """)

        self.assertIsNotNone(function(module, "dyn"))
        self.assertIn('__cy_vtable_Box_as_Container', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_associated_type_requirement"), 42)

    def test_class_interface_associated_type_requirement_rejects_missing_class_binding(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Container(Protocol):
                    type Item

                    @interface
                    def value(self) -> int64: ...

                class Box:
                    def __init__(self):
                        pass

                    def value(self) -> int64:
                        return 42

                def dyn(x: vref[Container]) -> int64:
                    return x.value()

                def main() -> int64:
                    box = Box()
                    return dyn(vref[Container](box))
            """)

    def test_vref_unknown_method_call_reports_protocol_type(self):
        with self.assertRaisesRegex(ModuleLoadError, "vref\\[Runner\\] has no method missing"):
            compile_source("""
                class Runner(Protocol):
                    @interface
                    def run(self) -> int64: ...

                class Job:
                    def __init__(self):
                        pass

                    def run(self) -> int64:
                        return 1

                def main() -> int64:
                    job = Job()
                    runner = vref[Runner](job)
                    return runner.missing()
            """)

    def test_class_interface_inherits_associated_type_requirement(self):
        module, ir = compile_source("""
            class Container(Protocol):
                type Item

            class ScoredContainer(Container):
                @interface
                def score(self) -> int64: ...

            class Box:
                type Item = int64

                def __init__(self):
                    pass

                def score(self) -> int64:
                    return 7

            def dyn(x: vref[ScoredContainer]) -> int64:
                return x.score()

            def main() -> int64:
                box = Box()
                return dyn(vref[ScoredContainer](box))
        """)

        self.assertIn('__cy_vtable_Box_as_ScoredContainer', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_inherited_associated_type"), 7)

    def test_protocol_associated_type_signature_rejects_runtime_vref(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Readable:
                    type Item

                    @interface
                    def get(self) -> Self.Item: ...

                class Box:
                    type Item = int64

                    def __init__(self):
                        pass

                    def get(self) -> int64:
                        return 7

                def dyn(x: vref[Readable]) -> int64:
                    return 0

                def main() -> int64:
                    box = Box()
                    return dyn(vref[Readable](box))
            """)

    def test_protocol_associated_type_default_allows_runtime_vref(self):
        module, ir = compile_source("""
            class Readable:
                type Item = int64

                @interface
                def get(self) -> Self.Item: ...

            class Box:
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            def dyn(x: vref[Readable]) -> int64:
                return x.get()

            def main() -> int64:
                box = Box()
                return dyn(vref[Readable](box))
        """)

        self.assertIn('__cy_vtable_Box_as_Readable', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_associated_type_default_vref"), 7)

    def test_protocol_associated_type_default_runtime_vref_rejects_overridden_binding(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Readable(Protocol):
                    type Item = int64

                    @interface
                    def get(self) -> Self.Item: ...

                class Box:
                    type Item = str

                    def __init__(self):
                        pass

                    def get(self) -> str:
                        return "ok"

                def dyn(x: vref[Readable]) -> int64:
                    return 0

                def main() -> int64:
                    box = Box()
                    return dyn(vref[Readable](box))
            """)

    def test_protocol_associated_type_constraint_allows_runtime_vref_without_default(self):
        module, ir = compile_source("""
            class Readable:
                type Item

                @interface
                def get(self) -> Self.Item: ...

            class Box:
                type Item = int64

                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            def dyn(x: vref[Readable[Item = int64]]) -> int64:
                return x.get()

            def main() -> int64:
                box = Box()
                return dyn(vref[Readable[Item = int64]](box))
        """)

        self.assertIsNotNone(function(module, "dyn"))
        self.assertIn('__cy_vtable_Box_as_Readable__Item_int64', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_associated_type_constrained_vref"), 7)

    def test_protocol_associated_type_constraint_rejects_mismatched_class_binding(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Readable(Protocol):
                    type Item

                    @interface
                    def get(self) -> Self.Item: ...

                class Box:
                    type Item = str

                    def __init__(self):
                        pass

                    def get(self) -> str:
                        return "ok"

                def dyn(x: vref[Readable[Item = int64]]) -> int64:
                    return 0

                def main() -> int64:
                    box = Box()
                    return dyn(vref[Readable[Item = int64]](box))
            """)

    def test_protocol_associated_type_constraint_rejects_unknown_binding_name(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Readable:
                    type Item

                    @interface
                    def get(self) -> Self.Item: ...

                def dyn(x: vref[Readable[Other = int64]]) -> int64:
                    return 0

                def main() -> int64:
                    return dyn(None)
            """)

    def test_class_protocol_associated_type_constraint_allows_runtime_vref_without_default(self):
        module, ir = compile_source("""
            class Readable(Protocol):
                type Item

                @interface
                def get(self) -> Self.Item: ...

            class Box(Readable[Item = int64]):
                def __init__(self):
                    pass

                def get(self) -> int64:
                    return 7

            def dyn(x: vref[Readable[Item = int64]]) -> int64:
                return x.get()

            def main() -> int64:
                box = Box()
                return dyn(vref[Readable[Item = int64]](box))
        """)

        self.assertIsNotNone(function(module, "dyn"))
        self.assertIn('__cy_vtable_Box_as_Readable__Item_int64', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "class_protocol_associated_type_constrained_vref"), 7)

    def test_class_protocol_associated_type_constraint_rejects_open_runtime_vref(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Readable(Protocol):
                    type Item

                    @interface
                    def get(self) -> Self.Item: ...

                class Box(Readable[Item = int64]):
                    def __init__(self):
                        pass

                    def get(self) -> int64:
                        return 7

                def main() -> int64:
                    box = Box()
                    return vref[Readable](box).get()
            """)

    def test_class_protocol_associated_type_constraint_rejects_mismatched_binding(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Readable(Protocol):
                    type Item

                    @interface
                    def get(self) -> Self.Item: ...

                class Box(Readable[Item = str]):
                    def __init__(self):
                        pass

                    def get(self) -> str:
                        return "ok"

                def main() -> int64:
                    box = Box()
                    return vref[Readable[Item = int64]](box).get()
            """)

    def test_protocol_associated_type_constraint_filters_runtime_isinstance(self):
        module, ir = compile_source("""
            class Readable:
                type Item

                @interface
                def get(self) -> Self.Item: ...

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

            def check(x: vref[Readable[Item = str]]) -> int64:
                if isinstance(x, Readable[Item = int64]):
                    return 1
                return 2

            def main() -> int64:
                box = StrBox()
                return check(vref[Readable[Item = str]](box))
        """)

        self.assertIn('__cy_vtable_StrBox_as_Readable__Item_str', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_associated_type_constrained_isinstance"), 2)

    def test_class_interface_isinstance_narrows_variant_to_matching_members(self):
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

            class Rock:
                def __init__(self):
                    pass

            def main() -> int64:
                value: variant[Dog, Cat, Rock] = variant[Dog, Cat, Rock](Dog())
                if isinstance(value, Speaker):
                    narrowed: variant[Dog, Cat] = value
                    return 1
                return 0
        """)

        self.assertIsNotNone(module)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 1)

    def test_class_interface_match_case_narrows_variant_to_matching_members(self):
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

            class Rock:
                def __init__(self):
                    pass

            def main() -> int64:
                value: variant[Dog, Cat, Rock] = variant[Dog, Cat, Rock](Cat())
                match value:
                    case Speaker:
                        narrowed: variant[Dog, Cat] = value
                        return 1
                    case _:
                        return 0
        """)

        self.assertIsNotNone(module)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 1)

    def test_class_interface_match_case_binding_narrows_variant_to_matching_members(self):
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

            class Rock:
                def __init__(self):
                    pass

            def main() -> int64:
                value: variant[Dog, Cat, Rock] = variant[Dog, Cat, Rock](Cat())
                match value:
                    case Speaker as item:
                        narrowed: variant[Dog, Cat] = item
                        return narrowed.speak()
                    case _:
                        return 0
        """)

        self.assertIsNotNone(module)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 2)

    def test_class_interface_isinstance_else_narrows_variant_to_non_matching_members(self):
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

            class Rock:
                def __init__(self):
                    pass

                def kind(self) -> int64:
                    return 3

            class Pebble:
                def __init__(self):
                    pass

                def kind(self) -> int64:
                    return 4

            def main() -> int64:
                value: variant[Dog, Cat, Rock, Pebble] = variant[Dog, Cat, Rock, Pebble](Pebble())
                if isinstance(value, Speaker):
                    return 0
                else:
                    remaining: variant[Rock, Pebble] = value
                    return remaining.kind()
        """)

        self.assertIsNotNone(module)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 4)

    def test_class_interface_isinstance_elif_chain_narrows_remaining_variant_members(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Pet:
                @interface
                def pet(self) -> int64: ...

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

            class Hamster:
                def __init__(self):
                    pass

                def pet(self) -> int64:
                    return 5

            class Rock:
                def __init__(self):
                    pass

                def kind(self) -> int64:
                    return 7

            def main() -> int64:
                value: variant[Dog, Cat, Hamster, Rock] = variant[Dog, Cat, Hamster, Rock](Rock())
                if isinstance(value, Speaker):
                    return 0
                elif isinstance(value, Pet):
                    return 1
                else:
                    remaining: Rock = value
                    return remaining.kind()
        """)

        self.assertIsNotNone(module)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 7)

    def test_class_interface_isinstance_name_reassignment_invalidates_narrowing(self):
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

            class Rock:
                def __init__(self):
                    pass

                def kind(self) -> int64:
                    return 9

            def main() -> int64:
                value: variant[Dog, Cat, Rock] = variant[Dog, Cat, Rock](Dog())
                if isinstance(value, Speaker):
                    value = variant[Dog, Cat, Rock](Rock())
                    if isinstance(value, Rock):
                        return value.kind()
                    return 0
                return -1
        """)

        self.assertIsNotNone(module)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 9)

    def test_class_interface_isinstance_attr_assignment_invalidates_narrowing(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    self.n = 1

                def speak(self) -> int64:
                    return self.n

            class Cat:
                def __init__(self):
                    self.n = 2

                def speak(self) -> int64:
                    return self.n

            class Rock:
                def __init__(self):
                    self.n = 11

                def kind(self) -> int64:
                    return self.n

            class Holder:
                def __init__(self):
                    self.value = variant[Dog, Cat, Rock](Dog())

            def main() -> int64:
                holder = Holder()
                if isinstance(holder.value, Speaker):
                    holder.value = variant[Dog, Cat, Rock](Rock())
                    if isinstance(holder.value, Rock):
                        return holder.value.kind()
                    return 0
                return -1
        """)

        self.assertIsNotNone(module)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 11)

    def test_class_interface_isinstance_subscript_assignment_invalidates_narrowing(self):
        module, ir = compile_source("""
            class Speaker:
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    self.n = 1

                def speak(self) -> int64:
                    return self.n

            class Cat:
                def __init__(self):
                    self.n = 2

                def speak(self) -> int64:
                    return self.n

            class Rock:
                def __init__(self):
                    self.n = 13

                def kind(self) -> int64:
                    return self.n

            def main() -> int64:
                values: list[variant[Dog, Cat, Rock]] = [variant[Dog, Cat, Rock](Dog())]
                if isinstance(values[0], Speaker):
                    values[0] = variant[Dog, Cat, Rock](Rock())
                    if isinstance(values[0], Rock):
                        return values[0].kind()
                    return 0
                return -1
        """)

        self.assertIsNotNone(module)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "main"), 13)

    def test_protocol_inherited_requirement_is_checked_for_explicit_impl(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Speaker(Protocol):
                    @interface
                    def speak(self) -> int64: ...

                class LoudSpeaker(Speaker):
                    @interface
                    def volume(self) -> int64: ...

                class Cat(LoudSpeaker):
                    def __init__(self):
                        pass

                    def volume(self) -> int64:
                        return 1

                def main() -> int64:
                    cat = Cat()
                    return vref[LoudSpeaker](cat).volume()
            """)

    def test_protocol_base_must_be_protocol(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Animal:
                    def __init__(self):
                        pass

                class Speaker(Animal, Protocol):
                    @interface
                    def speak(self) -> int64: ...

                def main() -> int64:
                    return 0
            """)

    def test_protocol_inheritance_cycle_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class A(B):
                    @interface
                    def a(self) -> int64: ...

                class B(A):
                    @interface
                    def b(self) -> int64: ...

                class C:
                    def __init__(self):
                        pass

                    def a(self) -> int64:
                        return 1

                    def b(self) -> int64:
                        return 2

                def main() -> int64:
                    c = C()
                    x = vref[A](c)
                    return x.a()
            """)

    def test_protocol_annotation_uses_explicit_vref_for_class_value(self):
        module, ir = compile_source("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    self.value = 41

                def speak(self) -> int64:
                    return self.value + 1

            def main() -> int64:
                d = Dog()
                s = vref[Speaker](d)
                return s.speak()
        """)

        self.assertIn('__cy_vtable_Dog_as_Speaker', ir)
        self.assertIn('__cy_vref_clean_wrap_Dog_as_Speaker_', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_annotation_local"), 42)

    def test_protocol_parameter_uses_explicit_vref_for_class_value(self):
        module, ir = compile_source("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class Dog:
                def __init__(self):
                    self.value = 41

                def speak(self) -> int64:
                    return self.value + 1

            def call(x: vref[Speaker]) -> int64:
                return x.speak()

            def main() -> int64:
                d = Dog()
                return call(vref[Speaker](d))
        """)

        self.assertRegex(ir, llvm_define_pattern("call") + r"\(\{ ptr, ptr \}")
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_annotation_param"), 42)

    def test_protocol_variable_can_rebind_to_another_structural_class(self):
        module, ir = compile_source("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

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
                s = vref[Speaker](d)
                s = vref[Speaker](c)
                return s.speak()
        """)

        self.assertIn('__cy_vtable_Cat_as_Speaker', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "protocol_annotation_rebind"), 12)

    def test_protocol_annotation_rejects_non_structural_class(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Speaker(Protocol):
                    @interface
                    def speak(self) -> int64: ...

                class Cat:
                    def __init__(self):
                        pass

                def main() -> int64:
                    c = Cat()
                    s = vref[Speaker](c)
                    return 0
            """)

    def test_class_can_explicitly_implement_protocol(self):
        module, ir = compile_source("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

            class Dog(Speaker):
                def __init__(self):
                    self.value = 41

                def speak(self) -> int64:
                    return self.value + 1

            def main() -> int64:
                d = Dog()
                s = vref[Speaker](d)
                return s.speak()
        """)

        self.assertIn('__cy_vtable_Dog_as_Speaker', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "explicit_protocol_impl"), 42)

    def test_explicit_protocol_implementation_is_checked(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class Speaker(Protocol):
                    @interface
                    def speak(self) -> int64: ...

                class Cat(Speaker):
                    def __init__(self):
                        pass

                def main() -> int64:
                    cat = Cat()
                    return vref[Speaker](cat).speak()
            """)

    def test_class_can_inherit_base_and_explicitly_implement_protocol(self):
        module, ir = compile_source("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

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
                s = vref[Speaker](d)
                a: ref[Animal] = ref[Animal].unsafe_cast(vref[Animal](d))
                return s.speak() + a.value()
        """)

        self.assertIn('__cy_vtable_Dog_as_Speaker', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "explicit_protocol_with_base"), 62)

    def test_class_can_inherit_multiple_bases_and_explicitly_implement_protocol(self):
        module, ir = compile_source("""
            class Speaker(Protocol):
                @interface
                def speak(self) -> int64: ...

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
                s = vref[Speaker](d)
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

                @interface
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

        self.assertRegex(ir, llvm_call_pattern("A__va", invoke=True))
        self.assertRegex(ir, llvm_call_pattern("B__vb", invoke=True))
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

                @interface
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

        self.assertIn('__cy_vref_clean_wrap_C_as_B_', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_second_nominal_base"), 20)

    def test_vref_to_derived_target_uses_second_base_default_slot_wrapper(self):
        module, ir = compile_source("""
            class A:
                def __init__(self):
                    self.a = 1

            class B:
                def __init__(self):
                    self.b = 10

                @interface
                def vb(self) -> int64:
                    return self.b

            class C(A, B):
                def __init__(self):
                    self.a = 2
                    self.b = 40
                    self.c = 2

            def main() -> int64:
                c = C()
                return vref[C](c).vb() + c.c
        """)

        self.assertIn('__cy_vtable_C_as_C', ir)
        self.assertIn('__cy_vref_clean_wrap_C_as_B_B__vb', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "vref_derived_target_second_base_default"), 42)

    def test_interface_only_base_after_storage_has_zero_field_offset(self):
        module, ir = compile_source("""
            class Storage:
                def __init__(self):
                    self.value = 40

            class Named:
                @interface
                def name(self) -> int64: ...

            class Child(Storage, Named):
                def __init__(self):
                    self.value = 41
                    self.extra = 1

                def name(self) -> int64:
                    return self.value + self.extra

            def main() -> int64:
                child = Child()
                return vref[Named](child).name()
        """)

        classes = {decl.name: decl for decl in module.declarations if isinstance(decl, HirClass)}
        self.assertTrue(is_interface_only_class(class_decl(module, "Named"), classes))
        self.assertEqual(class_base_field_offset(class_decl(module, "Child"), "Named", classes), 0)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_only_base_zero_offset"), 42)

    def test_interface_only_diamond_does_not_create_storage_conflict(self):
        module, ir = compile_source("""
            class Root:
                @interface
                def root(self) -> int64: ...

            class Left(Root):
                @interface
                def left(self) -> int64: ...

            class Right(Root):
                @interface
                def right(self) -> int64: ...

            class Impl(Left, Right):
                def __init__(self):
                    self.value = 39

                def root(self) -> int64:
                    return self.value

                def left(self) -> int64:
                    return 1

                def right(self) -> int64:
                    return 2

            def main() -> int64:
                value = Impl()
                return vref[Root](value).root() + vref[Left](value).left() + vref[Right](value).right()
        """)

        classes = {decl.name: decl for decl in module.declarations if isinstance(decl, HirClass)}
        self.assertTrue(is_interface_only_class(class_decl(module, "Root"), classes))
        self.assertTrue(is_interface_only_class(class_decl(module, "Left"), classes))
        self.assertTrue(is_interface_only_class(class_decl(module, "Right"), classes))
        self.assertIn('__cy_vtable_Impl_as_Root', ir)
        self.assertIn('__cy_vtable_Impl_as_Left', ir)
        self.assertIn('__cy_vtable_Impl_as_Right', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "interface_only_diamond"), 42)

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
                class Speaker(Protocol):
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    def __init__(self):
                        pass

                    def speak(self) -> int64:
                        return 1

                def make() -> vref[Speaker]:
                    d = Dog()
                    return vref[Speaker](d)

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
