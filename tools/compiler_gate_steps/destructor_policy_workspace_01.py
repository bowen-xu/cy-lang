"""Verification stage for the compiler gate's destructor_policy thin wrapper and external noexcept contract."""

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


def _has_call(ir: str, symbol: str) -> bool:
    return f'call void @"{symbol}"' in ir or f"call void @{symbol}" in ir


def _has_invoke(ir: str, symbol: str) -> bool:
    return f'invoke void @"{symbol}"' in ir or f"invoke void @{symbol}" in ir


class _DestructorPolicyWorkspaceState(Protocol):
    """Declare destructor source probe and IR evidence state for this stage."""

    tmp: str
    tmp_path: Path
    errors: list[str]
    checks: dict[str, bool]
    unraisable_wrapper_ir_checks: dict[str, bool]


def _compile_probe(
    state: _DestructorPolicyWorkspaceState,
    filename: str,
    source: str,
) -> str | None:
    path = state.tmp_path / filename
    _ = path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
    try:
        return compile_gate_file(
            str(path),
            search_paths=[state.tmp, str(COMPILER_GATE_ROOT)],
            compiled={},
        )
    except compile_error_type() as exc:
        state.errors.append(f"unexpected compile error for {filename}: {exc}")
        return None
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"unexpected exception for {filename}: {type(exc).__name__}: {exc}"
        )
        return None


def _check_unraisable_wrapper(ir: str, class_name: str, caller_name: str) -> bool:
    dtor_name = f"{class_name}____del__"
    body_name = f"__cy_dtor_body__{dtor_name}"
    caller_ir = _llvm_function_ir(ir, caller_name)
    wrapper_ir = _llvm_function_ir(ir, dtor_name)
    return (
        bool(caller_ir)
        and bool(wrapper_ir)
        and _has_call(caller_ir, dtor_name)
        and not _has_invoke(caller_ir, dtor_name)
        and _has_invoke(wrapper_ir, body_name)
        and _has_call(wrapper_ir, "__cy_report_unraisable_exception")
        and "__cy_legacy_exc_state" not in caller_ir
        and "__cy_legacy_exc_state" not in wrapper_ir
        and "call_exc_flag" not in caller_ir
    )


def run(state: _DestructorPolicyWorkspaceState) -> object:
    """Verify that a potentially throwing ``__del__`` emits a thin wrapper while preserving an external noexcept call contract.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    state.tmp_path = Path(state.tmp)

    direct_ir = _compile_probe(
        state,
        "raising_destructor.cy",
        """
        class Box:
            def __del__(self):
                raise RuntimeError("bad destructor")

        def main() -> int64:
            b = Box()
            return 0
        """,
    )
    if direct_ir is not None:
        main_ir = _llvm_function_ir(direct_ir, "main")
        wrapper_ir = _llvm_function_ir(direct_ir, "Box____del__")
        state.unraisable_wrapper_ir_checks["has_body_invoke_wrapper"] = _has_invoke(
            wrapper_ir, "__cy_dtor_body__Box____del__"
        )
        state.unraisable_wrapper_ir_checks["has_report_unraisable_call"] = _has_call(
            wrapper_ir, "__cy_report_unraisable_exception"
        )
        state.unraisable_wrapper_ir_checks[
            "caller_calls_destructor_without_invoke"
        ] = _has_call(main_ir, "Box____del__") and not _has_invoke(
            main_ir, "Box____del__"
        )
        state.unraisable_wrapper_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in main_ir
            and "__cy_legacy_exc_state" not in wrapper_ir
        )
        state.unraisable_wrapper_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in main_ir and "call_exc_flag" not in wrapper_ir
        )
        state.checks["allows_direct_raise"] = all(
            state.unraisable_wrapper_ir_checks.values()
        )
        state.checks["caller_calls_destructor_without_invoke"] = (
            state.unraisable_wrapper_ir_checks["caller_calls_destructor_without_invoke"]
        )

    user_exc_ir = _compile_probe(
        state,
        "raising_user_exception_destructor.cy",
        """
        class MyError(Exception):
            code: int64

            def __init__(self, code: int64):
                self.code = code

        class Box:
            def __del__(self):
                raise MyError(7)

        def main() -> int64:
            b = Box()
            return 0
        """,
    )
    if user_exc_ir is not None:
        state.checks["allows_direct_user_exception_constructor_raise"] = (
            _check_unraisable_wrapper(user_exc_ir, "Box", "main")
        )

    helper_ir = _compile_probe(
        state,
        "throwing_helper_destructor.cy",
        """
        def fail():
            raise ValueError("helper")

        class Box:
            def __del__(self):
                fail()

        def main() -> int64:
            b = Box()
            return 0
        """,
    )
    if helper_ir is not None:
        state.checks["allows_direct_exception_propagating_call"] = (
            _check_unraisable_wrapper(helper_ir, "Box", "main")
        )

    self_field_ir = _compile_probe(
        state,
        "self_and_field_destructor.cy",
        """
        class Inner:
            def fail(self):
                raise ValueError("inner")

        class Box:
            inner: Inner

            def __init__(self):
                self.inner = Inner()

            def helper(self):
                self.inner.fail()

            def __del__(self):
                self.helper()

        def main() -> int64:
            b = Box()
            return 0
        """,
    )
    if self_field_ir is not None:
        state.checks["allows_self_and_field_method_calls"] = (
            _check_unraisable_wrapper(self_field_ir, "Box", "main")
        )

    return state
