"""规范化 vref slot 类型 key，并生成 wrapper 默认参数常量。"""

from __future__ import annotations

from typing import override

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


class VrefWrapperCodegenTypeKeysAndConstantsMixin(VrefWrapperCodegenHost):
    """实现 vref type-key 规范化与默认参数常量生成。"""

    @override
    def _normalize_type_for_key(self, hir_type: HirType) -> HirType:
        """递归规范化引用包装内的语义类型。"""

        if isinstance(hir_type, HirRefType):
            return HirRefType(self._normalize_type_for_key(hir_type.inner))
        if isinstance(hir_type, HirCrefType):
            return HirCrefType(self._normalize_type_for_key(hir_type.inner))
        if isinstance(hir_type, HirVrefType):
            return HirVrefType(self._normalize_type_for_key(hir_type.inner))
        return hir_type

    @override
    def _static_class_type_id(self, class_name: str) -> int:
        """生成保持既有 witness ABI 的稳定 class type id。"""

        result = 1469598103934665603
        for character in class_name:
            result ^= ord(character)
            result *= 1099511628211
            result &= 0x7FFFFFFFFFFFFFFF
        return result

    @override
    def _constant_from_hir_expr(
        self,
        expression: HirExpression,
        target_type: object,
    ) -> VrefIRValueLike:
        """将 wrapper 缺省实参中的 HIR literal 转为 LLVM 常量。"""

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
