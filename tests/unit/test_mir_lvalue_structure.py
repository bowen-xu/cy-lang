"""MIR lvalue lowering 的依赖、宿主与所有权边界回归测试。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.mir.lower import MirLowerer
from cyc.mir.lvalue_host import LvalueLoweringHost
from cyc.mir.lvalues import LvalueLoweringMixin, LvalueLoweringOrchestrator
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_MIR_ROOT: Final[Path] = _ROOT / "cyc" / "mir"
_FAMILY_MODULES: Final[frozenset[str]] = frozenset(
    {"cyc.mir.lvalue_host", "cyc.mir.lvalues"}
)


class MirLvalueStructureTests(unittest.TestCase):
    """验证 lvalue lowering 只消费显式 HIR、MIR 与 host 契约。"""

    def test_family_is_absent_from_import_sccs(self) -> None:
        """验证 lvalue family 不属于 import SCC。"""

        result = audit_compiler_dependencies(_ROOT)
        family_sccs = tuple(
            scc for scc in result.sccs if _FAMILY_MODULES.intersection(scc.members)
        )
        self.assertEqual((), family_sccs)

    def test_runtime_host_is_empty_and_direct(self) -> None:
        """验证 runtime host 不遮蔽完整 lowerer 的能力实现。"""

        runtime_capabilities = {
            name
            for name in LvalueLoweringHost.__dict__
            if not (name.startswith("__") and name.endswith("__"))
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertNotIn(LvalueLoweringHost, LvalueLoweringMixin.__mro__)

    def test_lowerer_owns_lvalue_orchestrator_explicitly(self) -> None:
        """lvalue lowering 应由显式 collaborator 持有而非 root MRO。"""

        lowerer = MirLowerer()
        self.assertNotIn(LvalueLoweringMixin, MirLowerer.__mro__)
        self.assertIsInstance(
            lowerer._collaborators.lvalue,  # pyright: ignore[reportPrivateUsage]  # 窄 owner contract
            LvalueLoweringOrchestrator,
        )

    def test_implementation_uses_no_dynamic_field_helpers(self) -> None:
        """验证 lvalue lowering 不再动态探测 HIR/MIR 字段。"""

        path = _MIR_ROOT / "lvalues.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        dynamic_calls = {
            node.func.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in {"getattr", "hasattr", "setattr"}
        }
        self.assertEqual(set(), dynamic_calls)

    def test_family_has_no_python_standard_findings(self) -> None:
        """验证 lvalue family 满足项目 Python 编码规范。"""

        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY_MODULES
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
