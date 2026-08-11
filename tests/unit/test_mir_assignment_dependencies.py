"""MIR assignment feature 的静态依赖边界测试。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.hir.class_assignment import resolved_class_assign_function
from cyc.hir.nodes import HirAssign, HirFunction, HirLiteral, HirParam, HirVarDecl
from cyc.mir._assignment_lowering_contract import AssignmentLoweringContext
from cyc.mir.lower import MirLowerer
from tools._compiler_dependency_audit import audit_compiler_dependencies


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_ASSIGNMENT_FACADE: Final[str] = "cyc.mir.assignments"
_ASSIGNMENT_FACADE_PATH: Final[Path] = _ROOT / "cyc" / "mir" / "assignments.py"
_FRAGMENT_CONTRACTS: Final[frozenset[str]] = frozenset(
    {
        "AssignmentAndConstructorStateLoweringMixin",
        "AssignmentDestructorBeforeStoreLoweringMixin",
        "AssignmentDestructureAndReferenceLoweringMixin",
        "AssignmentTargetStorageLoweringMixin",
    }
)


class MirAssignmentDependencyTests(unittest.TestCase):
    """验证 assignment facade 与实现分片保持单向依赖。"""

    def test_assignment_facade_is_not_in_an_import_scc(self) -> None:
        """确认 assignment facade 不再属于非平凡 import SCC。"""

        result = audit_compiler_dependencies(_ROOT)

        facade_sccs = tuple(
            scc for scc in result.sccs if _ASSIGNMENT_FACADE in scc.members
        )

        self.assertEqual((), facade_sccs)

    def test_facade_imports_only_public_fragment_contracts(self) -> None:
        """确认 facade 只组合公开的 fragment mixin。"""

        tree = ast.parse(
            _ASSIGNMENT_FACADE_PATH.read_text(encoding="utf-8"),
            filename=str(_ASSIGNMENT_FACADE_PATH),
        )

        fragment_imports = tuple(
            imported.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith("_assignment_lowering_")
            for imported in node.names
        )

        self.assertEqual(_FRAGMENT_CONTRACTS, frozenset(fragment_imports))
        self.assertFalse(
            tuple(name for name in fragment_imports if name.startswith("_"))
        )

    def test_runtime_context_does_not_shadow_lowerer_capabilities(self) -> None:
        """确认运行时 context 不会在 MRO 中遮蔽 lowerer 能力。"""

        self.assertNotIn("_canonical_type", AssignmentLoweringContext.__dict__)
        self.assertEqual("cyc.mir.type_helpers", MirLowerer._canonical_type.__module__)
        self.assertEqual(
            "cyc.mir._cleanup_lowering_owned_value_destructors",
            MirLowerer._emit_tuple_destructor.__module__,
        )

    def test_class_assignment_metadata_is_explicit_on_all_owner_nodes(self) -> None:
        """确认 class assignment 生产者与消费者共享显式 HIR 字段。"""

        literal = HirLiteral(value=1, kind="int")
        statement = HirAssign(target=literal, value=literal)
        declaration = HirVarDecl(name="value")
        parameter = HirParam(name="value")
        function = HirFunction(name="Box____assign__")

        self.assertIsNone(resolved_class_assign_function(statement))
        self.assertEqual([], statement.class_assign_arguments)
        self.assertEqual([], declaration.class_assign_arguments)
        self.assertEqual([], parameter.class_assign_arguments)

        statement.class_assign_function = function
        self.assertIs(function, resolved_class_assign_function(statement))


if __name__ == "__main__":
    _ = unittest.main()
