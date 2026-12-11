"""Verify custom ``__assign__`` copy boundaries for recursive class fields."""

from __future__ import annotations

import unittest
from typing import cast

from cyc.codegen.class_value_copy import class_has_unhandled_custom_assign
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)


class _ClassLayoutProbe:
    """Provide a class declaration and its ordered fields."""

    def __init__(self) -> None:
        self._func_cache: dict[str, object] = {}
        self._hir_class_map: dict[str, HirClass] = {
            name: HirClass(name=name)
            for name in ("Plain", "Owned", "Nested", "Cycle", "Custom", "Derived")
        }
        self._hir_class_map["Custom"].members.append(HirFunction(name="__assign__"))
        self._hir_class_map["Derived"].base_type = HirUnresolvedType(name="Custom")
        integer = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self.fields: dict[str, list[HirType | None]] = {
            "Plain": [integer],
            "Owned": [HirListType(inner=integer)],
            "Nested": [HirUnresolvedType(name="Owned")],
            "Cycle": [HirUnresolvedType(name="Cycle")],
            "Custom": [HirRefType(inner=integer)],
            "Derived": [integer],
        }

    def _ordered_class_field_types(self, cls: HirClass) -> list[HirType | None]:
        return self.fields[cls.name]


class ClassOwnedCopyBoundaryTests(unittest.TestCase):
    """Verify that recursive owned field copying conservatively skips only custom ``__assign__`` methods that cannot be invoked automatically."""

    def test_owned_fields_are_supported_while_unhandled_custom_assign_is_conservative(
        self,
    ) -> None:
        host = cast(ContainerCleanupHost, cast(object, _ClassLayoutProbe()))
        plain = HirUnresolvedType(name="Plain")
        owned = HirUnresolvedType(name="Owned")
        nested = HirUnresolvedType(name="Nested")
        custom = HirUnresolvedType(name="Custom")
        derived = HirUnresolvedType(name="Derived")
        for supported in (
            plain,
            owned,
            nested,
            HirRefType(inner=custom),
            HirDictType(key=plain, value=owned),
            HirSetType(inner=plain),
            HirFuncType(params=[], return_type=plain),
            HirTupleType(elements=[plain, owned]),
            HirArrayType(inner=owned, size=2),
            HirVariantType(members=[plain, owned]),
            HirUnresolvedType(name="Missing"),
            HirUnresolvedType(name="Cycle"),
            None,
        ):
            with self.subTest(supported=supported):
                self.assertFalse(class_has_unhandled_custom_assign(host, supported, set()))
        for unhandled in (
            custom,
            derived,
            HirListType(inner=custom),
            HirDictType(key=plain, value=custom),
            HirSetType(inner=custom),
            HirTupleType(elements=[plain, derived]),
            HirArrayType(inner=custom, size=2),
            HirVariantType(members=[plain, derived]),
        ):
            with self.subTest(unhandled=unhandled):
                self.assertTrue(class_has_unhandled_custom_assign(host, unhandled, set()))
