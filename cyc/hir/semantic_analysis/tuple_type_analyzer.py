"""HIR tuple 类型推断的独立职责闭包。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.hir.nodes import (
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.type_identity import semantic_types_equal

__all__: list[str] = ["TupleTypeInferenceAnalyzer", "TupleTypeInferenceHost"]


class TupleTypeInferenceHost(Protocol):
    """声明 tuple analyzer 所需的最小语义能力。"""

    @property
    def type_error_cls(self) -> type[Exception]:
        """返回类型错误异常类。"""
        ...

    def resolve_tuple_element_type(self, typ: HirType) -> HirType | None:
        """解析 tuple 元素类型。"""
        ...

    def check_tuple_element_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查 tuple 元素的可赋值性。"""
        ...


@dataclass(slots=True)
class TupleTypeInferenceAnalyzer:
    """拥有 tuple 同质性、迭代值类型和 variant fallback 推断。"""

    host: TupleTypeInferenceHost

    def homogeneous_lvalue_type(self, typ: HirTupleType) -> HirType | None:
        """返回 tuple lvalue 的同质元素类型；异质或空 tuple 返回 ``None``。"""

        if not typ.elements:
            return None
        element_type = self.host.resolve_tuple_element_type(typ.elements[0])
        for other_type in typ.elements[1:]:
            if not semantic_types_equal(
                element_type, self.host.resolve_tuple_element_type(other_type)
            ):
                return None
        return element_type

    def homogeneous_value_type(self, typ: HirTupleType) -> HirType:
        """验证 tuple 元素可赋值到首元素类型，并返回该类型。"""

        if not typ.elements:
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        element_type = typ.elements[0]
        for other_type in typ.elements[1:]:
            self.host.check_tuple_element_assignable(element_type, other_type)
        return element_type

    def iter_value_type(self, typ: HirTupleType) -> HirType:
        """推断 tuple iterator 的值类型，异质 tuple 回落为 variant。"""

        if not typ.elements:
            return HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        try:
            return self.homogeneous_value_type(typ)
        except self.host.type_error_cls:
            return HirVariantType(members=list(typ.elements))
