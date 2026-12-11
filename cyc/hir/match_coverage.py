"""Determine the reachability and coverage of match case guards."""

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
    """Return the proven boolean value of the guard, or None if unknown.

    Args:
        case: The match case to inspect.

    Returns:
        True if unguarded or provably always true, False if provably always false, or None otherwise.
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
    """Return whether the case must match all previously unmatched normal control flow.

    Args:
        case: The match case to inspect.
        previous: Immediately preceding case, used to detect pure complementary guards.

    Returns:
        True if the remaining paths are guaranteed to match.
    """
    if case.kind != "wildcard":
        return False
    if match_case_guard_value(case) is True:
        return True
    if previous is None or previous.kind != "wildcard":
        return False
    return match_guards_are_complementary(previous, case)


def match_guards_are_complementary(first: HirMatchCase, second: HirMatchCase) -> bool:
    """Return whether two adjacent case guards read the same bool and are complementary.

    Callers must separately prove that both patterns cover the same values with no intervening cases.

    Args:
        first: The earlier case.
        second: The immediately following case.

    Returns:
        True if both pure reads must evaluate to opposite values.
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
