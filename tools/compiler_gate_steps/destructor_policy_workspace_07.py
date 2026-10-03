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

__all__: list[str] = []


class _DestructorPolicyWorkspaceState(Protocol):
    """声明本阶段的 hidden-boundary 源文件路径和 fail-closed 结果。"""

    tmp: str
    tmp_path: Path
    errors: list[str]
    checks: dict[str, bool]
    hidden_helper_boundary_path: Path
    hidden_try_finally_boundary_path: Path
    hidden_manual_del_boundary_path: Path
    hidden_staticmethod_boundary_path: Path
    hidden_nested_staticmethod_boundary_path: Path
    hidden_nested_self_method_boundary_path: Path
    hidden_self_field_method_boundary_path: Path
    cleanup_owning_nested_helper_field_alias_path: Path


def run(state: _DestructorPolicyWorkspaceState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    _ = state.hidden_helper_boundary_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def __init__(self):\n"
            + '                        raise RuntimeError("bad hidden constructor")\n\n  '
            + "              def make_helper():\n                    h = Helper()\n\n    "
            + "            class Box:\n                    def __del__(self):\n          "
            + "              make_helper()\n\n                def main() -> int64:\n     "
            + "               b = Box()\n                    return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.hidden_helper_boundary_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "destructor helper with hidden restricted boundary unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks["rejects_hidden_helper_restricted_boundary"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_hidden_helper_restricted_boundary"]:
            state.errors.append(
                f"unexpected destructor hidden-helper-boundary diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor hidden-helper-boundary exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.hidden_try_finally_boundary_path = (
        state.tmp_path / "hidden_try_finally_boundary_destructor.cy"
    )
    _ = state.hidden_try_finally_boundary_path.write_text(
        textwrap.dedent(
            "\n                def helper():\n                    try:\n               "
            + "         pass\n                    finally:\n                        pass"
            + "\n\n                class Box:\n                    def __del__(self):\n  "
            + "                      helper()\n\n                def main() -> int64:\n  "
            + "                  b = Box()\n                    return 0\n               "
            + " "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.hidden_try_finally_boundary_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "destructor helper with hidden try/finally boundary unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks["rejects_hidden_try_finally_restricted_boundary"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_hidden_try_finally_restricted_boundary"]:
            state.errors.append(
                f"unexpected destructor hidden-try-finally-boundary diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor hidden-try-finally-boundary exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.hidden_manual_del_boundary_path = (
        state.tmp_path / "hidden_manual_del_boundary_destructor.cy"
    )
    _ = state.hidden_manual_del_boundary_path.write_text(
        textwrap.dedent(
            "\n                class Item:\n                    def __del__(self):\n   "
            + "                     pass\n\n                def helper():\n              "
            + "      x = Item()\n                    r: ref[Item] = ref(x)\n             "
            + "       del r\n\n                class Box:\n                    def __del_"
            + "_(self):\n                        helper()\n\n                def main() -"
            + "> int64:\n                    b = Box()\n                    return 0\n   "
            + "             "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.hidden_manual_del_boundary_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "destructor helper with hidden manual del boundary unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks["rejects_hidden_manual_del_restricted_boundary"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_hidden_manual_del_restricted_boundary"]:
            state.errors.append(
                f"unexpected destructor hidden-manual-del-boundary diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor hidden-manual-del-boundary exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.hidden_staticmethod_boundary_path = (
        state.tmp_path / "hidden_staticmethod_boundary_destructor.cy"
    )
    _ = state.hidden_staticmethod_boundary_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def __init__(self):\n"
            + '                        raise RuntimeError("bad hidden staticmethod constr'
            + 'uctor")\n\n                class Factory:\n                    @staticmeth'
            + "od\n                    def make():\n                        h = Helper()"
            + "\n\n                class Box:\n                    def __del__(self):\n  "
            + "                      Factory.make()\n\n                def main() -> int6"
            + "4:\n                    b = Box()\n                    return 0\n         "
            + "       "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.hidden_staticmethod_boundary_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "destructor staticmethod helper with hidden restricted boundary unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks["rejects_hidden_staticmethod_restricted_boundary"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_hidden_staticmethod_restricted_boundary"]:
            state.errors.append(
                f"unexpected destructor hidden-staticmethod-boundary diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor hidden-staticmethod-boundary exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.hidden_nested_staticmethod_boundary_path = (
        state.tmp_path / "hidden_nested_staticmethod_boundary_destructor.cy"
    )
    _ = state.hidden_nested_staticmethod_boundary_path.write_text(
        textwrap.dedent(
            "\n                class Helper:\n                    def __init__(self):\n"
            + '                        raise RuntimeError("bad hidden nested staticmethod'
            + ' constructor")\n\n                class Factory:\n                    @sta'
            + "ticmethod\n                    def make():\n                        h = He"
            + "lper()\n\n                def outer():\n                    Factory.make()"
            + "\n\n                class Box:\n                    def __del__(self):\n  "
            + "                      outer()\n\n                def main() -> int64:\n   "
            + "                 b = Box()\n                    return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.hidden_nested_staticmethod_boundary_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "destructor nested staticmethod helper with hidden restricted boundary "
            + "unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks["rejects_hidden_nested_staticmethod_restricted_boundary"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_hidden_nested_staticmethod_restricted_boundary"]:
            state.errors.append(
                f"unexpected destructor hidden-nested-staticmethod-boundary diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor hidden-nested-staticmethod-boundary exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.hidden_nested_self_method_boundary_path = (
        state.tmp_path / "hidden_nested_self_method_boundary_destructor.cy"
    )
    _ = state.hidden_nested_self_method_boundary_path.write_text(
        textwrap.dedent(
            "\n                class Hidden:\n                    def __init__(self):\n"
            + '                        raise RuntimeError("bad hidden nested self method '
            + 'constructor")\n\n                class Box:\n                    def outer'
            + "(self):\n                        h = Hidden()\n\n                    def _"
            + "_del__(self):\n                        self.outer()\n\n                def"
            + " main() -> int64:\n                    b = Box()\n                    retu"
            + "rn 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.hidden_nested_self_method_boundary_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "destructor nested self-method with hidden restricted boundary unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks["rejects_hidden_nested_self_method_restricted_boundary"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_hidden_nested_self_method_restricted_boundary"]:
            state.errors.append(
                f"unexpected destructor hidden-nested-self-method-boundary diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor hidden-nested-self-method-boundary exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.hidden_self_field_method_boundary_path = (
        state.tmp_path / "hidden_self_field_method_boundary_destructor.cy"
    )
    _ = state.hidden_self_field_method_boundary_path.write_text(
        textwrap.dedent(
            "\n                class Hidden:\n                    def __init__(self):\n"
            + '                        raise RuntimeError("bad hidden field method constr'
            + 'uctor")\n\n                class Helper:\n                    def fail(sel'
            + "f):\n                        h = Hidden()\n\n                class Box:\n "
            + "                   helper: Helper\n\n                    def __init__(self"
            + "):\n                        self.helper = Helper()\n\n                    "
            + "def __del__(self):\n                        self.helper.fail()\n\n        "
            + "        def main() -> int64:\n                    b = Box()\n             "
            + "       return 0\n                "
        ).lstrip(),
        encoding="utf-8",
    )
    try:
        _ = compile_gate_file(
            str(state.hidden_self_field_method_boundary_path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
        state.errors.append(
            "destructor self-field method with hidden restricted boundary unexpectedly compiled"
        )
    except compile_error_type() as exc:
        state.checks["rejects_hidden_self_field_method_restricted_boundary"] = (
            "__del__ cannot call exception-propagating function" in str(exc)
        )
        if not state.checks["rejects_hidden_self_field_method_restricted_boundary"]:
            state.errors.append(
                f"unexpected destructor hidden-self-field-method-boundary diagnostic: {exc}"
            )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "unexpected destructor hidden-self-field-method-boundary exception: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.cleanup_owning_nested_helper_field_alias_path = (
        state.tmp_path / "cleanup_owning_nested_helper_field_alias_destructor.cy"
    )
