import unittest

from cyc.support import jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import compile_source


class ReflectionIntegrationTests(unittest.TestCase):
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

    def test_protocol_annotation_reflection_uses_vref_runtime_object_type(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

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
                speaker: Speaker = dog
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

    def test_isinstance_accepts_protocol_target_for_static_and_vref_values(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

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
                speaker: Speaker = dog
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

    def test_isinstance_protocol_target_uses_inherited_requirements(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

            protocol LoudSpeaker(Speaker):
                def volume(self) -> int64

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

    def test_variant_isinstance_accepts_protocol_target(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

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

    def test_type_expr_accepts_protocol_type_object(self):
        module, ir = compile_source("""
            protocol Speaker:
                def speak(self) -> int64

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
