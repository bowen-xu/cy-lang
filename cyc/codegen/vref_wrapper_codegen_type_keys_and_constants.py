"""Normalize vref slot type keys and emit wrapper default-argument constants."""

from __future__ import annotations

from cyc.codegen.vref_wrapper_codegen_contracts import VrefIRValueLike
from cyc.codegen.vref_wrapper_codegen_host import VrefWrapperCodegenHost
from cyc.hir.nodes import (
    HirCrefType,
    HirExpression,
    HirLiteral,
    HirRefType,
    HirType,
    HirVrefType,
)

__all__: list[str] = ["VrefWrapperCodegenTypeKeysAndConstantsMixin"]


class VrefWrapperCodegenTypeKeysAndConstantsMixin:
    """Implement vref type-key normalization and default-argument constant generation."""

    def _normalize_type_for_key(
        self: VrefWrapperCodegenHost, hir_type: HirType
    ) -> HirType:
        """Recursively normalize semantic types inside reference wrappers."""

        if isinstance(hir_type, HirRefType):
            return HirRefType(self._normalize_type_for_key(hir_type.inner))
        if isinstance(hir_type, HirCrefType):
            return HirCrefType(self._normalize_type_for_key(hir_type.inner))
        if isinstance(hir_type, HirVrefType):
            return HirVrefType(self._normalize_type_for_key(hir_type.inner))
        return hir_type

    def _static_class_type_id(self: VrefWrapperCodegenHost, class_name: str) -> int:
        """Generate a stable class type id preserving the legacy witness ABI."""

        result = 1469598103934665603
        for character in class_name:
            result ^= ord(character)
            result *= 1099511628211
            result &= 0x7FFFFFFFFFFFFFFF
        return result

    def _constant_from_hir_expr(
        self: VrefWrapperCodegenHost,
        expression: HirExpression,
        target_type: object,
    ) -> VrefIRValueLike:
        """Convert an HIR literal in wrapper default arguments to an LLVM constant."""

        if not isinstance(expression, HirLiteral):
            raise TypeError(
                f"Unsupported default argument for vref wrapper: {expression!r}"
            )
        value = expression.value
        if expression.kind == "none":
            value = 0
        if value is None:
            raise TypeError(
                f"Unsupported default argument for vref wrapper: {expression!r}"
            )
        if self._is_float_type(target_type):
            return self._const(target_type, float(value))
        if self._is_int_type(target_type):
            if expression.kind == "bool":
                return self._const(target_type, 1 if value else 0)
            return self._const(target_type, int(value))
        if self._is_pointer_type(target_type):
            return self._const(target_type, None if value == 0 else value)
        raise TypeError(
            f"Unsupported default argument for vref wrapper: {expression!r}"
        )
