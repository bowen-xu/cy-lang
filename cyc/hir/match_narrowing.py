"""Helpers for conservative match/case subject narrowing."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirExpression,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIsinstance,
    HirLiteral,
    HirNameRef,
    HirCrefType,
    HirRefType,
    HirRefExpr,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirType,
    HirTypeExpr,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
)
from cyc.hir.type_identity import semantic_type_key


def match_narrowing_key(expr: HirExpression) -> str | None:
    """Return a stable key for subject expressions we can safely narrow."""
    return _stable_expr_key(expr)


def match_expr_key(expr: HirExpression) -> str | None:
    """Return a structural key for a repeated match subject expression.

    Unlike ``match_narrowing_key``, this accepts non-lvalue expressions such as
    calls and arithmetic.  It is used only inside a case body to map an exact
    repetition of the already-evaluated match subject back to the subject slot.
    """
    return _expr_key(expr)


def _stable_expr_key(expr: HirExpression) -> str | None:
    if isinstance(expr, HirGenericClassTypeObjectExpr):
        fallback = getattr(expr, "_subscript_fallback", None)
        if fallback is not None:
            return _stable_expr_key(fallback)
    if isinstance(expr, HirNameRef):
        return f"name:{expr.name}"
    if isinstance(expr, HirCall):
        return _stable_ref_deref_call_key(expr)
    if isinstance(expr, HirAttr):
        obj_key = _stable_expr_key(expr.obj)
        if obj_key is not None:
            return f"attr:{obj_key}.{expr.name}"
    if isinstance(expr, HirSubscript):
        obj_key = _stable_expr_key(expr.obj)
        index_key = _stable_expr_key(expr.index)
        if obj_key is not None and index_key is not None:
            return f"sub:{obj_key}[{index_key}]"
    if isinstance(expr, HirLiteral):
        return _literal_key(expr)
    return None


def _stable_ref_deref_call_key(expr: HirCall) -> str | None:
    if expr.args or expr.kwargs:
        return None
    callee_type = getattr(expr.callee, "resolved_type", None)
    if not isinstance(callee_type, (HirRefType, HirCrefType)):
        return None
    callee_key = _stable_expr_key(expr.callee)
    if callee_key is None:
        return None
    return f"deref:{callee_key}()"


def _expr_key(expr: HirExpression) -> str | None:
    if isinstance(expr, HirGenericClassConsExpr):
        fallback = getattr(expr, "_call_fallback", None)
        if fallback is not None:
            return _expr_key(fallback)
    if isinstance(expr, HirGenericClassTypeObjectExpr):
        fallback = getattr(expr, "_subscript_fallback", None)
        if fallback is not None:
            return _expr_key(fallback)
    stable = _stable_expr_key(expr)
    if stable is not None:
        return stable
    if isinstance(expr, HirUnaryOp):
        operand = _expr_key(expr.operand)
        if operand is not None:
            return f"unary:{expr.op}({operand})"
    if isinstance(expr, HirBinOp):
        left = _expr_key(expr.left)
        right = _expr_key(expr.right)
        if left is not None and right is not None:
            return f"bin:{expr.op}({left},{right})"
    if isinstance(expr, HirCall):
        callee = _expr_key(expr.callee)
        args = [_expr_key(arg) for arg in expr.args]
        kwargs = {name: _expr_key(value) for name, value in expr.kwargs.items()}
        if callee is not None and all(arg is not None for arg in args) and all(value is not None for value in kwargs.values()):
            kw_key = ",".join(f"{name}={kwargs[name]}" for name in sorted(kwargs))
            return f"call:{callee}({','.join(args)};{kw_key})"
    if isinstance(expr, HirTernary):
        cond = _expr_key(expr.cond)
        true_val = _expr_key(expr.true_val)
        false_val = _expr_key(expr.false_val)
        if cond is not None and true_val is not None and false_val is not None:
            return f"tern:{cond}?{true_val}:{false_val}"
    if isinstance(expr, HirTupleLiteral):
        elements = [_expr_key(element) for element in expr.elements]
        if all(element is not None for element in elements):
            return f"tuple:({','.join(elements)})"
    if isinstance(expr, HirRefExpr):
        target = _expr_key(expr.target)
        if target is not None:
            return f"ref:{target}"
    if isinstance(expr, HirCrefExpr):
        target = _expr_key(expr.target)
        if target is not None:
            return f"cref:{target}"
    if isinstance(expr, HirVrefExpr):
        target = _expr_key(expr.target)
        if target is not None:
            return f"vref:{_type_identity_text(expr.target_type)}({target})"
    if isinstance(expr, HirUnsafeCastExpr):
        value = _expr_key(expr.value)
        if value is not None:
            return f"unsafe_cast:{_type_identity_text(expr.target_type)}({value})"
    if isinstance(expr, HirIsinstance):
        value = _expr_key(expr.expr)
        if value is not None:
            return f"isinstance:{value},{_type_identity_text(expr.type)}"
    if isinstance(expr, HirHasattr):
        obj = _expr_key(expr.obj)
        if obj is not None:
            return f"hasattr:{obj},{expr.name!r}"
    if isinstance(expr, HirTypeExpr):
        value = _expr_key(expr.expr)
        if value is not None:
            return f"type:{value}"
    if isinstance(expr, HirVariantConsExpr):
        value = _expr_key(expr.value)
        if value is not None:
            return f"variant:{_type_identity_text(expr.variant_type)}({value})"
    if isinstance(expr, HirArrayConsExpr):
        elements = [_expr_key(element) for element in expr.elements]
        size = expr.size if isinstance(expr.size, (int, str)) else _expr_key(expr.size)
        if all(element is not None for element in elements) and size is not None:
            return (
                f"array:{_type_identity_text(expr.element_type)}"
                f"[{size}]({','.join(elements)})"
            )
    return None


def _type_identity_text(typ: HirType) -> str:
    return semantic_type_key(typ).stable_text()


def _literal_key(expr: HirLiteral) -> str | None:
    if expr.kind in {"int", "float", "str", "bool", "none"}:
        return f"lit:{expr.kind}:{expr.value!r}"
    return None
