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
    """声明本阶段的字段 alias、constructor 和 shadowing 探针状态。"""

    tmp: str
    tmp_path: Path
    errors: list[str]
    checks: dict[str, bool]
    local_constructor_field_method_call_path: Path
    local_constructor_field_alias_method_call_path: Path
    no_unwind_constructor_path: Path
    self_alias_path: Path
    invalidated_self_ref_alias_path: Path
    for_target_shadowed_receiver_path: Path
    local_constructor_field_method_call_ir_checks: dict[str, bool]
    local_constructor_field_alias_method_call_ir_checks: dict[str, bool]
    no_unwind_constructor_ir_checks: dict[str, bool]
    ir: str
    main_ir: str
    dtor_ir: str


def run(state: _DestructorPolicyWorkspaceState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    _ = state.local_constructor_field_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Leaf:\n                    def fail(self):\n  "
            + '                      raise RuntimeError("bad destructor local field method")\n\n '
            + "               class Helper:\n                    leaf: Leaf\n\n      "
            + "              def __init__(self):\n                        self.leaf = "
            + "Leaf()\n\n                class Box:\n                    def __del__(self):\n "
            + "                       h = Helper()\n                        h.leaf.fail()\n\n "
            + "               def main() -> int64:\n                    b = Box()\n  "
            + "                  return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.local_constructor_field_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.local_constructor_field_method_call_ir_checks["has_invoke_destructor"] = (
            _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        )
        state.local_constructor_field_method_call_ir_checks[
            "has_local_field_method_call"
        ] = _llvm_ir_has_call(state.dtor_ir, "void", "Leaf__fail")
        state.local_constructor_field_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.local_constructor_field_method_call_ir_checks["has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir)
        )
        state.local_constructor_field_method_call_ir_checks["has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir)
        )
        state.checks[
            "allows_local_constructor_field_method_exception_propagating_call"
        ] = all(state.local_constructor_field_method_call_ir_checks.values())
        if not state.checks[
            "allows_local_constructor_field_method_exception_propagating_call"
        ]:
            state.errors.append(
                "throwing destructor local-constructor-field-method call did not produce "
                + "expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing destructor local-constructor-field-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing destructor local-constructor-field-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.local_constructor_field_alias_method_call_path = (
        state.tmp_path / "throwing_local_constructor_field_alias_destructor.cy"
    )
    _ = state.local_constructor_field_alias_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Leaf:\n                    def fail(self):\n  "
            + '                      raise RuntimeError("bad destructor local field alias '
            + 'method")\n\n                class Helper:\n                    leaf: Leaf\n\n '
            + "                   def __init__(self):\n                        self.leaf "
            + "= Leaf()\n\n                class Box:\n                    def __del__(self):\n "
            + "                       h = Helper()\n                        leaf = h.leaf\n "
            + "                       leaf.fail()\n\n                def main() -> int64:\n "
            + "                   b = Box()\n                    return 0\n          "
            + "      "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.local_constructor_field_alias_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.local_constructor_field_alias_method_call_ir_checks[
            "has_invoke_destructor"
        ] = _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        state.local_constructor_field_alias_method_call_ir_checks[
            "has_local_field_alias_method_call"
        ] = _llvm_ir_has_call(state.dtor_ir, "void", "Leaf__fail")
        state.local_constructor_field_alias_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.local_constructor_field_alias_method_call_ir_checks[
            "has_no_legacy_state"
        ] = _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir)
        state.local_constructor_field_alias_method_call_ir_checks[
            "has_no_call_exc_flag"
        ] = _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir)
        state.checks[
            "allows_local_constructor_field_alias_exception_propagating_call"
        ] = all(state.local_constructor_field_alias_method_call_ir_checks.values())
        if not state.checks[
            "allows_local_constructor_field_alias_exception_propagating_call"
        ]:
            state.errors.append(
                "throwing destructor local-constructor-field-alias method call did not "
                + "produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing destructor local-constructor-field-alias diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing destructor local-constructor-field-alias exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.no_unwind_constructor_path = (
        state.tmp_path / "no_unwind_constructor_destructor.cy"
    )
    _ = state.no_unwind_constructor_path.write_text(
        textwrap.dedent(
            "\n                class Leaf:\n                    value: int64\n\n   "
            + "                 def __init__(self):\n                        self.value "
            + "= 7\n\n                class Helper:\n                    leaf: Leaf\n\n "
            + "                   def __init__(self):\n                        self.leaf "
            + "= Leaf()\n\n                class Box:\n                    def __del__(self):\n "
            + "                       h = Helper()\n\n                def main() -> int64:\n "
            + "                   b = Box()\n                    return 0\n          "
            + "      "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.no_unwind_constructor_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.no_unwind_constructor_ir_checks["has_constructor_call"] = (
            'call void @"Helper____init__"' in state.dtor_ir
            or "call void @Helper____init__" in state.dtor_ir
        )
        state.no_unwind_constructor_ir_checks["has_clean_destructor_signature"] = bool(
            state.dtor_ir
        )
        state.no_unwind_constructor_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in state.dtor_ir
        )
        state.no_unwind_constructor_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in state.dtor_ir
        )
        state.checks["allows_static_no_unwind_constructor"] = all(
            state.no_unwind_constructor_ir_checks.values()
        )
        if not state.checks["allows_static_no_unwind_constructor"]:
            state.errors.append(
                "static no-unwind constructor in destructor did not produce expected clean IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected static no-unwind destructor constructor diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"unexpected static no-unwind destructor constructor exception: {type(exc).__name__}: "
            + f"{exc}"
        )
    state.self_alias_path = state.tmp_path / "throwing_self_alias_destructor.cy"
    _ = state.self_alias_path.write_text(
        textwrap.dedent(
            "\n                class Box:\n                    def fail(self):\n   "
            + '                     raise RuntimeError("bad destructor self alias")\n\n '
            + "                   def __del__(self):\n                        other = "
            + "self\n                        other.fail()\n\n                def main() "
            + "-> int64:\n                    b = Box()\n                    return 0\n "
            + "               "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.self_alias_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append("destructor self-alias method call unexpectedly compiled")
    except compile_error_type() as exc:
        state.checks["rejects_self_alias_exception_propagating_call"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_self_alias_exception_propagating_call"]:
            state.errors.append(f"unexpected destructor self-alias diagnostic: {exc}")
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"unexpected destructor self-alias exception: {type(exc).__name__}: {exc}"
        )
    state.invalidated_self_ref_alias_path = (
        state.tmp_path / "invalidated_self_ref_alias_destructor.cy"
    )
    _ = state.invalidated_self_ref_alias_path.write_text(
        textwrap.dedent(
            "\n                class Box:\n                    def fail(self):\n   "
            + '                     raise RuntimeError("bad invalidated self ref alias")\n\n '
            + "                   def outer(self):\n                        alias: ref[Box] "
            + "= ref(self)\n                        if 1 == 1:\n                     "
            + "       other = self\n                            alias = ref(other)\n "
            + "                       alias.fail()\n\n                    def __del__(self):\n "
            + "                       self.outer()\n\n                def main() -> int64:\n "
            + "                   b = Box()\n                    return 0\n          "
            + "      "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.invalidated_self_ref_alias_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "destructor invalidated self-ref alias method call unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks["rejects_control_flow_invalidated_self_ref_alias"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_control_flow_invalidated_self_ref_alias"]:
            state.errors.append(
                f"unexpected destructor invalidated-self-ref-alias diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"unexpected destructor invalidated-self-ref-alias exception: {type(exc).__name__}: "
            + f"{exc}"
        )
    state.for_target_shadowed_receiver_path = (
        state.tmp_path / "for_target_shadowed_receiver_destructor.cy"
    )
    _ = state.for_target_shadowed_receiver_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def fail(self):\n "
            + '                       raise RuntimeError("bad helper")\n\n           '
            + "     class Box:\n                    def fail(self):\n                "
            + '        raise RuntimeError("bad for-target shadowed receiver")\n\n    '
            + "                def __del__(self):\n                        h = Helper()\n "
            + "                       values: list[Box] = []\n                       "
            + " for h in values:\n                            h.fail()\n\n           "
            + "     def main() -> int64:\n                    b = Box()\n            "
            + "        return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
