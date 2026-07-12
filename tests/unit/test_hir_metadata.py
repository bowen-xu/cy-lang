"""HIR 显式 metadata 模型测试。"""

from __future__ import annotations

import copy
import unittest

from cyc.hir.nodes import HirFunction, HirImport, HirModule


class HirMetadataTests(unittest.TestCase):
    """验证默认隔离、deepcopy 与稳定字段可见性。"""

    def test_provenance_is_explicit_and_isolated_per_node(self) -> None:
        left = HirFunction("left")
        right = HirFunction("right")

        left.provenance.origin_module_name = "left_module"

        self.assertEqual("left_module", left.provenance.origin_module_name)
        self.assertIsNone(right.provenance.origin_module_name)

    def test_import_and_module_metadata_are_explicit(self) -> None:
        imported = HirModule("dependency")
        import_decl = HirImport("dependency")
        module = HirModule("main", imports=[import_decl], body=[import_decl])

        import_decl.import_metadata.resolved_modules = (imported,)
        module.module_metadata.resolved_import_modules = (imported,)

        self.assertEqual((imported,), import_decl.import_metadata.resolved_modules)
        self.assertEqual((imported,), module.module_metadata.resolved_import_modules)

    def test_deepcopy_projects_stable_metadata(self) -> None:
        function = HirFunction("work")
        function.provenance.origin_module_name = "source"
        function.provenance.imported_dependency = True

        cloned = copy.deepcopy(function)

        self.assertEqual(function.provenance, cloned.provenance)
        self.assertIsNot(function.provenance, cloned.provenance)


if __name__ == "__main__":
    unittest.main()
