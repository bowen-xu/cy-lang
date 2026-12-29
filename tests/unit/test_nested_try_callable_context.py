"""Verify lazy and memoized pre-try callable storage context resolution."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import cast
from unittest import mock

from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirFunction, HirTry
from cyc.hir.traversal import walk_hir
from cyc.mir.exception_contract import CleanCallableAnalysisContext
from cyc.mir.exception_finally_host import ExceptionFinallyHost
from cyc.mir.exception_unwind_host import ExceptionUnwindHost
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirFunction
from cyc.mir.lower import MirLowerer

__all__: list[str] = ["NestedTryCallableContextTests"]


def _load_main_and_tries(
    source_text: str,
) -> tuple[MirLowerer, HirFunction, list[HirTry]]:
    """Load semantic HIR and return a lowerer, ``main``, and its ``try`` nodes."""

    with tempfile.TemporaryDirectory() as tmpdir:
        source_path = Path(tmpdir) / "case.cy"
        _ = source_path.write_text(source_text, encoding="utf-8")
        hir_module = load_semantic_hir(str(source_path), search_paths=[tmpdir])
    lowerer = MirLowerer()
    main_func = next(
        decl
        for decl in hir_module.declarations
        if isinstance(decl, HirFunction) and decl.name == "main"
    )
    tries = [node for node in walk_hir(main_func.body) if isinstance(node, HirTry)]
    return lowerer, main_func, tries


class NestedTryCallableContextTests(unittest.TestCase):
    """Verify pre-try callable context evaluation avoids redundant scans."""

    def test_try_unwind_skips_pre_try_context_when_all_callable_sets_are_supplied(
        self,
    ) -> None:
        source = (
            "def main() -> int64:\n"
            "    x: int64 = 1\n"
            "    try:\n"
            "        try:\n"
            "            x = x + 1\n"
            "        except ValueError:\n"
            "            x = 0\n"
            "    except ValueError:\n"
            "        x = -1\n"
            "    return x\n"
        )
        lowerer, main_func, tries = _load_main_and_tries(source)
        inner_try = tries[1]
        function_host = cast(FunctionLoweringHost, cast(object, lowerer))
        unwind_host = cast(ExceptionUnwindHost, cast(object, lowerer))
        original_before_try = function_host._clean_callable_context_before_try
        calls = 0

        def counting_before_try(
            target: HirTry,
            current_function: HirFunction | MirFunction | None,
        ) -> CleanCallableAnalysisContext:
            nonlocal calls
            calls += 1
            return original_before_try(target, current_function)

        with mock.patch.object(
            lowerer,
            "_clean_callable_context_before_try",
            counting_before_try,
        ):
            supplied = unwind_host._try_unwind_exception_names_in_zero_cost_context(
                inner_try,
                main_func,
                set(),
                clean_callable_names=set(),
                clean_callable_list_names=set(),
                clean_callable_dict_names=set(),
                clean_callable_set_names=set(),
                clean_callable_tuple_names=set(),
                clean_callable_list_iterator_names=set(),
                clean_callable_tuple_iterator_names=set(),
                clean_callable_dict_view_iterator_names=set(),
            )
            self.assertEqual(calls, 0)

            omitted = unwind_host._try_unwind_exception_names_in_zero_cost_context(
                inner_try,
                main_func,
                set(),
            )
            self.assertGreaterEqual(calls, 1)

        self.assertEqual(supplied, set())
        self.assertEqual(omitted, supplied)

    def test_nested_try_control_flow_helpers_skip_pre_try_context_without_finally_or_return_call(
        self,
    ) -> None:
        source = (
            "def main() -> int64:\n"
            "    x: int64 = 1\n"
            "    try:\n"
            "        x = x + 1\n"
            "    except ValueError:\n"
            "        x = 0\n"
            "    return x\n"
        )
        lowerer, main_func, tries = _load_main_and_tries(source)
        only_try = tries[0]
        function_host = cast(FunctionLoweringHost, cast(object, lowerer))
        finally_host = cast(ExceptionFinallyHost, cast(object, lowerer))
        original_before_try = function_host._clean_callable_context_before_try
        calls = 0

        def counting_before_try(
            target: HirTry,
            current_function: HirFunction | MirFunction | None,
        ) -> CleanCallableAnalysisContext:
            nonlocal calls
            calls += 1
            return original_before_try(target, current_function)

        with (
            mock.patch.object(
                lowerer,
                "_nested_try_does_not_unwind_in_zero_cost_context",
                return_value=True,
            ),
            mock.patch.object(
                lowerer,
                "_clean_callable_context_before_try",
                counting_before_try,
            ),
        ):
            has_return_flow = finally_host._nested_try_has_supported_return_control_flow(
                only_try,
                main_func,
                set(),
            )
            has_loop_exit_flow = (
                finally_host._nested_try_has_supported_loop_exit_control_flow(
                    only_try,
                    main_func,
                    set(),
                )
            )
            self.assertFalse(has_return_flow)
            self.assertFalse(has_loop_exit_flow)
            self.assertEqual(calls, 0)


if __name__ == "__main__":
    _ = unittest.main()
