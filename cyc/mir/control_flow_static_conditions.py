"""MIR control-flow static condition and ``isinstance`` analysis."""

from __future__ import annotations

from typing import Protocol

from cyc.hir.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.nodes import (
    HirBinOp,
    HirCrefType,
    HirExpression,
    HirIsinstance,
    HirLiteral,
    HirPrimitiveType,
    HirRefType,
    HirStatement,
    HirType,
    HirUnaryOp,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "ControlFlowStaticConditionHost",
    "is_negative_constant",
    "is_positive_constant",
    "is_zero_constant",
    "predeclared_variant_union_decls",
    "static_condition_bool",
    "static_isinstance_bool",
    "static_type_matches_isinstance",
]


class ControlFlowStaticConditionHost(Protocol):
    """声明静态条件分析需要的只读类型查询能力。"""

    def _canonical_type(self, typ: HirType | None) -> HirType | None:
        """返回类型规范化后的表示。"""

        ...

    def _match_narrowed_expr_var(self, expr: HirExpression) -> MirVar | None:
        """返回已登记的 match narrowing storage。"""

        ...

    def _is_runtime_protocol_type(self, typ: HirType | None) -> bool:
        """判断类型是否为运行时协议。"""

        ...

    def _type_satisfies_runtime_protocol(
        self, actual: HirType | None, protocol_type: HirType
    ) -> bool:
        """判断实际类型是否满足运行时协议。"""

        ...

    def _is_subclass_name(self, cls_name: str, base_name: str) -> bool:
        """判断类名是否为目标类的子类。"""

        ...

    def _type_satisfies_runtime_class_interface(
        self, actual: HirType | None, interface_type: HirType
    ) -> bool | None:
        """判断实际类型是否满足运行时 class interface。"""

        ...

    def _is_runtime_class_interface_type(self, typ: HirType | None) -> bool:
        """判断类型是否为运行时 class interface。"""

        ...

    @property
    def _classes(self) -> dict[str, object]:
        """返回可用于名称存在性检查的 class 索引。"""

        ...


def _runtime_class_interface_match(
    host: ControlFlowStaticConditionHost,
    subject_type: HirType,
    target_type: HirType,
) -> bool | None:
    """通过 host contract 查询运行时 class interface。"""

    # 跨职责 host contract。
    _ = host._type_satisfies_runtime_class_interface  # pyright: ignore[reportPrivateUsage]
    return _(subject_type, target_type)


def static_condition_bool(
    host: ControlFlowStaticConditionHost, expr: HirExpression
) -> bool | None:
    """分析条件表达式的静态真假；无法证明时返回 ``None``。"""

    isinstance_value = static_isinstance_bool(host, expr)
    if isinstance_value is not None:
        return isinstance_value
    if isinstance(expr, HirUnaryOp) and expr.op == "not":
        operand_value = static_condition_bool(host, expr.operand)
        return None if operand_value is None else not operand_value
    if isinstance(expr, HirBinOp) and expr.op in ("and", "or"):
        left = static_condition_bool(host, expr.left)
        if expr.op == "and":
            if left is False:
                return False
            if left is True:
                return static_condition_bool(host, expr.right)
            return None
        if left is True:
            return True
        if left is False:
            return static_condition_bool(host, expr.right)
        return None
    try:
        return bool(eval_const_expr(expr))
    except ConstEvalError:
        return None


def static_isinstance_bool(
    host: ControlFlowStaticConditionHost, expr: HirExpression
) -> bool | None:
    """分析 ``isinstance`` 条件的静态真假。"""

    if not isinstance(expr, HirIsinstance):
        return None
    # 跨职责 host contract。
    subject_type = host._canonical_type(  # pyright: ignore[reportPrivateUsage]
        expr.expr.resolved_type
    )
    if subject_type is None or _is_dynamic_subject_type(subject_type):
        return None
    return static_type_matches_isinstance(host, subject_type, expr.type)


def static_type_matches_isinstance(
    host: ControlFlowStaticConditionHost,
    subject_type: HirType,
    target_type: HirType,
) -> bool | None:
    """判断两个已解析类型在运行时 ``isinstance`` 下的静态关系。"""

    # 跨职责 host contract。
    canonical_subject_type = host._canonical_type(  # pyright: ignore[reportPrivateUsage]
        subject_type
    )
    if canonical_subject_type is None:
        return None
    if isinstance(canonical_subject_type, (HirRefType, HirCrefType)):
        # 跨职责 host contract。
        inner_type = host._canonical_type(  # pyright: ignore[reportPrivateUsage]
            canonical_subject_type.inner
        )
        if inner_type is None:
            return None
        canonical_subject_type = inner_type
    subject_type = canonical_subject_type
    if is_variant_family_type(target_type):
        saw_static = False
        for member in target_type.members:
            result = static_type_matches_isinstance(host, subject_type, member)
            if result is True:
                return True
            if result is not None:
                saw_static = True
        return False if saw_static else None

    # 跨职责 host contract。
    canonical_target_type = host._canonical_type(  # pyright: ignore[reportPrivateUsage]
        target_type
    )
    if canonical_target_type is None:
        return None
    target_type = canonical_target_type
    if isinstance(subject_type, HirPrimitiveType) and isinstance(
        target_type, HirPrimitiveType
    ):
        return subject_type.kind == target_type.kind
    if (
        isinstance(subject_type, HirUnresolvedType)
        # 跨职责 host contract。
        and host._is_runtime_protocol_type(  # pyright: ignore[reportPrivateUsage]
            target_type
        )
        # 跨职责 host contract。
        and subject_type.name in host._classes  # pyright: ignore[reportPrivateUsage]
    ):
        # 跨职责 host contract。
        return host._type_satisfies_runtime_protocol(  # pyright: ignore[reportPrivateUsage]
            subject_type, target_type
        )
    if (
        isinstance(subject_type, HirUnresolvedType)
        and isinstance(target_type, HirUnresolvedType)
        # 跨职责 host contract。
        and subject_type.name in host._classes  # pyright: ignore[reportPrivateUsage]
        # 跨职责 host contract。
        and target_type.name in host._classes  # pyright: ignore[reportPrivateUsage]
    ):
        # 跨职责 host contract。
        if host._is_subclass_name(  # pyright: ignore[reportPrivateUsage]
            subject_type.name, target_type.name
        ):
            return True
        interface_result = _runtime_class_interface_match(
            host, subject_type, target_type
        )
        if interface_result is not None:
            return interface_result
        return False
    if (
        isinstance(subject_type, HirUnresolvedType)
        # 跨职责 host contract。
        and host._is_runtime_class_interface_type(  # pyright: ignore[reportPrivateUsage]
            target_type
        )
        # 跨职责 host contract。
        and subject_type.name in host._classes  # pyright: ignore[reportPrivateUsage]
    ):
        return _runtime_class_interface_match(host, subject_type, target_type)
    return None


def _is_dynamic_subject_type(typ: HirType) -> bool:
    """判断 ``isinstance`` subject 是否仍需运行时判定。"""

    return isinstance(typ, HirVrefType) or is_variant_family_type(typ)


def is_negative_constant(expr: HirExpression) -> bool:
    """判断表达式是否为编译期负数常量。"""

    if isinstance(expr, HirLiteral):
        return isinstance(expr.value, (int, float)) and expr.value < 0
    if isinstance(expr, HirUnaryOp) and expr.op == "-":
        return is_positive_constant(expr.operand)
    return False


def is_zero_constant(expr: HirExpression) -> bool:
    """判断表达式是否为编译期零常量。"""

    if isinstance(expr, HirLiteral):
        return expr.value == 0
    if isinstance(expr, HirUnaryOp) and expr.op in ("+", "-"):
        return is_zero_constant(expr.operand)
    return False


def is_positive_constant(expr: HirExpression) -> bool:
    """判断表达式是否为编译期正数常量。"""

    if isinstance(expr, HirLiteral):
        return isinstance(expr.value, (int, float)) and expr.value > 0
    if isinstance(expr, HirUnaryOp) and expr.op == "+":
        return is_positive_constant(expr.operand)
    return False


def predeclared_variant_union_decls(stmt: HirStatement) -> list[HirVarDecl]:
    """按声明顺序返回去重后的 variant-union 预声明。"""

    declarations: list[HirVarDecl] = []
    seen: set[int] = set()
    for declaration in stmt.predeclared_variant_union_decls:
        marker = id(declaration)
        if marker in seen:
            continue
        seen.add(marker)
        declarations.append(declaration)
    return declarations
