"""Verify lazy and memoized pre-try callable storage context resolution."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import cast
from unittest import mock

import cyc.mir.exception_try_callable_context as callable_context_module
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirFunction, HirParam, HirTry
from cyc.hir.traversal import walk_hir
from cyc.mir.exception_contract import CleanCallableAnalysisContext, TryCallableContext
from cyc.mir.exception_finally_host import ExceptionFinallyHost
from cyc.mir.exception_flow_host import ExceptionFlowHost
from cyc.mir.exception_try_callable_path import (
    FunctionTryCallableContextIndex,
    find_try_callable_context_in_body,
    index_try_callable_contexts_in_body,
)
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

    def test_pre_try_context_memo_matches_direct_search_and_isolates_returned_sets(
        self,
    ) -> None:
        source = (
            "def clean_fn() -> int64:\n"
            "    return 7\n"
            "\n"
            "def main() -> int64:\n"
            "    fn_a: callable[[], int64] = clean_fn\n"
            "    x: int64 = 0\n"
            "    if x == 0:\n"
            "        fn_b: callable[[], int64] = clean_fn\n"
            "        try:\n"
            "            try:\n"
            "                x = fn_a() + fn_b()\n"
            "            except ValueError:\n"
            "                x = 1\n"
            "        except ValueError:\n"
            "            x = 2\n"
            "    else:\n"
            "        try:\n"
            "            x = fn_a()\n"
            "        except ValueError:\n"
            "            x = 3\n"
            "    fn_after: callable[[], int64] = clean_fn\n"
            "    try:\n"
            "        x = fn_after()\n"
            "    except ValueError:\n"
            "        x = 4\n"
            "    finally:\n"
            "        x = x + 0\n"
            "    return x\n"
        )
        lowerer, main_func, tries = _load_main_and_tries(source)
        self.assertEqual(len(tries), 4)
        function_host = cast(FunctionLoweringHost, cast(object, lowerer))
        flow_host = cast(ExceptionFlowHost, cast(object, lowerer))
        finally_host = cast(ExceptionFinallyHost, cast(object, lowerer))

        def uncached_before_try(target: HirTry) -> CleanCallableAnalysisContext:
            initial = TryCallableContext(
                clean_callable_names=function_host._clean_callable_param_names(
                    main_func
                ),
                clean_callable_list_names=(
                    function_host._clean_callable_list_param_names(main_func)
                ),
                clean_callable_dict_names=(
                    function_host._clean_callable_dict_param_names(main_func)
                ),
                clean_callable_set_names=function_host._clean_callable_set_param_names(
                    main_func
                ),
                clean_callable_tuple_names=(
                    function_host._clean_callable_tuple_param_names(main_func)
                ),
                clean_callable_array_names=(
                    function_host._clean_callable_array_param_names(main_func)
                ),
                clean_callable_list_iterator_names=set(),
                clean_callable_set_iterator_names=set(),
                clean_callable_tuple_iterator_names=set(),
                clean_callable_array_iterator_names=set(),
                clean_callable_dict_view_iterator_names=set(),
                legacy_callable_boundary_names=(
                    function_host._legacy_callable_boundary_param_names(main_func)
                ),
            )
            found = find_try_callable_context_in_body(
                flow_host,
                main_func.body,
                target,
                initial,
                main_func,
            )
            return (found or initial).as_support_kwargs()

        original_index = index_try_callable_contexts_in_body
        index_builds = 0

        def counting_index(
            host: ExceptionFlowHost,
            function: HirFunction,
            initial_context: TryCallableContext,
        ) -> FunctionTryCallableContextIndex:
            nonlocal index_builds
            index_builds += 1
            return original_index(host, function, initial_context)

        with mock.patch.object(
            callable_context_module,
            "index_try_callable_contexts_in_body",
            counting_index,
        ):
            for candidate in tries:
                expected = uncached_before_try(candidate)
                actual = function_host._clean_callable_context_before_try(
                    candidate, main_func
                )
                self.assertEqual(actual, expected)
                # Mutating returned sets must never corrupt cached snapshots.
                actual["clean_callable_names"].add("__mutated_by_caller__")
                second = function_host._clean_callable_context_before_try(
                    candidate, main_func
                )
                self.assertEqual(second, expected)

            desugared = finally_host._desugar_try_except_finally(tries[3])
            self.assertEqual(
                function_host._clean_callable_context_before_try(desugared, main_func),
                uncached_before_try(desugared),
            )
            self.assertEqual(index_builds, 1)

            # Mutating module-level legacy callable target state must invalidate the memo.
            function_host._legacy_callable_storage_target_names.add("clean_fn")
            _ = function_host._clean_callable_context_before_try(tries[0], main_func)
            self.assertEqual(index_builds, 2)

            # Appending capture parameters in place during lowering must rebuild the index.
            main_func.params.append(HirParam(name="__captured__"))
            _ = function_host._clean_callable_context_before_try(tries[0], main_func)
            self.assertEqual(index_builds, 3)

    def test_find_try_callable_context_avoids_copies_across_pure_nested_tries(
        self,
    ) -> None:
        lines = ["def main() -> int64:", "    x: int64 = 1"]
        depth = 20
        for level in range(depth):
            indent = "    " * (level + 1)
            lines.append(f"{indent}try:")
        lines.append("    " * (depth + 1) + "x = x + 1")
        for level in reversed(range(depth)):
            indent = "    " * (level + 1)
            lines.append(f"{indent}except ValueError:")
            lines.append(f"{indent}    x = 0")
        lines.append("    return x")
        lowerer, main_func, tries = _load_main_and_tries("\n".join(lines) + "\n")
        flow_host = cast(ExceptionFlowHost, cast(object, lowerer))
        original_copy = TryCallableContext.copy
        copies = 0

        def counting_copy(context: TryCallableContext) -> TryCallableContext:
            nonlocal copies
            copies += 1
            return original_copy(context)

        initial = TryCallableContext(
            clean_callable_names=set(),
            clean_callable_list_names=set(),
            clean_callable_dict_names=set(),
            clean_callable_set_names=set(),
            clean_callable_tuple_names=set(),
            clean_callable_array_names=set(),
            clean_callable_list_iterator_names=set(),
            clean_callable_set_iterator_names=set(),
            clean_callable_tuple_iterator_names=set(),
            clean_callable_array_iterator_names=set(),
            clean_callable_dict_view_iterator_names=set(),
            legacy_callable_boundary_names=set(),
        )
        with mock.patch.object(TryCallableContext, "copy", counting_copy):
            found = find_try_callable_context_in_body(
                flow_host,
                main_func.body,
                tries[-1],
                initial,
                main_func,
            )
        self.assertIsNotNone(found)
        self.assertEqual(copies, 0)

    def test_memoized_try_unwind_returns_isolated_mutable_sets_and_ignores_nested_def_returns(
        self,
    ) -> None:
        source = (
            "def fail() -> int64:\n"
            "    raise ValueError('bad')\n"
            "\n"
            "def main() -> int64:\n"
            "    x: int64 = 0\n"
            "    try:\n"
            "        def helper() -> int64:\n"
            "            return 9\n"
            "        x = fail() + helper()\n"
            "    except RuntimeError:\n"
            "        x = 1\n"
            "    return x\n"
        )
        lowerer, main_func, tries = _load_main_and_tries(source)
        only_try = tries[0]
        unwind_host = cast(ExceptionUnwindHost, cast(object, lowerer))
        finally_host = cast(ExceptionFinallyHost, cast(object, lowerer))

        first = unwind_host._try_unwind_exception_names_in_zero_cost_context(
            only_try,
            main_func,
            set(),
        )
        self.assertEqual(first, {"ValueError"})
        assert first is not None
        first.add("__caller_mutation__")

        second = unwind_host._try_unwind_exception_names_in_zero_cost_context(
            only_try,
            main_func,
            set(),
        )
        self.assertEqual(second, {"ValueError"})

        # A ``return`` inside a nested ``def`` must not count as a return exit of ``only_try``.
        with mock.patch.object(
            lowerer,
            "_nested_try_does_not_unwind_in_zero_cost_context",
            return_value=True,
        ):
            self.assertFalse(
                finally_host._nested_try_has_supported_return_control_flow(
                    only_try,
                    main_func,
                    set(),
                )
            )


if __name__ == "__main__":
    _ = unittest.main()
