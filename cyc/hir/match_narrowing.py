"""Provide conservative narrowing keys for match/case subjects."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefType,
    HirExpression,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIsinstance,
    HirLiteral,
    HirNameRef,
    HirRefExpr,
    HirRefType,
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

__all__: list[str] = ["match_expr_key", "match_narrowing_key"]


def match_narrowing_key(expr: HirExpression) -> str | None:
    """Return a stable key for a subject expression that can be safely narrowed."""
    return _stable_expr_key(expr)


def match_expr_key(expr: HirExpression) -> str | None:
    """Return a structural key for repeated match subject expressions.

    Unlike ``match_narrowing_key``, this accepts non-lvalues such as calls and
    arithmetic expressions. The key is used only within a case body to map
    exact repeats of the evaluated subject back to the subject slot.
    """
    return _expr_key(expr)


def _stable_expr_key(expr: HirExpression) -> str | None:
    if isinstance(expr, HirGenericClassTypeObjectExpr):
        fallback = expr.subscript_fallback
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
    callee_type = expr.callee.resolved_type
    if not isinstance(callee_type, (HirRefType, HirCrefType)):
        return None
    callee_key = _stable_expr_key(expr.callee)
    if callee_key is None:
        return None
    return f"deref:{callee_key}()"


def _expr_key(expr: HirExpression) -> str | None:
    if isinstance(expr, HirGenericClassConsExpr):
        fallback = expr.call_metadata.fallback
        if fallback is not None:
            return _expr_key(fallback)
    if isinstance(expr, HirGenericClassTypeObjectExpr):
        fallback = expr.subscript_fallback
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
        if callee is None:
            return None
        args: list[str] = []
        for arg in expr.args:
            arg_key = _expr_key(arg)
            if arg_key is None:
                return None
            args.append(arg_key)
        kwargs: dict[str, str] = {}
        for name, value in expr.kwargs.items():
            value_key = _expr_key(value)
            if value_key is None:
                return None
            kwargs[name] = value_key
        kw_key = ",".join(f"{name}={kwargs[name]}" for name in sorted(kwargs))
        return f"call:{callee}({','.join(args)};{kw_key})"
    if isinstance(expr, HirTernary):
        cond = _expr_key(expr.cond)
        true_val = _expr_key(expr.true_val)
        false_val = _expr_key(expr.false_val)
        if cond is not None and true_val is not None and false_val is not None:
            return f"tern:{cond}?{true_val}:{false_val}"
    if isinstance(expr, HirTupleLiteral):
        tuple_keys: list[str] = []
        for element in expr.elements:
            element_key = _expr_key(element)
            if element_key is None:
                return None
            tuple_keys.append(element_key)
        return f"tuple:({','.join(tuple_keys)})"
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
        array_keys: list[str] = []
        for element in expr.elements:
            element_key = _expr_key(element)
            if element_key is None:
                return None
            array_keys.append(element_key)
        if isinstance(expr.size, (int, str)):
            size: int | str | None = expr.size
        elif isinstance(expr.size, HirExpression):
            size = _expr_key(expr.size)
        else:
            return None
        if size is None:
            return None
        return (
            f"array:{_type_identity_text(expr.element_type)}"
            f"[{size}]({','.join(array_keys)})"
        )
    return None


def _type_identity_text(typ: HirType) -> str:
    return semantic_type_key(typ).stable_text()


def _literal_key(expr: HirLiteral) -> str | None:
    if expr.kind in {"int", "float", "str", "bool", "none"}:
        return f"lit:{expr.kind}:{expr.value!r}"
    return None
