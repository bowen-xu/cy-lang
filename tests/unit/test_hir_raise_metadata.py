"""HIR raise 语义 metadata 的结构与默认值测试。"""

from __future__ import annotations

import unittest
from dataclasses import fields
from pathlib import Path
from typing import Final

from cyc.hir.metadata import HirRaiseMetadata
from cyc.hir.nodes import HirFunction, HirNameRef, HirRaise

__all__: list[str] = ["HirRaiseMetadataTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_LEGACY_MARKERS: Final[tuple[str, ...]] = (
    "_raise_exception_record",
    "_raise_object_class_name",
    "_raise_object_mode",
    "_raise_object_ownership",
    "_resolved_exception_ctor",
)


class HirRaiseMetadataTests(unittest.TestCase):
    """验证 raise producer 与 lowering 共享的显式 HIR 契约。"""

    def test_name_reference_declares_exception_constructor(self) -> None:
        """异常类名引用应显式保存已解析构造函数。"""

        constructor = HirFunction(name="Error____init__")
        expression = HirNameRef(name="Error")

        self.assertIsNone(expression.resolved_exception_constructor)
        expression.resolved_exception_constructor = constructor

        self.assertIs(expression.resolved_exception_constructor, constructor)

    def test_raise_metadata_defaults_do_not_change_node_construction(self) -> None:
        """现有 HirRaise 构造方式应得到无附加语义的默认 metadata。"""

        statement = HirRaise(expr=HirNameRef(name="ValueError"))

        self.assertFalse(statement.raise_metadata.is_exception_record)
        self.assertIsNone(statement.raise_metadata.object_class_name)
        self.assertIsNone(statement.raise_metadata.object_mode)

    def test_raise_metadata_is_slots_data_model(self) -> None:
        """固定字段模型不得退化为可动态注入属性的字典对象。"""

        metadata = HirRaiseMetadata(
            is_exception_record=True,
            object_class_name="OwnedError",
            object_mode="value",
        )

        self.assertNotIn("__dict__", type(metadata).__dict__)
        self.assertEqual(
            ("is_exception_record", "object_class_name", "object_mode"),
            tuple(field.name for field in fields(HirRaiseMetadata)),
        )

    def test_legacy_raise_markers_are_absent_from_production_sources(self) -> None:
        """旧动态 marker 不得残留在 HIR、MIR 或 codegen 生产代码中。"""

        source = "\n".join(
            path.read_text(encoding="utf-8")
            for package in ("cyc/hir", "cyc/mir", "cyc/codegen")
            for path in (_ROOT / package).rglob("*.py")
        )

        for marker in _LEGACY_MARKERS:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, source)


if __name__ == "__main__":
    _ = unittest.main()
