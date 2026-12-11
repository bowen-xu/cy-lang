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
    """Declare read-only type query capabilities required by static condition analysis."""

    def _canonical_type(self, typ: HirType | None) -> HirType | None:
        """Return the normalized representation of the type."""

        ...

    def _match_narrowed_expr_var(self, expr: HirExpression) -> MirVar | None:
        """Return the registered match narrowing storage."""

        ...

    def _is_runtime_protocol_type(self, typ: HirType | None) -> bool:
        """Return whether the type is a runtime protocol."""

        ...

    def _type_satisfies_runtime_protocol(
        self, actual: HirType | None, protocol_type: HirType
    ) -> bool:
        """Return whether the actual type satisfies the runtime protocol."""

        ...

    def _is_subclass_name(self, cls_name: str, base_name: str) -> bool:
        """Return whether the class name is a subclass of the target class."""

        ...

    def _type_satisfies_runtime_class_interface(
        self, actual: HirType | None, interface_type: HirType
    ) -> bool | None:
        """Return whether the actual type satisfies the runtime class interface."""

        ...

    def _is_runtime_class_interface_type(self, typ: HirType | None) -> bool:
        """Return whether the type is a runtime class interface."""

        ...

    @property
    def _classes(self) -> dict[str, object]:
        """Return the class index used for name existence checks."""

        ...


def _runtime_class_interface_match(
    host: ControlFlowStaticConditionHost,
    subject_type: HirType,
    target_type: HirType,
) -> bool | None:
    """Query the runtime class interface via the host contract."""

    # Cross-responsibility host contract.
    _ = host._type_satisfies_runtime_class_interface  # pyright: ignore[reportPrivateUsage]
    return _(subject_type, target_type)


def static_condition_bool(
    host: ControlFlowStaticConditionHost, expr: HirExpression
) -> bool | None:
    """Analyze the static truth value of a condition expression; return ``None`` if unprovable."""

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
    """Analyze the static truthiness of an ``isinstance`` condition."""

    if not isinstance(expr, HirIsinstance):
        return None
    # Cross-responsibility host contract.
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
    """Determine the static relationship between two resolved types under runtime ``isinstance``."""

    # Cross-responsibility host contract.
    canonical_subject_type = host._canonical_type(  # pyright: ignore[reportPrivateUsage]
        subject_type
    )
    if canonical_subject_type is None:
        return None
    if isinstance(canonical_subject_type, (HirRefType, HirCrefType)):
        # Cross-responsibility host contract.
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

    # Cross-responsibility host contract.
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
        # Cross-responsibility host contract.
        and host._is_runtime_protocol_type(  # pyright: ignore[reportPrivateUsage]
            target_type
        )
        # Cross-responsibility host contract.
        and subject_type.name in host._classes  # pyright: ignore[reportPrivateUsage]
    ):
        # Cross-responsibility host contract.
        return host._type_satisfies_runtime_protocol(  # pyright: ignore[reportPrivateUsage]
            subject_type, target_type
        )
    if (
        isinstance(subject_type, HirUnresolvedType)
        and isinstance(target_type, HirUnresolvedType)
        # Cross-responsibility host contract.
        and subject_type.name in host._classes  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        and target_type.name in host._classes  # pyright: ignore[reportPrivateUsage]
    ):
        # Cross-responsibility host contract.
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
        # Cross-responsibility host contract.
        and host._is_runtime_class_interface_type(  # pyright: ignore[reportPrivateUsage]
            target_type
        )
        # Cross-responsibility host contract.
        and subject_type.name in host._classes  # pyright: ignore[reportPrivateUsage]
    ):
        return _runtime_class_interface_match(host, subject_type, target_type)
    return None


def _is_dynamic_subject_type(typ: HirType) -> bool:
    """Determine whether the ``isinstance`` subject still requires a runtime check."""

    return isinstance(typ, HirVrefType) or is_variant_family_type(typ)


def is_negative_constant(expr: HirExpression) -> bool:
    """Return whether the expression is a compile-time negative constant."""

    if isinstance(expr, HirLiteral):
        return isinstance(expr.value, (int, float)) and expr.value < 0
    if isinstance(expr, HirUnaryOp) and expr.op == "-":
        return is_positive_constant(expr.operand)
    return False


def is_zero_constant(expr: HirExpression) -> bool:
    """Return whether the expression is a compile-time zero constant."""

    if isinstance(expr, HirLiteral):
        return expr.value == 0
    if isinstance(expr, HirUnaryOp) and expr.op in ("+", "-"):
        return is_zero_constant(expr.operand)
    return False


def is_positive_constant(expr: HirExpression) -> bool:
    """Return whether the expression is a compile-time positive constant."""

    if isinstance(expr, HirLiteral):
        return isinstance(expr.value, (int, float)) and expr.value > 0
    if isinstance(expr, HirUnaryOp) and expr.op == "+":
        return is_positive_constant(expr.operand)
    return False


def predeclared_variant_union_decls(stmt: HirStatement) -> list[HirVarDecl]:
    """Return deduplicated variant-union forward declarations in declaration order."""

    declarations: list[HirVarDecl] = []
    seen: set[int] = set()
    for declaration in stmt.predeclared_variant_union_decls:
        marker = id(declaration)
        if marker in seen:
            continue
        seen.add(marker)
        declarations.append(declaration)
    return declarations
