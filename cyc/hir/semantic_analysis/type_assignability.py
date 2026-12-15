"""Implement HIR type assignability rules."""

from __future__ import annotations

from typing import override

from cyc.hir.nodes import (
    HirArrayType,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirIListType,
    HirListType,
    HirPrimitiveType,
    HirPtrType,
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
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase
from cyc.hir.type_identity import (
    format_cy_source_type,
    semantic_types_equal,
    std_container_type_args,
)

__all__: list[str] = ["TypeAssignabilityMixin"]


class TypeAssignabilityMixin(TypeCheckMixinBase):
    """Check whether an inferred type is assignable to a declared type."""

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        """Verify that an inferred type satisfies the declared type's assignment constraints."""
        declared = self._resolve_type(declared)
        inferred = self._resolve_type(inferred)
        for checker in (
            self._check_variant_assignable,
            self._check_wrapper_assignable,
            self._check_collection_assignable,
            self._check_nominal_assignable,
            self._check_equal_or_tuple_assignable,
        ):
            if checker(declared, inferred):
                return

    def _check_variant_assignable(
        self, declared: HirType, inferred: HirType
    ) -> bool | None:
        if isinstance(declared, HirVariantType):
            if self._is_none_type(inferred):
                if any(self._is_none_type(member) for member in declared.members):
                    return True
                raise self._type_error_cls(f"Cannot assign None to {declared}")
            if isinstance(inferred, HirVariantType):
                if len(declared.members) != len(inferred.members):
                    raise self._type_error_cls(
                        f"Cannot assign {inferred} to {declared}"
                    )
                for declared_member, inferred_member in zip(
                    declared.members,
                    inferred.members,
                    strict=True,
                ):
                    if not semantic_types_equal(
                        self._resolve_type(declared_member),
                        self._resolve_type(inferred_member),
                    ):
                        raise self._type_error_cls(
                            f"Cannot assign {inferred} to {declared}"
                        )
                return True
            if self._select_variant_member(declared, inferred) is not None:
                return True
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirUnionType):
            for member in declared.members:
                try:
                    self._check_assignable(member, inferred)
                    return True
                except self._type_error_cls:
                    continue
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        return None

    def _check_wrapper_assignable(
        self, declared: HirType, inferred: HirType
    ) -> bool | None:
        if self._is_none_type(inferred):
            if self._is_none_type(declared) or isinstance(
                declared, (HirRefType, HirPtrType, HirUrefType, HirVrefType)
            ):
                return True
            raise self._type_error_cls(f"Cannot assign None to {declared}")
        if isinstance(declared, HirConstType):
            self._check_assignable(declared.inner, inferred)
            return True
        if isinstance(inferred, HirConstType):
            self._check_assignable(declared, inferred.inner)
            return True
        if isinstance(declared, HirTypeObjectType):
            if isinstance(inferred, HirTypeObjectType):
                if semantic_types_equal(
                    self._resolve_type(declared.inner),
                    self._resolve_type(inferred.inner),
                ):
                    return True
                if self._type_object_static_interface_assignable(
                    declared.inner, inferred.inner
                ):
                    return True
                self._check_assignable(declared.inner, inferred.inner)
                return True
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirUrefType):
            # ptr[T] erases to uref only through the explicit as_uref() boundary.
            if isinstance(inferred, HirUrefType) or (
                isinstance(inferred, HirRefType)
                and not isinstance(inferred, HirPtrType)
            ):
                return True
            raise self._type_error_cls(f"Cannot assign {inferred} to uref")
        if isinstance(declared, HirPtrType):
            if isinstance(inferred, HirPtrType) and semantic_types_equal(
                self._resolve_type(declared.inner),
                self._resolve_type(inferred.inner),
            ):
                return True
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirRefType):
            # ptr[T] is an unowned raw pointer; converting it to a checked
            # ref[T] must go through the explicit as_ref() boundary.
            if isinstance(inferred, HirRefType) and not isinstance(
                inferred, HirPtrType
            ):
                self._check_assignable(declared.inner, inferred.inner)
                return True
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        if isinstance(declared, HirCrefType):
            if isinstance(inferred, HirCrefType):
                self._check_assignable(declared.inner, inferred.inner)
                return True
            self._check_assignable(declared.inner, inferred)
            return True
        if isinstance(declared, HirVrefType):
            if isinstance(inferred, HirVrefType):
                if semantic_types_equal(
                    self._resolve_type(declared.inner),
                    self._resolve_type(inferred.inner),
                ):
                    return True
                self._check_assignable(declared.inner, inferred.inner)
                return True
            declared_inner = self._resolve_type(declared.inner)
            if (
                self._is_protocol_type(declared_inner)
                and isinstance(inferred, HirUnresolvedType)
                and self._class_satisfies_protocol(inferred, declared_inner)
            ):
                return True
            raise self._type_error_cls(
                f"Cannot assign {inferred} to {declared}; construct it with "
                + f"vref[{declared.inner}](...)"
            )
        return None

    def _check_collection_assignable(
        self, declared: HirType, inferred: HirType
    ) -> bool | None:
        if isinstance(declared, HirListType) and isinstance(inferred, HirListType):
            if (
                isinstance(inferred.inner, HirUnresolvedType)
                and inferred.inner.name == "?"
            ):
                return True
            self._check_assignable(declared.inner, inferred.inner)
            return True
        if (
            isinstance(inferred, HirListType)
            and isinstance(inferred.inner, HirUnresolvedType)
            and inferred.inner.name == "?"
            and std_container_type_args(declared, self._classes, "list") is not None
        ):
            return True
        if isinstance(declared, HirIListType):
            inferred_std_list_args = std_container_type_args(
                inferred, self._classes, "list"
            )
            if inferred_std_list_args is not None:
                self._check_assignable(declared.inner, inferred_std_list_args[0])
                return True
            if not isinstance(inferred, HirListType):
                raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
            if (
                isinstance(inferred.inner, HirUnresolvedType)
                and inferred.inner.name == "?"
            ):
                return True
            self._check_assignable(declared.inner, inferred.inner)
            return True
        if isinstance(declared, HirDictType) and isinstance(inferred, HirDictType):
            if isinstance(inferred.key, HirUnresolvedType) and inferred.key.name == "?":
                return True
            self._check_hashable_runtime_type(declared.key, "dict key")
            self._check_assignable(declared.key, inferred.key)
            self._check_assignable(declared.value, inferred.value)
            return True
        if (
            isinstance(inferred, HirDictType)
            and isinstance(inferred.key, HirUnresolvedType)
            and inferred.key.name == "?"
            and std_container_type_args(declared, self._classes, "dict") is not None
        ):
            return True
        if isinstance(declared, HirSetType) and isinstance(inferred, HirSetType):
            if (
                isinstance(inferred.inner, HirUnresolvedType)
                and inferred.inner.name == "?"
            ):
                return True
            self._check_hashable_runtime_type(declared.inner, "set element")
            self._check_assignable(declared.inner, inferred.inner)
            return True
        if (
            isinstance(inferred, HirSetType)
            and isinstance(inferred.inner, HirUnresolvedType)
            and inferred.inner.name == "?"
            and std_container_type_args(declared, self._classes, "set") is not None
        ):
            return True
        if isinstance(declared, HirFuncType) and isinstance(inferred, HirFuncType):
            if len(declared.params) != len(inferred.params):
                raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
            for declared_param, inferred_param in zip(declared.params, inferred.params):
                self._check_callable_param_compatible(declared_param, inferred_param)
            declared_return = declared.return_type or HirPrimitiveType(
                kind=PrimitiveKind.NONETYPE
            )
            inferred_return = inferred.return_type or HirPrimitiveType(
                kind=PrimitiveKind.NONETYPE
            )
            self._check_assignable(declared_return, inferred_return)
            return True
        if isinstance(declared, HirArrayType) and isinstance(inferred, HirArrayType):
            self._check_assignable(declared.inner, inferred.inner)
            declared_size = self._resolve_array_size(declared.size)
            inferred_size = self._resolve_array_size(inferred.size)
            if (
                declared_size == "..."
                or inferred_size == "..."
                or declared_size == inferred_size
            ):
                if declared_size == "..." and inferred_size != "...":
                    declared.size = inferred_size
                return True
            raise self._type_error_cls(f"Cannot assign {inferred} to {declared}")
        return None

    def _check_nominal_assignable(
        self, declared: HirType, inferred: HirType
    ) -> bool | None:
        if (
            isinstance(declared, HirUnresolvedType)
            and declared.name == "Hashable"
            and declared.name not in self._classes
            and declared.name not in self._protocols
        ):
            self._check_hashable_runtime_type(inferred, "Hashable type argument")
            return True
        if self._class_interface_target_has_surface(declared):
            if isinstance(
                inferred, HirUnresolvedType
            ) and self._class_satisfies_class_interface(inferred, declared):
                return True
            declared_name = self._class_interface_type_name(declared) or repr(declared)
            raise self._type_error_cls(
                f"Cannot assign {inferred} to interface {declared_name}"
            )
        if self._is_protocol_type(declared):
            if isinstance(
                inferred, HirUnresolvedType
            ) and self._class_satisfies_protocol(inferred, declared):
                return True
            protocol_name = (
                declared.name
                if isinstance(
                    declared,
                    (HirConstrainedProtocolType, HirUnresolvedType),
                )
                else repr(declared)
            )
            raise self._type_error_cls(
                f"Cannot assign {inferred} to protocol {protocol_name}"
            )
        if isinstance(declared, HirPrimitiveType) and isinstance(
            inferred, HirPrimitiveType
        ):
            if declared.kind == inferred.kind:
                return True
            integer_kinds = {
                PrimitiveKind.INT8,
                PrimitiveKind.INT16,
                PrimitiveKind.INT32,
                PrimitiveKind.INT64,
                PrimitiveKind.UINT8,
                PrimitiveKind.UINT16,
                PrimitiveKind.UINT32,
                PrimitiveKind.UINT64,
            }
            float_kinds = {PrimitiveKind.FLOAT32, PrimitiveKind.FLOAT64}
            if declared.kind in integer_kinds and inferred.kind in integer_kinds:
                return True
            if declared.kind in float_kinds and inferred.kind in float_kinds:
                return True
            if declared.kind in float_kinds and inferred.kind in integer_kinds:
                return True
            raise self._type_error_cls(
                f"Cannot assign {self._kind_name(inferred)} to {self._kind_name(declared)}"
            )
        if isinstance(declared, HirUnresolvedType) and isinstance(
            inferred,
            HirUnresolvedType,
        ):
            if declared.name == "slice" and inferred.name == "slice":
                return True
            if declared.name == inferred.name or self._is_subclass(
                inferred.name, declared.name
            ):
                return True
            raise self._type_error_cls(
                f"Cannot assign {inferred.name} to {declared.name}"
            )
        return None

    def _check_equal_or_tuple_assignable(
        self, declared: HirType, inferred: HirType
    ) -> bool:
        if semantic_types_equal(
            self._resolve_type(declared),
            self._resolve_type(inferred),
        ):
            return True
        if isinstance(declared, HirTupleType) and isinstance(inferred, HirTupleType):
            if len(declared.elements) != len(inferred.elements):
                raise self._type_error_cls(
                    f"Cannot assign {format_cy_source_type(inferred)} to "
                    + format_cy_source_type(declared)
                )
            for declared_element, inferred_element in zip(
                declared.elements,
                inferred.elements,
                strict=True,
            ):
                self._check_assignable(declared_element, inferred_element)
            return True
        raise self._type_error_cls(
            f"Cannot assign {format_cy_source_type(inferred)} to "
            + format_cy_source_type(declared)
        )

    def _is_numeric_primitive_type(self, typ: HirType | None) -> bool:
        typ = self._resolve_type(typ) if typ is not None else None
        if not isinstance(typ, HirPrimitiveType):
            return False
        return typ.kind in {
            PrimitiveKind.INT8,
            PrimitiveKind.INT16,
            PrimitiveKind.INT32,
            PrimitiveKind.INT64,
            PrimitiveKind.UINT8,
            PrimitiveKind.UINT16,
            PrimitiveKind.UINT32,
            PrimitiveKind.UINT64,
            PrimitiveKind.FLOAT32,
            PrimitiveKind.FLOAT64,
        }

    def _check_explicit_numeric_conversion_assignable(
        self,
        declared: HirType,
        inferred: HirType,
    ) -> None:
        declared = self._resolve_type(declared)
        inferred = self._resolve_type(inferred)
        if (
            isinstance(declared, HirPrimitiveType)
            and isinstance(inferred, HirPrimitiveType)
            and self._is_numeric_primitive_type(declared)
            and self._is_numeric_primitive_type(inferred)
        ):
            return
        self._check_assignable(declared, inferred)
