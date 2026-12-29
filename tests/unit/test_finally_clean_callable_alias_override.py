"""Verify finally body analysis tracks clean callable aliases after container __getitem__ calls."""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result

__all__: list[str] = ["FinallyCleanCallableAliasOverrideTests"]


def _extract_ir_function(ir: str, name: str) -> str:
    match = re.search(rf'^define [^\n]*@"?{re.escape(name)}"?\(', ir, re.MULTILINE)
    if match is None:
        raise AssertionError(f"missing function {name!r} in LLVM IR")
    start = match.start()
    end = ir.find("\n}\n", start)
    if end < 0:
        return ir[start:]
    return ir[start : end + 3]


def _compile_source(source: str) -> str:
    with tempfile.TemporaryDirectory() as tmp_dir:
        path = Path(tmp_dir) / "case.cy"
        _ = path.write_text(source, encoding="utf-8")
        return compile_file(str(path), opt_level=0)


class FinallyCleanCallableAliasOverrideTests(unittest.TestCase):
    """Ensure container-subscripted callable aliases inside finally keep clean zero-cost ABI."""

    def test_list_element_alias_call_in_finally_overrides_builtin_exception(self) -> None:
        """Calling a list-subscripted callable alias in finally must keep clean zero-cost EH."""

        source = """
marker: int64 = 0

def fail(x: int64) -> int64:
    raise RuntimeError
    return x

def inner(funcs: list[callable[[int64], int64]]) -> int64:
    global marker
    try:
        raise ValueError
    finally:
        marker = marker + 4
        f: callable[[int64], int64] = funcs[0]
        _ignored = f(1)
    return 0

def handled() -> int64:
    funcs: list[callable[[int64], int64]] = [fail]
    try:
        _res = inner(funcs)
    except RuntimeError:
        return marker
    except ValueError:
        return 99
    return 0

def main() -> int64:
    return handled()
"""
        ir = _compile_source(source)
        inner_ir = _extract_ir_function(ir, "inner")
        handled_ir = _extract_ir_function(ir, "handled")

        self.assertIn("personality", inner_ir)
        self.assertIn("invoke_callable_code", inner_ir)
        self.assertIn("zero_finally_cleanup:", inner_ir)
        self.assertIn("zero_finally_call_cleanup_landing:", inner_ir)
        self.assertIn("resume {", inner_ir)
        self.assertIn("__cy_callable_clean_thunk_fail_", ir)
        self.assertNotIn("__cy_legacy_exc_state", inner_ir)
        self.assertNotIn("call_exc_flag", inner_ir)
        self.assertNotIn("__cy_legacy_exc_state", handled_ir)

        result = run_linked_main_result(ir, opt_level=0)
        self.assertEqual(result.returncode, 4, result.stderr)

    def test_tuple_and_dict_element_alias_calls_in_finally_override_builtin_exception(
        self,
    ) -> None:
        """Calling tuple/dict-subscripted callable aliases in finally keeps clean zero-cost EH."""

        source = """
marker: int64 = 0

def fail(x: int64) -> int64:
    raise RuntimeError
    return x

def run_tuple(funcs: tuple[callable[[int64], int64]]) -> int64:
    global marker
    try:
        raise ValueError
    finally:
        marker = marker + 2
        f: callable[[int64], int64] = funcs[0]
        _ignored = f(1)
    return 0

def run_dict(funcs: dict[int64, callable[[int64], int64]]) -> int64:
    global marker
    try:
        raise ValueError
    finally:
        marker = marker + 3
        f: callable[[int64], int64] = funcs[1]
        _ignored = f(1)
    return 0

def main_impl() -> int64:
    total: int64 = 0
    funcs: tuple[callable[[int64], int64]] = (fail,)
    mapping: dict[int64, callable[[int64], int64]] = {1: fail}
    try:
        _r1 = run_tuple(funcs)
    except RuntimeError:
        total = total + marker * 10
    except ValueError:
        return 99
    try:
        _r2 = run_dict(mapping)
    except RuntimeError:
        total = total + marker
    except ValueError:
        return 99
    return total

def main() -> int64:
    return main_impl()
"""
        ir = _compile_source(source)
        tuple_ir = _extract_ir_function(ir, "run_tuple")
        dict_ir = _extract_ir_function(ir, "run_dict")

        for function_ir in (tuple_ir, dict_ir):
            self.assertIn("personality", function_ir)
            self.assertIn("invoke_callable_code", function_ir)
            self.assertIn("zero_finally_cleanup:", function_ir)
            self.assertIn("zero_finally_call_cleanup_landing:", function_ir)
            self.assertIn("resume {", function_ir)
            self.assertNotIn("__cy_legacy_exc_state", function_ir)
            self.assertNotIn("call_exc_flag", function_ir)

        result = run_linked_main_result(ir, opt_level=0)
        self.assertEqual(result.returncode, 25, result.stderr)


if __name__ == "__main__":
    _ = unittest.main()
