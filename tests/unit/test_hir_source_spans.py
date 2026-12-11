"""Verify SourceSpan and encoded column offset conversion across the CST -> HIR -> monomorphization pipeline."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

from cyc.grammar.lexer import parse
from cyc.hir.builder import HirBuilder
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import (
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirFunction,
    HirLiteral,
    HirModule,
    HirReturn,
    HirVarDecl,
)
from cyc.hir.semantic_analysis.monomorphize import Monomorphizer
from cyc.hir.source_location import (
    SourcePosition,
    SourceSpan,
    unicode_column_to_utf8_byte_column_1based,
    unicode_column_to_utf16_offset,
    utf16_offset_to_unicode_column,
)


def _build_module(source: str) -> HirModule:
    tree = parse(source)
    module = HirBuilder("span_test").visit(tree)
    assert isinstance(module, HirModule)
    return module


def test_declarations_and_chained_expressions_carry_exact_spans() -> None:
    source = dedent(
        """\
        class Point:
            def __init__(self, x: int64):
                self.x = x
            def add(self, dy: int64) -> int64:
                return self.x + dy

        def main() -> int64:
            p: Point = Point(10)
            return p.add(5)
        """
    )
    module = _build_module(source)
    cls_node = next(d for d in module.declarations if isinstance(d, HirClass))
    assert cls_node.span is not None
    assert cls_node.span.start == SourcePosition(1, 0)
    assert cls_node.name_span == SourceSpan(SourcePosition(1, 6), SourcePosition(1, 11))

    main_fn = next(
        d for d in module.declarations if isinstance(d, HirFunction) and d.name == "main"
    )
    assert main_fn.name_span == SourceSpan(SourcePosition(7, 4), SourcePosition(7, 8))

    var_decl = main_fn.body[0]
    assert isinstance(var_decl, HirVarDecl)
    assert var_decl.span is not None
    assert var_decl.span.start == SourcePosition(8, 4)
    assert var_decl.name_span == SourceSpan(SourcePosition(8, 4), SourcePosition(8, 5))
    assert var_decl.type_annotation is not None
    assert var_decl.type_annotation.span == SourceSpan(
        SourcePosition(8, 7), SourcePosition(8, 12)
    )

    ret_stmt = main_fn.body[1]
    assert isinstance(ret_stmt, HirReturn)
    assert isinstance(ret_stmt.value, HirCall)
    call_expr = ret_stmt.value
    assert call_expr.span == SourceSpan(SourcePosition(9, 11), SourcePosition(9, 19))
    assert isinstance(call_expr.callee, HirAttr)
    assert call_expr.callee.span == SourceSpan(SourcePosition(9, 11), SourcePosition(9, 16))
    assert call_expr.callee.name_span == SourceSpan(
        SourcePosition(9, 13), SourcePosition(9, 16)
    )


def test_source_span_does_not_affect_hir_equality() -> None:
    first = _build_module("def main() -> int64:\n    return 42\n")
    second = _build_module("\n\ndef main() -> int64:\n    return 42\n")
    fn1 = first.declarations[0]
    fn2 = second.declarations[0]
    assert fn1.span != fn2.span
    assert fn1 == fn2


def test_monomorphization_preserves_template_span_and_records_instantiation_site(
    tmp_path: Path,
) -> None:
    source_file = tmp_path / "generic_span.cy"
    _ = source_file.write_text(
        dedent(
            """\
            def ident[T](val: T) -> T:
                return val

            def main() -> int64:
                return ident(7)
            """
        ),
        encoding="utf-8",
    )
    hir_module = load_semantic_hir(str(source_file))
    hir_module = Monomorphizer().process(hir_module)
    specialized = next(
        d
        for d in hir_module.declarations
        if isinstance(d, HirFunction) and d.name.startswith("ident_")
    )
    assert specialized.name_span == SourceSpan(SourcePosition(1, 4), SourcePosition(1, 9))
    assert specialized.provenance.instantiation_span == SourceSpan(
        SourcePosition(5, 11), SourcePosition(5, 19)
    )


def test_unicode_utf16_and_utf8_column_conversions() -> None:
    line = 'msg = "你好🚀" + x'
    col_x = line.index("x")
    utf16_col = unicode_column_to_utf16_offset(line, col_x)
    # 🚀 takes 2 UTF-16 code units, so the UTF-16 offset exceeds the code point index by 1.
    assert utf16_col == col_x + 1
    assert utf16_offset_to_unicode_column(line, utf16_col) == col_x

    utf8_col_1based = unicode_column_to_utf8_byte_column_1based(line, col_x)
    assert utf8_col_1based == len(line[:col_x].encode("utf-8")) + 1
    lit_module = _build_module("def main() -> int64:\n    s = '中文'\n    return 1 + 2\n")
    fn = next(d for d in lit_module.declarations if isinstance(d, HirFunction))
    ret = fn.body[1]
    assert isinstance(ret, HirReturn) and isinstance(ret.value, HirBinOp)
    assert isinstance(ret.value.left, HirLiteral)
    assert ret.value.left.span == SourceSpan(SourcePosition(3, 11), SourcePosition(3, 12))
