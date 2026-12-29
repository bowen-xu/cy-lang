"""Verify linear O(d) exception analysis for nested container-argument calls inside try blocks."""

from __future__ import annotations

import tempfile
import unittest
from collections import Counter
from collections.abc import Callable, Container, Iterator
from pathlib import Path
from typing import Unpack, cast
from unittest import mock

from cyc.compiler import compile_file
from cyc.hir.nodes import HirExpression, HirFunction, HirStatement, HirType
from cyc.mir.cleanup_contract import CleanupLoweringContext
from cyc.mir.cleanup_ownership_registration import (
    CleanupOwnershipRegistrationLoweringMixin,
)
from cyc.mir.exception_body_unwind_analysis import ExceptionBodyUnwindAnalysisMixin
from cyc.mir.exception_flow_contract import (
    BodyUnwindAnalysisOptions,
    CleanCallableAnalysisOptions,
    ExceptionUnwindAnalysisState,
)
from cyc.mir.exception_nested_try_unwind_analysis import (
    ExceptionNestedTryUnwindAnalysisMixin,
)
from cyc.mir.exception_unwind_call_analysis import ExceptionUnwindCallAnalysisMixin
from cyc.mir.exception_unwind_host import ExceptionUnwindHost
from cyc.mir.function_dynamic_abi_calls import FunctionDynamicAbiCallAnalysisMixin
from cyc.mir.function_host import FunctionLoweringHost

__all__: list[str] = ["TryNestedCallUnwindLinearityTests"]

type _TypeNeedsCleanupFn = Callable[[CleanupLoweringContext, HirType | None], bool]
type _FuncBodyUnwindFn = Callable[
    [ExceptionUnwindHost, HirFunction, ExceptionUnwindAnalysisState | set[int]],
    set[str] | None,
]


class _BodyUnwindCallable:
    """Protocol-like callable wrapper for ``_body_unwind_exception_names_in_zero_cost_context``."""

    def __call__(
        self,
        host: ExceptionUnwindHost,
        body: list[HirStatement],
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        **kwargs: Unpack[BodyUnwindAnalysisOptions],
    ) -> set[str] | None:
        raise NotImplementedError


class _StmtUnwindCallable:
    """Protocol-like callable wrapper for ``_stmt_call_unwind_exception_names``."""

    def __call__(
        self,
        host: ExceptionUnwindHost,
        statement: HirStatement,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
        **kwargs: Unpack[CleanCallableAnalysisOptions],
    ) -> set[str] | None:
        raise NotImplementedError


class _WalkExpressionsCallable:
    """Protocol-like callable wrapper for ``_walk_expressions``."""

    def __call__(
        self,
        host: FunctionLoweringHost,
        expr: HirExpression,
        *,
        skipped_subtrees: Container[int] = (),
    ) -> Iterator[HirExpression]:
        raise NotImplementedError


def _call_in_list_try_source(depth: int, *, caught_name: str = "ValueError") -> str:
    """Build a ``call_in_list_try`` source program of ``depth`` nested calls."""

    expression = f"{'g([' * depth}x{'])' * depth}"
    return (
        "def g(xs: list[int64]) -> int64:\n"
        "    return xs[0]\n\n\n"
        "def main() -> int64:\n"
        "    x: int64 = 3\n"
        "    total: int64 = 0\n"
        "    try:\n"
        f"        total = {expression}\n"
        f"    except {caught_name}:\n"
        "        total = 1\n"
        "    return total\n"
    )


def _compile_program(source_text: str) -> str:
    """Compile ``source_text`` in an isolated temporary directory and return LLVM IR."""

    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "case.cy"
        _ = source.write_text(source_text, encoding="utf-8")
        return compile_file(str(source), search_paths=[tmpdir], compiled={})


class TryNestedCallUnwindLinearityTests(unittest.TestCase):
    """Ensure ``try`` unwind and cleanup-temporary analyses scale linearly with call depth."""

    def test_cleanup_temporary_type_checks_scale_linearly_in_call_depth(self) -> None:
        """Bottom-up subexpression memoization avoids quadratic ``_type_needs_cleanup`` rescans."""

        original = cast(
            "_TypeNeedsCleanupFn",
            vars(CleanupOwnershipRegistrationLoweringMixin)["_type_needs_cleanup"],
        )
        counts: dict[int, int] = {}

        for depth in (12, 48):
            calls = 0

            def counting_type_needs_cleanup(
                host: CleanupLoweringContext, typ: HirType | None
            ) -> bool:
                nonlocal calls
                calls += 1
                return original(host, typ)

            with mock.patch.object(
                CleanupOwnershipRegistrationLoweringMixin,
                "_type_needs_cleanup",
                counting_type_needs_cleanup,
            ):
                _ = _compile_program(_call_in_list_try_source(depth))
            counts[depth] = calls

        # Quadrupling depth from 12 to 48 would grow ~16x under quadratic rescanning;
        # linear evaluation stays well within a ~4.5x bound (including fixed prelude checks).
        self.assertLessEqual(counts[48], 5 * counts[12])

    def test_target_body_unwind_analysis_does_not_grow_with_call_sites(self) -> None:
        """Resolved call targets inside a ``try`` statement are analyzed O(1) times per query."""

        original = cast(
            "_BodyUnwindCallable",
            vars(ExceptionBodyUnwindAnalysisMixin)[
                "_body_unwind_exception_names_in_zero_cost_context"
            ],
        )

        def count_body_unwinds(depth: int, caught_name: str) -> Counter[str]:
            per_func: Counter[str] = Counter()

            def counting_body_unwind(
                host: ExceptionUnwindHost,
                body: list[HirStatement],
                current_func: HirFunction,
                visiting: ExceptionUnwindAnalysisState | set[int],
                **kwargs: Unpack[BodyUnwindAnalysisOptions],
            ) -> set[str] | None:
                per_func[current_func.name] += 1
                return original(
                    host,
                    body,
                    current_func,
                    visiting,
                    **kwargs,
                )

            with mock.patch.object(
                ExceptionBodyUnwindAnalysisMixin,
                "_body_unwind_exception_names_in_zero_cost_context",
                counting_body_unwind,
            ):
                _ = _compile_program(
                    _call_in_list_try_source(depth, caught_name=caught_name)
                )
            return per_func

        for caught in ("ValueError", "Exception"):
            eight = count_body_unwinds(8, caught)
            thirty_two = count_body_unwinds(32, caught)
            self.assertGreater(eight["g"], 0)
            self.assertEqual(thirty_two["g"], eight["g"])
            self.assertLessEqual(
                sum(thirty_two.values()),
                sum(eight.values()) + 4,
            )

    def test_cached_unwind_sets_return_fresh_mutable_copies(self) -> None:
        """Mutating a returned unwind-name set never corrupts cached query results."""

        original_func_unwind = cast(
            "_FuncBodyUnwindFn",
            vars(ExceptionNestedTryUnwindAnalysisMixin)[
                "_function_body_and_parameter_unwind_exception_names"
            ],
        )
        original_stmt_unwind = cast(
            "_StmtUnwindCallable",
            vars(ExceptionUnwindCallAnalysisMixin)[
                "_stmt_call_unwind_exception_names"
            ],
        )

        def mutating_func_unwind(
            host: ExceptionUnwindHost,
            func: HirFunction,
            visiting: ExceptionUnwindAnalysisState | set[int],
        ) -> set[str] | None:
            first = original_func_unwind(host, func, visiting)
            if first is not None:
                snapshot = set(first)
                first.add("__injected_mutation_probe__")
                second = original_func_unwind(host, func, visiting)
                self.assertEqual(second, snapshot)
                return second
            return None

        def mutating_stmt_unwind(
            host: ExceptionUnwindHost,
            statement: HirStatement,
            visiting: ExceptionUnwindAnalysisState | set[int],
            *,
            current_func: HirFunction | None = None,
            **kwargs: Unpack[CleanCallableAnalysisOptions],
        ) -> set[str] | None:
            first = original_stmt_unwind(
                host,
                statement,
                visiting,
                current_func=current_func,
                **kwargs,
            )
            if first is not None:
                snapshot = set(first)
                first.add("__injected_stmt_probe__")
                second = original_stmt_unwind(
                    host,
                    statement,
                    visiting,
                    current_func=current_func,
                    **kwargs,
                )
                self.assertEqual(second, snapshot)
                return second
            return None

        with (
            mock.patch.object(
                ExceptionNestedTryUnwindAnalysisMixin,
                "_function_body_and_parameter_unwind_exception_names",
                mutating_func_unwind,
            ),
            mock.patch.object(
                ExceptionUnwindCallAnalysisMixin,
                "_stmt_call_unwind_exception_names",
                mutating_stmt_unwind,
            ),
        ):
            ir_text = _compile_program(_call_in_list_try_source(6))
        self.assertIn("define", ir_text)

    def test_mutual_recursion_visiting_sets_do_not_collide_in_unwind_memo(self) -> None:
        """Mutually recursive functions under different ``visiting`` sets compute distinct sets."""

        source = (
            "def ping(n: int64) -> int64:\n"
            "    if n <= 0:\n"
            "        raise TypeError()\n"
            "    return pong(n - 1)\n\n\n"
            "def pong(n: int64) -> int64:\n"
            "    if n == 1:\n"
            "        raise ValueError()\n"
            "    return ping(n - 1)\n\n\n"
            "def main() -> int64:\n"
            "    out: int64 = 0\n"
            "    try:\n"
            "        out = pong(2) + pong(3)\n"
            "    except ValueError:\n"
            "        out = 1\n"
            "    return out\n"
        )
        ir_text = _compile_program(source)
        self.assertIn("define", ir_text)

    def test_total_expression_walk_yields_scale_linearly_in_call_depth(self) -> None:
        """All ``try`` statement call-analysis walks combined visit O(d) expression nodes."""

        original_walk = cast(
            "_WalkExpressionsCallable",
            vars(FunctionDynamicAbiCallAnalysisMixin)["_walk_expressions"],
        )

        def count_walk_yields(depth: int) -> int:
            yielded = 0

            def counting_walk(
                host: FunctionLoweringHost,
                expr: HirExpression,
                *,
                skipped_subtrees: Container[int] = (),
            ) -> Iterator[HirExpression]:
                nonlocal yielded
                for item in original_walk(
                    host, expr, skipped_subtrees=skipped_subtrees
                ):
                    yielded += 1
                    yield item

            with mock.patch.object(
                FunctionDynamicAbiCallAnalysisMixin,
                "_walk_expressions",
                counting_walk,
            ):
                _ = _compile_program(_call_in_list_try_source(depth))
            return yielded

        y16 = count_walk_yields(16)
        y64 = count_walk_yields(64)
        y128 = count_walk_yields(128)
        # Marginal expression-walk yields per nesting level must stay constant (O(1)/level).
        marginal_16_to_64 = (y64 - y16) / (64 - 16)
        marginal_64_to_128 = (y128 - y64) / (128 - 64)
        self.assertAlmostEqual(marginal_64_to_128, marginal_16_to_64, delta=2.0)


if __name__ == "__main__":
    _ = unittest.main()
