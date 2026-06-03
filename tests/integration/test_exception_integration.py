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

    def test_catch_as_exposes_null_payload_field_for_builtin_exception(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise RuntimeError("bad")
                catch RuntimeError as e:
                    if e.payload == None:
                        return 1
                    return 0
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "catch_payload_field_null"), 1)

    def test_except_keyword_alias_catches_builtin_exception(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                except ValueError as e:
                    return len(e.message)
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "except_keyword_alias"), 3)

    def test_finally_runs_after_normal_try_body(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 1
                try:
                    value = value + 2
                finally:
                    value = value + 10
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "finally_normal_try"), 13)

    def test_finally_runs_after_matching_except(self):
        module, ir = compile_source("""
            def main() -> int64:
                value = 1
                try:
                    raise ValueError
                except ValueError:
                    value = value + 2
                finally:
                    value = value + 10
                return value
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "finally_after_except"), 13)

    def test_finally_runs_before_return_leaves_try(self):
        module, ir = compile_source("""
            marker: int64 = 0

            def f() -> int64:
                global marker
                try:
                    return 5
                finally:
                    marker = 7

            def main() -> int64:
                value = f()
                return value + marker * 10
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "finally_before_return"), 75)

    def test_finally_return_overrides_try_return(self):
        module, ir = compile_source("""
            def f() -> int64:
                try:
                    return 1
                finally:
                    return 2

            def main() -> int64:
                return f()
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "finally_return_override"), 2)

    def test_finally_raise_overrides_try_return(self):
        module, ir = compile_source("""
            def f() -> int64:
                try:
                    return 1
                finally:
                    raise RuntimeError
                return 0

            def main() -> int64:
                try:
                    return f()
                except RuntimeError:
                    return 8
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "finally_raise_override"), 8)

    def test_finally_call_exception_is_not_caught_by_same_except(self):
        module, ir = compile_source("""
            def fail() -> int64:
                raise RuntimeError
                return 0

            def main() -> int64:
                try:
                    try:
                        return 1
                    except RuntimeError:
                        return 100
                    finally:
                        fail()
                except RuntimeError:
                    return 7
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "finally_call_exception_outer"), 7)

    def test_finally_runs_before_break_and_continue(self):
        module, ir = compile_source("""
            def main() -> int64:
                i = 0
                total = 0
                while i < 3:
                    i = i + 1
                    try:
                        if i == 1:
                            continue
                        if i == 2:
                            break
                    finally:
                        total = total + 10
                    total = total + 100
                return total + i
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "finally_break_continue"), 22)

    def test_finally_runs_before_exception_reaches_outer_except(self):
        module, ir = compile_source("""
            marker: int64 = 0

            def main() -> int64:
                global marker
                try:
                    try:
                        raise ValueError
                    finally:
                        marker = 9
                except ValueError:
                    return marker
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "finally_before_outer_except"), 9)

    def test_try_finally_without_except_does_not_swallow_exception(self):
        module, ir = compile_source("""
            marker: int64 = 0

            def main() -> int64:
                global marker
                try:
                    try:
                        raise RuntimeError
                    finally:
                        marker = 6
                except RuntimeError:
                    return marker
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "finally_only_propagates"), 6)

    def test_catch_as_payload_field_type_is_uref(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    raise ValueError("bad")
                catch ValueError as e:
                    if e.payload == None:
                        return 1
                return 0
        """)

        main = next(decl for decl in module.declarations if getattr(decl, "name", None) == "main")
        try_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirTry))
        catch_body = try_stmt.catch_clauses[0][2]
        condition = catch_body[0].cond
        self.assertEqual(repr(condition.left.resolved_type), "uref")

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

        self.assertIn('%"__cy_exc_state_message"', ir)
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

    def test_user_exception_payload_can_be_recovered_in_catch(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(42)
                catch MyError as e:
                    p = ref[MyError].unsafe_cast(e.payload)
                    return p().code
                return 0
        """)

        self.assertIn('%"__cy_exc_state_payload"', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_payload_catch"), 42)

    def test_user_exception_catch_as_binds_typed_ref(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(44)
                catch MyError as e:
                    return e().code
                return 0
        """)

        main = next(decl for decl in module.declarations if getattr(decl, "name", None) == "main")
        try_stmt = next(stmt for stmt in main.body if isinstance(stmt, HirTry))
        catch_decl = try_stmt._catch_decls[0]
        self.assertEqual(repr(catch_decl.resolved_type), "ref[Unresolved(MyError)]")

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_catch_as_typed_ref"), 44)

    def test_user_exception_catch_as_reads_field_directly(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(45)
                catch MyError as e:
                    return e.code
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_catch_as_direct_field"), 45)

    def test_user_exception_can_raise_default_constructible_class_name(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64 = 46):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError
                catch MyError as e:
                    return e.code
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_raise_class_name"), 46)

    def test_user_exception_class_name_requires_default_constructor(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class MyError(Exception):
                    def __init__(self, code: int64):
                        self.code = code

                def main() -> int64:
                    raise MyError
                    return 0
            """)

    def test_user_exception_raise_requires_base_exception_subclass(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class NotError:
                    def __init__(self, code: int64):
                        self.code = code

                def main() -> int64:
                    raise NotError(1)
                    return 0
            """)

    def test_catch_type_requires_base_exception_subclass(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class NotError:
                    pass

                def main() -> int64:
                    try:
                        raise ValueError
                    catch NotError:
                        return 1
                    return 0
            """)

    def test_builtin_exception_catch_matches_user_exception_subclass(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    raise MyError(47)
                catch Exception:
                    return 47
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "builtin_catch_matches_user_exception"), 47)

    def test_user_exception_payload_propagates_across_function_call(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def fail() -> int64:
                raise MyError(17)
                return 0

            def main() -> int64:
                try:
                    return fail()
                catch MyError as e:
                    p = ref[MyError].unsafe_cast(e.payload)
                    return p().code
                return 0
        """)

        self.assertIn('call i64 @"fail"({i64, i64, {i8*, i64}, i8*}* %"exc_state', ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_payload_cross_function"), 17)

    def test_cross_function_user_exception_catch_as_typed_ref(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def fail() -> int64:
                raise MyError(19)
                return 0

            def main() -> int64:
                try:
                    return fail()
                catch MyError as e:
                    return e().code
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "cross_function_user_exception_typed_ref"), 19)

    def test_user_exception_ref_value_can_be_raised(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                p: ref[MyError] = new MyError(51)
                try:
                    raise p
                catch MyError as e:
                    return e.code
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_ref_raise"), 51)

    def test_user_exception_value_can_be_raised_by_heap_copy(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                err = MyError(52)
                try:
                    raise err
                catch MyError as e:
                    return e.code
                return 0
        """)

        self.assertIn("new_obj_copy", ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_value_raise"), 52)

    def test_raise_ref_requires_base_exception_subclass(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class NotError:
                    def __init__(self, code: int64):
                        self.code = code

                def main() -> int64:
                    p: ref[NotError] = new NotError(1)
                    raise p
                    return 0
            """)

    def test_raise_exception_ref_transfers_payload_ownership(self):
        with self.assertRaises(ModuleLoadError):
            compile_source("""
                class MyError(Exception):
                    def __init__(self, code: int64):
                        self.code = code

                def main() -> int64:
                    p: ref[MyError] = new MyError(53)
                    try:
                        raise p
                    catch MyError:
                        pass
                    del p
                    return 0
            """)

    def test_raise_destructible_exception_value_moves_payload_ownership(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def run() -> int64:
                global destroyed
                err = MyError(54)
                try:
                    raise err
                catch MyError as e:
                    return e.code + destroyed * 100
                return 0

            def main() -> int64:
                value = run()
                return value + destroyed * 1000
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "destructible_exception_value_move"), 1054)

    def test_raise_destructible_exception_return_value_heap_copies_payload(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def make_error() -> MyError:
                return MyError(55)

            def run() -> int64:
                global destroyed
                try:
                    raise make_error()
                catch MyError as e:
                    return e.code + destroyed * 100
                return 0

            def main() -> int64:
                value = run()
                return value + destroyed * 1000
        """)

        make_error_ir = ir[ir.index('define {i64} @"make_error"'):]
        make_error_ir = make_error_ir[:make_error_ir.index('\ndefine ', 1)]
        run_ir = ir[ir.index('define i64 @"run"'):]
        run_ir = run_ir[:run_ir.index('\ndefine ', 1)]
        self.assertIn('call void @"MyError____del__"', make_error_ir)
        self.assertEqual(run_ir.count('call void @"MyError____del__"'), 1)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "destructible_exception_return_value_copy"), 2155)

    def test_bare_reraise_preserves_user_exception_payload(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

            def main() -> int64:
                try:
                    try:
                        raise MyError(23)
                    catch MyError:
                        raise
                catch MyError as e:
                    p = ref[MyError].unsafe_cast(e.payload)
                    return p().code
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_payload_bare_reraise"), 23)

    def test_builtin_catch_binding_reraise_preserves_type_and_message(self):
        module, ir = compile_source("""
            def main() -> int64:
                try:
                    try:
                        raise ValueError("bad")
                    catch ValueError as e:
                        raise e
                catch RuntimeError:
                    return 1
                catch ValueError as e:
                    return len(e.message)
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "builtin_catch_binding_reraise"), 3)

    def test_user_exception_catch_binding_reraise_preserves_payload(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def main() -> int64:
                try:
                    try:
                        raise MyError(29)
                    catch MyError as e:
                        raise e
                catch MyError as e:
                    return e.code + destroyed * 100
                return 0
        """)

        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_catch_binding_reraise"), 29)

    def test_uncaught_user_exception_catch_binding_reraise_cleans_payload_before_trap(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    pass

            def main() -> int64:
                try:
                    raise MyError(30)
                catch MyError as e:
                    raise e
                return 0
        """)

        catch_ir = ir[ir.index('catch_MyError:'):]
        self.assertLess(catch_ir.index('call void @"MyError____del__"'), catch_ir.rindex('call void @"cy_panic_null_ref"()'))

    def test_user_exception_payload_is_destroyed_after_catch_body(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    pass

            def main() -> int64:
                result = 0
                try:
                    raise MyError(31)
                catch MyError as e:
                    p = ref[MyError].unsafe_cast(e.payload)
                    result = p().code
                return result
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('payload_cleanup_MyError:', main_ir)
        self.assertIn('call void @"MyError____del__"', main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_payload_cleanup_after_catch"), 31)

    def test_user_exception_payload_is_destroyed_after_builtin_parent_catch(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def main() -> int64:
                global destroyed
                try:
                    raise MyError(32)
                except Exception:
                    pass
                return destroyed
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('payload_cleanup_MyError:', main_ir)
        self.assertIn('call void @"MyError____del__"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_payload_cleanup_parent_catch"), 1)

    def test_user_exception_payload_is_destroyed_before_catch_return(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    pass

            def main() -> int64:
                try:
                    raise MyError(37)
                catch MyError as e:
                    p = ref[MyError].unsafe_cast(e.payload)
                    value = p().code
                    return value
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('payload_cleanup_MyError:', main_ir)
        self.assertIn('call void @"MyError____del__"', main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_payload_cleanup_return"), 37)

    def test_user_exception_payload_is_destroyed_before_replaced_by_new_raise(self):
        module, ir = compile_source("""
            destroyed: int64 = 0

            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def main() -> int64:
                global destroyed
                try:
                    try:
                        raise MyError(41)
                    catch MyError:
                        raise RuntimeError
                catch RuntimeError:
                    return destroyed
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertIn('payload_cleanup_MyError:', main_ir)
        self.assertIn('call void @"MyError____del__"', main_ir)
        self.assertIn('call void @"cy_dealloc"', main_ir)
        linked = link_support_into_module(ir)
        self.assertEqual(jit_execute(linked, "user_exception_payload_cleanup_new_raise"), 1)

    def test_uncaught_user_exception_payload_is_destroyed_before_trap(self):
        module, ir = compile_source("""
            class MyError(Exception):
                def __init__(self, code: int64):
                    self.code = code

                def __del__(self):
                    pass

            def main() -> int64:
                raise MyError(43)
                return 0
        """)

        main_ir = ir[ir.index('define i64 @"main"'):]
        self.assertLess(main_ir.index('call void @"MyError____del__"'), main_ir.rindex('call void @"cy_panic_null_ref"()'))
        self.assertIn('call void @"cy_dealloc"', main_ir)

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

        self.assertIn('define i64 @"fail"({i64, i64, {i8*, i64}, i8*}* %"__cy_exc_state")', ir)
        self.assertIn('call i64 @"fail"({i64, i64, {i8*, i64}, i8*}* %"exc_state', ir)
        self.assertIn('%"__cy_exc_state_payload"', ir)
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
        cleanup_region = main_ir[main_ir.index('call_exception_cleanup:'):]
        self.assertIn('call void @"cy_panic_null_ref"()', cleanup_region)
        self.assertIn("unreachable", cleanup_region)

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

        self.assertIn('define i64 @"leaf"({i64, i64, {i8*, i64}, i8*}* %"__cy_exc_state")', ir)
        self.assertIn('define i64 @"middle"({i64, i64, {i8*, i64}, i8*}* %"__cy_exc_state")', ir)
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

        self.assertIn('define i64 @"Box__fail"({i64}* %"self", {i64, i64, {i8*, i64}, i8*}* %"__cy_exc_state")', ir)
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
        self.assertIn('{i64, i64, {i8*, i64}, i8*}* %"__cy_exc_state"', ir)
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
        self.assertIn('{i64, i64, {i8*, i64}, i8*}* %"__cy_exc_state"', ir)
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
        cleanup_region = main_ir[main_ir.index('call_exception_cleanup:'):]
        self.assertIn('call void @"cy_panic_null_ref"()', cleanup_region)
        self.assertIn("unreachable", cleanup_region)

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

        self.assertIn('define i64 @"Box__leaf"({i64}* %"self", {i64, i64, {i8*, i64}, i8*}* %"__cy_exc_state")', ir)
        self.assertIn('define i64 @"Box__middle"({i64}* %"self", {i64, i64, {i8*, i64}, i8*}* %"__cy_exc_state")', ir)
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
        self.assertLess(main_ir.index('call void @"Tracked____del__"'), main_ir.index('catch_dispatch:'))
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
        catch_entry_ir = ir_block(main_ir, "catch_ValueError")
        catch_region = main_ir[main_ir.index('catch_ValueError:'):]
        self.assertIn('call void @"cy_panic_null_ref"()', catch_region)
        self.assertIn('unreachable', catch_region)
        self.assertNotIn('br label %"after_catch"', catch_entry_ir)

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
        catch_entry_ir = ir_block(main_ir, "catch_ValueError")
        catch_region = main_ir[main_ir.index('catch_ValueError:'):]
        self.assertIn('call void @"cy_panic_null_ref"()', catch_region)
        self.assertIn('unreachable', catch_region)
        self.assertNotIn('br label %"after_catch"', catch_entry_ir)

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
