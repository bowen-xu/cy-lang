"""Value codegen boundary and static contract regression tests."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.codegen.value_codegen_host import ValueCodegenHost
from cyc.codegen.values import LLVMValueCodegenMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_CODEGEN_ROOT: Final[Path] = _ROOT / "cyc" / "codegen"
_FAMILY_MODULES: Final[frozenset[str]] = frozenset(
    {
        "cyc.codegen.value_codegen_contracts",
        "cyc.codegen.value_codegen_host",
        "cyc.codegen.values",
    }
)


class ValueCodegenStructureTests(unittest.TestCase):
    """Verify that value codegen collaborates only through explicit backend and host contracts."""

    def test_family_is_absent_from_import_sccs(self) -> None:
        """Verify that the value codegen family does not belong to an import SCC."""

        result = audit_compiler_dependencies(_ROOT)
        family_sccs = tuple(
            scc for scc in result.sccs if _FAMILY_MODULES.intersection(scc.members)
        )
        self.assertEqual((), family_sccs)

    def test_runtime_host_is_empty_and_does_not_shadow_mixin(self) -> None:
        """Verify that the runtime host contains no static capability implementations."""

        runtime_capabilities = {
            name
            for name in ValueCodegenHost.__dict__
            if not (name.startswith("__") and name.endswith("__"))
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertIs(ValueCodegenHost, LLVMValueCodegenMixin.__mro__[1])

    def test_family_uses_no_dynamic_field_helpers(self) -> None:
        """Verify that production implementations no longer probe backend or stage-private fields."""

        for filename in ("values.py", "value_codegen_contracts.py"):
            tree = ast.parse(
                (_CODEGEN_ROOT / filename).read_text(encoding="utf-8"),
                filename=filename,
            )
            dynamic_calls = {
                node.func.id
                for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in {"getattr", "hasattr", "setattr"}
            }
            with self.subTest(filename=filename):
                self.assertEqual(set(), dynamic_calls)

    def test_family_has_no_python_standard_findings(self) -> None:
        """Verify that the value codegen family complies with the project Python standard."""

        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY_MODULES
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
