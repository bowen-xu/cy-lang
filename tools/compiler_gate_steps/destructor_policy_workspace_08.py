"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

import re
import textwrap
from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import (
    COMPILER_GATE_ROOT,
    compile_error_type,
    compile_gate_file,
    compiler_gate_probe_errors,
)
from tools.compiler_gate_probe_contract import llvm_function_ir as _llvm_function_ir

__all__: list[str] = []

def _unwind_cleanup_ir(function_ir: str) -> str:
    """提取 fail 调用异常路径中、重新抛出之前可达的基本块。"""

    invoke = re.search(
        r'invoke\s+void\s+@"?fail"?\([^\n]*\)\s*'
        + r'to\s+label\s+%"?[\w.$-]+"?\s+unwind\s+label\s+%"?([\w.$-]+)"?',
        function_ir,
    )
    if invoke is None:
        return ""
    labels = list(
        re.finditer(
            r'^"?([\w.$-]+)"?:[ \t]*(?:;[^\n]*)?$', function_ir, re.MULTILINE
        )
    )
    blocks = {
        match.group(1): function_ir[match.end() : labels[index + 1].start()]
        if index + 1 < len(labels)
        else function_ir[match.end() :]
        for index, match in enumerate(labels)
    }
    pending = [invoke.group(1)]
    visited: set[str] = set()
    parts: list[str] = []
    while pending:
        label = pending.pop()
        if label in visited or label not in blocks:
            continue
        visited.add(label)
        block = blocks[label]
        parts.append(block)
        if re.search(r'\b(?:invoke|call)\s+void\s+@"?cy_rethrow"?\(', block):
            continue
        pending.extend(re.findall(r'label\s+%"?([\w.$-]+)"?', block))
    return "\n".join(parts)


class _DestructorPolicyWorkspaceState(Protocol):
    """声明本阶段的临时源文件、IR 片段和 fail-closed 检查结果。"""

    tmp: str
    tmp_path: Path
    cleanup_owning_nested_helper_field_alias_path: Path
    cleanup_owning_constructor_path: Path
    active_unwind_path: Path
    clean_path: Path
    errors: list[str]
    checks: dict[str, bool]
    active_unwind_ir_checks: dict[str, bool]
    clean_ir_checks: dict[str, bool]
    ir: str
    main_ir: str
    cleanup_ir: str
    cleanup_start: int
    next_block: int
    dtor_ir: str


def run(state: _DestructorPolicyWorkspaceState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    _ = state.cleanup_owning_nested_helper_field_alias_path.write_text(
        textwrap.dedent(
            "\n                class Leaf:\n                    def __del__(self):\n "
            + "                       pass\n\n                    def fail(self):\n  "
            + '                      raise RuntimeError("bad cleanup-owning nested helper '
            + 'field alias")\n\n                class Helper:\n                    leaf: '
            + "Leaf\n\n                    def __init__(self):\n                     "
            + "   self.leaf = Leaf()\n\n                class Box:\n                 "
            + "   def outer(self):\n                        h = Helper()\n           "
            + "             leaf = h.leaf\n                        leaf.fail()\n\n   "
            + "                 def __del__(self):\n                        self.outer()\n\n "
            + "               def main() -> int64:\n                    b = Box()\n  "
            + "                  return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.cleanup_owning_nested_helper_field_alias_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "cleanup-owning nested-helper local-constructor field alias unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks["rejects_cleanup_owning_nested_helper_local_constructor_field_alias"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_cleanup_owning_nested_helper_local_constructor_field_alias"]:
            state.errors.append(
                f"unexpected cleanup-owning nested-helper field-alias diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"unexpected cleanup-owning nested-helper field-alias exception: {type(exc).__name__}: "
            + f"{exc}"
        )
    state.cleanup_owning_constructor_path = (
        state.tmp_path / "cleanup_owning_constructor_destructor.cy"
    )
    _ = state.cleanup_owning_constructor_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def __del__(self):\n "
            + "                       pass\n\n                class Box:\n           "
            + "         def __del__(self):\n                        h = Helper()\n\n "
            + "               def main() -> int64:\n                    b = Box()\n  "
            + "                  return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.cleanup_owning_constructor_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append("cleanup-owning construction inside destructor unexpectedly compiled")
    except compile_error_type() as exc:
        state.checks["rejects_cleanup_owning_constructor"] = (
            "__del__ cannot construct cleanup-owning values" in str(exc)
        )
        if not state.checks["rejects_cleanup_owning_constructor"]:
            state.errors.append(f"unexpected cleanup-owning constructor diagnostic: {exc}")
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected cleanup-owning constructor exception: " + f"{type(exc).__name__}: {exc}"
        )
    state.active_unwind_path = state.tmp_path / "active_unwind_destructor.cy"
    _ = state.active_unwind_path.write_text(
        textwrap.dedent(
            """
            class Box:
                def __del__(self):
                    raise RuntimeError("bad destructor")

            def fail():
                raise ValueError("original")

            def inner() -> int64:
                b = Box()
                fail()
                return 0

            def main() -> int64:
                try:
                    return inner()
                except RuntimeError:
                    return 7
                except ValueError:
                    return 9
                return 0
            """
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.active_unwind_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "inner")
        state.cleanup_ir = _unwind_cleanup_ir(state.main_ir)
        state.active_unwind_ir_checks["has_cleanup_landing"] = (
            "landingpad" in state.cleanup_ir and "cleanup" in state.cleanup_ir
        )
        terminates_on_active_unwind = (
            "eh_active_unwind_terminate" in state.cleanup_ir
            and ('call void @"cy_terminate"' in state.main_ir or "call void @cy_terminate" in state.main_ir)
        )
        state.active_unwind_ir_checks["calls_destructor_without_invoke"] = (
            'call void @"Box____del__"' in state.cleanup_ir
            or "call void @Box____del__" in state.cleanup_ir
            or (
                ('invoke void @"Box____del__"' in state.cleanup_ir or "invoke void @Box____del__" in state.cleanup_ir)
                and terminates_on_active_unwind
            )
        )
        state.active_unwind_ir_checks["does_not_invoke_destructor_to_local_handler"] = (
            'invoke void @"Box____del__"' not in state.cleanup_ir
            and "invoke void @Box____del__" not in state.cleanup_ir
        ) or terminates_on_active_unwind
        state.active_unwind_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in state.main_ir
        )
        state.active_unwind_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in state.main_ir
        )
        if not all(state.active_unwind_ir_checks.values()):
            state.errors.append(
                "active-unwind destructor double-exception policy did not produce expected "
                + "terminate-style cleanup IR"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected active-unwind destructor exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.clean_path = state.tmp_path / "clean_destructor.cy"
    _ = state.clean_path.write_text(
        textwrap.dedent(
            "\n                def helper() -> int64:\n                    return 1\n\n "
            + "               class Box:\n                    def __del__(self):\n   "
            + "                     helper()\n\n                def main() -> int64:\n "
            + "                   b = Box()\n                    return 0\n          "
            + "      "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.clean_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.clean_ir_checks["has_helper_call"] = (
            'call i64 @"helper"()' in state.dtor_ir or "call i64 @helper()" in state.dtor_ir
        )
        state.clean_ir_checks["has_clean_destructor_signature"] = bool(state.dtor_ir)
        state.clean_ir_checks["has_no_legacy_state"] = "__cy_legacy_exc_state" not in state.dtor_ir
        state.clean_ir_checks["has_no_call_exc_flag"] = "call_exc_flag" not in state.dtor_ir
        state.checks["clean_no_unwind_helper"] = all(state.clean_ir_checks.values())
        if not state.checks["clean_no_unwind_helper"]:
            state.errors.append("clean destructor helper call did not produce expected clean IR")
    except compiler_gate_probe_errors() as exc:
        state.errors.append(f"unexpected clean destructor exception: {type(exc).__name__}: {exc}")
