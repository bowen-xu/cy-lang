"""Verify O(1) Python stack depth and exact HIR/SourceSpan fidelity in HirBuilder."""

from __future__ import annotations

import sys
import unittest
from collections.abc import Generator
from contextlib import contextmanager
from textwrap import dedent
from types import FrameType

from antlr4 import ParserRuleContext

from cyc.grammar.lexer import parse
from cyc.hir.builder import HirBuilder
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIf,
    HirIsinstance,
    HirListLiteral,
    HirLiteral,
    HirModule,
    HirNewExpr,
    HirRefExpr,
    HirReturn,
    HirSlice,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTypeExpr,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVrefExpr,
)
from cyc.hir.source_location import SourcePosition, SourceSpan

__all__: list[str] = ["HirDeepNestingTests"]

_DEFAULT_RECURSION_LIMIT: int = 1000
_DEEP_LEVELS: int = 3050


@contextmanager
def _recursion_limit(limit: int) -> Generator[None, None, None]:
    original = sys.getrecursionlimit()
    sys.setrecursionlimit(limit)
    try:
        yield
    finally:
        sys.setrecursionlimit(original)


def _parse_with_headroom(source: str) -> ParserRuleContext:
    """Parse CST with headroom for ANTLR's generated parser before testing HirBuilder."""

    with _recursion_limit(200_000):
        return parse(source)


def _build_at_default_limit(tree: ParserRuleContext) -> tuple[HirModule, HirBuilder]:
    """Run HirBuilder strictly under CPython's default 1,000-frame recursion limit."""

    with _recursion_limit(_DEFAULT_RECURSION_LIMIT):
        builder = HirBuilder("deep_test")
        module = builder.visit(tree)
        assert isinstance(module, HirModule)
        return module, builder


def _measure_builder_max_frames(tree: ParserRuleContext) -> int:
    """Return peak Python call-stack depth inside `HirBuilder.visit(tree)`."""

    with _recursion_limit(_DEFAULT_RECURSION_LIMIT):
        builder = HirBuilder("stack_probe")
        current_delta = 0
        max_delta = 0

        def profiler(_frame: FrameType, event: str, _arg: object) -> None:
            nonlocal current_delta, max_delta
            if event == "call":
                current_delta += 1
                max_delta = max(max_delta, current_delta)
            elif event == "return":
                current_delta -= 1

        sys.setprofile(profiler)
        try:
            _ = builder.visit(tree)
        finally:
            sys.setprofile(None)
        return max_delta


def _program_for_shape(shape: str, depth: int) -> str:
    if shape == "nested_call":
        return (
            "def g(x: int64) -> int64:\n"
            "    return x + 1\n\n"
            "def main() -> int64:\n"
            f"    return {'g(' * depth}1{')' * depth}\n"
        )
    if shape == "nested_list":
        return (
            "def main() -> int64:\n"
            f"    xs = {'[' * depth}1{']' * depth}\n"
            "    return 0\n"
        )
    if shape == "nested_paren":
        return f"def main() -> int64:\n    return {'(' * depth}1{')' * depth}\n"
    if shape == "nested_binop_paren":
        expr = "1"
        for _ in range(depth):
            expr = f"1 + ({expr})"
        return f"def main() -> int64:\n    return {expr}\n"
    if shape == "nested_if":
        lines = ["def main() -> int64:"]
        for i in range(depth):
            lines.append(" " * (i + 1) + "if True:")
        lines.append(" " * (depth + 1) + "return 1")
        lines.append(" " * depth + "elif False:")
        lines.append(" " * (depth + 1) + "return 2")
        lines.append(" " * depth + "else:")
        lines.append(" " * (depth + 1) + "return 3")
        lines.append(" return 0\n")
        return "\n".join(lines)
    if shape == "nested_try":
        lines = ["def main() -> int64:"]
        for i in range(depth):
            lines.append(" " * (i + 1) + "try:")
        lines.append(" " * (depth + 1) + "pass")
        for i in range(depth - 1, -1, -1):
            indent = " " * (i + 1)
            lines.append(f"{indent}except ValueError as err:")
            lines.append(f"{indent} pass")
            lines.append(f"{indent}finally:")
            lines.append(f"{indent} pass")
        lines.append(" return 0\n")
        return "\n".join(lines)
    if shape == "nested_def":
        lines = ["def main() -> int64:"]
        for i in range(depth):
            lines.append(" " * (i + 1) + f"def f_{i}() -> int64:")
        lines.append(" " * (depth + 1) + "return 1")
        for i in range(depth - 1, -1, -1):
            lines.append(" " * (i + 1) + f"return f_{i}()")
        return "\n".join(lines) + "\n"
    raise ValueError(f"unsupported shape: {shape}")


class HirDeepNestingTests(unittest.TestCase):
    """Verify iterative precedence unwrapping, O(1) stack frames, and 3,000+ depth."""

    def test_precedence_rules_preserve_operators_associativity_and_spans(self) -> None:
        """Verify prefix/postfix operators, associativity, lambdas, and parenthesized spans."""
        source = dedent(
            """\
            def main() -> int64:
                a = not not flag
                b = -42
                c = +1.5
                d = ~mask
                e = -(1 + 2)
                f = 2 ** 3 ** 4
                g = 1 if ok else 2 if alt else 3
                h = obj.field[1:3:1]()
                fn = lambda x: lambda y: x + y
                return (((1 + 2)))
            """
        )
        module, builder = _build_at_default_limit(_parse_with_headroom(source))
        main_fn = module.declarations[0]
        assert isinstance(main_fn, HirFunction)

        decl_a = main_fn.body[0]
        assert isinstance(decl_a, HirVarDecl)
        assert isinstance(decl_a.initializer, HirUnaryOp)
        self.assertEqual("not", decl_a.initializer.op)
        self.assertEqual(
            SourceSpan(SourcePosition(2, 8), SourcePosition(2, 20)),
            decl_a.initializer.span,
        )
        assert isinstance(decl_a.initializer.operand, HirUnaryOp)
        self.assertEqual("not", decl_a.initializer.operand.op)
        self.assertEqual(
            SourceSpan(SourcePosition(2, 12), SourcePosition(2, 20)),
            decl_a.initializer.operand.span,
        )

        decl_b = main_fn.body[1]
        assert isinstance(decl_b, HirVarDecl)
        assert isinstance(decl_b.initializer, HirLiteral)
        self.assertEqual(-42, decl_b.initializer.value)
        self.assertEqual(
            SourceSpan(SourcePosition(3, 8), SourcePosition(3, 11)),
            decl_b.initializer.span,
        )

        decl_c = main_fn.body[2]
        assert isinstance(decl_c, HirVarDecl)
        assert isinstance(decl_c.initializer, HirLiteral)
        self.assertEqual(1.5, decl_c.initializer.value)
        self.assertEqual(
            SourceSpan(SourcePosition(4, 8), SourcePosition(4, 12)),
            decl_c.initializer.span,
        )

        decl_d = main_fn.body[3]
        assert isinstance(decl_d, HirVarDecl)
        assert isinstance(decl_d.initializer, HirUnaryOp)
        self.assertEqual("~", decl_d.initializer.op)

        decl_e = main_fn.body[4]
        assert isinstance(decl_e, HirVarDecl)
        assert isinstance(decl_e.initializer, HirUnaryOp)
        self.assertEqual("-", decl_e.initializer.op)
        assert isinstance(decl_e.initializer.operand, HirBinOp)
        self.assertEqual(
            SourceSpan(SourcePosition(6, 10), SourcePosition(6, 15)),
            decl_e.initializer.operand.span,
        )

        decl_f = main_fn.body[5]
        assert isinstance(decl_f, HirVarDecl)
        assert isinstance(decl_f.initializer, HirBinOp)
        self.assertEqual("**", decl_f.initializer.op)
        assert isinstance(decl_f.initializer.left, HirLiteral)
        self.assertEqual(2, decl_f.initializer.left.value)
        assert isinstance(decl_f.initializer.right, HirBinOp)
        self.assertEqual("**", decl_f.initializer.right.op)

        decl_g = main_fn.body[6]
        assert isinstance(decl_g, HirVarDecl)
        assert isinstance(decl_g.initializer, HirTernary)
        assert isinstance(decl_g.initializer.false_val, HirTernary)

        decl_h = main_fn.body[7]
        assert isinstance(decl_h, HirVarDecl)
        assert isinstance(decl_h.initializer, HirCall)
        self.assertEqual(
            SourceSpan(SourcePosition(9, 8), SourcePosition(9, 26)),
            decl_h.initializer.span,
        )
        assert isinstance(decl_h.initializer.callee, HirSubscript)
        assert isinstance(decl_h.initializer.callee.index, HirSlice)
        assert isinstance(decl_h.initializer.callee.obj, HirAttr)
        self.assertEqual("field", decl_h.initializer.callee.obj.name)

        # Nested lambdas must register inner lambda first (_0), outer lambda second (_1).
        self.assertEqual(2, len(builder.lambda_functions))
        self.assertEqual("__lambda_deep_test_0", builder.lambda_functions[0].name)
        self.assertEqual("y", builder.lambda_functions[0].params[0].name)
        self.assertEqual("__lambda_deep_test_1", builder.lambda_functions[1].name)
        self.assertEqual("x", builder.lambda_functions[1].params[0].name)

        ret_stmt = main_fn.body[9]
        assert isinstance(ret_stmt, HirReturn)
        assert isinstance(ret_stmt.value, HirBinOp)
        # Parentheses around `(((1 + 2)))` must preserve the inner `1 + 2` span.
        self.assertEqual(
            SourceSpan(SourcePosition(11, 14), SourcePosition(11, 19)),
            ret_stmt.value.span,
        )

    def test_special_atoms_and_constructors_build_with_exact_spans(self) -> None:
        """Verify references, casts, constructors, and runtime queries attach spans."""
        source = dedent(
            """\
            def main() -> int64:
                r1 = ref(x)
                r2 = cref(x)
                r3 = vref[Proto](x)
                r4 = ref[int64].unsafe_cast(x)
                n1 = new Box(1)
                n2 = new (buf) Box(1)
                a1 = array[int64, 2]([1, 2])
                a2 = array[int64]([1, 2])
                g1 = Box[int64](1)
                g2: type[Box[int64]] = Box[int64]
                v1 = variant[int64, str](1)
                q1 = isinstance(x, int64)
                q2 = type(x)
                q3 = hasattr(x, "field")
                return 0
            """
        )
        module, _ = _build_at_default_limit(_parse_with_headroom(source))
        main_fn = module.declarations[0]
        assert isinstance(main_fn, HirFunction)
        expected_types = (
            HirRefExpr, HirCrefExpr, HirVrefExpr, HirUnsafeCastExpr,
            HirNewExpr, HirNewExpr, HirArrayConsExpr, HirArrayConsExpr,
            HirGenericClassConsExpr, HirGenericClassTypeObjectExpr,
            HirVariantConsExpr, HirIsinstance, HirTypeExpr, HirHasattr,
        )
        for idx, expected_cls in enumerate(expected_types):
            decl = main_fn.body[idx]
            assert isinstance(decl, HirVarDecl)
            self.assertIsInstance(decl.initializer, expected_cls)
            assert decl.initializer is not None
            self.assertIsNotNone(decl.initializer.span)
            assert decl.initializer.span is not None
            self.assertEqual(idx + 2, decl.initializer.span.start.line)

    def test_python_stack_depth_remains_bounded_o1_at_10_100_and_1000(self) -> None:
        """Verify peak Python call-stack depth inside HirBuilder stays constant."""
        shapes = (
            "nested_call", "nested_list", "nested_paren",
            "nested_binop_paren", "nested_if", "nested_try", "nested_def",
        )
        for shape in shapes:
            with self.subTest(shape=shape):
                frames_10 = _measure_builder_max_frames(
                    _parse_with_headroom(_program_for_shape(shape, 10))
                )
                frames_100 = _measure_builder_max_frames(
                    _parse_with_headroom(_program_for_shape(shape, 100))
                )
                frames_1000 = _measure_builder_max_frames(
                    _parse_with_headroom(_program_for_shape(shape, 1000))
                )
                self.assertEqual(frames_10, frames_100)
                self.assertEqual(frames_100, frames_1000)
                self.assertLessEqual(frames_1000, 30)

    def test_3050_deep_expressions_build_under_default_1000_recursion_limit(
        self,
    ) -> None:
        """Verify 3,000+ nested calls, lists, parens, and binary ops build at limit 1,000."""
        # 1. 3,200 nested calls: g(g(...g(1)...))
        call_module, _ = _build_at_default_limit(
            _parse_with_headroom(_program_for_shape("nested_call", _DEEP_LEVELS))
        )
        call_main = call_module.declarations[1]
        assert isinstance(call_main, HirFunction)
        call_ret = call_main.body[0]
        assert isinstance(call_ret, HirReturn)
        cur_expr = call_ret.value
        assert isinstance(cur_expr, HirCall)
        self.assertEqual(
            SourceSpan(
                SourcePosition(5, 11),
                SourcePosition(5, 11 + 3 * _DEEP_LEVELS + 1),
            ),
            cur_expr.span,
        )
        depth = 0
        while isinstance(cur_expr, HirCall):
            depth += 1
            self.assertEqual(1, len(cur_expr.args))
            cur_expr = cur_expr.args[0]
        self.assertEqual(_DEEP_LEVELS, depth)
        assert isinstance(cur_expr, HirLiteral)
        self.assertEqual(1, cur_expr.value)
        self.assertEqual(
            SourceSpan(
                SourcePosition(5, 11 + 2 * _DEEP_LEVELS),
                SourcePosition(5, 12 + 2 * _DEEP_LEVELS),
            ),
            cur_expr.span,
        )

        # 2. 3,200 nested list literals: [[...[1]...]]
        list_module, _ = _build_at_default_limit(
            _parse_with_headroom(_program_for_shape("nested_list", _DEEP_LEVELS))
        )
        list_main = list_module.declarations[0]
        assert isinstance(list_main, HirFunction)
        list_decl = list_main.body[0]
        assert isinstance(list_decl, HirVarDecl)
        cur_list = list_decl.initializer
        assert isinstance(cur_list, HirListLiteral)
        self.assertEqual(
            SourceSpan(
                SourcePosition(2, 9),
                SourcePosition(2, 9 + 2 * _DEEP_LEVELS + 1),
            ),
            cur_list.span,
        )
        list_depth = 0
        while isinstance(cur_list, HirListLiteral):
            list_depth += 1
            cur_list = cur_list.elements[0]
        self.assertEqual(_DEEP_LEVELS, list_depth)
        assert isinstance(cur_list, HirLiteral)
        self.assertEqual(1, cur_list.value)

        # 3. 3,200 nested parentheses: ((((1))))
        paren_module, _ = _build_at_default_limit(
            _parse_with_headroom(_program_for_shape("nested_paren", _DEEP_LEVELS))
        )
        paren_main = paren_module.declarations[0]
        assert isinstance(paren_main, HirFunction)
        paren_ret = paren_main.body[0]
        assert isinstance(paren_ret, HirReturn)
        assert isinstance(paren_ret.value, HirLiteral)
        self.assertEqual(1, paren_ret.value.value)
        self.assertEqual(
            SourceSpan(
                SourcePosition(2, 11 + _DEEP_LEVELS),
                SourcePosition(2, 12 + _DEEP_LEVELS),
            ),
            paren_ret.value.span,
        )

        # 4. 3,200 nested binary + parenthesized expressions: 1 + (1 + (1 + ...))
        bin_module, _ = _build_at_default_limit(
            _parse_with_headroom(_program_for_shape("nested_binop_paren", _DEEP_LEVELS))
        )
        bin_main = bin_module.declarations[0]
        assert isinstance(bin_main, HirFunction)
        bin_ret = bin_main.body[0]
        assert isinstance(bin_ret, HirReturn)
        cur_bin = bin_ret.value
        bin_depth = 0
        while isinstance(cur_bin, HirBinOp):
            self.assertEqual("+", cur_bin.op)
            assert cur_bin.span is not None
            self.assertEqual(11 + 5 * bin_depth, cur_bin.span.start.column)
            bin_depth += 1
            cur_bin = cur_bin.right
        self.assertEqual(_DEEP_LEVELS, bin_depth)
        assert isinstance(cur_bin, HirLiteral)
        self.assertEqual(1, cur_bin.value)

    def test_3050_deep_statements_build_under_default_1000_recursion_limit(
        self,
    ) -> None:
        """Verify 3,000+ nested if, try/except/finally, and def blocks build at limit 1,000."""
        # 1. 3,200 nested if + leaf elif/else
        if_module, _ = _build_at_default_limit(
            _parse_with_headroom(_program_for_shape("nested_if", _DEEP_LEVELS))
        )
        if_main = if_module.declarations[0]
        assert isinstance(if_main, HirFunction)
        cur_stmt = if_main.body[0]
        if_depth = 0
        last_if: HirIf | None = None
        while isinstance(cur_stmt, HirIf):
            last_if = cur_stmt
            assert cur_stmt.span is not None
            self.assertEqual(if_depth + 2, cur_stmt.span.start.line)
            if_depth += 1
            cur_stmt = cur_stmt.then_body[0]
        self.assertEqual(_DEEP_LEVELS, if_depth)
        assert last_if is not None
        self.assertEqual(1, len(last_if.elif_clauses))
        self.assertIsNotNone(last_if.else_body)

        # 2. 3,200 nested try / except / finally
        try_module, _ = _build_at_default_limit(
            _parse_with_headroom(_program_for_shape("nested_try", _DEEP_LEVELS))
        )
        try_main = try_module.declarations[0]
        assert isinstance(try_main, HirFunction)
        cur_try = try_main.body[0]
        try_depth = 0
        while isinstance(cur_try, HirTry):
            self.assertEqual(1, len(cur_try.except_clauses))
            exc_type, as_name, exc_body = cur_try.except_clauses[0]
            self.assertEqual("ValueError", exc_type)
            self.assertEqual("err", as_name)
            self.assertEqual(1, len(exc_body))
            self.assertEqual(1, len(cur_try.finally_body))
            try_depth += 1
            cur_try = cur_try.body[0]
        self.assertEqual(_DEEP_LEVELS, try_depth)

        # 3. 3,200 nested def declarations
        def_module, _ = _build_at_default_limit(
            _parse_with_headroom(_program_for_shape("nested_def", _DEEP_LEVELS))
        )
        def_main = def_module.declarations[0]
        assert isinstance(def_main, HirFunction)
        cur_def = def_main.body[0]
        def_depth = 0
        while isinstance(cur_def, HirFunction):
            self.assertEqual(f"f_{def_depth}", cur_def.name)
            assert cur_def.name_span is not None
            self.assertEqual(def_depth + 2, cur_def.name_span.start.line)
            def_depth += 1
            cur_def = cur_def.body[0]
        self.assertEqual(_DEEP_LEVELS, def_depth)


if __name__ == "__main__":
    _ = unittest.main()
