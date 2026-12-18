"""Cost of the scans that collect callable and vref targets over deep expression trees."""

from __future__ import annotations

import tempfile
import unittest
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Final, cast
from unittest import mock

from cyc.compiler import compile_file
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir import function_vref_surface
from cyc.mir.function_callable_scan_core import FunctionCallableScanCoreMixin
from cyc.mir.function_host import FunctionLoweringHost

__all__: list[str] = ["LegacyCallableStorageScanTests"]

_SCAN: Final[str] = "_collect_legacy_callable_storage_target_names_from_expr"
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

    def test_the_types_of_a_nested_generic_are_visited_once(self) -> None:
        shallow = _type_check_count(_nested_list_program(depth=3))
        deep = _type_check_count(_nested_list_program(depth=7))

        # Every level that nests ``list`` reaches the element type again through the
        # fields that store it. A scan that follows each of those paths multiplies its
        # visits by that factor per level, which is more than a thousand here.
        self.assertGreater(deep, shallow)
        self.assertLessEqual(deep, 8 * shallow)


def _scan_count(program: str) -> int:
    """Return how often the scan visited an expression while compiling ``program``."""

    with tempfile.TemporaryDirectory() as tmpdir:
        with _counting_scans() as scan:
            _compile(program, tmpdir)
        return scan.call_count


def _type_check_count(program: str) -> int:
    """Return how many types the vref target scan classified while compiling ``program``."""

    with tempfile.TemporaryDirectory() as tmpdir:
        with _counting_type_checks() as check:
            _compile(program, tmpdir)
        return check.call_count


def _compile(program: str, tmpdir: str) -> None:
    source = Path(tmpdir) / "main.cy"
    _ = source.write_text(program, encoding="utf-8")
    _ = compile_file(str(source), search_paths=[tmpdir], compiled={})


@contextmanager
def _counting_scans() -> Generator[mock.MagicMock, None, None]:
    """Count the scans without changing what they do."""

    # The lowering host protocol declares the scan; the mixin implements it.
    host_type = cast(
        "type[FunctionLoweringHost]", cast(object, FunctionCallableScanCoreMixin)
    )
    original = host_type._collect_legacy_callable_storage_target_names_from_expr
    with mock.patch.object(
        FunctionCallableScanCoreMixin, _SCAN, autospec=True, side_effect=original
    ) as scan:
        yield scan


@contextmanager
def _counting_type_checks() -> Generator[mock.MagicMock, None, None]:
    """Count the type classifications of the vref target scan without changing them."""

    with mock.patch.object(
        function_vref_surface,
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


def _nested_list_program(depth: int) -> str:
    return (
        "def main() -> int64:\n"
        "    x: int64 = 3\n"
        f"    value: {'list[' * depth}int64{']' * depth} = {'[' * depth}x{']' * depth}\n"
        "    return x\n"
    )


if __name__ == "__main__":
    unittest.main()
