"""HIR contract tests for exception syntax features."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from cyc.features.exceptions import (
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_OBJECT_TYPE_NAME,
    EXCEPTION_RECORD_FIELDS,
    EXCEPTION_RECORD_TYPE_NAME,
    ExceptionValueField,
    exception_object_field,
    exception_object_field_index,
    exception_object_field_type,
    exception_object_value_type,
    exception_record_field,
    exception_record_field_index,
    exception_record_field_type,
    exception_record_value_type,
    is_exception_object_type,
    is_exception_record_type,
)
from cyc.hir.nodes import HirPrimitiveType, HirUnresolvedType, HirUrefType, PrimitiveKind
from cyc.mir import exception_abi as mir_exception_abi

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_HIR_EXCEPTION_CONSUMERS: tuple[str, ...] = (
    "exceptions.py",
    "expression_forms.py",
    "expressions.py",
    "flow.py",
    "name_resolution_statements.py",
    "refs.py",
)


def _mir_imports(source_path: Path) -> tuple[str, ...]:
    """Return static imports in the module that point to the MIR layer."""

    tree = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
    imported_modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module is not None and node.module.startswith("cyc.mir"):
                imported_modules.append(node.module)
        elif isinstance(node, ast.Import):
            imported_modules.extend(
                alias.name for alias in node.names if alias.name.startswith("cyc.mir")
            )
    return tuple(imported_modules)


class ExceptionFeatureContractTests(unittest.TestCase):
    """Verify the exception HIR value model and MIR compatibility facade."""

    def test_nominal_value_types_have_stable_names(self) -> None:
        """Exception objects and catch records should use stable, distinct nominal types."""

        object_type = exception_object_value_type()
        record_type = exception_record_value_type()

        self.assertEqual(object_type.name, EXCEPTION_OBJECT_TYPE_NAME)
        self.assertEqual(record_type.name, EXCEPTION_RECORD_TYPE_NAME)
        self.assertTrue(is_exception_object_type(object_type))
        self.assertFalse(is_exception_object_type(record_type))
        self.assertTrue(is_exception_record_type(record_type))
        self.assertFalse(is_exception_record_type(object_type))
        self.assertFalse(is_exception_record_type(HirUnresolvedType(name="Other")))
        self.assertFalse(is_exception_record_type(None))

    def test_object_and_record_fields_preserve_semantic_layout(self) -> None:
        """Field lookups should preserve existing names, ordering, and HIR types."""

        self.assertEqual(
            [field.name for field in EXCEPTION_OBJECT_FIELDS],
            ["type_id", "message", "payload"],
        )
        self.assertEqual(
            [field.name for field in EXCEPTION_RECORD_FIELDS],
            ["message", "type_id", "payload"],
        )
        self.assertEqual(exception_object_field_index("type_id"), 0)
        self.assertEqual(exception_record_field_index("type_id"), 1)
        self.assertIsNone(exception_object_field("unknown"))
        self.assertIsNone(exception_record_field("unknown"))
        self.assertIsNone(exception_object_field_type("unknown"))
        self.assertIsNone(exception_record_field_type("unknown"))

        type_id_type = exception_object_field_type("type_id")
        message_type = exception_object_field_type("message")
        payload_type = exception_object_field_type("payload")
        self.assertIsInstance(type_id_type, HirPrimitiveType)
        self.assertEqual(type_id_type.kind, PrimitiveKind.INT64)
        self.assertIsInstance(message_type, HirPrimitiveType)
        self.assertEqual(message_type.kind, PrimitiveKind.STR)
        self.assertIsInstance(payload_type, HirUrefType)

        for field_name in ("message", "type_id", "payload"):
            self.assertIs(
                exception_record_field_type(field_name),
                exception_object_field_type(field_name),
            )

    def test_mir_exception_abi_reexports_existing_public_contract(self) -> None:
        """Legacy MIR import paths should continue exporting the same exception field model."""

        self.assertIs(mir_exception_abi.EXCEPTION_OBJECT_FIELDS, EXCEPTION_OBJECT_FIELDS)
        self.assertIs(mir_exception_abi.EXCEPTION_RECORD_FIELDS, EXCEPTION_RECORD_FIELDS)
        self.assertIs(mir_exception_abi.ExceptionAbiField, ExceptionValueField)
        self.assertIs(mir_exception_abi.exception_object_field, exception_object_field)
        self.assertIs(mir_exception_abi.exception_record_field, exception_record_field)

    def test_hir_exception_consumers_do_not_import_mir(self) -> None:
        """Exception HIR consumers must not back-depend on MIR lowering modules."""

        semantic_root = _PROJECT_ROOT / "cyc" / "hir" / "semantic_analysis"
        violations = {
            filename: imports
            for filename in _HIR_EXCEPTION_CONSUMERS
            if (imports := _mir_imports(semantic_root / filename))
        }

        self.assertEqual(violations, {})


if __name__ == "__main__":
    unittest.main()
