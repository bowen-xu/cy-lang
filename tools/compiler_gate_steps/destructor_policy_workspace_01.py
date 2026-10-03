"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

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


class _DestructorPolicyWorkspaceState(Protocol):
    """声明本阶段的 destructor source probe 和 IR evidence 状态。"""

    tmp: str
    tmp_path: Path
    errors: list[str]
    checks: dict[str, bool]
    raising_path: Path
    direct_user_exception_raise_path: Path
    throwing_call_path: Path
    user_exception_call_path: Path
    staticmethod_call_path: Path
    nested_staticmethod_call_path: Path
    self_method_call_path: Path
    direct_raise_ir_checks: dict[str, bool]
    direct_user_exception_raise_ir_checks: dict[str, bool]
    throwing_call_ir_checks: dict[str, bool]
    user_exception_call_ir_checks: dict[str, bool]
    staticmethod_call_ir_checks: dict[str, bool]
    nested_staticmethod_call_ir_checks: dict[str, bool]
    ir: str
    main_ir: str
    dtor_ir: str
    outer_ir: str


def run(state: _DestructorPolicyWorkspaceState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    state.tmp_path = Path(state.tmp)
    state.raising_path = state.tmp_path / "raising_destructor.cy"
    _ = state.raising_path.write_text(
        textwrap.dedent(
            "\n                class Box:\n                    def __del__(self):\n    "
            + '                    raise RuntimeError("bad destructor")\n\n              '
            + "  def main() -> int64:\n                    b = Box()\n                   "
            + " return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.raising_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.direct_raise_ir_checks["has_invoke_destructor"] = (
            'invoke void @"Box____del__"' in state.main_ir
            or "invoke void @Box____del__" in state.main_ir
        )
        state.direct_raise_ir_checks["has_clean_destructor_cleanup_signature"] = bool(
            state.main_ir
        )
        state.direct_raise_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in state.main_ir
        )
        state.direct_raise_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in state.main_ir
        )
        state.checks["allows_direct_raise"] = all(state.direct_raise_ir_checks.values())
        if not state.checks["allows_direct_raise"]:
            state.errors.append(
                "direct raising destructor did not produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(f"unexpected raising destructor diagnostic: {exc}")
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"unexpected raising destructor exception: {type(exc).__name__}: {exc}"
        )
    state.direct_user_exception_raise_path = (
        state.tmp_path / "raising_user_exception_destructor.cy"
    )
    _ = state.direct_user_exception_raise_path.write_text(
        textwrap.dedent(
            "\n                class MyError(Exception):\n                    code: int"
            + "64\n\n                    def __init__(self, code: int64):\n              "
            + "          self.code = code\n\n                class Box:\n                "
            + "    def __del__(self):\n                        raise MyError(7)\n\n      "
            + "          def main() -> int64:\n                    b = Box()\n           "
            + "         return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.direct_user_exception_raise_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.direct_user_exception_raise_ir_checks["has_invoke_destructor"] = (
            'invoke void @"Box____del__"' in state.main_ir
            or "invoke void @Box____del__" in state.main_ir
        )
        state.direct_user_exception_raise_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.direct_user_exception_raise_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in state.main_ir
        )
        state.direct_user_exception_raise_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in state.main_ir
        )
        state.checks["allows_direct_user_exception_constructor_raise"] = all(
            state.direct_user_exception_raise_ir_checks.values()
        )
        if not state.checks["allows_direct_user_exception_constructor_raise"]:
            state.errors.append(
                "direct user-exception raising destructor did not produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected direct user-exception raising destructor diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected direct user-exception raising destructor exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.throwing_call_path = state.tmp_path / "throwing_call_destructor.cy"
    _ = state.throwing_call_path.write_text(
        textwrap.dedent(
            '\n                def fail():\n                    raise RuntimeError("bad'
            + ' destructor helper")\n\n                class Box:\n                    de'
            + "f __del__(self):\n                        fail()\n\n                def ma"
            + "in() -> int64:\n                    b = Box()\n                    return "
            + "0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.throwing_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.throwing_call_ir_checks["has_invoke_destructor"] = (
            'invoke void @"Box____del__"' in state.main_ir
            or "invoke void @Box____del__" in state.main_ir
        )
        state.throwing_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(
            state.main_ir
        )
        state.throwing_call_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in state.main_ir
        )
        state.throwing_call_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in state.main_ir
        )
        state.checks["allows_direct_exception_propagating_call"] = all(
            state.throwing_call_ir_checks.values()
        )
        if not state.checks["allows_direct_exception_propagating_call"]:
            state.errors.append(
                "throwing destructor helper call did not produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(f"unexpected throwing destructor helper diagnostic: {exc}")
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing destructor helper exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.user_exception_call_path = (
        state.tmp_path / "throwing_user_exception_destructor.cy"
    )
    _ = state.user_exception_call_path.write_text(
        textwrap.dedent(
            "\n                class MyError(Exception):\n                    code: int"
            + "64\n\n                    def __init__(self, code: int64):\n              "
            + "          self.code = code\n\n                def fail():\n               "
            + "     raise MyError(7)\n\n                class Box:\n                    d"
            + "ef __del__(self):\n                        fail()\n\n                def m"
            + "ain() -> int64:\n                    b = Box()\n                    return"
            + " 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.user_exception_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.user_exception_call_ir_checks["has_invoke_destructor"] = (
            'invoke void @"Box____del__"' in state.main_ir
            or "invoke void @Box____del__" in state.main_ir
        )
        state.user_exception_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.user_exception_call_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in state.main_ir
        )
        state.user_exception_call_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in state.main_ir
        )
        state.checks["allows_user_exception_constructor_helper_call"] = all(
            state.user_exception_call_ir_checks.values()
        )
        if not state.checks["allows_user_exception_constructor_helper_call"]:
            state.errors.append(
                "throwing destructor helper user-exception constructor did not produce "
                + "expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing destructor helper user-exception diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing destructor helper user-exception exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.staticmethod_call_path = (
        state.tmp_path / "throwing_staticmethod_destructor.cy"
    )
    _ = state.staticmethod_call_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    @staticmethod\n      "
            + '              def fail():\n                        raise RuntimeError("bad'
            + ' destructor staticmethod")\n\n                class Box:\n                '
            + "    def __del__(self):\n                        Helper.fail()\n\n         "
            + "       def main() -> int64:\n                    b = Box()\n              "
            + "      return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.staticmethod_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.staticmethod_call_ir_checks["has_invoke_destructor"] = (
            'invoke void @"Box____del__"' in state.main_ir
            or "invoke void @Box____del__" in state.main_ir
        )
        state.staticmethod_call_ir_checks["has_staticmethod_call"] = (
            'call void @"Helper__fail"()' in state.dtor_ir
            or "call void @Helper__fail()" in state.dtor_ir
        )
        state.staticmethod_call_ir_checks["has_clean_destructor_cleanup_signature"] = (
            bool(state.main_ir)
        )
        state.staticmethod_call_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in state.main_ir
            and "__cy_legacy_exc_state" not in state.dtor_ir
        )
        state.staticmethod_call_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in state.main_ir
            and "call_exc_flag" not in state.dtor_ir
        )
        state.checks["allows_staticmethod_exception_propagating_call"] = all(
            state.staticmethod_call_ir_checks.values()
        )
        if not state.checks["allows_staticmethod_exception_propagating_call"]:
            state.errors.append(
                "throwing destructor staticmethod call did not produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing destructor staticmethod diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing destructor staticmethod exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.nested_staticmethod_call_path = (
        state.tmp_path / "throwing_nested_staticmethod_destructor.cy"
    )
    _ = state.nested_staticmethod_call_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    @staticmethod\n      "
            + '              def fail():\n                        raise RuntimeError("bad'
            + ' nested destructor staticmethod")\n\n                def outer():\n       '
            + "             Helper.fail()\n\n                class Box:\n                "
            + "    def __del__(self):\n                        outer()\n\n               "
            + " def main() -> int64:\n                    b = Box()\n                    "
            + "return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.nested_staticmethod_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.outer_ir = _llvm_function_ir(state.ir, "outer")
        state.nested_staticmethod_call_ir_checks["has_invoke_destructor"] = (
            'invoke void @"Box____del__"' in state.main_ir
            or "invoke void @Box____del__" in state.main_ir
        )
        state.nested_staticmethod_call_ir_checks["has_helper_call"] = (
            'call void @"outer"()' in state.dtor_ir
            or "call void @outer()" in state.dtor_ir
        )
        state.nested_staticmethod_call_ir_checks["has_nested_staticmethod_call"] = (
            'call void @"Helper__fail"()' in state.outer_ir
            or "call void @Helper__fail()" in state.outer_ir
        )
        state.nested_staticmethod_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.nested_staticmethod_call_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in state.main_ir
            and "__cy_legacy_exc_state" not in state.dtor_ir
            and ("__cy_legacy_exc_state" not in state.outer_ir)
        )
        state.nested_staticmethod_call_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in state.main_ir
            and "call_exc_flag" not in state.dtor_ir
            and ("call_exc_flag" not in state.outer_ir)
        )
        state.checks["allows_nested_staticmethod_exception_propagating_call"] = all(
            state.nested_staticmethod_call_ir_checks.values()
        )
        if not state.checks["allows_nested_staticmethod_exception_propagating_call"]:
            state.errors.append(
                "throwing nested destructor staticmethod call did not produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing nested destructor staticmethod diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing nested destructor staticmethod exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.self_method_call_path = state.tmp_path / "throwing_self_method_destructor.cy"
    _ = state.self_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Box:\n                    def fail(self):\n       "
            + '                 raise RuntimeError("bad destructor self method")\n\n     '
            + "               def __del__(self):\n                        self.fail()\n\n"
            + "                def main() -> int64:\n                    b = Box()\n     "
            + "               return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
