"""Inventory audit tests for ad hoc contracts in the Cy compiler."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.cyc_adhoc_audit import (
    AdhocAuditBaseline,
    audit_cyc_adhoc_contracts,
    baseline_from_json,
)


class CycAdhocAuditTests(unittest.TestCase):
    """Verify AST rules, generated file exclusions, and decreasing baseline."""

    def test_detects_semantic_contract_categories(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_path = root / "cyc" / "hir" / "semantic_analysis" / "sample.py"
            source_path.parent.mkdir(parents=True)
            source_path.write_text(
                """
def probe(self, actual_type, expected_type, symbol):
    metadata = getattr(self, "_resolved_imports", None)
    complete_call_args = getattr(self, "_complete_call_args", None)
    if repr(actual_type) == repr(expected_type):
        return getattr(self, "_type_needs_cleanup", lambda _type: False)(actual_type)
    if symbol.startswith("print__va_"):
        return True
    try:
        return False
    except Exception:
        return False
""",
                encoding="utf-8",
            )

            result = audit_cyc_adhoc_contracts(root)

        self.assertEqual(
            {
                "broad_semantic_exception": 1,
                "dynamic_hir_metadata_read": 1,
                "mangled_name_semantic_parse": 1,
                "repr_type_semantic_decision": 2,
                "silent_capability_fallback": 2,
            },
            result.rule_counts(),
        )

    def test_excludes_generated_sources(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            generated = root / "cyc" / "grammar" / "antlr" / "Generated.py"
            generated.parent.mkdir(parents=True)
            generated.write_text(
                "if repr(actual_type) == repr(expected_type): pass\n",
                encoding="utf-8",
            )

            result = audit_cyc_adhoc_contracts(root)

        self.assertEqual({}, result.rule_counts())

    def test_classifies_controlled_raw_name_boundaries(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            runtime_policy = root / "cyc" / "support_runtime_policy.py"
            runtime_policy.parent.mkdir(parents=True)
            runtime_policy.write_text(
                'is_runtime = name.startswith("__cy_typeinfo_")\n',
                encoding="utf-8",
            )
            globals_policy = root / "cyc" / "mir" / "globals.py"
            globals_policy.parent.mkdir(parents=True)
            globals_policy.write_text(
                'is_reserved = name.startswith("__")\n',
                encoding="utf-8",
            )

            result = audit_cyc_adhoc_contracts(root)

        self.assertEqual(
            {
                "raw_abi_symbol_namespace_boundary": 1,
                "reserved_source_name_policy": 1,
            },
            result.rule_counts(),
        )

    def test_detects_codegen_type_string_comparison_without_llvm_name(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_path = root / "cyc" / "codegen" / "sample.py"
            source_path.parent.mkdir(parents=True)
            source_path.write_text(
                "same = str(value.type) == str(target_type)\n",
                encoding="utf-8",
            )

            result = audit_cyc_adhoc_contracts(root)

        self.assertEqual(
            {"str_llvm_type_semantic_decision": 2},
            result.rule_counts(),
        )

    def test_baseline_rejects_growth_and_reports_removed_inventory(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_path = root / "cyc" / "hir" / "sample.py"
            source_path.parent.mkdir(parents=True)
            source_path.write_text(
                "same = repr(actual_type) == repr(expected_type)\n",
                encoding="utf-8",
            )
            baseline = AdhocAuditBaseline(
                schema_version=1,
                reasons={"repr_type_semantic_decision": "migration"},
                path_counts={
                    "repr_type_semantic_decision": {
                        "cyc/hir/sample.py": 2,
                        "cyc/hir/removed.py": 1,
                    }
                },
            )

            result = audit_cyc_adhoc_contracts(root, baseline=baseline)
            source_path.write_text(
                """
first = repr(actual_type) == repr(expected_type)
second = repr(actual_type) == repr(required_type)
""",
                encoding="utf-8",
            )
            grown = audit_cyc_adhoc_contracts(root, baseline=baseline)

        self.assertTrue(result.passed)
        self.assertEqual({"repr_type_semantic_decision": 1}, result.resolved_counts)
        self.assertFalse(grown.passed)
        self.assertIn("grew from 2 to 4", grown.violations[0])

    def test_checked_in_baseline_matches_current_inventory(self) -> None:
        root = Path(__file__).resolve().parents[2]
        payload = json.loads(
            (root / "tools" / "cyc_adhoc_contracts_baseline.json").read_text(encoding="utf-8")
        )

        result = audit_cyc_adhoc_contracts(root, baseline=baseline_from_json(payload))

        self.assertTrue(result.passed, result.violations)


if __name__ == "__main__":
    unittest.main()
