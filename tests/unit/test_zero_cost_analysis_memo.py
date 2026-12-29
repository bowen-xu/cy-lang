"""The zero-cost exception analyses answer a question once while the query that asks it runs."""

from __future__ import annotations

import tempfile
import unittest
from collections import Counter
from pathlib import Path
from typing import Final, cast, final
from unittest import mock

from cyc.compiler import compile_file
from cyc.hir.nodes import HirFunction, HirParam, HirTry
from cyc.mir import function_zero_cost_cache
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState
from cyc.mir.function_contract import ZeroCostAnalysisCache
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.lower import MirLowerer
from cyc.mir.zero_cost_analysis_memo import remembered_analysis

__all__: list[str] = ["ZeroCostAnalysisMemoTests", "ZeroCostEligibilityMemoTests"]

# What an analysis is asked about a statement: the function it names and the nodes being visited.
type _Question = tuple[
    HirFunction | None, set[int] | ExceptionUnwindAnalysisState | None
]


class _HiddenStateSet(set[int]):
    """Represent an unmodeled ``set`` subclass whose extra state is unknown to the memo."""


class _HiddenStateUnwindSubclass(ExceptionUnwindAnalysisState):
    """Represent a future ``ExceptionUnwindAnalysisState`` subclass with unmodeled fields."""

_NESTED_CALLS: Final[str] = (
    "def g(xs: list[int64]) -> int64:\n"
    "    return xs[0]\n"
    "\n"
    "\n"
    "def main() -> int64:\n"
    "    x: int64 = 3\n"
    "    total: int64 = 0\n"
    "    try:\n"
    "        try:\n"
    "            total = {expression}\n"
    "        except ValueError:\n"
    "            total = -1\n"
    "    finally:\n"
    "        total = total + 0\n"
    "    return total\n"
)


@final
class _Host:
    """Stand in for the lowering host and count how often an analysis is computed."""

    def __init__(self, lowered: HirFunction | None = None) -> None:
        self._zero_cost_analysis_cache = ZeroCostAnalysisCache()
        self._current_hir_func = lowered
        self.questions: list[_Question] = []
        self.computed = 0
        self.assumes = False
        self.kept = 0

    @remembered_analysis
    def shape(
        self,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | ExceptionUnwindAnalysisState | None = None,
    ) -> bool:
        del stmt, current_func, visiting
        self.computed += 1
        if self.assumes:
            self._zero_cost_analysis_cache.assumptions += 1
        return True

    @remembered_analysis
    def ask(
        self,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
    ) -> bool:
        """Ask ``shape`` about ``stmt`` for every recorded question, inside one query."""

        del current_func, visiting
        # The first question leaves out the function, as lowering does when it asks.
        answers = [self.shape(stmt)]
        answers += [
            self.shape(stmt, function, nodes) for function, nodes in self.questions
        ]
        self.kept = len(self._zero_cost_analysis_cache.nodes)
        return all(answers)


def _nested_calls(depth: int) -> str:
    """Return a program whose ``main`` has ``depth`` nested calls of ``g`` under two clauses."""

    return _NESTED_CALLS.format(
        expression="g([" * depth + "x" + "])" * depth,
    )


def _compile_counting_checks(depth: int) -> tuple[Counter[tuple[int, str]], int]:
    """Compile nested calls of ``depth`` levels and count the eligibility checks.

    Returns:
        The number of checks of each function in each query, and the number of queries.
    """

    checks: Counter[tuple[int, str]] = Counter()
    clear = ZeroCostAnalysisCache.clear
    query = 0

    def check(host: FunctionLoweringHost, func: HirFunction) -> bool:
        checks[(query, func.name)] += 1
        return function_zero_cost_cache.FunctionZeroCostCacheOrchestrator(
            host
        ).function_supports_zero_cost_fast_path_uncached(func)

    def end(cache: ZeroCostAnalysisCache) -> None:
        # The cache is cleared when the outermost analysis returns, which ends a query.
        nonlocal query
        query += 1
        clear(cache)

    with (
        mock.patch.object(
            function_zero_cost_cache.FunctionZeroCostCacheMixin,
            "_function_supports_zero_cost_fast_path_uncached",
            check,
        ),
        mock.patch.object(ZeroCostAnalysisCache, "clear", end),
        tempfile.TemporaryDirectory() as tmpdir,
    ):
        source = Path(tmpdir) / "case.cy"
        _ = source.write_text(_nested_calls(depth), encoding="utf-8")
        _ = compile_file(str(source), search_paths=[tmpdir], compiled={})
    return checks, query


def _checks_of(checks: Counter[tuple[int, str]], name: str) -> list[int]:
    """Return how often ``name`` was checked in each query that checked it."""

    return [count for (_, function), count in checks.items() if function == name]


class ZeroCostAnalysisMemoTests(unittest.TestCase):
    def test_an_analysis_is_computed_once_in_a_query(self) -> None:
        host = _Host()
        statement = HirTry(body=[], except_clauses=[])
        host.questions = [(None, None), (None, None)]

        self.assertTrue(host.ask(statement))

        # Nothing is kept for the query after it: lowering may change what the analysis reads.
        self.assertEqual(host.computed, 1)
        self.assertTrue(host.ask(statement))
        self.assertEqual(host.computed, 2)

    def test_the_cache_keeps_the_nodes_of_a_key_alive_until_the_query_ends(
        self,
    ) -> None:
        # A statement does not have to outlive the query: one with except and finally
        # clauses is analyzed through a copy. No later node may take its identity meanwhile.
        host = _Host()
        statement = HirTry(body=[], except_clauses=[])
        host.questions = [(None, None)]

        self.assertTrue(host.ask(statement))

        self.assertEqual(host.kept, 1)

    def test_the_function_and_the_visited_nodes_tell_questions_apart(self) -> None:
        host = _Host()
        statement = HirTry(body=[], except_clauses=[])
        first = HirFunction(name="first")
        host.questions = [
            (first, {1}),
            (first, {1}),
            (HirFunction(name="second"), {1}),
            (first, None),
        ]

        self.assertTrue(host.ask(statement))

        # With no function and no visited nodes, the first question is a fourth one.
        self.assertEqual(host.computed, 4)

    def test_an_analysis_that_is_not_given_a_function_reads_the_one_being_lowered(
        self,
    ) -> None:
        lowered = HirFunction(name="lowered")
        host = _Host(lowered)
        statement = HirTry(body=[], except_clauses=[])
        host.questions = [
            (None, None),
            (lowered, None),
            (HirFunction(name="other"), None),
        ]

        self.assertTrue(host.ask(statement))

        self.assertEqual(host.computed, 2)

    def test_a_result_computed_under_an_assumption_is_not_kept(self) -> None:
        # The result depends on the functions that were being checked when it was computed.
        host = _Host()
        statement = HirTry(body=[], except_clauses=[])
        host.assumes = True
        host.questions = [(None, None), (None, None)]

        self.assertTrue(host.ask(statement))

        self.assertEqual(host.computed, 3)

    def test_an_argument_with_hidden_state_is_not_asked_of_the_cache(self) -> None:
        host = _Host()
        statement = HirTry(body=[], except_clauses=[])
        host.questions = [
            (None, _HiddenStateSet({1})),
            (None, _HiddenStateSet({1})),
            (None, _HiddenStateUnwindSubclass({1})),
            (None, _HiddenStateUnwindSubclass({1})),
        ]

        self.assertTrue(host.ask(statement))

        # Neither unmodeled set subclasses nor subclasses of ExceptionUnwindAnalysisState
        # may silently reuse a parent description that omits subclass fields.
        self.assertEqual(host.computed, 5)

    def test_equal_unwind_analysis_states_hit_the_cache_and_keep_targets_alive(
        self,
    ) -> None:
        host = _Host()
        statement = HirTry(body=[], except_clauses=[])
        target = HirFunction(name="target")
        first_state = ExceptionUnwindAnalysisState({1, 2})
        first_state.clean_static_target_stack.append({"cb": target})
        second_state = ExceptionUnwindAnalysisState({2, 1})
        second_state.clean_static_target_stack.append({"cb": target})
        host.questions = [
            (None, first_state),
            (None, second_state),
        ]

        self.assertTrue(host.ask(statement))

        # Initial no-state question + one unique ExceptionUnwindAnalysisState question.
        self.assertEqual(host.computed, 2)
        # First call keeps ``statement`` (1); first unwind-state call keeps
        # ``statement`` and ``target`` (+2 = 3).
        self.assertGreaterEqual(host.kept, 3)

    def test_unwind_analysis_states_with_different_static_target_stacks_do_not_collide(
        self,
    ) -> None:
        host = _Host()
        statement = HirTry(body=[], except_clauses=[])
        first_target = HirFunction(name="first_target")
        second_target = HirFunction(name="second_target")

        empty_stack = ExceptionUnwindAnalysisState({1})
        bound_first = ExceptionUnwindAnalysisState({1})
        bound_first.clean_static_target_stack.append({"cb": first_target})
        bound_second = ExceptionUnwindAnalysisState({1})
        bound_second.clean_static_target_stack.append({"cb": second_target})
        bound_other_param = ExceptionUnwindAnalysisState({1})
        bound_other_param.clean_static_target_stack.append({"other": first_target})
        shadowed_empty_inner = ExceptionUnwindAnalysisState({1})
        shadowed_empty_inner.clean_static_target_stack.extend(
            [{"cb": first_target}, {}]
        )

        host.questions = [
            (None, empty_stack),
            (None, bound_first),
            (None, bound_second),
            (None, bound_other_param),
            (None, shadowed_empty_inner),
        ]

        self.assertTrue(host.ask(statement))

        # Initial None question + 5 distinct static-target-stack states with identical visiting={1}.
        self.assertEqual(host.computed, 6)

    def test_unwind_analysis_state_computed_under_an_assumption_is_not_kept(
        self,
    ) -> None:
        host = _Host()
        statement = HirTry(body=[], except_clauses=[])
        target = HirFunction(name="target")
        first_state = ExceptionUnwindAnalysisState({1})
        first_state.clean_static_target_stack.append({"cb": target})
        second_state = ExceptionUnwindAnalysisState({1})
        second_state.clean_static_target_stack.append({"cb": target})
        host.assumes = True
        host.questions = [
            (None, first_state),
            (None, second_state),
        ]

        self.assertTrue(host.ask(statement))

        self.assertEqual(host.computed, 3)

    def test_persistent_memo_reuses_unconditional_results_and_invalidates_on_env_change(
        self,
    ) -> None:
        lowerer = MirLowerer()
        typed_host = cast(FunctionLoweringHost, cast(object, lowerer))
        func = HirFunction(name="target_fn")
        statement = HirTry(body=[], except_clauses=[("ValueError", None, [])])
        computed = 0

        @remembered_analysis
        def probe(
            host: FunctionLoweringHost,
            stmt: HirTry,
            current_func: HirFunction | None = None,
        ) -> bool:
            nonlocal computed
            del host, stmt, current_func
            computed += 1
            return True

        self.assertTrue(probe(typed_host, statement, func))
        self.assertEqual(computed, 1)
        # Across top-level queries with unchanged module state, unconditional answers reuse memo.
        self.assertTrue(probe(typed_host, statement, func))
        self.assertEqual(computed, 1)

        # Mutating module-level callable target tables invalidates the persistent memo.
        typed_host._legacy_callable_storage_target_names.add("target_fn")
        self.assertTrue(probe(typed_host, statement, func))
        self.assertEqual(computed, 2)

        # Mutating queried function parameter count also invalidates the persistent key.
        func.params.append(HirParam(name="extra"))
        self.assertTrue(probe(typed_host, statement, func))
        self.assertEqual(computed, 3)

    def test_persistent_memo_skips_results_computed_under_coinductive_assumptions(
        self,
    ) -> None:
        lowerer = MirLowerer()
        typed_host = cast(FunctionLoweringHost, cast(object, lowerer))
        func = HirFunction(name="recursive_fn")
        statement = HirTry(body=[], except_clauses=[("ValueError", None, [])])
        computed = 0

        @remembered_analysis
        def assuming_probe(
            host: FunctionLoweringHost,
            stmt: HirTry,
            current_func: HirFunction | None = None,
        ) -> bool:
            nonlocal computed
            del stmt, current_func
            computed += 1
            host._zero_cost_analysis_cache.assumptions += 1
            return True

        self.assertTrue(assuming_probe(typed_host, statement, func))
        self.assertTrue(assuming_probe(typed_host, statement, func))
        self.assertEqual(computed, 2)


class ZeroCostEligibilityMemoTests(unittest.TestCase):
    def test_a_function_is_checked_once_in_a_query_however_many_call_sites_it_has(
        self,
    ) -> None:
        checks, queries = _compile_counting_checks(depth=32)

        self.assertGreater(queries, 1)
        # ``g`` has 32 call sites; no query checks it for more than one of them.
        self.assertEqual(set(_checks_of(checks, "g")), {1})

    def test_the_checks_do_not_grow_with_the_number_of_call_sites(self) -> None:
        eight, _ = _compile_counting_checks(depth=8)
        thirty_two, _ = _compile_counting_checks(depth=32)

        self.assertEqual(sum(_checks_of(thirty_two, "g")), sum(_checks_of(eight, "g")))
        self.assertLessEqual(sum(thirty_two.values()), 2 * sum(eight.values()))


if __name__ == "__main__":
    _ = unittest.main()
