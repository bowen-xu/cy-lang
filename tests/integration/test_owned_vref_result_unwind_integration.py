"""Exception and deallocation boundary for dynamic owned result destruction."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Protocol, cast

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from cyc.lljit_loader import load_lljit
from cyc.support import link_support_into_module
from tests.integration.ref_model_helpers import compile_source

_ROOT = Path(__file__).resolve().parents[2]

_SOURCE = """
destroyed: int64 = 0
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Dog:
    def __init__(self):
        pass
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
        raise ValueError("drop")
    def speak(self) -> int64:
        return 42
def exercise() -> int64:
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    return item.speak()
def main() -> int64:
    try:
        code = exercise()
        if code == 42 and destroyed == 1:
            return 42
        return destroyed
    except ValueError:
        return 99
"""

# Inspect the actual runtime header via the generated destruction wrapper:
# 0 means unconstructed; on destructor exception, still free data, zero out, and preserve original exception.
_PROBE_IR = """
@probe_count = global i64 0
@probe_message = constant [1 x i8] zeroinitializer
@probe_exception = global {i64, {ptr, i64}, ptr} {i64 42, {ptr, i64} {ptr @probe_message, i64 0}, ptr null}
@probe_layout = constant {i64, i64, i64, i64, ptr} {i64 1, i64 777, i64 8, i64 8, ptr @probe_drop}
define void @probe_drop(ptr %data) {
entry:
  %old = load i64, ptr @probe_count
  %new = add i64 %old, 1
  store i64 %new, ptr @probe_count
  call void @cy_throw(ptr @probe_exception)
  unreachable
}
define i64 @probe_empty() {
entry:
  call void @__cy_owned_result_destroy_with_unwind(ptr null)
  %h = alloca {i64, ptr, ptr}
  store {i64, ptr, ptr} zeroinitializer, ptr %h
  call void @__cy_owned_result_destroy_with_unwind(ptr %h)
  call void @__cy_owned_result_destroy_with_unwind(ptr %h)
  ret i64 42
}
define i64 @probe_uninitialized() {
entry:
  %h = alloca {i64, ptr, ptr}
  %data = call ptr @cy_type_object_owned_result_alloc(ptr %h, ptr @probe_layout)
  call void @__cy_owned_result_destroy_with_unwind(ptr %h)
  call void @__cy_owned_result_destroy_with_unwind(ptr %h)
  %id = load i64, ptr %h
  %dp = getelementptr {i64, ptr, ptr}, ptr %h, i32 0, i32 1
  %lp = getelementptr {i64, ptr, ptr}, ptr %h, i32 0, i32 2
  %data_after = load ptr, ptr %dp
  %layout_after = load ptr, ptr %lp
  %a = icmp eq i64 %id, 0
  %b = icmp eq ptr %data_after, null
  %c = icmp eq ptr %layout_after, null
  %ab = and i1 %a, %b
  %abc = and i1 %ab, %c
  %count = load i64, ptr @probe_count
  %not_called = icmp eq i64 %count, 0
  %ok = and i1 %abc, %not_called
  %answer = select i1 %ok, i64 42, i64 0
  ret i64 %answer
}
define i64 @probe_throw() personality ptr @__cy_personality_v0 {
entry:
  %h = alloca {i64, ptr, ptr}
  %data = call ptr @cy_type_object_owned_result_alloc(ptr %h, ptr @probe_layout)
  store i64 777, ptr %h
  invoke void @__cy_owned_result_destroy_with_unwind(ptr %h) to label %fail unwind label %catch
fail:
  ret i64 0
catch:
  %lp = landingpad {ptr, i32} catch ptr null
  %exn = extractvalue {ptr, i32} %lp, 0
  %caught = call ptr @cy_begin_catch(ptr %exn)
  %type = call i64 @cy_caught_exception_type_id(ptr %caught)
  %id = load i64, ptr %h
  %dp = getelementptr {i64, ptr, ptr}, ptr %h, i32 0, i32 1
  %layoutp = getelementptr {i64, ptr, ptr}, ptr %h, i32 0, i32 2
  %data_after = load ptr, ptr %dp
  %layout_after = load ptr, ptr %layoutp
  call void @__cy_owned_result_destroy_with_unwind(ptr %h)
  %count = load i64, ptr @probe_count
  call void @cy_end_catch()
  %a = icmp eq i64 %id, 0
  %b = icmp eq ptr %data_after, null
  %c = icmp eq ptr %layout_after, null
  %d = icmp eq i64 %count, 1
  %e = icmp eq i64 %type, 42
  %ab = and i1 %a, %b
  %cd = and i1 %c, %d
  %abcd = and i1 %ab, %cd
  %ok = and i1 %abcd, %e
  %answer = select i1 %ok, i64 42, i64 0
  ret i64 %answer
}
"""


class _ExecutionBackend(Protocol):
    def run_ir(
        self, ir: str, *, module_name: str, entry_symbol: str, require_eh: bool
    ) -> int: ...


class OwnedResultUnwindTests(unittest.TestCase):
    """Verify behavioral contract between the real runtime and generated wrappers."""

    def test_real_owned_result_destructor_unwinds_jit_and_native(self) -> None:
        """Destructor exceptions from concrete dynamically typed results propagate only once."""
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            source = directory / "main.cy"
            _ = source.write_text(_SOURCE, encoding="utf-8")
            for optimization in (0, 2):
                with self.subTest(backend="jit", optimization=optimization):
                    ir = compile_file(
                        str(source),
                        search_paths=[str(directory), str(_ROOT)],
                        opt_level=optimization,
                    )
                    ir_path = directory / "module.ll"
                    _ = ir_path.write_text(ir, encoding="utf-8")
                    script = (
                        "import sys; from pathlib import Path; "
                        "from tests.integration.lljit_execution_helpers "
                        "import run_linked_main_value; "
                        "ir = Path(sys.argv[1]).read_text(encoding='utf-8'); "
                        "value = run_linked_main_value(ir, entry_symbol='main', "
                        "opt_level=int(sys.argv[2])); "
                        "raise SystemExit(value % 256)"
                    )
                    result = subprocess.run(
                        [sys.executable, "-c", script, str(ir_path), str(optimization)],
                        cwd=_ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=30,
                    )
                    self.assertEqual(
                        result.stderr,
                        "Exception ignored in: Dog.__del__\nValueError: drop\n",
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
                with self.subTest(backend="native", optimization=optimization):
                    if not check_in_process_linker_capabilities().available:
                        self.skipTest("当前平台不支持进程内原生链接")
                    executable = directory / "program"
                    built = subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "cyc.main",
                            "build",
                            f"-O{optimization}",
                            str(source),
                            "-o",
                            str(executable),
                        ],
                        cwd=_ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=120,
                    )
                    self.assertEqual(built.returncode, 0, built.stderr)
                    result = subprocess.run(
                        [str(executable)],
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=30,
                    )
                    self.assertEqual(
                        result.stderr,
                        "Exception ignored in: Dog.__del__\nValueError: drop\n",
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)

    def test_generated_wrapper_handles_empty_partial_and_throwing_headers(self) -> None:
        _, ir = compile_source(_SOURCE)
        linked_ir = link_support_into_module(ir) + _PROBE_IR
        backend = cast(_ExecutionBackend, cast(object, load_lljit()))
        for entry in ("probe_empty", "probe_uninitialized", "probe_throw"):
            with self.subTest(entry=entry):
                result = backend.run_ir(
                    linked_ir,
                    module_name=entry,
                    entry_symbol=entry,
                    require_eh=True,
                )
                self.assertEqual(result, 42)
