import unittest

from cyc.hir.modules import ModuleLoadError
from cyc.hir.nodes import HirTry
from cyc.support import jit_execute, link_support_into_module
from tests.integration.ref_model_helpers import compile_source, ir_block


class ExceptionIntegrationTests(unittest.TestCase):
    def test_str_equality_compares_content(self):
        module, ir = compile_source("""
            def main() -> int64:
                if "bad" == "bad":
                    if "bad" != "good":
                        return 1
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_equality_content"), 1)

    def test_len_supports_str_values(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = "hello"
                return len(value) + len("")
        """)

        self.assertIn('extractvalue {i8*, i64}', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "str_len"), 5)

    def test_len_supports_catch_message_str(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                    return 0
                catch ValueError as e:
                    return len(e)
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "catch_message_len"), 3)

    def test_uncaught_stop_iteration_outside_for_lowers_to_trap(self):
        module, ir = compile_source("""
            def main() -> int64:
                raise StopIteration
                return 0
        """)

        self.assertIn('call void @"cy_panic_null_ref"()', ir)
        self.assertIn('unreachable', ir)
        self.assertNotIn('ret i64 0', ir)

    def test_uncaught_builtin_exception_lowers_to_trap(self):
        module, ir = compile_source("""
            def main() -> int64:
                raise ValueError()
                return 0
        """)

        self.assertIn('call void @"cy_panic_null_ref"()', ir)
        self.assertIn('unreachable', ir)
        self.assertNotIn('ret i64 0', ir)

    def test_try_catch_runs_catch_and_skips_statements_after_raise(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 1
                try:
                    total = total + 10
                    raise StopIteration
                    total = total + 100
                catch StopIteration:
                    total = total + 1000
                return total
        """)

        self.assertIn("try_check", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_raise_skip"), 1011)

    def test_stop_iteration_outside_for_can_be_caught(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise StopIteration()
                catch StopIteration:
                    total = 7
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_stop_iteration"), 7)

    def test_try_catch_matches_later_builtin_exception_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise ValueError()
                    total = 100
                catch StopIteration:
                    total = 1
                catch ValueError:
                    total = 2
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_value_error_match"), 2)

    def test_builtin_exception_message_is_type_checked_and_caught_by_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                catch ValueError:
                    return 7
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_value_error_message"), 7)

    def test_builtin_exception_message_must_be_str(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    raise ValueError(1)
                    return 0
            """)

    def test_builtin_exception_constructor_rejects_multiple_messages(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    raise ValueError("a", "b")
                    return 0
            """)

    def test_try_catch_exception_catches_regular_builtin_errors(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise RuntimeError
                catch Exception:
                    total = 9
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_exception_base"), 9)

    def test_try_catch_base_exception_catches_stop_iteration(self):
        module, ir = compile_source("""
            def main() -> int64:
                total = 0
                try:
                    raise StopIteration
                catch Exception:
                    total = 1
                catch BaseException:
                    total = 5
                return total
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_base_exception"), 5)

    def test_try_catch_as_binds_builtin_exception_message(self):
        module, ir = compile_source("""
            def main() -> int64:
                result = 0
                try:
                    raise ValueError("bad")
                catch ValueError as e:
                    if e == "bad":
                        result = 1
                return result
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_catch_as_message"), 1)

    def test_catch_as_binds_exception_record_type(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                catch ValueError as e:
                    return len(e.message)
                return 0
        """)

        main = next(decl for decl in module.declarations if getattr(decl, "name", None) == "main")
        try_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirTry))
        catch_decl = try_stmt._catch_decls[0]
        self.assertEqual(repr(catch_decl.resolved_type), "Unresolved(ExceptionRecord)")

    def test_catch_as_exposes_message_field(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                catch ValueError as e:
                    return len(e.message)
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "catch_message_field"), 3)

    def test_catch_as_exposes_type_id_field(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise RuntimeError("bad")
                catch RuntimeError as e:
                    if e.type_id == type(RuntimeError):
                        return 1
                    return 0
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "catch_type_id_field"), 1)

    def test_cross_function_exception_preserves_message_payload(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise RuntimeError("from leaf")
                return 1

            def main() -> int64:
                try:
                    fail()
                catch RuntimeError as e:
                    if e == "from leaf":
                        return 9
                return 0
        """)

        self.assertIn('%"__cy_exc_message"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cross_function_message_payload"), 9)

    def test_cross_function_exception_exposes_message_field(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise RuntimeError("from leaf")
                return 1

            def main() -> int64:
                try:
                    fail()
                catch RuntimeError as e:
                    return len(e.message)
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cross_function_message_field"), 9)

    def test_try_catch_as_name_is_scoped_to_catch_body(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError
                    catch ValueError as e:
                        pass
                    return e
            """)

    def test_try_catch_catches_builtin_exception_from_called_function(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise ValueError
                return 1

            def main() -> int64:
                try:
                    value = fail()
                    return value
                catch ValueError:
                    return 7
                return 0
        """)

        self.assertIn('define i64 @"fail"(i64* %"__cy_exc_flag", i64* %"__cy_exc_type", {i8*, i64}* %"__cy_exc_message")', ir)
        self.assertIn('call i64 @"fail"(i64* %"exc_flag', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cross_function_catch"), 7)

    def test_uncaught_cross_function_exception_in_main_lowers_to_trap_after_call(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise ValueError
                return 1

            def main() -> int64:
                fail()
                return 9
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("call_exc_flag", main_ir)
        self.assertIn("call_exception_cleanup", main_ir)
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup")
        self.assertIn('call void @"cy_panic_null_ref"()', cleanup_ir)
        self.assertIn("unreachable", cleanup_ir)

    def test_try_catch_catches_builtin_exception_through_call_chain(self):
        module, ir = compile_source("""
            def leaf() -> int64:
                raise RuntimeError
                return 1

            def middle() -> int64:
                return leaf()

            def main() -> int64:
                try:
                    return middle()
                catch RuntimeError:
                    return 11
                return 0
        """)

        self.assertIn('define i64 @"leaf"(i64* %"__cy_exc_flag", i64* %"__cy_exc_type", {i8*, i64}* %"__cy_exc_message")', ir)
        self.assertIn('define i64 @"middle"(i64* %"__cy_exc_flag", i64* %"__cy_exc_type", {i8*, i64}* %"__cy_exc_message")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cross_function_chain_catch"), 11)

    def test_cross_function_exception_skips_caller_statements_during_propagation(self):
        module, ir = compile_source("""
            def leaf() -> int64:
                raise RuntimeError
                return 1

            def mark() -> int64:
                raise ValueError
                return 2

            def middle() -> int64:
                leaf()
                mark()
                return 99

            def main() -> int64:
                try:
                    return middle()
                catch RuntimeError:
                    return 11
                catch ValueError:
                    return 22
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cross_function_skip_after_raise"), 11)

    def test_cross_function_exception_runs_try_body_cleanup_before_catch(self):
        module, ir = compile_source("""
            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

            def fail() -> int64:
                raise ValueError
                return 1

            def main() -> int64:
                try:
                    value = Tracked()
                    fail()
                catch ValueError:
                    return 3
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn("call_exception_cleanup", main_ir)
        cleanup_ir = main_ir[main_ir.index('call_exception_cleanup:'):main_ir.index('catch_dispatch:')]
        self.assertIn('call void @"Tracked____del__"', cleanup_ir)
        self.assertIn('br label %"try_check"', cleanup_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cross_function_cleanup"), 3)

    def test_try_catch_catches_builtin_exception_from_method(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

                def fail(self) -> int64:
                    raise ValueError
                    return 1

            def main() -> int64:
                b = Box()
                try:
                    return b.fail()
                catch ValueError:
                    return 7
                return 0
        """)

        self.assertIn('define i64 @"Box__fail"({i64}* %"self", i64* %"__cy_exc_flag", i64* %"__cy_exc_type", {i8*, i64}* %"__cy_exc_message")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "method_exception_catch"), 7)

    def test_try_catch_catches_builtin_exception_from_value_constructor(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                try:
                    b = Box()
                    return 1
                catch ValueError:
                    return 7
                return 0
        """)

        self.assertIn('define void @"Box____init__"', ir)
        self.assertIn('i64* %"__cy_exc_flag", i64* %"__cy_exc_type", {i8*, i64}* %"__cy_exc_message"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "constructor_exception_value"), 7)

    def test_try_catch_catches_builtin_exception_from_new_constructor(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                try:
                    p: ref[Box] = new Box()
                    return 1
                catch ValueError:
                    return 7
                return 0
        """)

        self.assertIn('define void @"Box____init__"', ir)
        self.assertIn('i64* %"__cy_exc_flag", i64* %"__cy_exc_type", {i8*, i64}* %"__cy_exc_message"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "constructor_exception_new"), 7)

    def test_uncaught_constructor_exception_in_main_lowers_to_trap_after_call(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    raise ValueError("bad")

            def main() -> int64:
                b = Box()
                return 9
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('call void @"Box____init__"', main_ir)
        self.assertIn("call_exc_flag", main_ir)
        cleanup_ir = ir_block(main_ir, "call_exception_cleanup")
        self.assertIn('call void @"cy_panic_null_ref"()', cleanup_ir)
        self.assertIn("unreachable", cleanup_ir)

    def test_method_exception_propagates_through_method_chain(self):
        module, ir = compile_source("""
            class Box:
                def __init__(self):
                    pass

                def leaf(self) -> int64:
                    raise RuntimeError
                    return 1

                def mark(self) -> int64:
                    raise ValueError
                    return 2

                def middle(self) -> int64:
                    self.leaf()
                    self.mark()
                    return 99

            def main() -> int64:
                b = Box()
                try:
                    return b.middle()
                catch RuntimeError:
                    return 11
                catch ValueError:
                    return 22
                return 0
        """)

        self.assertIn('define i64 @"Box__leaf"({i64}* %"self", i64* %"__cy_exc_flag", i64* %"__cy_exc_type", {i8*, i64}* %"__cy_exc_message")', ir)
        self.assertIn('define i64 @"Box__middle"({i64}* %"self", i64* %"__cy_exc_flag", i64* %"__cy_exc_type", {i8*, i64}* %"__cy_exc_message")', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "method_exception_chain"), 11)

    def test_try_body_local_destructor_runs_before_catch_dispatch_on_raise(self):
        module, ir = compile_source("""
            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

            def main() -> int64:
                try:
                    value = Tracked()
                    raise ValueError
                catch ValueError:
                    return 1
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        raise_path_ir = main_ir[main_ir.index('call_no_exception:'):main_ir.index('call_exception_cleanup:')]
        self.assertLess(raise_path_ir.index('call void @"Tracked____del__"'), raise_path_ir.index('br label %"try_check"'))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_cleanup_local"), 1)

    def test_try_outer_local_is_not_cleaned_before_catch_dispatch(self):
        module, ir = compile_source("""
            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

                def value(self) -> int64:
                    return 4

            def main() -> int64:
                outer = Tracked()
                try:
                    raise ValueError
                catch ValueError:
                    return outer.value()
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        raise_path_ir = ir_block(main_ir, "call_no_exception")
        catch_return_ir = ir_block(main_ir, "call_no_exception_1")
        self.assertNotIn('call void @"Tracked____del__"', raise_path_ir)
        self.assertIn('call void @"Tracked____del__"', catch_return_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "try_cleanup_outer"), 4)

    def test_catch_body_local_destructor_runs_before_after_catch(self):
        module, ir = compile_source("""
            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

            def main() -> int64:
                result = 0
                try:
                    raise ValueError
                catch ValueError:
                    value = Tracked()
                    result = 5
                return result
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        catch_ir = main_ir[main_ir.index('catch_ValueError:'):]
        self.assertLess(catch_ir.index('call void @"Tracked____del__"'), catch_ir.index('br label %"after_catch"'))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "catch_cleanup_local"), 5)

    def test_catch_body_local_destructor_runs_before_return(self):
        module, ir = compile_source("""
            class Tracked:
                def __init__(self):
                    pass

                def __del__(self):
                    pass

            def main() -> int64:
                try:
                    raise ValueError
                catch ValueError:
                    value = Tracked()
                    return 7
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertLess(main_ir.index('call void @"Tracked____del__"'), main_ir.index('ret i64 7'))
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "catch_cleanup_return"), 7)

    def test_raise_inside_catch_without_outer_try_lowers_to_trap(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError
                catch ValueError:
                    raise RuntimeError
                return 9
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        catch_ir = main_ir[main_ir.index('catch_ValueError:'):main_ir.index('catch_unmatched:')]
        self.assertIn('call void @"cy_panic_null_ref"()', catch_ir)
        self.assertIn('unreachable', catch_ir)
        self.assertNotIn('br label %"after_catch"', catch_ir)

    def test_raise_inside_catch_can_be_caught_by_outer_try(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    try:
                        raise ValueError
                    catch ValueError:
                        raise RuntimeError
                catch RuntimeError:
                    return 4
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "catch_reraise_outer"), 4)

    def test_bare_raise_outside_catch_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    raise
                    return 0
            """)

    def test_bare_raise_inside_nested_function_in_catch_is_rejected(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                def main() -> int64:
                    try:
                        raise ValueError
                    catch ValueError:
                        def inner() -> int64:
                            raise
                            return 0
                        return inner()
                    return 0
            """)

    def test_bare_raise_inside_catch_without_outer_try_lowers_to_trap(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError
                catch ValueError:
                    raise
                return 9
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        catch_ir = main_ir[main_ir.index('catch_ValueError:'):main_ir.index('catch_unmatched:')]
        self.assertIn('call void @"cy_panic_null_ref"()', catch_ir)
        self.assertIn('unreachable', catch_ir)
        self.assertNotIn('br label %"after_catch"', catch_ir)

    def test_bare_raise_inside_catch_reraises_original_exception_to_outer_try(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    try:
                        raise ValueError
                    catch ValueError:
                        raise
                catch RuntimeError:
                    return 1
                catch ValueError:
                    return 7
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "bare_reraise_outer"), 7)
