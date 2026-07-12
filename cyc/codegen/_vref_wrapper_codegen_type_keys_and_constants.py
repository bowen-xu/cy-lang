"""Vref wrapper codegen 的 type_keys_and_constants 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.vref_wrappers import (
    HirCrefType,
    HirLiteral,
    HirRefType,
    HirVrefType,
)


class _VrefWrapperCodegenTypeKeysAndConstants:
    """封装 vref wrapper 的 type_keys_and_constants 能力。"""

    def _normalize_type_for_key(self, typ):
        if isinstance(typ, HirRefType):
            return HirRefType(self._normalize_type_for_key(typ.inner))
        if isinstance(typ, HirCrefType):
            return HirCrefType(self._normalize_type_for_key(typ.inner))
        if isinstance(typ, HirVrefType):
            return HirVrefType(self._normalize_type_for_key(typ.inner))
        return typ

    def _static_class_type_id(self, class_name: str) -> int:
        result = 1469598103934665603
        for ch in class_name:
            result ^= ord(ch)
            result *= 1099511628211
            result &= 0x7fffffffffffffff
        return result

    def _constant_from_hir_expr(self, expr, target_type):
        if isinstance(expr, HirLiteral) or (
            expr.__class__.__name__ == "HirLiteral"
            and hasattr(expr, "kind")
            and hasattr(expr, "value")
        ):
            value = expr.value
            if expr.kind == "none":
                value = 0
            if self._is_float_type(target_type):
                return self._const(target_type, float(value))
            if self._is_int_type(target_type):
                if expr.kind == "bool":
                    return self._const(target_type, 1 if value else 0)
                return self._const(target_type, int(value))
            if hasattr(target_type, "pointee"):
                return self._const(target_type, None if value == 0 else value)
        raise TypeError(f"Unsupported default argument for vref wrapper: {expr!r}")
