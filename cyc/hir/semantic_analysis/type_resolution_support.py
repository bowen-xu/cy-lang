"""Resolve HIR type references and nested type structures."""

from __future__ import annotations

import copy
from typing import cast, overload, override

from cyc.hir.nodes import (
    HirArrayType,
    HirAssociatedTypeRef,
    HirClass,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirScope,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase
from cyc.hir.type_normalization import normalize_union_type, normalize_variant_type

__all__: list[str] = ["TypeResolutionSupportMixin"]


class TypeResolutionSupportMixin(TypeCheckMixinBase):
    """Resolve primitive, alias, reference, and inner container types."""

    def _is_slice_type(self, typ: HirType | None) -> bool:
        typ = self._resolve_type(typ) if typ is not None else None
        return isinstance(typ, HirUnresolvedType) and typ.name == "slice"

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve a type node to a concrete type in the current semantic environment."""
        if typ is None:
            return None
        t = typ
        if (
            isinstance(t, HirPrimitiveType)
            and t.kind == PrimitiveKind.STR
            and "str" in self._classes
        ):
            return HirUnresolvedType(name="str")
        if isinstance(t, HirUnresolvedType):
            primitives = {
                "int8": PrimitiveKind.INT8,
                "int16": PrimitiveKind.INT16,
                "int32": PrimitiveKind.INT32,
                "int64": PrimitiveKind.INT64,
                "uint8": PrimitiveKind.UINT8,
                "uint16": PrimitiveKind.UINT16,
                "uint32": PrimitiveKind.UINT32,
                "uint64": PrimitiveKind.UINT64,
                "float32": PrimitiveKind.FLOAT32,
                "float64": PrimitiveKind.FLOAT64,
                "bool": PrimitiveKind.BOOL,
                "str": PrimitiveKind.STR,
                "None": PrimitiveKind.NONETYPE,
                "NoneType": PrimitiveKind.NONETYPE,
            }
            if t.name in primitives:
                if t.name == "str" and "str" in self._classes:
                    return t
                return HirPrimitiveType(kind=primitives[t.name])
            scoped_alias = self._scoped_class_alias_target(t)
            if scoped_alias is not None:
                return HirUnresolvedType(name=scoped_alias.name)
            scoped_type_alias = self._scoped_type_alias_target(t)
            if scoped_type_alias is not None:
                return self._resolve_type_alias_target(t.name, scoped_type_alias)
            class_alias = self._class_aliases.get(t.name)
            if class_alias is not None:
                return HirUnresolvedType(name=class_alias.name)
            type_alias = self._type_aliases.get(t.name)
            if type_alias is not None:
                return self._resolve_type_alias_target(t.name, type_alias)
            return t
        if isinstance(t, HirAssociatedTypeRef):
            return t
        if isinstance(t, HirConstrainedProtocolType):
            t.associated_types = {
                name: self._resolve_type(typ)
                for name, typ in t.associated_types.items()
            }
            return t
        if isinstance(t, HirGenericClassType):
            return self._resolve_generic_class_type(t)
        if isinstance(t, HirRefType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirPtrType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirCrefType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirVrefType):
            t.inner = self._resolve_type(t.inner)
            t.inner = self._normalize_class_interface_target_type(t.inner)
            if self._is_protocol_type(t.inner):
                self._ensure_protocol_can_be_runtime_vref(t.inner)
            elif self._is_class_interface_type(t.inner):
                self._ensure_class_interface_can_be_runtime_vref(t.inner)
            return t
        if isinstance(t, HirUrefType):
            return t
        if isinstance(t, HirFuncType):
            t.params = [self._resolve_type(param) for param in t.params]
            t.return_type = self._resolve_type(t.return_type) if t.return_type else None
            return t
        if isinstance(t, HirConstType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirTypeObjectType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirListType):
            t.inner = self._resolve_type(t.inner)
            if (
                "list" in self._classes
                and not (isinstance(t.inner, HirUnresolvedType) and t.inner.name == "?")
            ):
                return self._resolve_generic_class_type(
                    HirGenericClassType(name="list", type_args=[t.inner])
                )
            return t
        if isinstance(t, HirIListType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirDictType):
            t.key = self._resolve_type(t.key)
            t.value = self._resolve_type(t.value)
            if (
                "dict" in self._classes
                and not (isinstance(t.key, HirUnresolvedType) and t.key.name == "?")
                and not (isinstance(t.value, HirUnresolvedType) and t.value.name == "?")
            ):
                return self._resolve_generic_class_type(
                    HirGenericClassType(name="dict", type_args=[t.key, t.value])
                )
            return t
        if isinstance(t, HirSetType):
            t.inner = self._resolve_type(t.inner)
            if (
                "set" in self._classes
                and not (isinstance(t.inner, HirUnresolvedType) and t.inner.name == "?")
            ):
                return self._resolve_generic_class_type(
                    HirGenericClassType(name="set", type_args=[t.inner])
                )
            return t
        if isinstance(t, HirTupleType):
            t.elements = [self._resolve_type(e) for e in t.elements]
            return t
        if isinstance(t, HirArrayType):
            t.inner = self._resolve_type(t.inner)
            t.size = self._resolve_array_size(t.size)
            return t
        if isinstance(t, HirVariantType):
            t.members = [self._resolve_type(m) for m in t.members]
            return normalize_variant_type(t, self._resolve_type)
        if isinstance(t, HirUnionType):
            t.members = [self._resolve_type(m) for m in t.members]
            return normalize_union_type(t, self._resolve_type)
        return t

    def _scoped_class_alias_target(self, t: HirUnresolvedType) -> HirClass | None:
        scope = cast(HirScope | None, t.scope)
        target = scope.lookup(t.name) if scope is not None else None
        if isinstance(target, HirVarDecl):
            alias = target.class_alias_target
            if isinstance(alias, HirClass):
                return alias
        return None

    def _scoped_type_alias_target(self, t: HirUnresolvedType) -> HirType | None:
        scope = cast(HirScope | None, t.scope)
        target = scope.lookup(t.name) if scope is not None else None
        if isinstance(target, HirTypeAlias):
            return target.target_type
        if isinstance(target, HirVarDecl):
            alias = target.type_alias_target
            if isinstance(alias, HirTypeAlias):
                return alias.target_type
        return None

    def _resolve_type_alias_target(
        self,
        alias_name: str,
        target_type: HirType,
    ) -> HirType:
        if alias_name in self._resolving_type_aliases:
            raise self._type_error_cls(f"cyclic type alias involving {alias_name}")
        self._resolving_type_aliases.add(alias_name)
        try:
            return self._resolve_type(copy.deepcopy(target_type))
        finally:
            self._resolving_type_aliases.remove(alias_name)
