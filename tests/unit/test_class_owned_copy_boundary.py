"""验证递归 class 字段的复制前置边界。"""

from __future__ import annotations

import unittest
from typing import cast

from cyc.codegen.container_cleanup_element_destructors import (
    _class_field_requires_owned_copy,  # pyright: ignore[reportPrivateUsage]  # 验证 owned-copy 安全边界
)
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
    """提供 class 声明及其有序字段。"""

    def __init__(self) -> None:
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
    """仅在字段复制安全时才能递归启用新析构。"""

    def test_nested_owned_values_and_unknown_layout_are_conservative(self) -> None:
        host = cast(ContainerCleanupHost, cast(object, _ClassLayoutProbe()))
        plain = HirUnresolvedType(name="Plain")
        owned = HirUnresolvedType(name="Owned")
        nested = HirUnresolvedType(name="Nested")
        self.assertFalse(_class_field_requires_owned_copy(host, plain, set()))
        self.assertFalse(
            _class_field_requires_owned_copy(host, HirRefType(inner=owned), set())
        )
        for typ in (
            owned,
            nested,
            HirDictType(key=plain, value=plain),
            HirSetType(inner=plain),
            HirFuncType(params=[], return_type=plain),
            HirTupleType(elements=[plain, owned]),
            HirArrayType(inner=owned, size=2),
            HirVariantType(members=[plain, owned]),
            HirUnresolvedType(name="Missing"),
            HirUnresolvedType(name="Cycle"),
            HirUnresolvedType(name="Custom"),
            HirUnresolvedType(name="Derived"),
            None,
        ):
            with self.subTest(typ=typ):
                self.assertTrue(_class_field_requires_owned_copy(host, typ, set()))
