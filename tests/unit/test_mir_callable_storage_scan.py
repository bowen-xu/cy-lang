"""Cost of the legacy callable storage scan over deep expression trees."""

from __future__ import annotations

import tempfile
import unittest
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Final, cast
from unittest import mock

from cyc.compiler import compile_file
from cyc.mir.function_callable_scan_core import FunctionCallableScanCoreMixin
from cyc.mir.function_host import FunctionLoweringHost

__all__: list[str] = ["LegacyCallableStorageScanTests"]

_SCAN: Final[str] = "_collect_legacy_callable_storage_target_names_from_expr"


class LegacyCallableStorageScanTests(unittest.TestCase):
    def test_each_expression_of_a_tree_is_scanned_once(self) -> None:
        shallow = _scan_count(terms=6)
        deep = _scan_count(terms=12)

        # A term adds one literal and one binary node, and each of them is scanned once
        # here. A scan that also walks the descendants of every descendant scans a node
        # once per ancestor, which adds hundreds of scans per term at this depth.
        self.assertGreater(deep - shallow, 0)
        self.assertLessEqual(deep - shallow, 64 * (12 - 6))


def _scan_count(*, terms: int) -> int:
    """Return how often the scan visited an expression while compiling a sum of ``terms``."""

    with tempfile.TemporaryDirectory() as tmpdir:
        source = Path(tmpdir) / "main.cy"
        _ = source.write_text(_sum_program(terms), encoding="utf-8")
        with _counting_scans() as scan:
            _ = compile_file(str(source), search_paths=[tmpdir], compiled={})
        return scan.call_count


@contextmanager
def _counting_scans() -> Generator[mock.MagicMock, None, None]:
    """Count the scans without changing what they do."""

    # The lowering host protocol declares the scan; the mixin implements it.
    host_type = cast(
        "type[FunctionLoweringHost]", cast(object, FunctionCallableScanCoreMixin)
    )
    original = host_type._collect_legacy_callable_storage_target_names_from_expr
    with mock.patch.object(
        FunctionCallableScanCoreMixin,
        _SCAN,
        autospec=True,
        side_effect=original,
    ) as scan:
        yield scan


def _sum_program(terms: int) -> str:
    return (
        "def main() -> int64:\n"
        "    total: int64 = 0\n"
        f"    total = {' + '.join(str(index + 1) for index in range(terms))}\n"
        "    return total\n"
    )


if __name__ == "__main__":
    unittest.main()
