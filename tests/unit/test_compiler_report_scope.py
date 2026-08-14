import unittest

from cyc.compiler import _attach_typeflow_report_modules
from cyc.hir.nodes import HirModule


class CompilerReportScopeTests(unittest.TestCase):
    def test_report_scope_ignores_unreachable_cache_modules_and_non_hir_values(self):
        entry = HirModule("entry")
        dependency = HirModule("dependency")
        unrelated = HirModule("unrelated")
        entry.module_metadata.resolved_import_modules = (dependency,)

        _attach_typeflow_report_modules(entry)

        self.assertEqual(
            (entry, dependency), entry.module_metadata.typeflow_report_modules
        )
        self.assertEqual(
            (entry, dependency), dependency.module_metadata.typeflow_report_modules
        )
        self.assertEqual((), unrelated.module_metadata.typeflow_report_modules)


if __name__ == "__main__":
    unittest.main()
