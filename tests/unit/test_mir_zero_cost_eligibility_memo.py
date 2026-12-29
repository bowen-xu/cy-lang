"""Unit tests for module-scoped unconditional zero-cost function eligibility memoization."""

from __future__ import annotations

import tempfile
import textwrap
import unittest
import weakref
from dataclasses import replace
from pathlib import Path
from unittest import mock

from cyc.compiler import compile_file
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirParam,
    HirPrimitiveType,
    PrimitiveKind,
)
from cyc.mir import function_zero_cost_cache
from cyc.mir.function_contract import ModuleZeroCostEligibilityMemo
from cyc.mir.lower import MirLowerer


def _nested_def_source(depth: int) -> str:
    lines = ["def main() -> int64:"]
    for index in range(depth):
        indent = "    " * (index + 1)
        lines.append(f"{indent}def a{index}() -> int64:")
    lines.append(f"{'    ' * (depth + 1)}return 3")
    for index in reversed(range(depth - 1)):
        indent = "    " * (index + 2)
        lines.append(f"{indent}return a{index + 1}()")
    if depth > 0:
        lines.append("    return a0()")
    else:
        lines.append("    return 3")
    return "\n".join(lines) + "\n"


class ModuleZeroCostEligibilityMemoTests(unittest.TestCase):
    """Verify invalidation, node lifetime retention, and O(d) nested-def check counts."""

    def test_memo_invalidates_on_module_table_or_function_signature_changes(
        self,
    ) -> None:
        lowerer = MirLowerer()
        module_state = lowerer.capture_function_module_state()
        class_fields: dict[str, dict[str, int]] = {}
        memo = ModuleZeroCostEligibilityMemo()
        func = HirFunction(
            name="target",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
            body=[],
        )

        self.assertIsNone(
            memo.get(
                func,
                lowered_name="target",
                module_state=module_state,
                class_fields=class_fields,
                externalize_imported=False,
            )
        )
        memo.put(
            func,
            True,
            lowered_name="target",
            module_state=module_state,
            class_fields=class_fields,
            externalize_imported=False,
        )
        self.assertEqual(
            memo.get(
                func,
                lowered_name="target",
                module_state=module_state,
                class_fields=class_fields,
                externalize_imported=False,
            ),
            True,
        )

        # Appending synthesized capture parameters changes len(func.params) and misses.
        func.params.append(
            HirParam(
                name="captured",
                type_annotation=HirPrimitiveType(kind=PrimitiveKind.INT64),
            )
        )
        self.assertIsNone(
            memo.get(
                func,
                lowered_name="target",
                module_state=module_state,
                class_fields=class_fields,
                externalize_imported=False,
            )
        )

        # Mutating class tables or legacy callable targets invalidates prior entries.
        memo.put(
            func,
            True,
            lowered_name="target",
            module_state=module_state,
            class_fields=class_fields,
            externalize_imported=False,
        )
        class_fields["Box"] = {"value": 0}
        self.assertIsNone(
            memo.get(
                func,
                lowered_name="target",
                module_state=module_state,
                class_fields=class_fields,
                externalize_imported=False,
            )
        )

        updated_state = replace(
            module_state,
            classes={"Box": HirClass(name="Box")},
            legacy_callable_storage_target_names={"target"},
        )
        memo.put(
            func,
            False,
            lowered_name="target",
            module_state=updated_state,
            class_fields=class_fields,
            externalize_imported=False,
        )
        self.assertEqual(
            memo.get(
                func,
                lowered_name="target",
                module_state=updated_state,
                class_fields=class_fields,
                externalize_imported=False,
            ),
            False,
        )

    def test_memo_keeps_cached_function_alive_until_cleared(self) -> None:
        lowerer = MirLowerer()
        module_state = lowerer.capture_function_module_state()
        class_fields: dict[str, dict[str, int]] = {}
        memo = ModuleZeroCostEligibilityMemo()
        transient: HirFunction | None = HirFunction(name="transient")
        assert transient is not None
        ref = weakref.ref(transient)

        memo.put(
            transient,
            True,
            lowered_name="transient",
            module_state=module_state,
            class_fields=class_fields,
            externalize_imported=False,
        )
        transient = None
        self.assertIsNotNone(ref())

        memo.clear()
        self.assertIsNone(ref())

    def test_coinductive_mutual_recursion_does_not_leak_conditional_eligibility(
        self,
    ) -> None:
        source = textwrap.dedent("""
            def ping(n: int64) -> int64:
                if n <= 0:
                    return 0
                return pong(n - 1)

            def pong(n: int64) -> int64:
                if n <= 0:
                    return 0
                return ping(n - 1)

            def main() -> int64:
                return ping(4)
        """).lstrip("\n")

        with tempfile.TemporaryDirectory() as tmpdir:
            source_path = Path(tmpdir) / "mutual.cy"
            _ = source_path.write_text(source, encoding="utf-8")
            ir = compile_file(str(source_path), search_paths=[tmpdir], compiled={})
        self.assertIn("define i64 @ping(", ir)
        self.assertIn("define i64 @pong(", ir)

    def test_nested_def_zero_cost_uncached_checks_scale_linearly(self) -> None:
        original = (
            function_zero_cost_cache.FunctionZeroCostCacheOrchestrator.function_supports_zero_cost_fast_path_uncached
        )

        def count_uncached(depth: int) -> int:
            calls = 0

            def counting(
                orchestrator: function_zero_cost_cache.FunctionZeroCostCacheOrchestrator,
                func: HirFunction,
            ) -> bool:
                nonlocal calls
                calls += 1
                return original(orchestrator, func)

            with (
                mock.patch.object(
                    function_zero_cost_cache.FunctionZeroCostCacheOrchestrator,
                    "function_supports_zero_cost_fast_path_uncached",
                    new=counting,
                ),
                tempfile.TemporaryDirectory() as tmpdir,
            ):
                source_path = Path(tmpdir) / "nested.cy"
                _ = source_path.write_text(
                    _nested_def_source(depth),
                    encoding="utf-8",
                )
                _ = compile_file(str(source_path), search_paths=[tmpdir], compiled={})
            return calls

        # Warm up builtins/stdlib cache once so counts reflect only the target module.
        _ = count_uncached(2)
        calls_25 = count_uncached(25)
        calls_50 = count_uncached(50)
        calls_100 = count_uncached(100)

        delta_25_to_50 = calls_50 - calls_25
        delta_50_to_100 = calls_100 - calls_50
        self.assertGreater(delta_25_to_50, 0)
        # Each added nested local function runs at most 2 uncached checks
        # (once before lowered local name assignment and once under its lowered name).
        self.assertLessEqual(delta_25_to_50, 25 * 2)
        self.assertEqual(delta_50_to_100, 2 * delta_25_to_50)


if __name__ == "__main__":
    _ = unittest.main()
