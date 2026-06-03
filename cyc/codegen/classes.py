"""LLVM struct declaration helpers for Cy classes."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.class_layout import ordered_class_field_names, ordered_class_field_types


class ClassTypeCodegenMixin:
    """Declare LLVM class struct layouts from HIR class metadata."""

    def _declare_class_type(self, cls):
        """Declare LLVM struct type for a class. Also handles inheritance."""
        field_types = [
            self._llvm_type(field_type)
            for field_type in self._ordered_class_field_types(cls)
        ]

        if not field_types:
            field_types = [self._int64]
        self._class_types[cls.name] = ll.LiteralStructType(field_types)

    def _ordered_class_field_types(self, cls):
        field_types = ordered_class_field_types(cls, self._hir_class_map)
        return [
            field_types.get(name)
            for name in self._ordered_class_field_names(cls)
        ]

    def _ordered_class_field_names(self, cls) -> list[str]:
        return ordered_class_field_names(cls, self._hir_class_map)
