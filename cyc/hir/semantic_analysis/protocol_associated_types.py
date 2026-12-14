"""Protocol associated type binding and type mapping."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import override

from cyc.hir.nodes import (
    HirArrayType,
    HirAssociatedTypeRef,
    HirCall,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirNameRef,
    HirParam,
    HirPrimitiveType,
    HirProtocolMethod,
    HirPtrType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.protocol_host import ProtocolInferenceMixinBase

__all__: list[str] = ["ProtocolAssociatedTypeMixin"]


class ProtocolAssociatedTypeMixin(ProtocolInferenceMixinBase):
    """Resolves protocol constraints and substitutes associated types."""

    @override
    def _resolve_protocol_requirement(
        self,
        cls: HirClass,
        requirement: HirProtocolMethod,
        bindings: dict[str, HirType],
    ) -> HirFunction | None:
        call = HirCall(
            callee=HirNameRef(name=requirement.name),
            args=[
                self._protocol_dummy_arg(param, bindings)
                for param in requirement.params
                if param.name != "self"
            ],
        )
        method = self._resolve_method_by_call(cls, requirement.name, call)
        if method is None:
            return None
        expected_return = self._substitute_associated_types(
            requirement.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE),
            bindings,
        )
        actual_return = method.return_type or HirPrimitiveType(
            kind=PrimitiveKind.NONETYPE
        )
        try:
            self._check_assignable(expected_return, actual_return)
        except self._type_error_cls:
            return None
        return method

    @override
    def _protocol_dummy_arg(
        self,
        param: HirParam,
        bindings: dict[str, HirType],
    ) -> HirNameRef:
        arg = HirNameRef(name=f"__protocol_arg_{param.name}")
        arg.resolved_type = (
            self._substitute_associated_types(param.type_annotation, bindings)
            if param.type_annotation is not None
            else HirUnresolvedType(name="?")
        )
        return arg

    @override
    def _substitute_associated_types(
        self, typ: HirType, bindings: dict[str, HirType]
    ) -> HirType:
        typ = copy.deepcopy(typ)
        return self._map_type(
            typ,
            lambda item: self._substitute_associated_type_leaf(item, bindings),
        )

    @override
    def _substitute_associated_type_leaf(
        self, typ: HirType, bindings: dict[str, HirType]
    ) -> HirType:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            replacement = bindings.get(typ.name)
            if replacement is None:
                raise self._type_error_cls(
                    f"Missing associated type binding {typ.name}"
                )
            return copy.deepcopy(self._resolve_type(replacement))
        if isinstance(typ, HirUnresolvedType) and typ.name in bindings:
            return copy.deepcopy(self._resolve_type(bindings[typ.name]))
        return typ

    @override
    def _type_contains_associated_type_ref(self, typ: HirType | None) -> bool:
        if typ is None:
            return False
        if isinstance(typ, HirGenericClassType):
            return any(
                self._type_contains_associated_type_ref(type_arg)
                for type_arg in typ.type_args
            )
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            return True
        if isinstance(
            typ,
            (
                HirPtrType,
                HirRefType,
                HirCrefType,
                HirVrefType,
                HirConstType,
                HirListType,
                HirIListType,
                HirSetType,
            ),
        ):
            return self._type_contains_associated_type_ref(typ.inner)
        if isinstance(typ, HirDictType):
            return self._type_contains_associated_type_ref(
                typ.key
            ) or self._type_contains_associated_type_ref(typ.value)
        if isinstance(typ, HirTupleType):
            return any(
                self._type_contains_associated_type_ref(element)
                for element in typ.elements
            )
        if isinstance(typ, HirArrayType):
            return self._type_contains_associated_type_ref(typ.inner)
        if isinstance(typ, HirFuncType):
            return any(
                self._type_contains_associated_type_ref(param) for param in typ.params
            ) or self._type_contains_associated_type_ref(typ.return_type)
        if isinstance(typ, (HirVariantType, HirUnionType)):
            return any(
                self._type_contains_associated_type_ref(member)
                for member in typ.members
            )
        return False

    @override
    def _type_associated_type_ref_names(self, typ: HirType | None) -> set[str]:
        if typ is None:
            return set()
        if isinstance(typ, HirGenericClassType):
            generic_names: set[str] = set()
            for type_arg in typ.type_args:
                generic_names.update(self._type_associated_type_ref_names(type_arg))
            return generic_names
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            return {typ.name}
        if isinstance(
            typ,
            (
                HirPtrType,
                HirRefType,
                HirCrefType,
                HirVrefType,
                HirConstType,
                HirListType,
                HirIListType,
                HirSetType,
            ),
        ):
            return self._type_associated_type_ref_names(typ.inner)
        if isinstance(typ, HirDictType):
            return self._type_associated_type_ref_names(
                typ.key
            ) | self._type_associated_type_ref_names(typ.value)
        if isinstance(typ, HirTupleType):
            tuple_names: set[str] = set()
            for element in typ.elements:
                tuple_names.update(self._type_associated_type_ref_names(element))
            return tuple_names
        if isinstance(typ, HirArrayType):
            return self._type_associated_type_ref_names(typ.inner)
        if isinstance(typ, HirFuncType):
            function_names: set[str] = set()
            for param in typ.params:
                function_names.update(self._type_associated_type_ref_names(param))
            function_names.update(self._type_associated_type_ref_names(typ.return_type))
            return function_names
        if isinstance(typ, (HirVariantType, HirUnionType)):
            member_names: set[str] = set()
            for member in typ.members:
                member_names.update(self._type_associated_type_ref_names(member))
            return member_names
        return set()

    @override
    def _type_mentions_associated_name(
        self, typ: HirType | None, names: set[str]
    ) -> bool:
        if typ is None:
            return False
        if isinstance(typ, HirGenericClassType):
            return any(
                self._type_mentions_associated_name(type_arg, names)
                for type_arg in typ.type_args
            )
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            return typ.name in names
        if isinstance(typ, HirUnresolvedType):
            return typ.name in names
        if isinstance(
            typ,
            (
                HirPtrType,
                HirRefType,
                HirCrefType,
                HirVrefType,
                HirConstType,
                HirListType,
                HirIListType,
                HirSetType,
            ),
        ):
            return self._type_mentions_associated_name(typ.inner, names)
        if isinstance(typ, HirDictType):
            return self._type_mentions_associated_name(
                typ.key, names
            ) or self._type_mentions_associated_name(typ.value, names)
        if isinstance(typ, HirTupleType):
            return any(
                self._type_mentions_associated_name(element, names)
                for element in typ.elements
            )
        if isinstance(typ, HirArrayType):
            return self._type_mentions_associated_name(typ.inner, names)
        if isinstance(typ, HirFuncType):
            return any(
                self._type_mentions_associated_name(param, names)
                for param in typ.params
            ) or self._type_mentions_associated_name(typ.return_type, names)
        if isinstance(typ, (HirVariantType, HirUnionType)):
            return any(
                self._type_mentions_associated_name(member, names)
                for member in typ.members
            )
        return False

    @override
    def _map_type(
        self,
        typ: HirType,
        leaf_mapper: Callable[[HirType], HirType],
    ) -> HirType:
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [
                self._map_type(type_arg, leaf_mapper) for type_arg in typ.type_args
            ]
            return leaf_mapper(typ)
        typ = leaf_mapper(typ)
        if isinstance(typ, (HirAssociatedTypeRef, HirUnresolvedType, HirPrimitiveType)):
            return typ
        if isinstance(typ, HirPtrType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirRefType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirCrefType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirVrefType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirConstType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirListType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirIListType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirSetType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._map_type(typ.key, leaf_mapper)
            typ.value = self._map_type(typ.value, leaf_mapper)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [
                self._map_type(element, leaf_mapper) for element in typ.elements
            ]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirFuncType):
            typ.params = [self._map_type(param, leaf_mapper) for param in typ.params]
            typ.return_type = (
                self._map_type(typ.return_type, leaf_mapper)
                if typ.return_type
                else None
            )
            return typ
        if isinstance(typ, HirVariantType):
            typ.members = [
                self._map_type(member, leaf_mapper) for member in typ.members
            ]
            return typ
        if isinstance(typ, HirUnionType):
            typ.members = [
                self._map_type(member, leaf_mapper) for member in typ.members
            ]
            return typ
        return typ
