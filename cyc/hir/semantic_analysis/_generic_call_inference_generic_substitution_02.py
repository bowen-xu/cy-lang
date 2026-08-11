"""Generic call inference 的 generic_substitution 职责分片 2。"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING

from cyc.hir._nodes_types import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantType,
    HirVrefType,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.generic_call_contract import GenericCallInferenceContext

__all__: list[str] = ["GenericTypeSubstitutionMixin"]


class GenericTypeSubstitutionMixin:
    """封装 generic_substitution 阶段的特化与替换规则。"""

    def _substitute_type_args(
        self: GenericCallInferenceContext,
        typ: HirType,
        type_args: dict[str, HirType],
    ) -> HirType:
        typ = copy.deepcopy(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in type_args:
            return copy.deepcopy(type_args[typ.name])
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [
                self._substitute_type_args(type_arg, type_args) for type_arg in typ.type_args
            ]
            return typ
        if isinstance(
            typ,
            (
                HirRefType,
                HirCrefType,
                HirUrefType,
                HirVrefType,
                HirConstType,
                HirListType,
                HirIListType,
                HirSetType,
            ),
        ):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._substitute_type_args(typ.key, type_args)
            typ.value = self._substitute_type_args(typ.value, type_args)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [
                self._substitute_type_args(element, type_args) for element in typ.elements
            ]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, HirTypeObjectType):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [self._substitute_type_args(member, type_args) for member in typ.members]
            return typ
        return typ
