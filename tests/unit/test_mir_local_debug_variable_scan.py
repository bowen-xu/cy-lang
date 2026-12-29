"""Unit tests for function-local MIR debug variable discovery across nested functions."""

from __future__ import annotations

import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirNode
from cyc.hir.traversal import direct_hir_children
from cyc.mir import function_declaration_lowering
from cyc.mir.ir import MirModule
from cyc.mir.lower import MirLowerer


def _lower_source(source: str) -> MirModule:
    dedented = textwrap.dedent(source).lstrip("\n")
    with tempfile.TemporaryDirectory() as tmpdir:
        source_path = Path(tmpdir) / "case.cy"
        _ = source_path.write_text(dedented, encoding="utf-8")
        hir_module = load_semantic_hir(
            str(source_path),
            search_paths=[tmpdir],
            compiled={},
        )
        return MirLowerer().lower_module(hir_module)


def _nested_def_source(depth: int) -> str:
    lines = ["def main() -> int64:"]
    for index in range(depth):
        indent = "    " * (index + 1)
        lines.append(f"{indent}def a{index}() -> int64:")
    lines.append(f"{'    ' * (depth + 1)}leaf: int64 = 3")
    lines.append(f"{'    ' * (depth + 1)}return leaf")
    for index in reversed(range(depth - 1)):
        indent = "    " * (index + 2)
        lines.append(f"{indent}return a{index + 1}()")
    if depth > 0:
        lines.append("    return a0()")
    else:
        lines.append("    return 3")
    return "\n".join(lines) + "\n"


class MirLocalDebugVariableScanTests(unittest.TestCase):
    """Verify debug-local discovery stays scoped to each function and scales linearly."""

    def test_outer_and_inner_functions_collect_only_their_own_debug_locals(
        self,
    ) -> None:
        mir_module = _lower_source("""
            def outer(seed: int64) -> int64:
                outer_val: int64 = seed + 1
                for loop_idx in range(2):
                    outer_val = outer_val + loop_idx

                try:
                    if outer_val > 0:
                        branch_val: int64 = outer_val
                        outer_val = branch_val
                except ValueError as err:
                    outer_val = 0

                match outer_val:
                    case int64 as matched_val:
                        outer_val = matched_val

                def inner(step: int64) -> int64:
                    inner_only: int64 = step + 2
                    return inner_only

                return outer_val + inner(3)

            def main() -> int64:
                return outer(5)
        """)

        functions = {func.name: func for func in mir_module.functions}
        outer_func = functions["outer"]
        inner_func = next(
            func
            for name, func in functions.items()
            if name.startswith("outer__local_inner_")
        )

        self.assertEqual(outer_func.debug_user_param_names, ("seed",))
        self.assertEqual(
            set(outer_func.debug_local_slots),
            {"seed", "outer_val", "loop_idx", "branch_val", "matched_val"},
        )
        self.assertNotIn("inner_only", outer_func.debug_local_slots)
        self.assertEqual(inner_func.debug_user_param_names, ("step",))
        self.assertEqual(set(inner_func.debug_local_slots), {"step", "inner_only"})

    def test_nested_def_debug_variable_scan_visits_constant_nodes_per_level(
        self,
    ) -> None:
        def count_child_queries(depth: int) -> int:
            calls = 0

            def counting_children(node: HirNode) -> list[HirNode]:
                nonlocal calls
                calls += 1
                return direct_hir_children(node)

            with mock.patch.object(
                function_declaration_lowering,
                "direct_hir_children",
                new=counting_children,
            ):
                _ = _lower_source(_nested_def_source(depth))
            return calls

        calls_20 = count_child_queries(20)
        calls_40 = count_child_queries(40)
        calls_80 = count_child_queries(80)

        # Each additional nested function body (`return a_{k+1}()`) has 4 local HIR nodes
        # (`HirReturn`, `HirCall`, `HirNameRef`), so marginal child queries per level must
        # remain a constant multiple rather than scaling quadratically.
        delta_20_to_40 = calls_40 - calls_20
        delta_40_to_80 = calls_80 - calls_40
        self.assertGreater(delta_20_to_40, 0)
        self.assertEqual(delta_40_to_80, 2 * delta_20_to_40)


if __name__ == "__main__":
    _ = unittest.main()
