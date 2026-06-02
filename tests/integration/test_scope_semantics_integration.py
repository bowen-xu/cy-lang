import os
import tempfile
import textwrap
import unittest

from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.support import jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import ROOT, compile_source


def load_source(source: str):
    with tempfile.TemporaryDirectory() as tmpdir:
        path = os.path.join(tmpdir, "case.cy")
        with open(path, "w") as f:
            f.write(textwrap.dedent(source).lstrip())
        return load_semantic_hir(path, search_paths=[tmpdir, ROOT], compiled={}, include_entry_declarations=True)


class ScopeSemanticsIntegrationTests(unittest.TestCase):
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

    def test_while_true_body_assignment_does_not_definitely_assign_value(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    value: int64
                    while True:
                        value = 1
                    return value
            """)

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

    def test_try_catch_outer_read_and_local_write_of_same_name_is_ambiguous(self):
        with self.assertRaisesRegex(ModuleLoadError, "ambiguous|outer|local"):
            compile_source("""
                outer: int64 = 1

                def main() -> int64:
                    try:
                        y = outer
                    catch RuntimeError:
                        outer = 2
                    return outer
            """)

    def test_global_declaration_resolves_try_catch_outer_read_write_ambiguity(self):
        module, ir = compile_source("""
            outer: int64 = 1

            def main() -> int64:
                global outer
                try:
                    y = outer
                catch RuntimeError:
                    outer = 2
                return outer
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "global_try_disambiguates"), 1)

    def test_nonlocal_declaration_resolves_try_catch_outer_read_write_ambiguity(self):
        module, ir = compile_source("""
            def main() -> int64:
                outer = 1
                def inner() -> int64:
                    nonlocal outer
                    try:
                        y = outer
                    catch RuntimeError:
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
