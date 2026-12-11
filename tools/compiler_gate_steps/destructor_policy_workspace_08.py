"""Verification stage for the compiler gate's destructor_policy full capability, active unwind, and zero-overhead checks."""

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
    """Extract basic blocks reachable on the fail call exception path before rethrowing."""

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


def _has_call(ir: str, symbol: str) -> bool:
    return f'call void @"{symbol}"' in ir or f"call void @{symbol}" in ir


def _has_invoke(ir: str, symbol: str) -> bool:
    return f'invoke void @"{symbol}"' in ir or f"invoke void @{symbol}" in ir


def _has_active_unwind_def(ir: str) -> bool:
    return any(
        line.startswith("define ") and "_active_unwind" in line
        for line in ir.splitlines()
    )


class _DestructorPolicyWorkspaceState(Protocol):
    """Declare temporary source files, IR fragments, and gate check results for this stage."""

    tmp: str
    tmp_path: Path
    errors: list[str]
    checks: dict[str, bool]
    unrestricted_body_ir_checks: dict[str, bool]
    active_unwind_ir_checks: dict[str, bool]
    clean_ir_checks: dict[str, bool]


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


def run(state: _DestructorPolicyWorkspaceState) -> object:
    """Verify full ``__del__`` capabilities, non-terminating cleanup during active exceptions, and zero overhead for clean destruction.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    state.tmp_path = Path(state.tmp)

    rich_ir = _compile_probe(
        state,
        "unrestricted_destructor_body.cy",
        """
        class Leaf:
            def __del__(self):
                pass

        def make_cb() -> callable[[int64], int64]:
            def cb(x: int64) -> int64:
                return x + 1
            return cb

        class RichBox:
            def __del__(self):
                print("cleanup")
                local_leaf = Leaf()
                heap_leaf = new Leaf()
                del heap_leaf
                fn = make_cb()
                val = fn(1)
                try:
                    raise RuntimeError("inside")
                finally:
                    print("done")

        def main() -> int64:
            b = RichBox()
            return 0
        """,
    )
    if rich_ir is not None:
        main_ir = _llvm_function_ir(rich_ir, "main")
        wrapper_ir = _llvm_function_ir(rich_ir, "RichBox____del__")
        state.unrestricted_body_ir_checks["compiles_rich_destructor"] = bool(
            wrapper_ir
        )
        state.unrestricted_body_ir_checks["has_body_invoke_wrapper"] = _has_invoke(
            wrapper_ir, "__cy_dtor_body__RichBox____del__"
        )
        state.unrestricted_body_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in main_ir
            and "__cy_legacy_exc_state" not in wrapper_ir
        )
        state.unrestricted_body_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in main_ir and "call_exc_flag" not in wrapper_ir
        )
        ok = all(state.unrestricted_body_ir_checks.values())
        state.checks["allows_print_in_destructor"] = ok
        state.checks["allows_cleanup_owning_constructor"] = ok
        state.checks["allows_runtime_callable_in_destructor"] = ok
        state.checks["allows_try_finally_and_manual_del"] = ok

    active_ir = _compile_probe(
        state,
        "active_unwind_destructor.cy",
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
        """,
    )
    if active_ir is not None:
        inner_ir = _llvm_function_ir(active_ir, "inner")
        cleanup_ir = _unwind_cleanup_ir(inner_ir)
        state.active_unwind_ir_checks["has_cleanup_landing"] = (
            "landingpad" in cleanup_ir and "cleanup" in cleanup_ir
        )
        state.active_unwind_ir_checks["calls_destructor_without_invoke"] = _has_call(
            cleanup_ir, "Box____del__"
        ) and not _has_invoke(cleanup_ir, "Box____del__")
        state.active_unwind_ir_checks["does_not_call_cy_terminate"] = (
            not _has_call(active_ir, "cy_terminate")
            and "eh_active_unwind_terminate" not in active_ir
        )
        state.active_unwind_ir_checks["no_active_unwind_duplicate_thunks"] = (
            not _has_active_unwind_def(active_ir)
        )
        state.active_unwind_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in inner_ir
        )
        state.active_unwind_ir_checks["has_no_call_exc_flag"] = (
            "call_exc_flag" not in inner_ir
        )
        state.checks["active_unwind_calls_destructor_without_terminate"] = all(
            state.active_unwind_ir_checks.values()
        )
        state.checks["no_active_unwind_duplicate_thunks"] = (
            state.active_unwind_ir_checks["no_active_unwind_duplicate_thunks"]
        )
        if not state.checks["active_unwind_calls_destructor_without_terminate"]:
            state.errors.append(
                "active-unwind destructor policy did not produce expected non-terminating cleanup IR"
            )

    clean_ir = _compile_probe(
        state,
        "clean_destructor.cy",
        """
        class Value:
            x: int64

            def __init__(self, x: int64):
                self.x = x

        def helper() -> int64:
            return 1

        class Box:
            def __del__(self):
                v = Value(helper())

        def main() -> int64:
            b = Box()
            return 0
        """,
    )
    if clean_ir is not None:
        dtor_ir = _llvm_function_ir(clean_ir, "Box____del__")
        state.clean_ir_checks["has_helper_call"] = (
            'call i64 @"helper"()' in dtor_ir or "call i64 @helper()" in dtor_ir
        )
        state.clean_ir_checks["has_clean_destructor_signature"] = bool(dtor_ir)
        state.clean_ir_checks["has_no_wrapper_or_personality"] = (
            "personality" not in dtor_ir
            and "__cy_dtor_body__" not in clean_ir
            and "__cy_report_unraisable_exception" not in clean_ir
        )
        state.clean_ir_checks["has_no_legacy_state"] = (
            "__cy_legacy_exc_state" not in dtor_ir
        )
        state.clean_ir_checks["has_no_call_exc_flag"] = "call_exc_flag" not in dtor_ir
        ok = all(state.clean_ir_checks.values())
        state.checks["allows_static_no_unwind_constructor"] = ok
        state.checks["clean_no_unwind_helper"] = ok
        if not ok:
            state.errors.append(
                "clean destructor helper call did not produce expected zero-overhead IR"
            )

    return state
