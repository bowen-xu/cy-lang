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
    """声明本阶段的临时源文件、IR 片段和检查结果。"""

    tmp: str
    tmp_path: Path
    errors: list[str]
    checks: dict[str, bool]
    local_constructor_method_call_path: Path
    local_constructor_field_method_call_path: Path
    nested_helper_local_constructor_method_call_path: Path
    nested_helper_local_constructor_field_method_call_path: Path
    nested_helper_local_constructor_field_alias_method_call_path: Path
    local_constructor_method_call_ir_checks: dict[str, bool]
    nested_helper_local_constructor_method_call_ir_checks: dict[str, bool]
    nested_helper_local_constructor_field_method_call_ir_checks: dict[str, bool]
    nested_helper_local_constructor_field_alias_method_call_ir_checks: dict[str, bool]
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
            str(state.local_constructor_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.local_constructor_method_call_ir_checks["has_invoke_destructor"] = (
            _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        )
        state.local_constructor_method_call_ir_checks["has_local_method_call"] = (
            _llvm_ir_has_call(state.dtor_ir, "void", "Helper__fail")
        )
        state.local_constructor_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.local_constructor_method_call_ir_checks["has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir)
        )
        state.local_constructor_method_call_ir_checks["has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir)
        )
        state.checks["allows_local_constructor_method_exception_propagating_call"] = (
            all(state.local_constructor_method_call_ir_checks.values())
        )
        if not state.checks[
            "allows_local_constructor_method_exception_propagating_call"
        ]:
            state.errors.append(
                "throwing destructor local-constructor-method call did not produce "
                + "expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing destructor local-constructor-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing destructor local-constructor-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.nested_helper_local_constructor_method_call_path = (
        state.tmp_path / "throwing_nested_helper_local_constructor_method_destructor.cy"
    )
    _ = state.nested_helper_local_constructor_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def fail(self):\n    "
            + '                    raise RuntimeError("bad nested helper local constructo'
            + 'r")\n\n                class Factory:\n                    @staticmethod\n'
            + "                    def outer():\n                        h = Helper()\n  "
            + "                      h.fail()\n\n                class Box:\n            "
            + "        def __del__(self):\n                        Factory.outer()\n\n   "
            + "             def main() -> int64:\n                    b = Box()\n        "
            + "            return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.nested_helper_local_constructor_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.outer_ir = _llvm_function_ir(state.ir, "Factory__outer")
        state.nested_helper_local_constructor_method_call_ir_checks[
            "has_invoke_destructor"
        ] = _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        state.nested_helper_local_constructor_method_call_ir_checks[
            "has_helper_call"
        ] = _llvm_ir_has_call(state.dtor_ir, "void", "Factory__outer")
        state.nested_helper_local_constructor_method_call_ir_checks[
            "has_local_method_call"
        ] = _llvm_ir_has_call(state.outer_ir, "void", "Helper__fail")
        state.nested_helper_local_constructor_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.nested_helper_local_constructor_method_call_ir_checks[
            "has_no_legacy_state"
        ] = _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir, state.outer_ir)
        state.nested_helper_local_constructor_method_call_ir_checks[
            "has_no_call_exc_flag"
        ] = _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir, state.outer_ir)
        state.checks[
            "allows_nested_helper_local_constructor_method_exception_propagating_call"
        ] = all(state.nested_helper_local_constructor_method_call_ir_checks.values())
        if not state.checks[
            "allows_nested_helper_local_constructor_method_exception_propagating_call"
        ]:
            state.errors.append(
                "throwing nested-helper local-constructor-method call did not produce "
                + "expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing nested-helper local-constructor-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing nested-helper local-constructor-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.nested_helper_local_constructor_field_method_call_path = (
        state.tmp_path
        / "throwing_nested_helper_local_constructor_field_method_destructor.cy"
    )
    _ = state.nested_helper_local_constructor_field_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Leaf:\n                    def fail(self):\n      "
            + '                  raise RuntimeError("bad nested helper local field method'
            + '")\n\n                class Helper:\n                    leaf: Leaf\n\n   '
            + "                 def __init__(self):\n                        self.leaf = "
            + "Leaf()\n\n                class Factory:\n                    @staticmetho"
            + "d\n                    def outer():\n                        h = Helper()"
            + "\n                        h.leaf.fail()\n\n                class Box:\n   "
            + "                 def __del__(self):\n                        Factory.outer"
            + "()\n\n                def main() -> int64:\n                    b = Box()"
            + "\n                    return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.nested_helper_local_constructor_field_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.outer_ir = _llvm_function_ir(state.ir, "Factory__outer")
        state.nested_helper_local_constructor_field_method_call_ir_checks[
            "has_invoke_destructor"
        ] = _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        state.nested_helper_local_constructor_field_method_call_ir_checks[
            "has_helper_call"
        ] = _llvm_ir_has_call(state.dtor_ir, "void", "Factory__outer")
        state.nested_helper_local_constructor_field_method_call_ir_checks[
            "has_local_field_method_call"
        ] = _llvm_ir_has_call(state.outer_ir, "void", "Leaf__fail")
        state.nested_helper_local_constructor_field_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.nested_helper_local_constructor_field_method_call_ir_checks[
            "has_no_legacy_state"
        ] = _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir, state.outer_ir)
        state.nested_helper_local_constructor_field_method_call_ir_checks[
            "has_no_call_exc_flag"
        ] = _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir, state.outer_ir)
        state.checks[
            "allows_nested_helper_local_constructor_field_method_exception_propagating_call"
        ] = all(
            state.nested_helper_local_constructor_field_method_call_ir_checks.values()
        )
        if not state.checks[
            "allows_nested_helper_local_constructor_field_method_exception_propagating_call"
        ]:
            state.errors.append(
                "throwing nested-helper local-constructor-field-method call did not "
                + "produce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing nested-helper local-constructor-field-method diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing nested-helper local-constructor-field-method exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.nested_helper_local_constructor_field_alias_method_call_path = (
        state.tmp_path
        / "throwing_nested_helper_local_constructor_field_alias_destructor.cy"
    )
    _ = state.nested_helper_local_constructor_field_alias_method_call_path.write_text(
        textwrap.dedent(
            "\n                class Leaf:\n                    def fail(self):\n      "
            + '                  raise RuntimeError("bad nested helper local field alias '
            + 'method")\n\n                class Helper:\n                    leaf: Leaf'
            + "\n\n                    def __init__(self):\n                        self."
            + "leaf = Leaf()\n\n                class Box:\n                    def outer"
            + "(self):\n                        h = Helper()\n                        lea"
            + "f = h.leaf\n                        leaf.fail()\n\n                    def"
            + " __del__(self):\n                        self.outer()\n\n                d"
            + "ef main() -> int64:\n                    b = Box()\n                    re"
            + "turn 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        state.ir = compile_gate_file(
            str(state.nested_helper_local_constructor_field_alias_method_call_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.main_ir = _llvm_function_ir(state.ir, "main")
        state.dtor_ir = _llvm_function_ir(state.ir, "Box____del__")
        state.outer_ir = _llvm_function_ir(state.ir, "Box__outer")
        state.nested_helper_local_constructor_field_alias_method_call_ir_checks[
            "has_invoke_destructor"
        ] = _llvm_ir_has_invoke(state.main_ir, "void", "Box____del__")
        state.nested_helper_local_constructor_field_alias_method_call_ir_checks[
            "has_helper_call"
        ] = _llvm_ir_has_call(state.dtor_ir, "void", "Box__outer")
        state.nested_helper_local_constructor_field_alias_method_call_ir_checks[
            "has_local_field_alias_method_call"
        ] = _llvm_ir_has_call(state.outer_ir, "void", "Leaf__fail")
        state.nested_helper_local_constructor_field_alias_method_call_ir_checks[
            "has_clean_destructor_cleanup_signature"
        ] = bool(state.main_ir)
        state.nested_helper_local_constructor_field_alias_method_call_ir_checks[
            "has_no_legacy_state"
        ] = _llvm_ir_has_no_legacy_state(state.main_ir, state.dtor_ir, state.outer_ir)
        state.nested_helper_local_constructor_field_alias_method_call_ir_checks[
            "has_no_call_exc_flag"
        ] = _llvm_ir_has_no_call_exc_flag(state.main_ir, state.dtor_ir, state.outer_ir)
        state.checks[
            "allows_nested_helper_local_constructor_field_alias_exception_propagating_call"
        ] = all(
            state.nested_helper_local_constructor_field_alias_method_call_ir_checks.values()
        )
        if not state.checks[
            "allows_nested_helper_local_constructor_field_alias_exception_propagating_call"
        ]:
            state.errors.append(
                "throwing nested-helper local-constructor-field-alias method call did not p"
                + "roduce expected clean EH IR"
            )
    except compile_error_type() as exc:
        state.errors.append(
            f"unexpected throwing nested-helper local-constructor-field-alias diagnostic: {exc}"
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected throwing nested-helper local-constructor-field-alias exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.local_constructor_field_method_call_path = (
        state.tmp_path / "throwing_local_constructor_field_method_destructor.cy"
    )
