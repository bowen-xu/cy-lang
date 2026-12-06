"""判断 match case guard 的可达性和覆盖范围。"""

from __future__ import annotations

from cyc.hir.nodes import (
    HirBinOp,
    HirExpression,
    HirLiteral,
    HirMatchCase,
    HirNameRef,
    HirPrimitiveType,
    HirUnaryOp,
    HirVarDecl,
    PrimitiveKind,
)

__all__: list[str] = [
    "match_case_guard_value",
    "match_case_is_exhaustive_wildcard",
    "match_guards_are_complementary",
]


def match_case_guard_value(
    case: HirMatchCase,
) -> bool | None:
    """返回 guard 的已证明布尔值；未知时返回 None。

    Args:
        case: 待检查的 match case。

    Returns:
        无 guard 或可证明恒真时为 True，可证明恒假时为 False，否则为 None。
    """
    return True if case.guard is None else _normal_result_bool(case.guard)


def _normal_result_bool(expr: HirExpression) -> bool | None:
    if isinstance(expr, HirLiteral) and expr.kind == "bool":
        return expr.value if isinstance(expr.value, bool) else None
    if isinstance(expr, HirUnaryOp) and expr.op == "not":
        operand = _normal_result_bool(expr.operand)
        return None if operand is None else not operand
    if not isinstance(expr, HirBinOp) or expr.resolved_operator_function is not None:
        return None
    if expr.op not in ("and", "or"):
        return None
    left = _normal_result_bool(expr.left)
    right = _normal_result_bool(expr.right)
    if expr.op == "and":
        if left is False or right is False:
            return False
        return True if left is True and right is True else None
    if left is True or right is True:
        return True
    return False if left is False and right is False else None


def match_case_is_exhaustive_wildcard(
    case: HirMatchCase,
    previous: HirMatchCase | None = None,
) -> bool:
    """判断 case 是否必然匹配此前未匹配的正常控制流。

    Args:
        case: 待检查的 match case。
        previous: 紧邻此前的 case，用于判断无副作用的互补 guard。

    Returns:
        必然匹配剩余路径时返回 True。
    """
    if case.kind != "wildcard":
        return False
    if match_case_guard_value(case) is True:
        return True
    if previous is None or previous.kind != "wildcard":
        return False
    return match_guards_are_complementary(previous, case)


def match_guards_are_complementary(first: HirMatchCase, second: HirMatchCase) -> bool:
    """判断相邻两个 case 的 guard 是否读取同一 bool 且互补。

    调用方须另行证明两个 pattern 覆盖相同的值且中间无其他 case。

    Args:
        first: 较早执行的 case。
        second: 紧邻其后的 case。

    Returns:
        两次纯读取必然取相反值时返回 True。
    """
    if first.bind_name is not None or second.bind_name is not None:
        return False
    first_guard = _pure_boolean_guard(first.guard)
    second_guard = _pure_boolean_guard(second.guard)
    return (
        first_guard is not None
        and second_guard is not None
        and first_guard[0] is second_guard[0]
        and first_guard[1] != second_guard[1]
    )


def _pure_boolean_guard(expr: HirExpression | None) -> tuple[HirVarDecl, bool] | None:
    positive = True
    if isinstance(expr, HirUnaryOp) and expr.op == "not":
        positive = False
        expr = expr.operand
    if not isinstance(expr, HirNameRef) or not isinstance(
        expr.resolved_def, HirVarDecl
    ):
        return None
    declaration = expr.resolved_def
    typ = expr.resolved_type or declaration.resolved_type or declaration.type_annotation
    if not isinstance(typ, HirPrimitiveType) or typ.kind is not PrimitiveKind.BOOL:
        return None
    return declaration, positive
