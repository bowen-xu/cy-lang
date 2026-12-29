"""Unit tests for HIR closure capture collection and linear nested scanning."""

from __future__ import annotations

import textwrap
import unittest
from collections.abc import Sequence
from unittest import mock

from cyc.grammar.lexer import parse
from cyc.hir.builder import HirBuilder
from cyc.hir.nodes import (
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirModule,
    HirNode,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.semantic_analysis import new_name_resolver
from cyc.hir.semantic_analysis.name_resolution_captures import (
    CaptureNameResolutionMixin,
)
from cyc.hir.std_prelude import inject_std_prelude


def _build_module(source: str) -> HirModule:
    cst = parse(textwrap.dedent(source).lstrip("\n"))
    builder = HirBuilder("capture_test")
    module = builder.visit(cst)
    assert isinstance(module, HirModule)
    for lambda_func in builder.lambda_functions:
        module.declarations.append(lambda_func)
        module.body.append(lambda_func)
    inject_std_prelude(module)
    return module


def _resolve_source(source: str) -> HirModule:
    module = _build_module(source)
    return new_name_resolver().resolve(module)


def _top_level_function(module: HirModule, name: str) -> HirFunction:
    for declaration in module.declarations:
        if isinstance(declaration, HirFunction) and declaration.name == name:
            return declaration
    raise AssertionError(f"Missing top-level function {name!r}")


def _local_function(statements: Sequence[HirStatement], name: str) -> HirFunction:
    for statement in statements:
        if isinstance(statement, HirFunction) and (
            statement.source_name == name or statement.name == name
        ):
            return statement
    raise AssertionError(f"Missing local function {name!r}")


def _capture_names(function: HirFunction) -> list[str]:
    return [declaration.name for declaration in function.captured_vars]


def _ref_capture_names(function: HirFunction) -> list[str]:
    return [declaration.name for declaration in function.captured_by_ref]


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


class _CaptureMethodProbe(CaptureNameResolutionMixin):
    """Access protected capture hooks from a typed subclass for call-count assertions."""

    @classmethod
    def count_calls(cls, module: HirModule) -> tuple[int, int]:
        del cls
        original_find = CaptureNameResolutionMixin._find_outer_refs
        original_scan = CaptureNameResolutionMixin._scan_for_outer
        find_calls = 0
        scan_calls = 0

        def counting_find(
            resolver: CaptureNameResolutionMixin,
            nested: HirFunction,
            enclosing: HirFunction | None,
        ) -> None:
            nonlocal find_calls
            find_calls += 1
            original_find(resolver, nested, enclosing)

        def counting_scan(
            resolver: CaptureNameResolutionMixin,
            node: HirNode,
            nested_func: HirFunction,
        ) -> None:
            nonlocal scan_calls
            scan_calls += 1
            original_scan(resolver, node, nested_func)

        with (
            mock.patch.object(
                CaptureNameResolutionMixin,
                "_find_outer_refs",
                new=counting_find,
            ),
            mock.patch.object(
                CaptureNameResolutionMixin,
                "_scan_for_outer",
                new=counting_scan,
            ),
        ):
            _ = new_name_resolver().resolve(module)
        return find_calls, scan_calls


class NameResolutionCapturesTests(unittest.TestCase):
    """Verify capture discovery semantics and linear traversal across nested local functions."""

    def test_multi_level_nested_defs_without_captures_remain_empty(self) -> None:
        module = _resolve_source(_nested_def_source(4))

        current = _top_level_function(module, "main")
        self.assertEqual(_capture_names(current), [])
        self.assertEqual(_ref_capture_names(current), [])

        for index in range(4):
            current = _local_function(current.body, f"a{index}")
            self.assertEqual(_capture_names(current), [])
            self.assertEqual(_ref_capture_names(current), [])

    def test_value_ref_cref_and_nonlocal_captures_preserve_order(self) -> None:
        module = _resolve_source("""
            def outer(param: int64) -> int64:
                first: int64 = 10
                second: int64 = 20
                mutable_slot: int64 = 30
                readonly_slot: int64 = 40
                counter: int64 = 0

                def inner(local_arg: int64) -> int64:
                    nonlocal counter
                    local_only: int64 = local_arg + second + first + param + second
                    counter = counter + 1
                    return local_only + ref(mutable_slot)() + cref(readonly_slot)() + counter

                return inner(1)
        """)

        outer = _top_level_function(module, "outer")
        inner = _local_function(outer.body, "inner")

        self.assertEqual(
            _capture_names(inner),
            ["counter", "second", "first", "param", "mutable_slot", "readonly_slot"],
        )
        self.assertEqual(
            _ref_capture_names(inner),
            ["counter", "mutable_slot", "readonly_slot"],
        )

    def test_multi_level_nested_closures_preserve_scope_capture_boundaries(self) -> None:
        pass_through = _resolve_source("""
            def main() -> int64:
                x: int64 = 3
                def level_zero() -> int64:
                    y: int64 = x
                    def level_one() -> int64:
                        return y
                    return level_one()
                return level_zero()
        """)
        main_pass = _top_level_function(pass_through, "main")
        level_zero_pass = _local_function(main_pass.body, "level_zero")
        level_one_pass = _local_function(level_zero_pass.body, "level_one")

        self.assertEqual(_capture_names(level_zero_pass), ["x"])
        self.assertEqual(_ref_capture_names(level_zero_pass), [])
        self.assertEqual(_capture_names(level_one_pass), ["y"])
        self.assertEqual(_ref_capture_names(level_one_pass), [])

        direct_grandparent = _resolve_source("""
            def main() -> int64:
                x: int64 = 3
                def level_zero() -> int64:
                    def level_one() -> int64:
                        return x
                    return level_one()
                return level_zero()
        """)
        main_direct = _top_level_function(direct_grandparent, "main")
        level_zero_direct = _local_function(main_direct.body, "level_zero")
        level_one_direct = _local_function(level_zero_direct.body, "level_one")

        # Intermediate functions that do not reference an ancestor binding themselves
        # keep an empty capture list in HIR name resolution.
        self.assertEqual(_capture_names(level_zero_direct), [])
        self.assertEqual(_capture_names(level_one_direct), ["x"])

    def test_control_flow_blocks_with_nested_defs_collect_captures(self) -> None:
        module = _resolve_source("""
            def outer(flag: bool, selector: int64) -> int64:
                a: int64 = 1
                b: int64 = 2
                c: int64 = 3
                d: int64 = 4
                e: int64 = 5
                f: int64 = 6
                g: int64 = 7

                if flag:
                    def in_then() -> int64:
                        mid: int64 = a
                        def in_then_inner() -> int64:
                            return mid
                        return in_then_inner()
                elif selector == 1:
                    def in_elif() -> int64:
                        return b
                else:
                    def in_else() -> int64:
                        return c

                while flag:
                    def in_while() -> int64:
                        return d
                    break

                for idx in range(2):
                    def in_for() -> int64:
                        return e + idx

                try:
                    def in_try() -> int64:
                        return f
                except ValueError:
                    def in_except() -> int64:
                        return ref(g)()
                finally:
                    def in_finally() -> int64:
                        return a + g

                match selector:
                    case 0:
                        def in_match() -> int64:
                            return b + c
                    case _:
                        pass

                if False:
                    def in_dead_branch() -> int64:
                        def in_dead_inner() -> int64:
                            return a
                        return in_dead_inner()

                return a
        """)

        outer = _top_level_function(module, "outer")
        if_blocks = [stmt for stmt in outer.body if isinstance(stmt, HirIf)]
        branch_if, dead_if = if_blocks[0], if_blocks[1]

        in_then = _local_function(branch_if.then_body, "in_then")
        in_then_inner = _local_function(in_then.body, "in_then_inner")
        in_elif = _local_function(branch_if.elif_clauses[0][1], "in_elif")
        assert branch_if.else_body is not None
        in_else = _local_function(branch_if.else_body, "in_else")

        while_stmt = next(stmt for stmt in outer.body if isinstance(stmt, HirWhile))
        for_stmt = next(stmt for stmt in outer.body if isinstance(stmt, HirFor))
        try_stmt = next(stmt for stmt in outer.body if isinstance(stmt, HirTry))
        match_stmt = next(stmt for stmt in outer.body if isinstance(stmt, HirMatch))

        in_while = _local_function(while_stmt.body, "in_while")
        in_for = _local_function(for_stmt.body, "in_for")
        in_try = _local_function(try_stmt.body, "in_try")
        in_except = _local_function(try_stmt.except_clauses[0][2], "in_except")
        in_finally = _local_function(try_stmt.finally_body, "in_finally")
        in_match = _local_function(match_stmt.cases[0].body, "in_match")
        in_dead = _local_function(dead_if.then_body, "in_dead_branch")
        in_dead_inner = _local_function(in_dead.body, "in_dead_inner")

        self.assertEqual(_capture_names(in_then), ["a"])
        self.assertEqual(_capture_names(in_then_inner), ["mid"])
        self.assertEqual(_capture_names(in_elif), ["b"])
        self.assertEqual(_capture_names(in_else), ["c"])
        self.assertEqual(_capture_names(in_while), ["d"])
        self.assertEqual(_capture_names(in_for), ["e", "idx"])
        self.assertEqual(_capture_names(in_try), ["f"])
        self.assertEqual(_capture_names(in_except), ["g"])
        self.assertEqual(_ref_capture_names(in_except), ["g"])
        self.assertEqual(_capture_names(in_finally), ["a", "g"])
        self.assertEqual(_capture_names(in_match), ["b", "c"])
        self.assertEqual(_capture_names(in_dead), [])
        self.assertEqual(_capture_names(in_dead_inner), [])

    def test_lambda_inside_nested_def_collects_captures(self) -> None:
        module = _resolve_source("""
            def outer() -> int64:
                base: int64 = 10
                def inner() -> int64:
                    step: int64 = base + 5
                    fn = lambda (x: int64): x + step + ref(step)()
                    return fn(1)
                return inner()
        """)

        outer = _top_level_function(module, "outer")
        inner = _local_function(outer.body, "inner")
        alias_decl = next(
            stmt for stmt in inner.body if isinstance(stmt, HirVarDecl) and stmt.name == "fn"
        )
        lambda_target = alias_decl.function_alias_target
        self.assertIsInstance(lambda_target, HirFunction)
        assert isinstance(lambda_target, HirFunction)

        self.assertEqual(_capture_names(inner), ["base"])
        self.assertEqual(_capture_names(lambda_target), ["step"])
        self.assertEqual(_ref_capture_names(lambda_target), ["step"])

    def test_multiple_name_resolver_passes_are_idempotent(self) -> None:
        module = _build_module("""
            def outer(seed: int64) -> int64:
                total: int64 = 1
                box: int64 = 2
                def mid() -> int64:
                    nonlocal total
                    local_val: int64 = seed + total + ref(box)()
                    def leaf() -> int64:
                        return local_val
                    total = total + 1
                    return leaf()
                return mid()
        """)

        shared_resolver = new_name_resolver()
        module = shared_resolver.resolve(module)

        outer = _top_level_function(module, "outer")
        mid = _local_function(outer.body, "mid")
        leaf = _local_function(mid.body, "leaf")
        expected_mid = ["total", "seed", "box"]
        expected_mid_ref = ["total", "box"]
        expected_leaf = ["local_val"]

        self.assertEqual(_capture_names(mid), expected_mid)
        self.assertEqual(_ref_capture_names(mid), expected_mid_ref)
        self.assertEqual(_capture_names(leaf), expected_leaf)
        self.assertEqual(_ref_capture_names(leaf), [])

        # Re-running both on the same resolver instance and on a fresh resolver instance
        # must leave capture lists and ordering unchanged without duplicate entries.
        module = shared_resolver.resolve(module)
        module = new_name_resolver().resolve(module)

        self.assertEqual(_capture_names(mid), expected_mid)
        self.assertEqual(_ref_capture_names(mid), expected_mid_ref)
        self.assertEqual(_capture_names(leaf), expected_leaf)
        self.assertEqual(_ref_capture_names(leaf), [])

    def test_deep_nested_def_chain_scans_each_function_body_once(self) -> None:
        def measure_counts(depth: int) -> tuple[int, int]:
            module = _build_module(_nested_def_source(depth))
            return _CaptureMethodProbe.count_calls(module)

        find_20, scan_20 = measure_counts(20)
        find_40, scan_40 = measure_counts(40)
        find_80, scan_80 = measure_counts(80)

        # Marginal calls per added nested function level must be strictly constant:
        # 1 _find_outer_refs call and 4 _scan_for_outer calls per nested level.
        self.assertEqual(find_40 - find_20, 20)
        self.assertEqual(find_80 - find_40, 40)
        self.assertEqual(scan_40 - scan_20, 20 * 4)
        self.assertEqual(scan_80 - scan_40, 40 * 4)

    def test_nested_def_lexical_subscope_bindings_are_not_falsely_captured(
        self,
    ) -> None:
        module = _resolve_source("""
            def outer(flag: bool, outer_v: variant[int64, str]) -> int64:
                outer_x: int64 = 10

                def inner() -> int64:
                    result: int64 = 0
                    try:
                        if flag:
                            raise ValueError("oops")
                    except ValueError as err:
                        def leaf_from_except() -> int64:
                            return len(err.message)
                        result = len(err.message) + outer_x + leaf_from_except()
                    match outer_v:
                        case int64 as matched:
                            def leaf_from_match() -> int64:
                                return matched
                            return matched + result + leaf_from_match()
                        case str as matched:
                            return len(matched) + result
                    return result

                return inner()
        """)

        outer = _top_level_function(module, "outer")
        inner = _local_function(outer.body, "inner")
        self.assertEqual(_capture_names(inner), ["flag", "outer_x", "outer_v"])
        self.assertEqual(_ref_capture_names(inner), [])

        try_stmt = next(stmt for stmt in inner.body if isinstance(stmt, HirTry))
        leaf_from_except = _local_function(
            try_stmt.except_clauses[0][2], "leaf_from_except"
        )
        self.assertEqual(_capture_names(leaf_from_except), ["err"])

        match_stmt = next(stmt for stmt in inner.body if isinstance(stmt, HirMatch))
        leaf_from_match = _local_function(match_stmt.cases[0].body, "leaf_from_match")
        self.assertEqual(_capture_names(leaf_from_match), ["matched"])


if __name__ == "__main__":
    _ = unittest.main()
