"""Verify in-memory source overrides, DiagnosticSink multi-error collection and recovery, and MIR debug/synthetic location markers."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

from cyc.hir.diagnostics import DiagnosticSink
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import (
    HirFunction,
    HirPrimitiveType,
    HirReturn,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.mir.lower import MirLowerer


def test_in_memory_source_override_analyzes_unsaved_buffer(tmp_path: Path) -> None:
    target = tmp_path / "unsaved_demo.cy"
    # Disk file stores old code while in-memory override supplies new code.
    _ = target.write_text("def main() -> int64:\n    return 1\n", encoding="utf-8")
    unsaved_text = dedent(
        """\
        def helper(x: int64) -> int64:
            return x + 10

        def main() -> int64:
            val = helper(32)
            return val
        """
    )
    hir_module = load_semantic_hir(
        str(target),
        source_overrides={str(target): unsaved_text},
    )
    main_fn = next(
        d for d in hir_module.declarations if isinstance(d, HirFunction) and d.name == "main"
    )
    val_decl = main_fn.body[0]
    assert isinstance(val_decl, HirVarDecl)
    assert isinstance(val_decl.resolved_type, HirPrimitiveType)
    assert val_decl.resolved_type.kind == PrimitiveKind.INT64


def test_diagnostic_sink_collects_multiple_errors_and_preserves_valid_types(
    tmp_path: Path,
) -> None:
    target = tmp_path / "multi_err.cy"
    unsaved_text = dedent(
        """\
        def broken_one() -> int64:
            bad: int64 = "not_an_int"
            good = 40 + 2
            return bad + good

        def healthy_two(n: int64) -> str:
            wrong_sum = n + "oops"
            label = "cy"
            return label
        """
    )
    sink = DiagnosticSink()
    hir_module = load_semantic_hir(
        str(target),
        source_overrides={str(target): unsaved_text},
        diagnostic_sink=sink,
    )
    assert sink.has_errors
    assert len(sink.diagnostics) >= 2
    error_lines = [d.span.start.line for d in sink.diagnostics if d.span is not None]
    assert 2 in error_lines
    assert 7 in error_lines

    broken_fn = next(
        d
        for d in hir_module.declarations
        if isinstance(d, HirFunction) and d.name == "broken_one"
    )
    good_decl = broken_fn.body[1]
    assert isinstance(good_decl, HirVarDecl)
    assert isinstance(good_decl.resolved_type, HirPrimitiveType)
    assert good_decl.resolved_type.kind == PrimitiveKind.INT64

    healthy_fn = next(
        d
        for d in hir_module.declarations
        if isinstance(d, HirFunction) and d.name == "healthy_two"
    )
    ret_stmt = healthy_fn.body[2]
    assert isinstance(ret_stmt, HirReturn)
    assert ret_stmt.value is not None
    assert isinstance(ret_stmt.value.resolved_type, HirUnresolvedType)
    assert ret_stmt.value.resolved_type.name == "str"


def test_mir_stamps_user_source_lines_and_synthetic_raii_cleanup(
    tmp_path: Path,
) -> None:
    target = tmp_path / "raii_debug.cy"
    _ = target.write_text(
        dedent(
            """\
            class Box:
                def __init__(self, v: int64):
                    self.v = v
                def __del__(self):
                    pass

            def main() -> int64:
                b = Box(99)
                items: list[int64] = [1, 2, 3]
                return b.v + len(items)
            """
        ),
        encoding="utf-8",
    )
    hir_module = load_semantic_hir(str(target))
    mir_module = MirLowerer().lower_module(hir_module)
    main_mf = next(f for f in mir_module.functions if f.is_entrypoint)
    assert main_mf.debug_source_path == str(target.resolve())
    assert main_mf.debug_span is not None
    assert main_mf.debug_span.start.line == 7
    assert "b" in main_mf.debug_local_slots
    assert "items" in main_mf.debug_local_slots

    user_lines: set[int] = set()
    synthetic_items = 0
    for block in main_mf.blocks.values():
        for item in (*block.instructions, block.terminator):
            span = main_mf.debug_span_for(item)
            if span is not None:
                if span.is_synthetic:
                    synthetic_items += 1
                else:
                    user_lines.add(span.start.line)
    assert {8, 9, 10}.issubset(user_lines)
    assert synthetic_items >= 1
