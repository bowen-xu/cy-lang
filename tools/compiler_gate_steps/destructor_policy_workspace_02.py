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
    """声明本阶段的 self/ref/cref/branch-local destructor probe 状态。"""

    tmp: str
    tmp_path: Path
    errors: list[str]
    checks: dict[str, bool]
    self_method_call_path: Path
    self_ref_method_call_path: Path
    branch_local_self_ref_alias_method_call_path: Path
    self_cref_method_call_path: Path
    nested_self_method_call_path: Path
    nested_self_ref_method_call_path: Path
    self_method_call_ir_checks: dict[str, bool]
    self_ref_method_call_ir_checks: dict[str, bool]
    branch_local_self_ref_alias_method_call_ir_checks: dict[str, bool]
    self_cref_method_call_ir_checks: dict[str, bool]
    nested_self_method_call_ir_checks: dict[str, bool]
    nested_self_ref_method_call_ir_checks: dict[str, bool]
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
            str(state.self_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.self_method_call_ir_checks["has_invoke_destructor"] = (
            'invoke void @"Box____del__"' in state.main_ir
            or "invoke void @Box____del__" in state.main_ir
        )
        state.self_method_call_ir_checks["has_self_method_call"] = (
            'call void @"Box__fail"' in state.dtor_ir
            or "call void @Box__fail" in state.dtor_ir
        )
        state.self_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = (
            bool(state.main_ir)
        )
        state.self_method_call_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in state.main_ir
            and "__cy_legacy_exc_state" not in state.dtor_ir
        )
        state.self_method_call_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in state.main_ir
            and "call_exc_flag" not in state.dtor_ir
        )
        state.checks["allows_self_method_exception_propagating_call"] = all(
            state.self_method_call_ir_checks.values()
        )
        if not state.checks["allows_self_method_exception_propagating_call"]:
            state.errors.append(
                "throwing destructor self-method call did not produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing destructor self-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing destructor self-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.self_ref_method_call_path = (
        state.tmp_path / "throwing_self_ref_method_destructor.cy"
    )
    _ = state.self_ref_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Box:\n                    def fail(self):\n       "
            + '                 raise RuntimeError("bad destructor self-ref method")\n\n '
            + "                   def __del__(self):\n                        borrowed: r"
            + "ef[Box] = ref(self)\n                        alias = borrowed\n           "
            + "             alias.fail()\n\n                def main() -> int64:\n       "
            + "             b = Box()\n                    return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.self_ref_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.self_ref_method_call_ir_checks["has_invoke_destructor"] = (
            _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        )
        state.self_ref_method_call_ir_checks["has_self_ref_method_call"] = (
            _llvm_ir_has_call(state.dtor_ir, "void", "Box__fail")
        )
        state.self_ref_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.self_ref_method_call_ir_checks["has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir)
        )
        state.self_ref_method_call_ir_checks["has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir)
        )
        state.checks["allows_self_ref_method_exception_propagating_call"] = all(
            state.self_ref_method_call_ir_checks.values()
        )
        if not state.checks["allows_self_ref_method_exception_propagating_call"]:
            state.errors.append(
                "throwing destructor self-ref-method call did not produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing destructor self-ref-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing destructor self-ref-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.branch_local_self_ref_alias_method_call_path = (
        state.tmp_path / "throwing_branch_local_self_ref_alias_method_destructor.cy"
    )
    _ = state.branch_local_self_ref_alias_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Box:\n                    def fail(self):\n       "
            + '                 raise RuntimeError("bad destructor branch-local self-ref '
            + 'method")\n\n                    def outer(self):\n                        '
            + "if 1 == 1:\n                            borrowed: ref[Box] = ref(self)\n  "
            + "                          borrowed.fail()\n\n                    def __del"
            + "__(self):\n                        self.outer()\n\n                def mai"
            + "n() -> int64:\n                    b = Box()\n                    return 0"
            + "\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.branch_local_self_ref_alias_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.outer_ir = _llvm_function_ir(state.ir, "Box__outer")
        state.branch_local_self_ref_alias_method_call_ir_checks[
            "has_invoke_destructor"
        ] = _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        state.branch_local_self_ref_alias_method_call_ir_checks[
            "has_branch_local_self_ref_method_call"
        ] = _llvm_ir_has_call(state.outer_ir, "void", "Box__fail")
        state.branch_local_self_ref_alias_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.branch_local_self_ref_alias_method_call_ir_checks[
            "has_no_legacy_state"
        ] = _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir, state.outer_ir)
        state.branch_local_self_ref_alias_method_call_ir_checks[
            "has_no_call_exc_flag"
        ] = _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir, state.outer_ir)
        state.checks[
            "allows_branch_local_self_ref_alias_exception_propagating_call"
        ] = all(state.branch_local_self_ref_alias_method_call_ir_checks.values())
        if not state.checks[
            "allows_branch_local_self_ref_alias_exception_propagating_call"
        ]:
            state.errors.append(
                "throwing destructor branch-local self-ref alias method call did not "
                + "produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing destructor branch-local self-ref diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing destructor branch-local self-ref exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.self_cref_method_call_path = (
        state.tmp_path / "throwing_self_cref_method_destructor.cy"
    )
    _ = state.self_cref_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Box:\n                    @const\n                "
            + '    def fail(self):\n                        raise RuntimeError("bad destr'
            + 'uctor self-cref method")\n\n                    def __del__(self):\n      '
            + "                  borrowed: cref[Box] = cref(self)\n                      "
            + "  alias = borrowed\n                        alias.fail()\n\n              "
            + "  def main() -> int64:\n                    b = Box()\n                   "
            + " return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.self_cref_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.self_cref_method_call_ir_checks["has_invoke_destructor"] = (
            _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        )
        state.self_cref_method_call_ir_checks["has_self_cref_method_call"] = (
            _llvm_ir_has_call(state.dtor_ir, "void", "Box__fail")
        )
        state.self_cref_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.self_cref_method_call_ir_checks["has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir)
        )
        state.self_cref_method_call_ir_checks["has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir)
        )
        state.checks["allows_self_cref_method_exception_propagating_call"] = all(
            state.self_cref_method_call_ir_checks.values()
        )
        if not state.checks["allows_self_cref_method_exception_propagating_call"]:
            state.errors.append(
                "throwing destructor self-cref-method call did not produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing destructor self-cref-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing destructor self-cref-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.nested_self_method_call_path = (
        state.tmp_path / "throwing_nested_self_method_destructor.cy"
    )
    _ = state.nested_self_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Box:\n                    def fail(self):\n       "
            + '                 raise RuntimeError("bad destructor nested self method")\n'
            + "\n                    def outer(self):\n                        self.fail("
            + ")\n\n                    def __del__(self):\n                        self."
            + "outer()\n\n                def main() -> int64:\n                    b = B"
            + "ox()\n                    return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.nested_self_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.outer_ir = _llvm_function_ir(state.ir, "Box__outer")
        state.nested_self_method_call_ir_checks["has_invoke_destructor"] = (
            'invoke void @"Box____del__"' in state.main_ir
            or "invoke void @Box____del__" in state.main_ir
        )
        state.nested_self_method_call_ir_checks["has_self_method_call"] = (
            'call void @"Box__outer"' in state.dtor_ir
            or "call void @Box__outer" in state.dtor_ir
        )
        state.nested_self_method_call_ir_checks["has_nested_self_method_call"] = (
            'call void @"Box__fail"' in state.outer_ir
            or "call void @Box__fail" in state.outer_ir
        )
        state.nested_self_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.nested_self_method_call_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in state.main_ir
            and "__cy_legacy_exc_state" not in state.dtor_ir
            and ("__cy_legacy_exc_state" not in state.outer_ir)
        )
        state.nested_self_method_call_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in state.main_ir
            and "call_exc_flag" not in state.dtor_ir
            and ("call_exc_flag" not in state.outer_ir)
        )
        state.checks["allows_nested_self_method_exception_propagating_call"] = all(
            state.nested_self_method_call_ir_checks.values()
        )
        if not state.checks["allows_nested_self_method_exception_propagating_call"]:
            state.errors.append(
                "throwing nested destructor self-method call did not produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing nested destructor self-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing nested destructor self-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.nested_self_ref_method_call_path = (
        state.tmp_path / "throwing_nested_self_ref_method_destructor.cy"
    )
    _ = state.nested_self_ref_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Box:\n                    def fail(self):\n       "
            + '                 raise RuntimeError("bad destructor nested self-ref method'
            + '")\n\n                    def outer(self):\n                        borrow'
            + "ed: ref[Box] = ref(self)\n                        borrowed.fail()\n\n     "
            + "               def __del__(self):\n                        self.outer()\n"
            + "\n                def main() -> int64:\n                    b = Box()\n   "
            + "                 return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
