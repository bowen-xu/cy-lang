"""Type generic substitution responsibility for generic call inference."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import override

from cyc.hir.declaration_nodes import HirGenericParam
from cyc.hir.generic_binding import resolved_generic_bindings
from cyc.hir.semantic_analysis.generic_call_host import GenericCallInferenceMixinBase
from cyc.hir.type_nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirPtrType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
)

__all__: list[str] = ["GenericTypeSubstitutionMixin"]


class GenericTypeSubstitutionMixin(GenericCallInferenceMixinBase):
    """Encapsulate specialization and substitution rules for the generic_substitution phase."""

    @override
    def _substitute_type_args(
        self,
        typ: HirType,
        type_args: Mapping[str, HirType],
    ) -> HirType:
        scoped_bindings = resolved_generic_bindings(type_args)
        if (
            isinstance(typ, HirUnresolvedType)
            and scoped_bindings is not None
            and typ.scope is not None
        ):
            target = typ.scope.lookup(typ.name)
            if target is not None and (
                not isinstance(target, HirGenericParam)
                or not scoped_bindings.contains_parameter(target)
            ):
                return copy.deepcopy(typ, {id(typ.scope): typ.scope})
        memo = scoped_bindings.deepcopy_memo() if scoped_bindings is not None else {}
        if typ.scope is not None:
            memo[id(typ.scope)] = typ.scope
        typ = copy.deepcopy(typ, memo)
        if isinstance(typ, HirUnresolvedType) and typ.name in type_args:
            return copy.deepcopy(type_args[typ.name])
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [
                self._substitute_type_args(type_arg, type_args)
                for type_arg in typ.type_args
            ]
            return typ
        if isinstance(
            typ,
            (
                HirRefType,
                HirPtrType,
                HirCrefType,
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
                self._substitute_type_args(element, type_args)
                for element in typ.elements
            ]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, HirTypeObjectType):
            typ.inner = self._substitute_type_args(typ.inner, type_args)
            return typ
        if isinstance(typ, (HirVariantType, HirUnionType)):
            typ.members = [
                self._substitute_type_args(member, type_args) for member in typ.members
            ]
            return typ
        return typ
