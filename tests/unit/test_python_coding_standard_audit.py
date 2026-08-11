"""Python 结构规范审计器的单元测试。"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from tools._python_coding_standard_audit import (
    CodingStandardFinding,
    CodingStandardPolicy,
    audit_python_coding_standard,
    coding_standard_policy_from_json,
)


class PythonCodingStandardAuditTests(unittest.TestCase):
    """验证规范库存和只减不增 policy。"""

    def test_scanner_finds_updated_standard_violations(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module_path = root / "cyc" / "hir" / "sample.py"
            module_path.parent.mkdir(parents=True)
            source = "\n".join(
                (
                    "'''旧式文档。'''",
                    "class PublicThing:",
                    "    def run(self, value):",
                    "        setattr(value, '_state', 1)",
                    "        return getattr(value, '_state', None)",
                )
            )
            _ = module_path.write_text(
                source + "\n",
                encoding="utf-8",
            )

            result = audit_python_coding_standard(root)
            codes = {finding.code for finding in result.findings}

            self.assertIn("missing-all", codes)
            self.assertIn("triple-single-docstring", codes)
            self.assertIn("missing-public-docstring", codes)
            self.assertIn("missing-parameter-annotation", codes)
            self.assertIn("missing-return-annotation", codes)
            self.assertIn("dynamic-setattr", codes)
            self.assertIn("dynamic-getattr", codes)

    def test_policy_allows_exact_baseline_and_rejects_expansion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module_path = root / "cyc" / "mir" / "sample.py"
            module_path.parent.mkdir(parents=True)
            source = "\n".join(
                (
                    '"""示例。"""',
                    "__all__: list[str] = []",
                    "def _probe(value: object) -> object:",
                    "    return getattr(value, '_state', None)",
                )
            )
            _ = module_path.write_text(
                source + "\n",
                encoding="utf-8",
            )
            baseline = audit_python_coding_standard(root)
            policy = CodingStandardPolicy(schema_version=1, allowed=baseline.findings)

            self.assertTrue(audit_python_coding_standard(root, policy=policy).passed)

            _ = module_path.write_text(
                module_path.read_text(encoding="utf-8")
                + "\ndef _probe_again(value: object) -> object:\n"
                + "    return getattr(value, '_state', None)\n",
                encoding="utf-8",
            )

            expanded = audit_python_coding_standard(root, policy=policy)
            self.assertFalse(expanded.passed)
            self.assertTrue(
                any("new dynamic-getattr" in violation for violation in expanded.violations)
            )

    def test_policy_allows_removing_existing_findings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module_path = root / "cyc" / "codegen" / "sample.py"
            module_path.parent.mkdir(parents=True)
            source = "\n".join(
                (
                    '"""示例。"""',
                    "__all__: list[str] = []",
                    "def _probe(value: object) -> bool:",
                    "    return hasattr(value, '_state')",
                )
            )
            _ = module_path.write_text(
                source + "\n",
                encoding="utf-8",
            )
            baseline = audit_python_coding_standard(root)
            policy = CodingStandardPolicy(schema_version=1, allowed=baseline.findings)

            _ = module_path.write_text(
                '"""示例。"""\n__all__: list[str] = []\n',
                encoding="utf-8",
            )

            self.assertTrue(audit_python_coding_standard(root, policy=policy).passed)

    def test_scanner_finds_private_import_and_external_field_injection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module_path = root / "cyc" / "mir" / "sample.py"
            module_path.parent.mkdir(parents=True)
            source = "\n".join(
                (
                    '"""示例。"""',
                    "from cyc.hir.other import _private_helper",
                    "__all__: list[str] = []",
                    "def _inject(target: object) -> None:",
                    "    target._state = _private_helper()",
                )
            )
            _ = module_path.write_text(
                source + "\n",
                encoding="utf-8",
            )

            result = audit_python_coding_standard(root)
            codes = {finding.code for finding in result.findings}

            self.assertIn("cross-module-private-import", codes)
            self.assertIn("external-private-attribute-write", codes)

    def test_policy_json_requires_positive_counts(self) -> None:
        payload = {
            "schema_version": 1,
            "findings": [
                {
                    "code": "missing-all",
                    "module": "cyc.hir.sample",
                    "scope": "<module>",
                    "detail": "__all__",
                    "count": 0,
                }
            ],
        }

        with self.assertRaisesRegex(ValueError, "positive integer"):
            _ = coding_standard_policy_from_json(payload)

    def test_policy_json_accepts_compact_finding_rows(self) -> None:
        payload = {
            "schema_version": 1,
            "findings": [
                ["missing-all", "cyc.hir.sample", "<module>", "__all__", 2]
            ],
        }

        policy = coding_standard_policy_from_json(payload)
        finding = CodingStandardFinding(
            code="missing-all",
            module="cyc.hir.sample",
            scope="<module>",
            detail="__all__",
        )

        self.assertEqual(2, policy.allowed[finding])

    def test_finding_json_is_stable(self) -> None:
        finding = CodingStandardFinding(
            code="missing-all",
            module="cyc.hir.sample",
            scope="<module>",
            detail="__all__",
        )

        self.assertEqual(
            {
                "code": "missing-all",
                "module": "cyc.hir.sample",
                "scope": "<module>",
                "detail": "__all__",
                "count": 2,
            },
            finding.as_json(count=2),
        )


if __name__ == "__main__":
    _ = unittest.main()
