import os
import tempfile
import textwrap
import unittest

from cyc.compiler import compile_file
from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.hir.nodes import HirCall, HirFunction, HirReturn, HirVrefType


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
        self.assertIn('extractvalue {i8*, i8*}', ir)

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
