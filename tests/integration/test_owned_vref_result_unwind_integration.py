"""动态 owned result 销毁的异常释放边界。"""

from __future__ import annotations

import unittest
from typing import Protocol, cast

from cyc.lljit_loader import load_lljit
from cyc.support import link_support_into_module
from tests.integration.ref_model_helpers import compile_source

_SOURCE = """
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Dog:
    def __init__(self):
        pass
    def __del__(self):
        raise ValueError("drop")
    def speak(self) -> int64:
        return 42
def exercise() -> int64:
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    return item.speak()
def main() -> int64:
    try:
        exercise()
    except ValueError:
        return 42
    return 0
"""

# 通过已生成的销毁 wrapper 检查实际 runtime header：
# 0 表示未构造，发生析构异常时仍需释放数据、清零并保留原异常。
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
    """验证真实 runtime 与生成 wrapper 的行为契约。"""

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
