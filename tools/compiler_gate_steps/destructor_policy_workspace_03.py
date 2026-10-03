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
from tools.compiler_gate_probe_contract import llvm_ir_has_call as _llvm_ir_has_call
from tools.compiler_gate_probe_contract import llvm_ir_has_invoke as _llvm_ir_has_invoke
from tools.compiler_gate_probe_contract import (
    llvm_ir_has_no_call_exc_flag as _llvm_ir_has_no_call_exc_flag,
)
from tools.compiler_gate_probe_contract import (
    llvm_ir_has_no_legacy_state as _llvm_ir_has_no_legacy_state,
)

__all__: list[str] = []


class _DestructorPolicyWorkspaceState(Protocol):
    """声明本阶段的 self/field/local-constructor 源文件和 IR checks。"""

    tmp: str
    tmp_path: Path
    errors: list[str]
    checks: dict[str, bool]
    nested_self_ref_method_call_path: Path
    nested_self_cref_method_call_path: Path
    self_field_method_call_path: Path
    nested_self_field_method_call_path: Path
    local_constructor_method_call_path: Path
    nested_self_ref_method_call_ir_checks: dict[str, bool]
    nested_self_cref_method_call_ir_checks: dict[str, bool]
    self_field_method_call_ir_checks: dict[str, bool]
    nested_self_field_method_call_ir_checks: dict[str, bool]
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
    try:
        state.ir = compile_gate_file(
            str(state.nested_self_ref_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.outer_ir = _llvm_function_ir(state.ir, "Box__outer")
        state.nested_self_ref_method_call_ir_checks["has_invoke_destructor"] = (
            _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        )
        state.nested_self_ref_method_call_ir_checks["has_self_method_call"] = (
            _llvm_ir_has_call(state.dtor_ir, "void", "Box__outer")
        )
        state.nested_self_ref_method_call_ir_checks[
            "has_nested_self_ref_method_call"
        ] = _llvm_ir_has_call(state.outer_ir, "void", "Box__fail")
        state.nested_self_ref_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.nested_self_ref_method_call_ir_checks["has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir, state.outer_ir)
        )
        state.nested_self_ref_method_call_ir_checks["has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir, state.outer_ir)
        )
        state.checks["allows_nested_self_ref_method_exception_propagating_call"] = all(
            state.nested_self_ref_method_call_ir_checks.values()
        )
        if not state.checks["allows_nested_self_ref_method_exception_propagating_call"]:
            state.errors.append(
                "throwing nested destructor self-ref-method call did not produce "
                + "expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing nested destructor self-ref-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing nested destructor self-ref-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.nested_self_cref_method_call_path = (
        state.tmp_path / "throwing_nested_self_cref_method_destructor.cy"
    )
    _ = state.nested_self_cref_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Box:\n                    @const\n                "
            + '    def fail(self):\n                        raise RuntimeError("bad destr'
            + 'uctor nested self-cref method")\n\n                    def outer(self):\n '
            + "                       borrowed: cref[Box] = cref(self)\n                 "
            + "       borrowed.fail()\n\n                    def __del__(self):\n        "
            + "                self.outer()\n\n                def main() -> int64:\n    "
            + "                b = Box()\n                    return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.nested_self_cref_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.outer_ir = _llvm_function_ir(state.ir, "Box__outer")
        state.nested_self_cref_method_call_ir_checks["has_invoke_destructor"] = (
            _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        )
        state.nested_self_cref_method_call_ir_checks["has_self_method_call"] = (
            _llvm_ir_has_call(state.dtor_ir, "void", "Box__outer")
        )
        state.nested_self_cref_method_call_ir_checks[
            "has_nested_self_cref_method_call"
        ] = _llvm_ir_has_call(state.outer_ir, "void", "Box__fail")
        state.nested_self_cref_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.nested_self_cref_method_call_ir_checks["has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir, state.outer_ir)
        )
        state.nested_self_cref_method_call_ir_checks["has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir, state.outer_ir)
        )
        state.checks["allows_nested_self_cref_method_exception_propagating_call"] = all(
            state.nested_self_cref_method_call_ir_checks.values()
        )
        if not state.checks[
            "allows_nested_self_cref_method_exception_propagating_call"
        ]:
            state.errors.append(
                "throwing nested destructor self-cref-method call did not produce "
                + "expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing nested destructor self-cref-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing nested destructor self-cref-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.self_field_method_call_path = (
        state.tmp_path / "throwing_self_field_method_destructor.cy"
    )
    _ = state.self_field_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def fail(self):\n    "
            + '                    raise RuntimeError("bad destructor field method")\n\n '
            + "               class Box:\n                    helper: Helper\n\n         "
            + "           def __init__(self):\n                        self.helper = Help"
            + "er()\n\n                    def __del__(self):\n                        se"
            + "lf.helper.fail()\n\n                def main() -> int64:\n                "
            + "    b = Box()\n                    return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.self_field_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.self_field_method_call_ir_checks["has_invoke_destructor"] = (
            'invoke void @"Box____del__"' in state.main_ir
            or "invoke void @Box____del__" in state.main_ir
        )
        state.self_field_method_call_ir_checks["has_self_field_method_call"] = (
            'call void @"Helper__fail"' in state.dtor_ir
            or "call void @Helper__fail" in state.dtor_ir
        )
        state.self_field_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.self_field_method_call_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in state.main_ir
            and "__cy_legacy_exc_state" not in state.dtor_ir
        )
        state.self_field_method_call_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in state.main_ir
            and "call_exc_flag" not in state.dtor_ir
        )
        state.checks["allows_self_field_method_exception_propagating_call"] = all(
            state.self_field_method_call_ir_checks.values()
        )
        if not state.checks["allows_self_field_method_exception_propagating_call"]:
            state.errors.append(
                "throwing destructor self-field-method call did not produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing destructor self-field-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing destructor self-field-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.nested_self_field_method_call_path = (
        state.tmp_path / "throwing_nested_self_field_method_destructor.cy"
    )
    _ = state.nested_self_field_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def fail(self):\n    "
            + '                    raise RuntimeError("bad destructor nested self-field m'
            + 'ethod")\n\n                class Box:\n                    helper: Helper'
            + "\n\n                    def __init__(self):\n                        self."
            + "helper = Helper()\n\n                    def outer(self):\n               "
            + "         self.helper.fail()\n\n                    def __del__(self):\n   "
            + "                     self.outer()\n\n                def main() -> int64:"
            + "\n                    b = Box()\n                    return 0\n           "
            + "     "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.nested_self_field_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.outer_ir = _llvm_function_ir(state.ir, "Box__outer")
        state.nested_self_field_method_call_ir_checks["has_invoke_destructor"] = (
            _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        )
        state.nested_self_field_method_call_ir_checks["has_self_method_call"] = (
            _llvm_ir_has_call(state.dtor_ir, "void", "Box__outer")
        )
        state.nested_self_field_method_call_ir_checks[
            "has_nested_self_field_method_call"
        ] = _llvm_ir_has_call(state.outer_ir, "void", "Helper__fail")
        state.nested_self_field_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.nested_self_field_method_call_ir_checks["has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir, state.outer_ir)
        )
        state.nested_self_field_method_call_ir_checks["has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir, state.outer_ir)
        )
        state.checks["allows_nested_self_field_method_exception_propagating_call"] = (
            all(state.nested_self_field_method_call_ir_checks.values())
        )
        if not state.checks[
            "allows_nested_self_field_method_exception_propagating_call"
        ]:
            state.errors.append(
                "throwing nested destructor self-field-method call did not produce "
                + "expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing nested destructor self-field-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing nested destructor self-field-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.local_constructor_method_call_path = (
        state.tmp_path / "throwing_local_constructor_method_destructor.cy"
    )
    _ = state.local_constructor_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def fail(self):\n    "
            + '                    raise RuntimeError("bad destructor local method")\n\n '
            + "               class Box:\n                    def __del__(self):\n       "
            + "                 h = Helper()\n                        h.fail()\n\n       "
            + "         def main() -> int64:\n                    b = Box()\n            "
            + "        return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
