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
    """声明本阶段的 shadowing、alias 和 nested-helper 探针状态。"""

    tmp: str
    tmp_path: Path
    errors: list[str]
    checks: dict[str, bool]
    for_target_shadowed_receiver_path: Path
    hidden_helper_boundary_path: Path
    scoped_for_target_outer_receiver_path: Path
    match_shadowed_receiver_path: Path
    nested_helper_match_shadowed_receiver_path: Path
    local_constructor_alias_path: Path
    nested_helper_local_constructor_alias_path: Path
    local_constructor_alias_method_call_ir_checks: dict[str, bool]
    nested_helper_local_constructor_alias_method_call_ir_checks: dict[str, bool]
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
        _ = compile_gate_file(
            str(state.for_target_shadowed_receiver_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "destructor for-target shadowed receiver unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks["rejects_for_target_shadowed_receiver"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_for_target_shadowed_receiver"]:
            state.errors.append(
                f"unexpected destructor for-target-shadowed-receiver diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor for-target-shadowed-receiver exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.scoped_for_target_outer_receiver_path = (
        state.tmp_path / "scoped_for_target_outer_receiver_destructor.cy"
    )
    _ = state.scoped_for_target_outer_receiver_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def fail(self):\n    "
            + '                    raise RuntimeError("bad helper")\n\n                cl'
            + "ass Box:\n                    def __del__(self):\n                        "
            + "h = Helper()\n                        values: list[int64] = [1]\n         "
            + "               for h in values:\n                            pass\n       "
            + "                 h.fail()\n\n                def main() -> int64:\n       "
            + "             b = Box()\n                    return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.scoped_for_target_outer_receiver_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.checks["allows_outer_receiver_after_scoped_for_target"] = True
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected destructor scoped-for-target outer receiver diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor scoped-for-target outer receiver exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.match_shadowed_receiver_path = (
        state.tmp_path / "match_shadowed_receiver_destructor.cy"
    )
    _ = state.match_shadowed_receiver_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def fail(self):\n    "
            + '                    raise RuntimeError("bad helper")\n\n                cl'
            + "ass Box:\n                    def fail(self):\n                        rai"
            + 'se RuntimeError("bad shadowed receiver")\n\n                    def __del_'
            + "_(self):\n                        h = Helper()\n                        ma"
            + "tch (self,):\n                            case (Box as h,):\n             "
            + "                   h.fail()\n\n                def main() -> int64:\n     "
            + "               b = Box()\n                    return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.match_shadowed_receiver_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "destructor match pattern binding shadowed receiver unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks["rejects_match_pattern_binding_shadowed_receiver"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_match_pattern_binding_shadowed_receiver"]:
            state.errors.append(
                f"unexpected destructor match-shadowed-receiver diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor match-shadowed-receiver exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.nested_helper_match_shadowed_receiver_path = (
        state.tmp_path / "nested_helper_match_shadowed_receiver_destructor.cy"
    )
    _ = state.nested_helper_match_shadowed_receiver_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def fail(self):\n    "
            + '                    raise RuntimeError("bad helper")\n\n                cl'
            + "ass Box:\n                    def fail(self):\n                        rai"
            + 'se RuntimeError("bad nested helper shadowed receiver")\n\n                '
            + "    def outer(self):\n                        h = Helper()\n              "
            + "          match (self,):\n                            case (Box as h,):\n "
            + "                               h.fail()\n\n                    def __del__"
            + "(self):\n                        self.outer()\n\n                def main("
            + ") -> int64:\n                    b = Box()\n                    return 0\n"
            + "                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.nested_helper_match_shadowed_receiver_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "destructor nested-helper match pattern binding shadowed receiver unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks[
            "rejects_nested_helper_match_pattern_binding_shadowed_receiver"
        ] = "__del__ cannot call exception-propagating function" in str(exc)
        if not state.checks[
            "rejects_nested_helper_match_pattern_binding_shadowed_receiver"
        ]:
            state.errors.append(
                f"unexpected destructor nested-helper match-shadowed-receiver diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor nested-helper match-shadowed-receiver exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.local_constructor_alias_path = (
        state.tmp_path / "throwing_local_constructor_alias_destructor.cy"
    )
    _ = state.local_constructor_alias_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def fail(self):\n    "
            + '                    raise RuntimeError("bad destructor local alias")\n\n  '
            + "              class Box:\n                    def __del__(self):\n        "
            + "                h = Helper()\n                        first = h\n         "
            + "               second = first\n                        second.fail()\n\n  "
            + "              def main() -> int64:\n                    b = Box()\n       "
            + "             return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.local_constructor_alias_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.local_constructor_alias_method_call_ir_checks["has_invoke_destructor"] = (
            _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        )
        state.local_constructor_alias_method_call_ir_checks[
            "has_local_alias_method_call"
        ] = _llvm_ir_has_call(state.dtor_ir, "void", "Helper__fail")
        state.local_constructor_alias_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.local_constructor_alias_method_call_ir_checks["has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir)
        )
        state.local_constructor_alias_method_call_ir_checks["has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir)
        )
        state.checks["allows_local_constructor_alias_exception_propagating_call"] = all(
            state.local_constructor_alias_method_call_ir_checks.values()
        )
        if not state.checks[
            "allows_local_constructor_alias_exception_propagating_call"
        ]:
            state.errors.append(
                "throwing destructor local-constructor alias method call did not "
                + "produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected destructor local-constructor-alias diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor local-constructor-alias exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.nested_helper_local_constructor_alias_path = (
        state.tmp_path / "throwing_nested_helper_local_constructor_alias_destructor.cy"
    )
    _ = state.nested_helper_local_constructor_alias_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def fail(self):\n    "
            + '                    raise RuntimeError("bad nested helper local alias")\n'
            + "\n                class Box:\n                    def outer(self):\n      "
            + "                  h = Helper()\n                        first = h\n       "
            + "                 second = first\n                        second.fail()\n\n"
            + "                    def __del__(self):\n                        self.outer"
            + "()\n\n                def main() -> int64:\n                    b = Box()"
            + "\n                    return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.nested_helper_local_constructor_alias_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.outer_ir = _llvm_function_ir(state.ir, "Box__outer")
        state.nested_helper_local_constructor_alias_method_call_ir_checks[
            "has_invoke_destructor"
        ] = _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        state.nested_helper_local_constructor_alias_method_call_ir_checks[
            "has_helper_call"
        ] = _llvm_ir_has_call(state.dtor_ir, "void", "Box__outer")
        state.nested_helper_local_constructor_alias_method_call_ir_checks[
            "has_local_alias_method_call"
        ] = _llvm_ir_has_call(state.outer_ir, "void", "Helper__fail")
        state.nested_helper_local_constructor_alias_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.nested_helper_local_constructor_alias_method_call_ir_checks[
            "has_no_legacy_state"
        ] = _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir, state.outer_ir)
        state.nested_helper_local_constructor_alias_method_call_ir_checks[
            "has_no_call_exc_flag"
        ] = _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir, state.outer_ir)
        state.checks[
            "allows_nested_helper_local_constructor_alias_exception_propagating_call"
        ] = all(
            state.nested_helper_local_constructor_alias_method_call_ir_checks.values()
        )
        if not state.checks[
            "allows_nested_helper_local_constructor_alias_exception_propagating_call"
        ]:
            state.errors.append(
                "throwing nested-helper local-constructor alias method call did not "
                + "produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected destructor nested-helper local-constructor-alias diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor nested-helper local-constructor-alias exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.hidden_helper_boundary_path = (
        state.tmp_path / "hidden_helper_boundary_destructor.cy"
    )
