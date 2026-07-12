"""将具有构造语义的 HIR 表达式降低为 MIR。"""

from __future__ import annotations

from collections.abc import Iterable

from dataclasses import dataclass

from cyc.hir.class_layout import class_base_field_offset

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirNewExpr,
    HirPrimitiveType,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
    HirVrefType,
    PrimitiveKind,
)

from cyc.mir.callable_storage_abi import CallableStorageAbi, project_callable_storage_fields_for_abi

from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["ConstructorExpressionLoweringMixin"]

def _shared_non_none_attribute(
    values: Iterable[object],
    attribute: str,
) -> object | None:
    """返回所有 value 共有的非空属性值，否则返回 ``None``。"""

    iterator = iter(values)
    first_value = next(iterator, None)
    if first_value is None:
        return None
    candidate = getattr(first_value, attribute, None)
    if candidate is None:
        return None
    if all(getattr(value, attribute, None) == candidate for value in iterator):
        return candidate
    return None

@dataclass(slots=True)
class _DictLiteralMetadata:
    """维护 dict value 的 clean callable 候选与最终 legacy 字段。"""

    allows_direct_callable: bool
    value_list_element_callable_abi: str | None
    value_tuple_element_callable_abis: object | None
    value_tuple_element_list_element_callable_abis: object | None
    value_tuple_element_tuple_element_callable_abis: object | None
    value_tuple_element_dict_value_callable_abis: object | None
    value_callable_abi: str | None = None

    def allows_clean_lowering(self, value_storage_abi: CallableStorageAbi | None) -> bool:
        """判断 value expression 是否可在 clean callable context 中降低。"""

        return (
            value_storage_abi is not None
            and value_storage_abi.has_clean_callable()
        ) or self.allows_direct_callable or any(
            candidate is not None
            for candidate in (
                self.value_tuple_element_callable_abis,
                self.value_tuple_element_list_element_callable_abis,
                self.value_tuple_element_tuple_element_callable_abis,
                self.value_tuple_element_dict_value_callable_abis,
                self.value_list_element_callable_abi,
            )
        )

    def as_legacy_fields(self) -> dict[str, object | None]:
        """返回 MIR/codegen 仍消费的稳定 metadata 字段名。"""

        return {
            "value_callable_abi": self.value_callable_abi,
            "value_list_elem_callable_abi": self.value_list_element_callable_abi,
            "value_tuple_elem_callable_abis": self.value_tuple_element_callable_abis,
            "value_tuple_elem_list_elem_callable_abis": (
                self.value_tuple_element_list_element_callable_abis
            ),
            "value_tuple_elem_tuple_elem_callable_abis": (
                self.value_tuple_element_tuple_element_callable_abis
            ),
            "value_tuple_elem_dict_value_callable_abis": (
                self.value_tuple_element_dict_value_callable_abis
            ),
        }

@dataclass(slots=True)
class _ListLiteralMetadata:
    """维护 list element 的递归 clean callable 候选与最终字段。"""

    allows_direct_callable: bool
    element_list_element_callable_abi: str | None
    element_tuple_element_callable_abis: object | None
    element_tuple_element_list_element_callable_abis: object | None
    element_tuple_element_tuple_element_callable_abis: object | None
    element_tuple_element_dict_value_callable_abis: object | None
    element_dict_value_callable_abi: str | None
    element_dict_value_list_element_callable_abi: str | None
    element_dict_value_tuple_element_callable_abis: object | None
    element_dict_value_tuple_element_list_element_callable_abis: object | None
    element_dict_value_tuple_element_tuple_element_callable_abis: object | None
    element_dict_value_tuple_element_dict_value_callable_abis: object | None
    element_callable_abi: str | None = None

    def allows_clean_lowering(
        self,
        element_storage_abi: CallableStorageAbi | None,
    ) -> bool:
        """判断 element expression 是否可在 clean callable context 中降低。"""

        return (
            element_storage_abi is not None
            and element_storage_abi.has_clean_callable()
        ) or self.allows_direct_callable or any(
            candidate is not None
            for candidate in (
                self.element_list_element_callable_abi,
                self.element_tuple_element_callable_abis,
                self.element_tuple_element_list_element_callable_abis,
                self.element_tuple_element_tuple_element_callable_abis,
                self.element_tuple_element_dict_value_callable_abis,
                self.element_dict_value_callable_abi,
                self.element_dict_value_list_element_callable_abi,
                self.element_dict_value_tuple_element_callable_abis,
                self.element_dict_value_tuple_element_list_element_callable_abis,
                self.element_dict_value_tuple_element_tuple_element_callable_abis,
                self.element_dict_value_tuple_element_dict_value_callable_abis,
            )
        )

    def as_legacy_fields(self) -> dict[str, object | None]:
        """返回 MIR/codegen 仍消费的稳定 metadata 字段名。"""

        return {
            "elem_callable_abi": self.element_callable_abi,
            "elem_list_elem_callable_abi": self.element_list_element_callable_abi,
            "elem_tuple_elem_callable_abis": self.element_tuple_element_callable_abis,
            "elem_tuple_elem_list_elem_callable_abis": (
                self.element_tuple_element_list_element_callable_abis
            ),
            "elem_tuple_elem_tuple_elem_callable_abis": (
                self.element_tuple_element_tuple_element_callable_abis
            ),
            "elem_tuple_elem_dict_value_callable_abis": (
                self.element_tuple_element_dict_value_callable_abis
            ),
            "elem_dict_value_callable_abi": self.element_dict_value_callable_abi,
            "elem_dict_value_list_elem_callable_abi": (
                self.element_dict_value_list_element_callable_abi
            ),
            "elem_dict_value_tuple_elem_callable_abis": (
                self.element_dict_value_tuple_element_callable_abis
            ),
            "elem_dict_value_tuple_elem_list_elem_callable_abis": (
                self.element_dict_value_tuple_element_list_element_callable_abis
            ),
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis": (
                self.element_dict_value_tuple_element_tuple_element_callable_abis
            ),
            "elem_dict_value_tuple_elem_dict_value_callable_abis": (
                self.element_dict_value_tuple_element_dict_value_callable_abis
            ),
        }

from ._constructor_expression_lowering_list_dict_01 import _ConstructorExpressionLoweringListDict01
from ._constructor_expression_lowering_list_dict_02 import _ConstructorExpressionLoweringListDict02
from ._constructor_expression_lowering_list_dict_03 import _ConstructorExpressionLoweringListDict03
from ._constructor_expression_lowering_tuple_set_array_01 import _ConstructorExpressionLoweringTupleSetArray01
from ._constructor_expression_lowering_tuple_set_array_02 import _ConstructorExpressionLoweringTupleSetArray02
from ._constructor_expression_lowering_variant_reference_vref_01 import _ConstructorExpressionLoweringVariantReferenceVref01
from ._constructor_expression_lowering_callable_metadata_01 import _ConstructorExpressionLoweringCallableMetadata01
from ._constructor_expression_lowering_callable_metadata_02 import _ConstructorExpressionLoweringCallableMetadata02
from ._constructor_expression_lowering_reference_address_01 import _ConstructorExpressionLoweringReferenceAddress01

__all__: list[str] = ["ConstructorExpressionLoweringMixin"]


class ConstructorExpressionLoweringMixin(
    _ConstructorExpressionLoweringListDict01,
    _ConstructorExpressionLoweringListDict02,
    _ConstructorExpressionLoweringListDict03,
    _ConstructorExpressionLoweringTupleSetArray01,
    _ConstructorExpressionLoweringTupleSetArray02,
    _ConstructorExpressionLoweringVariantReferenceVref01,
    _ConstructorExpressionLoweringCallableMetadata01,
    _ConstructorExpressionLoweringCallableMetadata02,
    _ConstructorExpressionLoweringReferenceAddress01,
):
    """组合容器、variant、引用、VRef 与 callable metadata 构造职责。"""
