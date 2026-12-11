"""Precedence of HIR resolution info for reference calls."""

from __future__ import annotations

from cyc.hir import nodes as hir
from typeflow.adapters import CyHIRAdapter
from typeflow.model import Call, Deref, Invoke, TypeLiteral


def test_resolved_callee_type_overrides_declaration_annotation() -> None:
    """A resolved callable must not be turned into a dereference by stale reference annotations."""
    number = hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
    declaration = hir.HirVarDecl("value", type_annotation=hir.HirRefType(number))
    callee = hir.HirNameRef("value", resolved_def=declaration)
    callee.resolved_type = hir.HirFuncType([], number)
    result = CyHIRAdapter().adapt_expr(hir.HirCall(callee, []))
    assert isinstance(result, Call)


def test_unknown_unannotated_name_stays_a_named_call() -> None:
    """Preserve existing call handling when type evidence is absent instead of guessing references from variable names."""
    declaration = hir.HirVarDecl("value")
    callee = hir.HirNameRef("value", resolved_def=declaration)
    result = CyHIRAdapter().adapt_expr(hir.HirCall(callee, []))
    assert isinstance(result, Call)


def test_resolved_vref_type_keeps_existing_dereference() -> None:
    """Explicitly typed vref values continue using the original reference-read path."""
    callee = hir.HirNameRef("value")
    callee.resolved_type = hir.HirVrefType(hir.HirUnresolvedType("Readable"))
    result = CyHIRAdapter().adapt_expr(hir.HirCall(callee, []))
    assert isinstance(result, Deref)


def test_generic_type_object_overrides_conflicting_reference_metadata() -> None:
    """Concrete generic type objects are unaffected by stale same-named reference declarations left over from rebinding."""
    number = hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
    for resolved_type in (None, hir.HirRefType(number), hir.HirFuncType([], number)):
        declaration = hir.HirVarDecl("T", type_annotation=hir.HirRefType(number))
        callee = hir.HirNameRef(
            "T", generic_type_object_type=number, resolved_def=declaration
        )
        callee.resolved_type = resolved_type
        result = CyHIRAdapter().adapt_expr(hir.HirCall(callee, []))
        assert isinstance(result, Invoke)
        assert isinstance(result.callable_expr, TypeLiteral)
        assert result.callable_expr.type_name == "int64"
