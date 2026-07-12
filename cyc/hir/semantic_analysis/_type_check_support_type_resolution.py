"""Type-check support 的 type_resolution 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.type_checks import (
    HirArrayType,
    HirAssociatedTypeRef,
    HirClass,
    HirConstType,
    HirConstrainedProtocolType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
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
    copy,
    normalize_union_type,
    normalize_variant_type,
)


class _TypeCheckSupportTypeResolution:
    """封装类型检查的 type_resolution 能力。"""

    def _is_slice_type(self, typ: HirType | None) -> bool:
        typ = self._resolve_type(typ) if typ is not None else None
        return isinstance(typ, HirUnresolvedType) and typ.name == "slice"

    def _resolve_type(self, t: HirType) -> HirType:
        """Resolve a type node to its concrete form."""
        if isinstance(t, HirUnresolvedType):
            primitives = {
                'int8': PrimitiveKind.INT8, 'int16': PrimitiveKind.INT16,
                'int32': PrimitiveKind.INT32, 'int64': PrimitiveKind.INT64,
                'uint8': PrimitiveKind.UINT8, 'uint16': PrimitiveKind.UINT16,
                'uint32': PrimitiveKind.UINT32, 'uint64': PrimitiveKind.UINT64,
                'float32': PrimitiveKind.FLOAT32, 'float64': PrimitiveKind.FLOAT64,
                'bool': PrimitiveKind.BOOL, 'str': PrimitiveKind.STR,
                'None': PrimitiveKind.NONETYPE, 'NoneType': PrimitiveKind.NONETYPE,
            }
            if t.name in primitives:
                return HirPrimitiveType(kind=primitives[t.name])
            scoped_alias = self._scoped_class_alias_target(t)
            if scoped_alias is not None:
                return HirUnresolvedType(name=scoped_alias.name)
            scoped_type_alias = self._scoped_type_alias_target(t)
            if scoped_type_alias is not None:
                return self._resolve_type_alias_target(t.name, scoped_type_alias)
            class_alias = getattr(self, "_class_aliases", {}).get(t.name)
            if class_alias is not None:
                return HirUnresolvedType(name=class_alias.name)
            type_alias = getattr(self, "_type_aliases", {}).get(t.name)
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
        if isinstance(t, HirCrefType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirVrefType):
            t.inner = self._resolve_type(t.inner)
            normalize_class_target = getattr(self, "_normalize_class_interface_target_type", None)
            if normalize_class_target is not None:
                t.inner = normalize_class_target(t.inner)
            if self._is_protocol_type(t.inner):
                self._ensure_protocol_can_be_runtime_vref(t.inner)
            elif self._is_class_interface_type(t.inner):
                ensure_class_target = getattr(self, "_ensure_class_interface_can_be_runtime_vref", None)
                if ensure_class_target is not None:
                    ensure_class_target(t.inner)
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
            return t
        if isinstance(t, HirIListType):
            t.inner = self._resolve_type(t.inner)
            return t
        if isinstance(t, HirDictType):
            t.key = self._resolve_type(t.key)
            t.value = self._resolve_type(t.value)
            return t
        if isinstance(t, HirSetType):
            t.inner = self._resolve_type(t.inner)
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
        scope = getattr(t, "scope", None)
        target = scope.lookup(t.name) if scope is not None else None
        if isinstance(target, HirVarDecl):
            alias = getattr(target, "_class_alias", None)
            if isinstance(alias, HirClass):
                return alias
        return None

    def _scoped_type_alias_target(self, t: HirUnresolvedType) -> HirType | None:
        scope = getattr(t, "scope", None)
        target = scope.lookup(t.name) if scope is not None else None
        if isinstance(target, HirTypeAlias):
            return target.target_type
        if isinstance(target, HirVarDecl):
            alias = getattr(target, "_type_alias", None)
            if isinstance(alias, HirTypeAlias):
                return alias.target_type
        return None

    def _resolve_type_alias_target(self, alias_name: str, target_type: HirType) -> HirType:
        resolving = getattr(self, "_resolving_type_aliases", set())
        if alias_name in resolving:
            raise self._type_error_cls(f"cyclic type alias involving {alias_name}")
        resolving.add(alias_name)
        self._resolving_type_aliases = resolving
        try:
            return self._resolve_type(copy.deepcopy(target_type))
        finally:
            resolving.remove(alias_name)
