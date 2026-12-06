"""引用调用的 HIR 解析信息优先级。"""

from __future__ import annotations

from cyc.hir import nodes as hir
from typeflow.adapters import CyHIRAdapter
from typeflow.model import Call, Deref, Invoke, TypeLiteral


def test_resolved_callee_type_overrides_declaration_annotation() -> None:
    """已解析 callable 不能被旧的引用注解改成解引用。"""
    number = hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
    declaration = hir.HirVarDecl("value", type_annotation=hir.HirRefType(number))
    callee = hir.HirNameRef("value", resolved_def=declaration)
    callee.resolved_type = hir.HirFuncType([], number)
    result = CyHIRAdapter().adapt_expr(hir.HirCall(callee, []))
    assert isinstance(result, Call)


def test_unknown_unannotated_name_stays_a_named_call() -> None:
    """没有类型证据时保留已有调用处理，不能从变量名猜测引用。"""
    declaration = hir.HirVarDecl("value")
    callee = hir.HirNameRef("value", resolved_def=declaration)
    result = CyHIRAdapter().adapt_expr(hir.HirCall(callee, []))
    assert isinstance(result, Call)


def test_resolved_vref_type_keeps_existing_dereference() -> None:
    """有明确类型的 vref 继续使用原有引用读取路径。"""
    callee = hir.HirNameRef("value")
    callee.resolved_type = hir.HirVrefType(hir.HirUnresolvedType("Readable"))
    result = CyHIRAdapter().adapt_expr(hir.HirCall(callee, []))
    assert isinstance(result, Deref)


def test_generic_type_object_overrides_conflicting_reference_metadata() -> None:
    """具体泛型类型对象不受重绑定遗留的同名引用声明影响。"""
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
