"""Cost and coverage of the scans that collect callable and vref targets over deep expression trees."""

from __future__ import annotations

import tempfile
import unittest
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Final, cast
from unittest import mock

from cyc.compiler import CompileError, compile_file
from cyc.hir.nodes import HirFunction, HirModule
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir import runtime_vref_targets
from cyc.mir.function_callable_return_analysis import (
    FunctionCallableReturnAnalysisMixin,
)
from cyc.mir.function_callable_scan_core import FunctionCallableScanCoreMixin
from cyc.mir.function_host import FunctionLoweringHost

__all__: list[str] = ["LegacyCallableStorageScanTests"]

_SCAN: Final[str] = "_collect_legacy_callable_storage_target_names_from_expr"
_CONTEXT: Final[str] = "_legacy_callable_scan_context"
_TYPE_CHECK: Final[str] = "is_variant_family_type"


class LegacyCallableStorageScanTests(unittest.TestCase):
    def test_each_expression_of_a_tree_is_scanned_once(self) -> None:
        shallow = _scan_count(_sum_program(terms=6))
        deep = _scan_count(_sum_program(terms=12))

        # A term adds one literal and one binary node, and each of them is scanned once
        # here. A scan that also walks the descendants of every descendant scans a node
        # once per ancestor, which adds hundreds of scans per term at this depth.
        self.assertGreater(deep - shallow, 0)
        self.assertLessEqual(deep - shallow, 64 * (12 - 6))

    def test_a_nested_call_is_not_scanned_again_for_every_ancestor(self) -> None:
        shallow = _scan_count(_nested_call_program(depth=6))
        deep = _scan_count(_nested_call_program(depth=14))

        # Eight more levels add eight call nodes and their leaves. A scan that hands the
        # argument of a nested call on in full walks the rest of the chain once more at
        # every level, which doubles the scans with every level and ends above a hundred
        # times the shallow count.
        self.assertGreater(deep, shallow)
        self.assertLessEqual(deep, 4 * shallow)

    def test_the_scans_of_nested_calls_grow_with_the_depth(self) -> None:
        near, middle, far = (
            _context_count(_nested_call_program(depth=depth)) for depth in (12, 24, 48)
        )

        # Twice the depth adds twice the scans of the nested statement. A scan that walks
        # the subtree of every level and follows the argument chain of every call it
        # reaches added about seven times as many per doubling; dropping the walks and
        # keeping the chains still added four times as many.
        self.assertGreater(middle - near, 0)
        self.assertLessEqual(far - middle, 3 * (middle - near))

    def test_the_scans_of_calls_inside_nested_containers_grow_with_the_depth(
        self,
    ) -> None:
        near, middle, far = (
            _context_count(_call_in_list_program(depth=depth)) for depth in (6, 12, 24)
        )

        # Each level adds a call and a list literal around the next level. A walk that
        # enters the subtree of every call again scans the whole rest of the chain once
        # per level here as well.
        self.assertGreater(middle - near, 0)
        self.assertLessEqual(far - middle, 3 * (middle - near))

    def test_the_types_of_a_nested_generic_are_visited_once(self) -> None:
        shallow = _type_check_count(_nested_list_program(depth=3))
        deep = _type_check_count(_nested_list_program(depth=7))

        # Every level that nests ``list`` reaches the element type again through the
        # fields that store it. A scan that follows each of those paths multiplies its
        # visits by that factor per level, which is more than a thousand here.
        self.assertGreater(deep, shallow)
        self.assertLessEqual(deep, 8 * shallow)

    def test_a_callable_in_the_callee_of_an_argument_is_collected(self) -> None:
        targets = _collected_targets(_callable_in_callee_program())

        # The declaration makes ``make(...)`` a callable boundary, and a boundary does not
        # walk its descendants. Its argument is no boundary, so the walk of the argument
        # reaches the call in its callee, whose rule hands ``callee_target`` the callable
        # type of its parameter.
        self.assertEqual(targets, {"main": ["callee_target", "returned_target"]})

    def test_callables_inside_nested_containers_are_collected(self) -> None:
        targets = _collected_targets(_nested_container_program())

        # The container rules hand their element types down through every level of
        # nesting. ``walked_target`` is only reached by a walk: it sits in the callee of a
        # call that is an element of a list of integers, where no rule expects a type.
        self.assertEqual(
            targets,
            {"main": ["first", "second", "third", "walked_target"]},
        )


def _scan_count(program: str) -> int:
    """Return how often the scan visited an expression while compiling ``program``."""

    return _count_calls(program, _SCAN)


def _context_count(program: str) -> int:
    """Return how many storage positions the scan classified while compiling ``program``."""

    return _count_calls(program, _CONTEXT)


def _count_calls(program: str, method: str) -> int:
    """Compile ``program`` and count the calls of a scan method without changing them."""

    with tempfile.TemporaryDirectory() as tmpdir:
        with _counting(method) as counter:
            _compile(program, tmpdir)
        return counter.call_count


def _type_check_count(program: str) -> int:
    """Return how many types the vref target scan classified while compiling ``program``."""

    with tempfile.TemporaryDirectory() as tmpdir:
        with _counting_type_checks() as check:
            _compile(program, tmpdir)
        return check.call_count


def _collected_targets(program: str) -> dict[str, list[str]]:
    """Return the targets each module collects when no function target can use the clean ABI.

    Lowering rejects such targets afterwards, which fails the compilation; the targets are
    collected before that and are what this returns.
    """

    targets: dict[str, list[str]] = {}
    with (
        tempfile.TemporaryDirectory() as tmpdir,
        _collecting_every_target(targets),
    ):
        try:
            _compile(program, tmpdir)
        except CompileError:
            pass
    return targets


@contextmanager
def _collecting_every_target(
    targets: dict[str, list[str]],
) -> Generator[None, None, None]:
    """Treat every function target as legacy and record what each module collects."""

    original = _host_type()._collect_legacy_callable_storage_target_names

    def collect(self: FunctionLoweringHost, hir_module: HirModule) -> set[str]:
        names = original(self, hir_module)
        targets[hir_module.name] = sorted(names)
        return names

    def never_clean(self: FunctionLoweringHost, target: HirFunction) -> bool:
        del self, target
        return False

    with (
        mock.patch.object(
            FunctionCallableScanCoreMixin,
            "_collect_legacy_callable_storage_target_names",
            new=collect,
        ),
        mock.patch.object(
            FunctionCallableReturnAnalysisMixin,
            "_callable_target_can_use_clean_abi",
            new=never_clean,
        ),
    ):
        yield


def _compile(program: str, tmpdir: str) -> None:
    source = Path(tmpdir) / "main.cy"
    _ = source.write_text(program, encoding="utf-8")
    _ = compile_file(str(source), search_paths=[tmpdir], compiled={})


def _host_type() -> type[FunctionLoweringHost]:
    """Return the host protocol that declares the scan; the mixin implements it."""

    return cast(
        "type[FunctionLoweringHost]", cast(object, FunctionCallableScanCoreMixin)
    )


@contextmanager
def _counting(method: str) -> Generator[mock.MagicMock, None, None]:
    """Count the calls of a scan method without changing what they do."""

    original = cast("Callable[..., object]", getattr(_host_type(), method))
    with mock.patch.object(
        FunctionCallableScanCoreMixin, method, autospec=True, side_effect=original
    ) as counter:
        yield counter


@contextmanager
def _counting_type_checks() -> Generator[mock.MagicMock, None, None]:
    """Count the type classifications of the vref target scan without changing them."""

    with mock.patch.object(
        runtime_vref_targets,
        _TYPE_CHECK,
        autospec=True,
        side_effect=is_variant_family_type,
    ) as check:
        yield check


def _sum_program(terms: int) -> str:
    return (
        "def main() -> int64:\n"
        "    total: int64 = 0\n"
        f"    total = {' + '.join(str(index + 1) for index in range(terms))}\n"
        "    return total\n"
    )


def _nested_call_program(depth: int) -> str:
    return (
        "def g(x: int64) -> int64:\n"
        "    return x + 1\n"
        "\n"
        "\n"
        "def main() -> int64:\n"
        "    x: int64 = 3\n"
        "    total: int64 = 0\n"
        f"    total = {'g(' * depth}x{')' * depth}\n"
        "    return total\n"
    )


def _call_in_list_program(depth: int) -> str:
    return (
        "def g(xs: list[int64]) -> int64:\n"
        "    return xs[0]\n"
        "\n"
        "\n"
        "def main() -> int64:\n"
        "    x: int64 = 3\n"
        f"    total: int64 = {'g([' * depth}x{'])' * depth}\n"
        "    return total\n"
    )


def _nested_list_program(depth: int) -> str:
    return (
        "def main() -> int64:\n"
        "    x: int64 = 3\n"
        f"    value: {'list[' * depth}int64{']' * depth} = {'[' * depth}x{']' * depth}\n"
        "    return x\n"
    )


def _callable_in_callee_program() -> str:
    return (
        "def callee_target() -> int64:\n"
        "    return 1\n"
        "\n"
        "\n"
        "def returned_target() -> int64:\n"
        "    return 2\n"
        "\n"
        "\n"
        "def wrap(f: callable[[], int64]) -> callable[[], int64]:\n"
        "    return f\n"
        "\n"
        "\n"
        "def make(x: int64) -> callable[[], int64]:\n"
        "    return returned_target\n"
        "\n"
        "\n"
        "def main() -> int64:\n"
        "    handler: callable[[], int64] = make(wrap(callee_target)())\n"
        "    return handler()\n"
    )


def _nested_container_program() -> str:
    return (
        "def first() -> int64:\n"
        "    return 1\n"
        "\n"
        "\n"
        "def second() -> int64:\n"
        "    return 2\n"
        "\n"
        "\n"
        "def third() -> int64:\n"
        "    return 3\n"
        "\n"
        "\n"
        "def walked_target() -> int64:\n"
        "    return 4\n"
        "\n"
        "\n"
        "def wrap(f: callable[[], int64]) -> callable[[], int64]:\n"
        "    return f\n"
        "\n"
        "\n"
        "def apply(fs: list[callable[[], int64]]) -> int64:\n"
        "    return fs[0]()\n"
        "\n"
        "\n"
        "def main() -> int64:\n"
        "    nested: list[list[callable[[], int64]]] = [[first], [wrap(second)]]\n"
        "    table: dict[int64, tuple[callable[[], int64], int64]] = {\n"
        "        1: (first, apply([third])),\n"
        "        2: (second, 2),\n"
        "    }\n"
        "    results: list[list[int64]] = [[wrap(walked_target)()]]\n"
        "    return nested[0][0]() + table[1][0]() + results[0][0]\n"
    )


if __name__ == "__main__":
    unittest.main()
