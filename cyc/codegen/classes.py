"""LLVM struct declaration helpers for Cy classes."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirAssign, HirFunction


class ClassTypeCodegenMixin:
    """Declare LLVM class struct layouts from HIR class metadata."""

    def _declare_class_type(self, cls):
        """Declare LLVM struct type for a class. Also handles inheritance."""
        field_types = []

        classes_to_scan = [cls]
        if hasattr(cls, "_base_class") and cls._base_class:
            classes_to_scan.append(cls._base_class)

        for scan_cls in classes_to_scan:
            for member in scan_cls.members:
                is_init = isinstance(member, HirFunction) and (
                    member.name == "__init__" or member.name.endswith("____init__")
                )
                if is_init:
                    for stmt in member.body:
                        if isinstance(stmt, HirAssign):
                            target = stmt.target
                            if (
                                hasattr(target, "obj")
                                and hasattr(target.obj, "name")
                                and target.obj.name == "self"
                            ):
                                field_types.append(self._int64)

        if not field_types:
            field_types = [self._int64]
        self._class_types[cls.name] = ll.LiteralStructType(field_types)
