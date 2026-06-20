"""LLVM struct declaration helpers for Cy classes."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.class_layout import class_inheritance_chain, ordered_class_field_names, ordered_class_field_types
from cyc.hir.nodes import HirFuncType, HirTupleType


class ClassTypeCodegenMixin:
    """Declare LLVM class struct layouts from HIR class metadata."""

    def _declare_class_type(self, cls):
        """Declare LLVM struct type for a class. Also handles inheritance."""
        field_names = self._ordered_class_field_names(cls)
        field_types_by_name = ordered_class_field_types(cls, self._hir_class_map)
        field_types = []
        for field_name in field_names:
            field_type = field_types_by_name.get(field_name)
            field_types.append(self._llvm_class_field_type(cls, field_name, field_type))

        if not field_types:
            field_types = [self._int64]
        self._class_types[cls.name] = ll.LiteralStructType(field_types)

    def _llvm_class_field_type(self, cls, field_name: str, field_type) -> ll.Type:
        storage_abi = self._class_field_clean_storage_abi(cls, field_name)
        if storage_abi is not None:
            return self._llvm_type_for_callable_storage_abi(field_type, storage_abi)

        clean_callable_fields = getattr(cls, "_clean_callable_field_names", set())
        clean_tuple_fields = getattr(cls, "_clean_callable_tuple_field_abis", {})
        if isinstance(field_type, HirFuncType) and field_name in clean_callable_fields:
            return self._llvm_callable_type_for_abi(field_type, clean=True)
        if isinstance(field_type, HirTupleType) and field_name in clean_tuple_fields:
            return self._llvm_tuple_type_for_abi(
                field_type,
                elem_callable_abis=clean_tuple_fields[field_name],
            )
        return self._llvm_type(field_type)

    def _class_field_clean_storage_abi(self, cls, field_name: str):
        storage_abi = getattr(cls, "_clean_callable_field_storage_abis", {}).get(field_name)
        if storage_abi is not None:
            return storage_abi
        for scan_cls in class_inheritance_chain(cls, self._hir_class_map):
            storage_abi = getattr(scan_cls, "_clean_callable_field_storage_abis", {}).get(field_name)
            if storage_abi is not None:
                return storage_abi
        return None

    def _ordered_class_field_types(self, cls):
        field_types = ordered_class_field_types(cls, self._hir_class_map)
        return [
            field_types.get(name)
            for name in self._ordered_class_field_names(cls)
        ]

    def _ordered_class_field_names(self, cls) -> list[str]:
        return ordered_class_field_names(cls, self._hir_class_map)
