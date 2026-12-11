"""Function dynamic ABI type analysis."""

from __future__ import annotations

from typing import cast

__all__: list[str] = ["FunctionDynamicAbiTypeAnalysisMixin"]

from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTry,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirUrefType,
    HirVarDecl,
    HirVrefType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.function_host import FunctionLoweringHost


class FunctionDynamicAbiTypeAnalysisMixin:
    """Encapsulate MIR lowering behavior for dynamic_abi_analysis."""

    def _type_supports_zero_cost_fast_path(
        self: FunctionLoweringHost,
        typ: HirType | None,
        *,
        allow_top_level_dynamic_data: bool = True,
    ) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return True
        if isinstance(typ, HirPrimitiveType):
            return True
        if isinstance(typ, HirUrefType):
            return True
        if isinstance(typ, HirFuncType):
            # A callable value can be passed through a clean zero-cost function
            # as top-level data. Runtime callable dispatch is supported only
            # where the scanner can prove a clean callable value or storage
            # source, so unresolved legacy storage remains an explicit boundary.
            return allow_top_level_dynamic_data
        if isinstance(typ, HirVrefType):
            # A vref value can be passed through a clean zero-cost function as
            # top-level data. Dynamic vref dispatch is supported for proven
            # clean slots; unknown or legacy wrapper storage stays outside the
            # clean fast path.
            return allow_top_level_dynamic_data
        if isinstance(typ, HirUnresolvedType):
            if typ.name == "slice":
                return True
            if self._is_list_iterator_type(typ):
                return self._type_supports_zero_cost_fast_path(
                    self._list_iterator_value_type(typ)
                )
            if self._is_set_iterator_type(typ):
                return self._type_supports_zero_cost_fast_path(
                    self._set_iterator_value_type(typ)
                )
            if self._is_array_iterator_type(typ):
                return self._type_supports_zero_cost_fast_path(
                    self._array_iterator_value_type(typ)
                )
            if self._is_tuple_iterator_type(typ):
                return self._type_supports_zero_cost_fast_path(
                    self._tuple_iterator_value_type(typ)
                )
            if self._is_dict_iterator_type(typ):
                return self._dict_runtime_storage_supports_zero_cost_fast_path(typ)
            if self._is_dict_view_type(typ):
                return self._dict_runtime_storage_supports_zero_cost_fast_path(typ)
            if self._is_dict_view_iterator_type(typ):
                return self._dict_runtime_storage_supports_zero_cost_fast_path(typ)
            if typ.name in (self)._classes:
                return self._class_value_storage_supports_zero_cost_fast_path(
                    self._classes[typ.name]
                )
            return typ.name in {
                "int8",
                "int16",
                "int32",
                "int64",
                "uint8",
                "uint16",
                "uint32",
                "uint64",
                "float32",
                "float64",
                "bool",
                "str",
                "None",
                "NoneType",
                "ExceptionRecord",
            }
        if isinstance(typ, HirTypeObjectType):
            # Runtime type objects are lowered as stable type ids (i64). They do
            # not own class storage and should not inherit class-value cleanup or
            # dynamic-dispatch ABI restrictions from their inner type.
            return True
        if isinstance(typ, HirConstType):
            return self._type_supports_zero_cost_fast_path(
                typ.inner,
                allow_top_level_dynamic_data=allow_top_level_dynamic_data,
            )
        if isinstance(typ, (HirRefType, HirCrefType)):
            inner = self._canonical_type(typ.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name in (self)._classes:
                return self._class_ref_supports_zero_cost_fast_path(
                    self._classes[inner.name]
                )
            if (
                allow_top_level_dynamic_data
                and self._type_contains_explicit_dynamic_exception_abi(typ.inner)
            ):
                # A top-level reference to callable/vref-bearing data is still
                # just address data. Actual runtime callable or vref dispatch
                # must still prove a clean source before it can use indirect
                # invoke; otherwise the call remains a legacy boundary.
                return True
            return not self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, HirArrayType):
            return self._runtime_container_element_supports_zero_cost_fast_path(
                typ.inner
            )
        if isinstance(typ, (HirListType, HirDictType, HirSetType)):
            if (
                allow_top_level_dynamic_data
                and self._type_is_clean_vref_storage_container(typ)
            ):
                return True
            if allow_top_level_dynamic_data and (
                self._type_is_top_level_callable_list(typ)
                or self._type_is_top_level_callable_dict_value(typ)
            ):
                return True
            if (
                allow_top_level_dynamic_data
                and self._type_contains_raw_dynamic_callable_storage(typ)
            ):
                return True
            return (
                allow_top_level_dynamic_data
                and self._runtime_container_signature_supports_zero_cost_fast_path(typ)
            )
        if isinstance(typ, HirTupleType):
            if allow_top_level_dynamic_data and self._type_is_top_level_callable_tuple(
                typ
            ):
                return True
            if (
                allow_top_level_dynamic_data
                and self._type_contains_raw_dynamic_callable_storage(typ)
            ):
                return True
            if allow_top_level_dynamic_data and all(
                self._runtime_container_element_supports_zero_cost_fast_path(element)
                for element in typ.elements
            ):
                return True
            return all(
                self._type_supports_zero_cost_fast_path(
                    element,
                    allow_top_level_dynamic_data=False,
                )
                for element in typ.elements
            )
        if is_variant_family_type(typ):
            return all(
                self._variant_member_supports_zero_cost_fast_path(
                    member,
                    allow_top_level_dynamic_data=allow_top_level_dynamic_data,
                )
                for member in typ.members
            )
        return False

    def _runtime_container_signature_supports_zero_cost_fast_path(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = cast(HirType, self._canonical_type(typ))
        if isinstance(typ, HirListType):
            return self._runtime_container_element_supports_zero_cost_fast_path(
                typ.inner
            )
        if isinstance(typ, HirSetType):
            return self._runtime_container_element_supports_zero_cost_fast_path(
                typ.inner
            )
        if isinstance(typ, HirDictType):
            return self._runtime_container_element_supports_zero_cost_fast_path(
                typ.key
            ) and self._runtime_container_element_supports_zero_cost_fast_path(
                typ.value
            )
        return False

    def _dict_runtime_storage_supports_zero_cost_fast_path(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = self._canonical_type(typ)
        if not isinstance(typ, HirUnresolvedType):
            return False
        if self._is_dict_view_type(typ):
            key = typ.dict_view_metadata.key
            value = typ.dict_view_metadata.value
        else:
            key = typ.iterator_metadata.key
            value = typ.iterator_metadata.value
        return (
            key is not None
            and value is not None
            and self._runtime_container_element_supports_zero_cost_fast_path(key)
            and self._runtime_container_element_supports_zero_cost_fast_path(value)
        )

    def _runtime_container_element_supports_zero_cost_fast_path(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return False
        if (
            self._type_is_top_level_callable_list(typ)
            or self._type_is_top_level_callable_tuple(typ)
            or self._type_is_top_level_callable_dict_value(typ)
        ):
            return True
        if self._type_contains_explicit_dynamic_exception_abi(typ):
            return False
        if isinstance(typ, HirUnresolvedType) and typ.name in (self)._classes:
            return self._class_value_storage_supports_zero_cost_fast_path(
                self._classes[typ.name]
            )
        if (
            isinstance(typ, HirUnresolvedType)
            and typ.name in (self)._external_dependency_value_type_names
        ):
            return True
        if isinstance(typ, (HirListType, HirDictType, HirSetType)):
            return self._runtime_container_signature_supports_zero_cost_fast_path(typ)
        if isinstance(typ, HirArrayType):
            return self._runtime_container_element_supports_zero_cost_fast_path(
                typ.inner
            )
        if isinstance(typ, HirTupleType):
            return all(
                self._runtime_container_element_supports_zero_cost_fast_path(element)
                for element in typ.elements
            )
        if is_variant_family_type(typ):
            return all(
                self._runtime_container_element_supports_zero_cost_fast_path(member)
                for member in typ.members
            )
        if self._type_needs_cleanup(typ):
            return False
        return self._type_supports_zero_cost_fast_path(
            typ,
            allow_top_level_dynamic_data=False,
        )

    def _variant_member_supports_zero_cost_fast_path(
        self: FunctionLoweringHost,
        typ: HirType,
        *,
        allow_top_level_dynamic_data: bool = False,
    ) -> bool:
        typ = cast(HirType, self._canonical_type(typ))
        if isinstance(typ, HirUnresolvedType) and typ.name in (self)._classes:
            return self._class_value_storage_supports_zero_cost_fast_path(
                self._classes[typ.name]
            )
        return self._type_supports_zero_cost_fast_path(
            typ,
            allow_top_level_dynamic_data=allow_top_level_dynamic_data,
        )

    def _class_ref_supports_zero_cost_fast_path(
        self: FunctionLoweringHost, cls: HirClass
    ) -> bool:
        if self._exception_class_matches_builtin_base(cls.name):
            return True
        return True

    def _type_contains_explicit_dynamic_exception_abi(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        active_classes: set[str] = set()

        def contains(current: HirType | None) -> bool:
            current = self._canonical_type(current)
            if current is None:
                return False
            if isinstance(current, HirFuncType):
                return True
            if isinstance(current, (HirUrefType, HirTypeObjectType)):
                return False
            if self._type_is_top_level_callable_list(
                current
            ) or self._type_is_top_level_callable_tuple(current):
                return False
            if (
                isinstance(current, HirDictType)
                and self._type_has_top_level_callable_storage_kind(current, "dict_value")
                and not contains(current.key)
            ):
                return False
            if isinstance(
                current,
                (HirConstType, HirRefType, HirCrefType, HirArrayType, HirListType, HirSetType),
            ):
                return contains(current.inner)
            if isinstance(current, HirDictType):
                return contains(current.key) or contains(current.value)
            if isinstance(current, HirTupleType):
                return any(contains(element) for element in current.elements)
            if is_variant_family_type(current):
                return any(contains(member) for member in current.members)
            if not isinstance(current, HirUnresolvedType):
                return False
            if self._is_list_iterator_type(current):
                return contains(self._list_iterator_value_type(current))
            if self._is_set_iterator_type(current):
                return contains(self._set_iterator_value_type(current))
            if self._is_array_iterator_type(current):
                return contains(self._array_iterator_value_type(current))
            if self._is_tuple_iterator_type(current):
                return contains(self._tuple_iterator_value_type(current))
            if self._is_dict_view_iterator_type(current):
                return contains(self._dict_view_iterator_value_type(current))
            if current.name in active_classes:
                return False
            cls = self._classes.get(current.name)
            if cls is None:
                return False
            # Skip only back-edges on the current DFS path; remaining fields of the same class must still be checked.
            active_classes.add(current.name)
            try:
                fields = cls.field_types or cls.direct_field_types or {}
                return any(contains(field_type) for field_type in fields.values())
            finally:
                active_classes.remove(current.name)

        return contains(typ)

    def _function_contains_try(self: FunctionLoweringHost, func: HirFunction) -> bool:
        return any(
            isinstance(stmt, HirTry) for stmt in self._walk_statements(func.body)
        )

    def _module_lifecycle_is_zero_cost_main_safe(self: FunctionLoweringHost) -> bool:
        for decl in (self)._module_global_decls:
            if not self._module_global_is_zero_cost_main_safe(decl):
                return False
        return True

    def _module_global_is_zero_cost_main_safe(
        self: FunctionLoweringHost, decl: HirVarDecl
    ) -> bool:
        if (decl).name == "__name__":
            return True
        typ = decl.resolved_type or decl.type_annotation
        class_name = self._class_name_from_type(typ)
        if class_name is not None:
            return self._module_global_class_initializer_is_zero_cost_safe(
                decl, class_name
            )
        if (
            isinstance(self._canonical_type(typ), HirFuncType)
            and self._module_global_callable_abi(decl) == "clean"
        ):
            initializer = (decl).initializer
            return (
                initializer is None
                or self._module_global_initializer_is_zero_cost_safe(initializer)
            )
        if not self._module_global_cleanup_is_zero_cost_safe(typ):
            return False
        initializer = (decl).initializer
        if initializer is None:
            return True
        return self._module_global_initializer_is_zero_cost_safe(initializer)

    def _module_global_cleanup_is_zero_cost_safe(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        typ = self._canonical_type(typ)
        if not self._type_needs_cleanup(typ):
            return True
        if self._variant_needs_cleanup(typ) or self._tuple_needs_cleanup(typ):
            return self._type_supports_zero_cost_fast_path(
                typ,
                allow_top_level_dynamic_data=True,
            )
        if isinstance(typ, HirArrayType):
            return self._runtime_container_element_supports_zero_cost_fast_path(
                typ.inner
            )
        if isinstance(typ, (HirListType, HirDictType, HirSetType)):
            return self._runtime_container_signature_supports_zero_cost_fast_path(typ)
        return False
