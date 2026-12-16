"""Verify custom ``__assign__`` copy boundaries for recursive class fields."""

from __future__ import annotations

import unittest
from typing import cast

from cyc.codegen.class_value_copy import class_has_unhandled_custom_assign
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirFunction,
    HirFuncType,
    HirPrimitiveType,
    HirRefType,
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
            for name in (
                "Plain",
                "Owned",
                "Nested",
                "Cycle",
                "Custom",
                "Derived",
                "StdListInt",
                "StdDictPlainOwned",
                "StdSetPlain",
                "StdListCustom",
                "StdDictPlainCustom",
                "StdSetCustom",
            )
        }
        self._hir_class_map["Custom"].members.append(HirFunction(name="__assign__"))
        self._hir_class_map["Derived"].base_type = HirUnresolvedType(name="Custom")
        integer = HirPrimitiveType(kind=PrimitiveKind.INT64)
        plain = HirUnresolvedType(name="Plain")
        owned = HirUnresolvedType(name="Owned")
        custom = HirUnresolvedType(name="Custom")
        self.fields: dict[str, list[HirType | None]] = {
            "Plain": [integer],
            "Owned": [HirUnresolvedType(name="StdListInt")],
            "Nested": [owned],
            "Cycle": [HirUnresolvedType(name="Cycle")],
            "Custom": [HirRefType(inner=integer)],
            "Derived": [integer],
            "StdListInt": [integer],
            "StdDictPlainOwned": [plain, owned],
            "StdSetPlain": [plain],
            "StdListCustom": [custom],
            "StdDictPlainCustom": [plain, custom],
            "StdSetCustom": [custom],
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
            HirUnresolvedType(name="StdDictPlainOwned"),
            HirUnresolvedType(name="StdSetPlain"),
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
            HirUnresolvedType(name="StdListCustom"),
            HirUnresolvedType(name="StdDictPlainCustom"),
            HirUnresolvedType(name="StdSetCustom"),
            HirTupleType(elements=[plain, derived]),
            HirArrayType(inner=custom, size=2),
            HirVariantType(members=[plain, derived]),
        ):
            with self.subTest(unhandled=unhandled):
                self.assertTrue(class_has_unhandled_custom_assign(host, unhandled, set()))
