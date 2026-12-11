"""Unit tests for the Python structural standard auditor."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.python_coding_standard_audit import (
    CodingStandardFinding,
    CodingStandardPolicy,
    audit_python_coding_standard,
    coding_standard_policy_from_json,
)


class PythonCodingStandardAuditTests(unittest.TestCase):
    """Verify the standard inventory and ratchet-only policy."""

    def test_scanner_finds_updated_standard_violations(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module_path = root / "cyc" / "hir" / "sample.py"
            module_path.parent.mkdir(parents=True)
            source = _source_lines(
                "'''旧式文档。'''",
                "class PublicThing:",
                "    def run(self, value):",
                "        setattr(value, '_state', 1)",
                "        return getattr(value, '_state', None)",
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
            source = _source_lines(
                '"""示例。"""',
                "__all__: list[str] = []",
                "def _probe(value: object) -> object:",
                "    return getattr(value, '_state', None)",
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
                any(
                    "new dynamic-getattr" in violation
                    for violation in expanded.violations
                )
            )

    def test_policy_allows_removing_existing_findings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module_path = root / "cyc" / "codegen" / "sample.py"
            module_path.parent.mkdir(parents=True)
            source = _source_lines(
                '"""示例。"""',
                "__all__: list[str] = []",
                "def _probe(value: object) -> bool:",
                "    return hasattr(value, '_state')",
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
            source = _source_lines(
                '"""示例。"""',
                "from cyc.hir.other import _private_helper",
                "__all__: list[str] = []",
                "def _inject(target: object) -> None:",
                "    target._state = _private_helper()",
            )
            _ = module_path.write_text(
                source + "\n",
                encoding="utf-8",
            )

            result = audit_python_coding_standard(root)
            codes = {finding.code for finding in result.findings}

            self.assertIn("cross-module-private-import", codes)
            self.assertIn("external-private-attribute-write", codes)

    def test_scanner_finds_private_module_and_star_imports(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module_path = root / "cyc" / "hir" / "sample.py"
            module_path.parent.mkdir(parents=True)
            source = _source_lines(
                '"""示例。"""',
                "from cyc.hir._private_helpers import *",
                "__all__: list[str] = []",
            )
            _ = module_path.write_text(source + "\n", encoding="utf-8")

            result = audit_python_coding_standard(root)
            codes = {finding.code for finding in result.findings}

            self.assertIn("cross-module-private-module-import", codes)
            self.assertIn("star-import", codes)

    def test_scanner_requires_literal_public_all_exports(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "cyc" / "hir"
            package.mkdir(parents=True)
            _ = (package / "private_export.py").write_text(
                _source_lines(
                    '"""示例。"""',
                    '__all__: list[str] = ["_private_helper"]',
                )
                + "\n",
                encoding="utf-8",
            )
            _ = (package / "computed_export.py").write_text(
                _source_lines(
                    '"""示例。"""',
                    "__all__: list[str] = list[str]()",
                )
                + "\n",
                encoding="utf-8",
            )

            result = audit_python_coding_standard(root)
            codes = {finding.code for finding in result.findings}

            self.assertIn("private-name-in-all", codes)
            self.assertIn("nonliteral-all", codes)

    def test_scanner_finds_mutable_defaults_and_unsafe_exception_handlers(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module_path = root / "cyc" / "mir" / "sample.py"
            module_path.parent.mkdir(parents=True)
            source = _source_lines(
                '"""示例。"""',
                "__all__: list[str] = []",
                "def _collect(values: list[int] = []) -> None:",
                "    try:",
                "        _ = values[0]",
                "    except:",
                "        pass",
                "def _probe() -> None:",
                "    try:",
                "        raise RuntimeError",
                "    except Exception:",
                "        ...",
                "def _convert() -> None:",
                "    try:",
                "        raise ValueError",
                "    except ValueError:",
                "        raise RuntimeError",
            )
            _ = module_path.write_text(source + "\n", encoding="utf-8")

            result = audit_python_coding_standard(root)
            codes = {finding.code for finding in result.findings}

            self.assertIn("mutable-default-argument", codes)
            self.assertIn("bare-except", codes)
            self.assertIn("broad-exception-catch", codes)
            self.assertIn("silent-exception-handler", codes)
            self.assertIn("unlinked-exception-raise", codes)

    def test_scanner_requires_scoped_tool_ignores_with_chinese_reason(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module_path = root / "cyc" / "codegen" / "sample.py"
            module_path.parent.mkdir(parents=True)
            source = _source_lines(
                "# 第三方 stub 参数名必须保持调用端关键字兼容。",
                "# pyright: reportPrivateUsage=false",
                '"""示例。"""',
                "__all__: list[str] = []",
                "_value = 1  # type: ignore",
                "_safe = 2  # pyright: ignore[reportAssignmentType] 外部库类型错误",
                "_unsafe = 3  # pyright: ignore[reportAssignmentType]",
            )
            _ = module_path.write_text(source + "\n", encoding="utf-8")

            result = audit_python_coding_standard(root)
            findings = {
                (finding.code, finding.detail): count
                for finding, count in result.findings.items()
            }

            self.assertEqual(1, findings[("unexplained-tool-ignore", "pyright")])
            self.assertEqual(1, findings[("broad-tool-ignore", "pyright")])
            self.assertEqual(
                1,
                findings[("unexplained-tool-ignore", "type: ignore")],
            )
            self.assertEqual(1, findings[("broad-tool-ignore", "type: ignore")])

    def test_line_width_exempts_only_justified_narrow_tool_directives(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            module_path = root / "cyc" / "codegen" / "sample.py"
            module_path.parent.mkdir(parents=True)
            directive_only_overflow = (
                "_value = target._private_member_with_a_really_long_name_for_contract_testing  "
                "# pyright: ignore[reportPrivateUsage] 跨模块测试合同"
            )
            overlong_code_prefix = (
                "_other = "
                + "a" * 100
                + "  # pyright: ignore[reportPrivateUsage] 跨模块测试合同"
            )
            self.assertGreater(len(directive_only_overflow), 100)
            self.assertGreater(len(overlong_code_prefix.split("#", maxsplit=1)[0]), 100)
            _ = module_path.write_text(
                _source_lines(
                    '"""示例。"""',
                    "__all__: list[str] = []",
                    directive_only_overflow,
                    overlong_code_prefix,
                )
                + "\n",
                encoding="utf-8",
            )

            result = audit_python_coding_standard(root)
            line_width_counts = [
                count
                for finding, count in result.findings.items()
                if finding.code == "line-too-long"
            ]

            self.assertEqual([1], line_width_counts)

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
            "findings": [["missing-all", "cyc.hir.sample", "<module>", "__all__", 2]],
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


def _source_lines(*lines: str) -> str:
    return "\n".join(lines)


if __name__ == "__main__":
    _ = unittest.main()
