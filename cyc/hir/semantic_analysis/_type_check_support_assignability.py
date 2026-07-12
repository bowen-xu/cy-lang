"""Type-check support 的 assignability 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import semantic_types_equal
from cyc.hir.semantic_analysis.type_checks import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirIListType,
    HirListType,
    HirPrimitiveType,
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
    PrimitiveKind,
)


class _TypeCheckSupportAssignability:
    """封装类型检查的 assignability 能力。"""

    def _check_assignable(self, declared: HirType, inferred: HirType):
        """Check if inferred type is assignable to declared type."""
        declared = self._resolve_type(declared)
        inferred = self._resolve_type(inferred)
        if isinstance(declared, HirVariantType):
            if self._is_none_type(inferred):
                if any(self._is_none_type(member) for member in declared.members):
                    return
                raise self._type_error_cls(f"Cannot assign None to {declared}")
            if isinstance(inferred, HirVariantType):
                if len(declared.members) != len(inferred.members):
                    raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
                for declared_member, inferred_member in zip(declared.members, inferred.members):
                    if not semantic_types_equal(
                        self._resolve_type(declared_member),
                        self._resolve_type(inferred_member),
                    ):
                        raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
                return
            if self._select_variant_member(declared, inferred) is not None:
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirUnionType):
            for member in declared.members:
                try:
                    self._check_assignable(member, inferred)
                    return
                except self._type_error_cls:
                    continue
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if self._is_none_type(inferred):
            if self._is_none_type(declared) or isinstance(declared, (HirRefType, HirUrefType, HirVrefType)):
                return
            raise self._type_error_cls(f"Cannot assign None to {declared}")
        if isinstance(declared, HirConstType):
            self._check_assignable(declared.inner, inferred)
            return
        if isinstance(inferred, HirConstType):
            self._check_assignable(declared, inferred.inner)
            return
        if isinstance(declared, HirTypeObjectType):
            if isinstance(inferred, HirTypeObjectType):
                if semantic_types_equal(
                    self._resolve_type(declared.inner),
                    self._resolve_type(inferred.inner),
                ):
                    return
                if self._type_object_static_interface_assignable(declared.inner, inferred.inner):
                    return
                self._check_assignable(declared.inner, inferred.inner)
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirUrefType):
            if isinstance(inferred, (HirUrefType, HirRefType)):
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to uref")
        if isinstance(declared, HirRefType):
            if isinstance(inferred, HirRefType):
                self._check_assignable(declared.inner, inferred.inner)
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirCrefType):
            if isinstance(inferred, HirCrefType):
                self._check_assignable(declared.inner, inferred.inner)
                return
            self._check_assignable(declared.inner, inferred)
            return
        if isinstance(declared, HirVrefType):
            if isinstance(inferred, HirVrefType):
                if semantic_types_equal(
                    self._resolve_type(declared.inner),
                    self._resolve_type(inferred.inner),
                ):
                    return
                self._check_assignable(declared.inner, inferred.inner)
                return
            declared_inner = self._resolve_type(declared.inner)
            if (
                self._is_protocol_type(declared_inner)
                and isinstance(inferred, HirUnresolvedType)
                and self._class_satisfies_protocol(inferred, declared_inner)
            ):
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}; construct it with vref[{declared.inner}](...)")
        if isinstance(declared, HirListType) and isinstance(inferred, HirListType):
            if isinstance(inferred.inner, HirUnresolvedType) and inferred.inner.name == '?':
                return
            self._check_assignable(declared.inner, inferred.inner)
            return
        if isinstance(declared, HirIListType):
            if not isinstance(inferred, HirListType):
                raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
            if isinstance(inferred.inner, HirUnresolvedType) and inferred.inner.name == '?':
                return
            self._check_assignable(declared.inner, inferred.inner)
            return
        if isinstance(declared, HirDictType) and isinstance(inferred, HirDictType):
            if isinstance(inferred.key, HirUnresolvedType) and inferred.key.name == '?':
                return
            self._check_hashable_runtime_type(declared.key, "dict key")
            self._check_assignable(declared.key, inferred.key)
            self._check_assignable(declared.value, inferred.value)
            return
        if isinstance(declared, HirSetType) and isinstance(inferred, HirSetType):
            if isinstance(inferred.inner, HirUnresolvedType) and inferred.inner.name == '?':
                return
            self._check_hashable_runtime_type(declared.inner, "set element")
            self._check_assignable(declared.inner, inferred.inner)
            return
        if isinstance(declared, HirFuncType) and isinstance(inferred, HirFuncType):
            if len(declared.params) != len(inferred.params):
                raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
            for declared_param, inferred_param in zip(declared.params, inferred.params):
                self._check_callable_param_compatible(declared_param, inferred_param)
            self._check_assignable(declared.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE), inferred.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE))
            return
        if isinstance(declared, HirArrayType) and isinstance(inferred, HirArrayType):
            self._check_assignable(declared.inner, inferred.inner)
            declared_size = self._resolve_array_size(declared.size)
            inferred_size = self._resolve_array_size(inferred.size)
            if declared_size == '...' or inferred_size == '...' or declared_size == inferred_size:
                if declared_size == '...' and inferred_size != '...':
                    declared.size = inferred_size
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if self._class_interface_target_has_surface(declared):
            if (
                isinstance(inferred, HirUnresolvedType)
                and self._class_satisfies_class_interface(inferred, declared)
            ):
                return
            declared_name = self._class_interface_type_name(declared) or repr(declared)
            raise self._type_error_cls(f"Cannot assign {inferred} to interface {declared_name}")
        if self._is_protocol_type(declared):
            if isinstance(inferred, HirUnresolvedType) and self._class_satisfies_protocol(inferred, declared):
                return
            raise self._type_error_cls(f"Cannot assign {inferred} to protocol {declared.name}")
        if isinstance(declared, HirPrimitiveType) and isinstance(inferred, HirPrimitiveType):
            if declared.kind == inferred.kind:
                return
            integer_kinds = {
                PrimitiveKind.INT8, PrimitiveKind.INT16, PrimitiveKind.INT32, PrimitiveKind.INT64,
                PrimitiveKind.UINT8, PrimitiveKind.UINT16, PrimitiveKind.UINT32, PrimitiveKind.UINT64,
            }
            float_kinds = {PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64}
            if declared.kind in integer_kinds and inferred.kind in integer_kinds:
                return
            if declared.kind in float_kinds and inferred.kind in float_kinds:
                return
            if declared.kind in float_kinds and inferred.kind in integer_kinds:
                return
            raise self._type_error_cls(
                f"Cannot assign {self._kind_name(inferred)} to {self._kind_name(declared)}"
            )
        if isinstance(declared, HirUnresolvedType) and isinstance(inferred, HirUnresolvedType):
            if declared.name == "slice" and inferred.name == "slice":
                return
            if declared.name == inferred.name or self._is_subclass(inferred.name, declared.name):
                return
            raise self._type_error_cls(f"Cannot assign {inferred.name} to {declared.name}")
        if semantic_types_equal(
            self._resolve_type(declared),
            self._resolve_type(inferred),
        ):
            return
        if isinstance(declared, HirTupleType) and isinstance(inferred, HirTupleType):
            if len(declared.elements) != len(inferred.elements):
                raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
            for d, i in zip(declared.elements, inferred.elements):
                self._check_assignable(d, i)
            return
        raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")

    def _is_numeric_primitive_type(self, typ: HirType | None) -> bool:
        typ = self._resolve_type(typ) if typ is not None else None
        if not isinstance(typ, HirPrimitiveType):
            return False
        return typ.kind in {
            PrimitiveKind.INT8, PrimitiveKind.INT16, PrimitiveKind.INT32, PrimitiveKind.INT64,
            PrimitiveKind.UINT8, PrimitiveKind.UINT16, PrimitiveKind.UINT32, PrimitiveKind.UINT64,
            PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64,
        }

    def _check_explicit_numeric_conversion_assignable(self, declared: HirType, inferred: HirType) -> None:
        declared = self._resolve_type(declared)
        inferred = self._resolve_type(inferred)
        if isinstance(declared, HirPrimitiveType) and isinstance(inferred, HirPrimitiveType):
            if self._is_numeric_primitive_type(declared) and self._is_numeric_primitive_type(inferred):
                return
        self._check_assignable(declared, inferred)
