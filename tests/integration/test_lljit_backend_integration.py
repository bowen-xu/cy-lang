import signal
import tempfile
import unittest
from contextlib import nullcontext
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest import mock

from cyc import main as cy_main
from cyc import jit_backend
from cyc import support
from cyc.compiler import compile_file
from cyc.grounding.grounding_space import support_sources
from cyc.lljit_loader import load_lljit
from cyc.support_runtime_policy import check_native_runtime_symbol_table
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated


ROOT = Path(__file__).resolve().parents[2]

MINIMAL_MAIN_IR = """
define i64 @main() {
entry:
  ret i64 42
}
"""

NO_MAIN_IR = """
define i64 @not_main() {
entry:
  ret i64 42
}
"""

SUPPORT_ALLOC_MAIN_IR = """
declare ptr @cy_alloc(i64, i64)
declare void @cy_dealloc(ptr)

define i64 @main() {
entry:
  %ptr = call ptr @cy_alloc(i64 8, i64 1)
  call void @cy_dealloc(ptr %ptr)
  ret i64 42
}
"""

SUPPORT_LIST_MAIN_IR = """
declare ptr @cy_list_create(i64)
declare void @cy_list_free(ptr)
declare void @cy_list_append(ptr, ptr)
declare ptr @cy_list_get_ref(ptr, i64)
declare i64 @cy_list_len(ptr)

define i64 @main() {
entry:
  %value = alloca i64, align 8
  store i64 41, ptr %value, align 8
  %list = call ptr @cy_list_create(i64 8)
  call void @cy_list_append(ptr %list, ptr %value)
  %len = call i64 @cy_list_len(ptr %list)
  %ref = call ptr @cy_list_get_ref(ptr %list, i64 0)
  %loaded = load i64, ptr %ref, align 8
  call void @cy_list_free(ptr %list)
  %result = add i64 %loaded, %len
  ret i64 %result
}
"""

SUPPORT_SET_MAIN_IR = """
declare ptr @cy_set_create(i64, i64, ptr, ptr, ptr)
declare void @cy_set_free(ptr)
declare void @cy_set_add(ptr, ptr)
declare i64 @cy_set_contains(ptr, ptr)
declare i64 @cy_set_len(ptr)
declare i64 @cy_set_remove(ptr, ptr)

define i64 @main() {
entry:
  %value = alloca i64, align 8
  store i64 40, ptr %value, align 8
  %set = call ptr @cy_set_create(i64 8, i64 0, ptr null, ptr null, ptr null)
  call void @cy_set_add(ptr %set, ptr %value)
  %contains = call i64 @cy_set_contains(ptr %set, ptr %value)
  %len = call i64 @cy_set_len(ptr %set)
  %removed = call i64 @cy_set_remove(ptr %set, ptr %value)
  call void @cy_set_free(ptr %set)
  %sum1 = add i64 39, %contains
  %sum2 = add i64 %sum1, %len
  %result = add i64 %sum2, %removed
  ret i64 %result
}
"""

SUPPORT_DICT_MAIN_IR = """
declare ptr @cy_dict_create(i64, i64, i64, ptr, ptr, ptr)
declare void @cy_dict_free(ptr)
declare void @cy_dict_set(ptr, ptr, ptr)
declare ptr @cy_dict_get_ref(ptr, ptr)
declare i64 @cy_dict_contains(ptr, ptr)
declare i64 @cy_dict_len(ptr)

define i64 @main() {
entry:
  %key = alloca i64, align 8
  %value = alloca i64, align 8
  store i64 7, ptr %key, align 8
  store i64 40, ptr %value, align 8
  %dict = call ptr @cy_dict_create(i64 8, i64 8, i64 0, ptr null, ptr null, ptr null)
  call void @cy_dict_set(ptr %dict, ptr %key, ptr %value)
  %contains = call i64 @cy_dict_contains(ptr %dict, ptr %key)
  %len = call i64 @cy_dict_len(ptr %dict)
  %ref = call ptr @cy_dict_get_ref(ptr %dict, ptr %key)
  %loaded = load i64, ptr %ref, align 8
  call void @cy_dict_free(ptr %dict)
  %sum1 = add i64 %loaded, %contains
  %result = add i64 %sum1, %len
  ret i64 %result
}
"""

SUPPORT_VREF_MAIN_IR = """
declare [2 x i64] @cy_make_vref(ptr, ptr)
declare ptr @cy_vref_object([2 x i64])
declare ptr @cy_vref_vtable([2 x i64])

define i64 @main() {
entry:
  %value = alloca i64, align 8
  store i64 42, ptr %value, align 8
  %ref = call [2 x i64] @cy_make_vref(ptr %value, ptr null)
  %obj = call ptr @cy_vref_object([2 x i64] %ref)
  %vtable = call ptr @cy_vref_vtable([2 x i64] %ref)
  %loaded = load i64, ptr %obj, align 8
  %is_null = icmp eq ptr %vtable, null
  %bonus = select i1 %is_null, i64 0, i64 1000
  %result = add i64 %loaded, %bonus
  ret i64 %result
}
"""

SUPPORT_TYPE_OBJECT_RESULT_MAIN_IR = """
%layout = type { i64, i64, i64, i64, ptr }
%result = type { i64, ptr, ptr }

declare ptr @cy_type_object_owned_result_alloc(ptr, ptr)
declare void @cy_type_object_owned_result_destroy(ptr)

define i64 @main() {
entry:
  %layout = alloca %layout, align 8
  %result = alloca %result, align 8
  %abi = getelementptr inbounds %layout, ptr %layout, i32 0, i32 0
  store i64 1, ptr %abi, align 8
  %actual_type = getelementptr inbounds %layout, ptr %layout, i32 0, i32 1
  store i64 42, ptr %actual_type, align 8
  %size = getelementptr inbounds %layout, ptr %layout, i32 0, i32 2
  store i64 8, ptr %size, align 8
  %align = getelementptr inbounds %layout, ptr %layout, i32 0, i32 3
  store i64 8, ptr %align, align 8
  %drop = getelementptr inbounds %layout, ptr %layout, i32 0, i32 4
  store ptr null, ptr %drop, align 8
  %data = call ptr @cy_type_object_owned_result_alloc(ptr %result, ptr %layout)
  %ok = icmp ne ptr %data, null
  call void @cy_type_object_owned_result_destroy(ptr %result)
  %answer = select i1 %ok, i64 42, i64 0
  ret i64 %answer
}
"""

SUPPORT_PRINT_CONVERSION_MAIN_IR = """
declare [2 x i64] @_int64_to_str(i64)
declare [2 x i64] @_uint64_to_str(i64)
declare [2 x i64] @_bool_to_str(i1)
declare [2 x i64] @_str_to_str([2 x i64])
declare void @_print([2 x i64])
declare void @cy_dealloc(ptr)

@empty = private unnamed_addr constant [1 x i8] zeroinitializer

define i64 @main() {
entry:
  %empty_ptr = ptrtoint ptr @empty to i64
  %empty0 = insertvalue [2 x i64] poison, i64 %empty_ptr, 0
  %empty = insertvalue [2 x i64] %empty0, i64 0, 1
  call void @_print([2 x i64] %empty)

  %signed = call [2 x i64] @_int64_to_str(i64 42)
  %signed_ptr_i = extractvalue [2 x i64] %signed, 0
  %signed_len = extractvalue [2 x i64] %signed, 1
  %signed_ptr = inttoptr i64 %signed_ptr_i to ptr
  %signed_first = load i8, ptr %signed_ptr, align 1
  %signed_len_ok = icmp eq i64 %signed_len, 2
  %signed_first_ok = icmp eq i8 %signed_first, 52

  %unsigned = call [2 x i64] @_uint64_to_str(i64 7)
  %unsigned_ptr_i = extractvalue [2 x i64] %unsigned, 0
  %unsigned_len = extractvalue [2 x i64] %unsigned, 1
  %unsigned_ptr = inttoptr i64 %unsigned_ptr_i to ptr
  %unsigned_first = load i8, ptr %unsigned_ptr, align 1
  %unsigned_len_ok = icmp eq i64 %unsigned_len, 1
  %unsigned_first_ok = icmp eq i8 %unsigned_first, 55

  %truth = call [2 x i64] @_bool_to_str(i1 true)
  %truth_len = extractvalue [2 x i64] %truth, 1
  %truth_len_ok = icmp eq i64 %truth_len, 4

  %roundtrip = call [2 x i64] @_str_to_str([2 x i64] %signed)
  %roundtrip_len = extractvalue [2 x i64] %roundtrip, 1
  %roundtrip_ok = icmp eq i64 %roundtrip_len, 2

  call void @cy_dealloc(ptr %signed_ptr)
  call void @cy_dealloc(ptr %unsigned_ptr)

  %ok1 = and i1 %signed_len_ok, %signed_first_ok
  %ok2 = and i1 %unsigned_len_ok, %unsigned_first_ok
  %ok3 = and i1 %truth_len_ok, %roundtrip_ok
  %ok4 = and i1 %ok1, %ok2
  %ok = and i1 %ok4, %ok3
  %answer = select i1 %ok, i64 42, i64 0
  ret i64 %answer
}
"""

SUPPORT_EH_MAIN_IR = """
%cy_str = type { ptr, i64 }
%cy_eh_exception_object = type { i64, %cy_str, ptr }

declare void @cy_throw(ptr)
declare ptr @cy_begin_catch(ptr)
declare void @cy_end_catch()
declare i64 @cy_caught_exception_type_id(ptr)
declare i32 @__cy_personality_v0(i32, i32, i64, ptr, ptr)

@message = private unnamed_addr constant [1 x i8] zeroinitializer

define i64 @main() personality ptr @__cy_personality_v0 {
entry:
  %object = alloca %cy_eh_exception_object, align 8
  %type_id = getelementptr inbounds %cy_eh_exception_object, ptr %object, i32 0, i32 0
  store i64 42, ptr %type_id, align 8
  %message = getelementptr inbounds %cy_eh_exception_object, ptr %object, i32 0, i32 1
  %message_ptr = getelementptr inbounds %cy_str, ptr %message, i32 0, i32 0
  store ptr @message, ptr %message_ptr, align 8
  %message_len = getelementptr inbounds %cy_str, ptr %message, i32 0, i32 1
  store i64 0, ptr %message_len, align 8
  %payload = getelementptr inbounds %cy_eh_exception_object, ptr %object, i32 0, i32 2
  store ptr null, ptr %payload, align 8
  invoke void @cy_throw(ptr %object)
          to label %unexpected unwind label %catch

unexpected:
  ret i64 0

catch:
  %lp = landingpad { ptr, i32 }
          catch ptr null
  %exn = extractvalue { ptr, i32 } %lp, 0
  %caught = call ptr @cy_begin_catch(ptr %exn)
  %caught_type = call i64 @cy_caught_exception_type_id(ptr %caught)
  call void @cy_end_catch()
  ret i64 %caught_type
}
"""

RUNTIME_SYMBOL_IR_CASES = (
    ("alloc", SUPPORT_ALLOC_MAIN_IR),
    ("list", SUPPORT_LIST_MAIN_IR),
    ("set", SUPPORT_SET_MAIN_IR),
    ("dict", SUPPORT_DICT_MAIN_IR),
    ("vref", SUPPORT_VREF_MAIN_IR),
    ("type_object_result", SUPPORT_TYPE_OBJECT_RESULT_MAIN_IR),
    ("print_conversion", SUPPORT_PRINT_CONVERSION_MAIN_IR),
    ("eh_throw_catch", SUPPORT_EH_MAIN_IR),
)

REAL_CY_EH_CASES = (
    (
        "finally_normal_path",
        """
def main() -> int64:
    value: int64 = 1
    try:
        value = 7
    finally:
        value = value + 35
    return value
""",
        ("__cy_personality_v0",),
    ),
    (
        "finally_after_raise",
        """
def main() -> int64:
    value: int64 = 1
    try:
        try:
            raise ValueError
            value = 0
        finally:
            value = 41
    except ValueError:
        return value + 1
    return 0
""",
        ("__cy_personality_v0", "cy_throw", "cy_rethrow"),
    ),
    (
        "builtin_reraise",
        """
def inner() -> int64:
    try:
        raise ValueError
    except ValueError as e:
        raise e
    return 0

def main() -> int64:
    try:
        return inner()
    except ValueError:
        return 42
""",
        ("__cy_personality_v0", "cy_throw", "cy_rethrow"),
    ),
    (
        "user_payload",
        """
class MyError(Exception):
    code: int64

    def __init__(self, code: int64):
        self.code = code

def main() -> int64:
    try:
        raise MyError(41)
    except MyError as e:
        return e.code + 1
    return 0
""",
        ("__cy_personality_v0", "cy_throw"),
    ),
    (
        "user_payload_reraise_preserves_payload",
        """
destroyed: int64 = 0

class MyError(Exception):
    code: int64

    def __init__(self, code: int64):
        self.code = code

    def __del__(self):
        global destroyed
        destroyed = destroyed + 1

def main() -> int64:
    try:
        try:
            raise MyError(42)
        except MyError as e:
            raise e
    except MyError as e:
        return e.code + destroyed * 100
    return 0
""",
        ("__cy_personality_v0", "cy_throw", "cy_rethrow", "MyError____del__"),
    ),
    (
        "constructor_cleanup_resumes_to_outer_handler",
        """
class Box:
    def __init__(self):
        raise ValueError("bad")

def make() -> int64:
    p: ref[Box] = new Box()
    del p
    return 0

def main() -> int64:
    try:
        return make()
    except ValueError:
        return 42
    return 0
""",
        ("__cy_personality_v0", "cy_throw", "resume {"),
    ),
    (
        "try_body_local_destructor_before_except_dispatch",
        """
destroyed: int64 = 0

class Tracked:
    def __init__(self):
        pass

    def __del__(self):
        global destroyed
        destroyed = destroyed + 1

def main() -> int64:
    try:
        value = Tracked()
        raise ValueError
    except ValueError:
        return destroyed + 41
    return 0
""",
        ("__cy_personality_v0", "cy_throw", "Tracked____del__"),
    ),
)

EXAMPLE_CY_CASES = (
    ("fib.cy", 55),
    ("for.cy", 10),
    ("foriter.cy", 45),
    ("forstep.cy", 20),
    ("forbreak.cy", 15),
    ("closure.cy", 42),
    ("capture.cy", 42),
    ("default.cy", 42),
    ("lambda.cy", 42),
    ("class.cy", 7),
    ("ref.cy", 42),
    ("opover.cy", 10),
    ("placement_new.cy", 29),
    ("try.cy", 99),
    ("raii.cy", 42),
    ("isinstance.cy", 1),
)


class CyLLJITBackendIntegrationTests(unittest.TestCase):
    def _require_lljit_backend(self, attributes):
        try:
            lljit = load_lljit()
        except Exception as exc:
            self.skipTest(f"lljit package is not importable: {exc}")
        for attribute in attributes:
            if not hasattr(lljit, attribute):
                self.skipTest(f"lljit package does not expose {attribute}")
        if not lljit.cy_support_runtime_symbols():
            self.skipTest("lljit native library was not built with Cy support runtime")
        return lljit

    def _execute_cy_source(self, source: str, module_name: str) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp) / "main.cy"
            source_path.write_text(source.lstrip(), encoding="utf-8")
            ir = compile_file(str(source_path), opt_level=2)
            linked_ir = support.link_support_into_module(ir, opt_level=2)
            result = support.execute_linked_ir(linked_ir, module_name, opt_level=2)
        return result, ir

    def _execute_cy_file(self, source_path: Path, module_name: str) -> int:
        ir = compile_file(
            str(source_path),
            search_paths=[str(source_path.parent), str(ROOT)],
            compiled={},
            opt_level=2,
        )
        linked_ir = support.link_support_into_module(ir, opt_level=2)
        return support.execute_linked_ir(linked_ir, module_name, opt_level=2)

    def test_lljit_backend_executes_linked_minimal_main(self):
        try:
            lljit = load_lljit()
        except Exception as exc:
            self.skipTest(f"lljit package is not importable: {exc}")
        for attribute in ("LLJIT", "EntrySignature", "link_ir_modules", "cy_support_runtime_symbols"):
            if not hasattr(lljit, attribute):
                self.skipTest(f"lljit package does not expose {attribute}")
        if not lljit.cy_support_runtime_symbols():
            self.skipTest("lljit native library was not built with Cy support runtime")

        linked_ir = support.link_support_into_module(MINIMAL_MAIN_IR, opt_level=2)
        result = support.execute_linked_ir(
            linked_ir,
            "lljit_integration_smoke",
            opt_level=2,
        )

        self.assertEqual(result, 42)

    def test_lljit_backend_reports_missing_main_without_legacy_fallback(self):
        lljit = self._require_lljit_backend(("run_ir", "link_ir_modules", "cy_support_runtime_symbols"))
        profiler = type("Profiler", (), {})()
        profiler.events = []
        profiler.stages = []
        profiler.event = lambda name, **meta: profiler.events.append((name, meta))
        profiler.stage = lambda name, **meta: profiler.stages.append((name, meta)) or nullcontext()

        with self.assertRaisesRegex(RuntimeError, "LLJIT backend failed") as raised:
            support.execute_linked_ir(
                NO_MAIN_IR,
                "lljit_missing_main_integration",
                opt_level=0,
                profiler=profiler,
            )

        self.assertIsInstance(raised.exception.__cause__, lljit.SymbolNotFoundError)
        self.assertIn("_main", str(raised.exception.__cause__))
        self.assertIn(
            ("support.lljit.lookup_entry", {"entry_symbol": "main"}),
            profiler.stages,
        )
        self.assertNotIn(
            "support.lljit.run_entry",
            [name for name, _meta in profiler.stages],
        )
        selected_events = {
            name: meta
            for name, meta in profiler.events
            if name in {"support.execution.selected", "support.execution.lljit", "support.execution.lljit_failed"}
        }
        self.assertFalse(selected_events["support.execution.selected"]["legacy_fallback"])
        self.assertFalse(selected_events["support.execution.selected"]["external_tool_subprocess"])
        self.assertFalse(selected_events["support.execution.lljit"]["legacy_fallback"])
        self.assertFalse(selected_events["support.execution.lljit"]["external_tool_subprocess"])
        self.assertFalse(selected_events["support.execution.lljit_failed"]["fallback"])

    def test_lljit_native_runtime_symbol_table_matches_support_policy(self):
        lljit = self._require_lljit_backend(("cy_support_runtime_symbols", "cy_support_runtime_info"))
        check = check_native_runtime_symbol_table(lljit.cy_support_runtime_symbols())
        info = lljit.cy_support_runtime_info()
        expected_sources = {
            source
            for source in support_sources()
            if source.endswith(".cpp")
        }

        self.assertGreater(check.exported_count, 0)
        self.assertEqual(check.forbidden_inline_primitives, ())
        self.assertEqual(check.forbidden_bitcode_fragments, ())
        self.assertTrue(info.available)
        self.assertEqual(info.symbol_count, check.exported_count)
        self.assertEqual(set(info.sources), expected_sources)

    def test_lljit_cy_capability_gate_accepts_current_runtime_and_eh(self):
        self._require_lljit_backend(("cy_support_runtime_symbols", "cy_support_runtime_info", "probe_cy_eh_support"))

        report = jit_backend.check_lljit_backend_capabilities(require_eh=True)

        self.assertTrue(report.available, report.message)
        self.assertTrue(report.runtime_symbols)
        self.assertTrue(report.runtime_metadata)
        self.assertTrue(report.eh_supported)
        self.assertEqual(report.missing, ())

    def test_lljit_backend_executes_runtime_symbols_without_support_ir_link(self):
        try:
            lljit = load_lljit()
        except Exception as exc:
            self.skipTest(f"lljit package is not importable: {exc}")
        for attribute in ("LLJIT", "EntrySignature", "attach_cy_support_runtime", "cy_support_runtime_symbols"):
            if not hasattr(lljit, attribute):
                self.skipTest(f"lljit package does not expose {attribute}")
        if not lljit.cy_support_runtime_symbols():
            self.skipTest("lljit native library was not built with Cy support runtime")

        for name, ir in RUNTIME_SYMBOL_IR_CASES:
            with self.subTest(name=name):
                result = support.execute_linked_ir(
                    ir,
                    f"lljit_support_symbols_{name}",
                    opt_level=0,
                )

                self.assertEqual(result, 42)

    def test_lljit_backend_executes_real_cy_source(self):
        self._require_lljit_backend(("run_ir", "link_ir_modules", "cy_support_runtime_symbols"))
        result, _ir = self._execute_cy_source(
            """
def main() -> int64:
    return 42
""",
            "lljit_cy_source",
        )

        self.assertEqual(result, 42)

    def test_run_file_real_path_has_no_support_ir_cache_api_to_touch(self):
        self._require_lljit_backend(("run_ir", "link_ir_modules", "cy_support_runtime_symbols"))
        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp) / "main.cy"
            source_path.write_text(
                """
def main() -> int64:
    return 42
""".lstrip(),
                encoding="utf-8",
            )
            with redirect_stderr(StringIO()):
                cy_main.run_file(str(source_path), opt_level=2)

        self.assertFalse(hasattr(support, "ensure_support_ir"))

    def test_lljit_backend_executes_real_cy_exception_source(self):
        self._require_lljit_backend(("run_ir", "link_ir_modules", "cy_support_runtime_symbols"))
        result, ir = self._execute_cy_source(
            """
def main() -> int64:
    try:
        raise ValueError
        return 0
    except ValueError:
        return 42
""",
            "lljit_cy_exception_source",
        )

        self.assertEqual(result, 42)
        self.assertIn("__cy_personality_v0", ir)
        self.assertIn("cy_throw", ir)

    def test_lljit_backend_reports_uncaught_cy_exception_through_safe_entry(self):
        lljit = self._require_lljit_backend(("run_ir", "link_ir_modules", "cy_support_runtime_symbols"))
        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp) / "main.cy"
            source_path.write_text(
                """
def main() -> int64:
    raise ValueError
    return 0
""".lstrip(),
                encoding="utf-8",
            )
            ir = compile_file(str(source_path), opt_level=2)
            linked_ir = support.link_support_into_module(ir, opt_level=2)

            with self.assertRaises(RuntimeError) as raised:
                support.execute_linked_ir(
                    linked_ir,
                    "lljit_uncaught_cy_exception_safe_entry",
                    opt_level=2,
                )

        self.assertIsInstance(raised.exception.__cause__, lljit.UncaughtJITExceptionError)
        self.assertIn("uncaught", str(raised.exception.__cause__))
        self.assertIn("__cy_personality_v0", ir)
        self.assertIn("cy_throw", ir)
        self.assertIn("cy_rethrow", linked_ir)
        self.assertNotIn('call void @"cy_panic_null_ref"()', linked_ir)

    def test_lljit_backend_reports_uncaught_cy_exception_message(self):
        lljit = self._require_lljit_backend(("run_ir", "link_ir_modules", "cy_support_runtime_symbols"))
        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp) / "main.cy"
            source_path.write_text(
                """
def main() -> int64:
    raise ValueError("bad")
    return 0
""".lstrip(),
                encoding="utf-8",
            )
            ir = compile_file(str(source_path), opt_level=2)
            linked_ir = support.link_support_into_module(ir, opt_level=2)

            with self.assertRaises(RuntimeError) as raised:
                support.execute_linked_ir(
                    linked_ir,
                    "lljit_uncaught_cy_exception_message",
                    opt_level=2,
                )

        self.assertIsInstance(raised.exception.__cause__, lljit.UncaughtJITExceptionError)
        cause_message = str(raised.exception.__cause__)
        self.assertIn("uncaught Cy exception", cause_message)
        self.assertIn("type_id=", cause_message)
        self.assertIn('message="bad"', cause_message)

    def test_lljit_backend_reports_destructor_throw_during_active_unwind(self):
        lljit = self._require_lljit_backend(("run_ir", "link_ir_modules", "cy_support_runtime_symbols"))
        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp) / "main.cy"
            source_path.write_text(
                """
class Box:
    def __del__(self):
        raise RuntimeError

def main() -> int64:
    try:
        b = Box()
        raise ValueError
    except RuntimeError:
        return 7
    except ValueError:
        return 9
""".lstrip(),
                encoding="utf-8",
            )
            ir = compile_file(str(source_path), opt_level=2)
            linked_ir = support.link_support_into_module(ir, opt_level=2)
            result = run_linked_main_result_isolated(
                ir,
                module_name="lljit_destructor_throw_during_active_unwind",
                opt_level=2,
            )

        # Destructor exceptions during active exception propagation report unraisable to stderr while outer try catches ValueError.
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Box.__del__\nRuntimeError\n",
        )
        self.assertIn("__cy_personality_v0", ir)
        self.assertIn("Box____del__", linked_ir)
        self.assertIn("__cy_report_unraisable_exception", linked_ir)
        self.assertNotIn("cy_terminate", ir)

    def test_lljit_backend_executes_real_cy_eh_matrix(self):
        self._require_lljit_backend(("run_ir", "link_ir_modules", "cy_support_runtime_symbols"))

        for name, source, required_ir_fragments in REAL_CY_EH_CASES:
            with self.subTest(name=name):
                result, ir = self._execute_cy_source(source, f"lljit_cy_eh_{name}")

                self.assertEqual(result, 42)
                for fragment in required_ir_fragments:
                    self.assertIn(fragment, ir)

    def test_lljit_backend_executes_representative_examples(self):
        self._require_lljit_backend(("run_ir", "link_ir_modules", "cy_support_runtime_symbols"))

        for rel_path, expected in EXAMPLE_CY_CASES:
            with self.subTest(path=rel_path):
                source_path = ROOT / "examples" / rel_path
                result = self._execute_cy_file(
                    source_path,
                    f"lljit_example_{source_path.stem}",
                )

                self.assertEqual(result, expected)

    def test_lljit_backend_executes_repository_fibonacci(self):
        self._require_lljit_backend(("run_ir", "link_ir_modules", "cy_support_runtime_symbols"))

        result = self._execute_cy_file(
            ROOT / "benchmarks" / "fibonacci" / "fibonacci.cy",
            "lljit_repository_fibonacci",
        )

        self.assertEqual(result, 0)

    def test_default_backend_repeated_runs_do_not_collide(self):
        self._require_lljit_backend(("run_ir", "link_ir_modules", "cy_support_runtime_symbols"))

        sources = (
            (
                """
def main() -> int64:
    return 41
""",
                41,
            ),
            (
                """
def main() -> int64:
    return 42
""",
                42,
            ),
        )

        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for index, (source, _expected) in enumerate(sources):
                path = Path(tmp) / f"main_{index}.cy"
                path.write_text(source.lstrip(), encoding="utf-8")
                paths.append(path)

            for round_index in range(4):
                path = paths[round_index % len(paths)]
                expected = sources[round_index % len(sources)][1]
                with self.subTest(round=round_index, expected=expected):
                    ir = compile_file(str(path), opt_level=2)
                    linked_ir = support.link_support_into_module(ir, opt_level=2)
                    result = support.jit_execute(
                        linked_ir,
                        "repeated_default_auto_collision_probe",
                        opt_level=2,
                    )

                    self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
