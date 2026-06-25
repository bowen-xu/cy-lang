import json
import os
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
CY = str(ROOT / "cy")


class LLJITStatusCLIIntegrationTests(unittest.TestCase):
    def _run_status(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        return subprocess.run(
            [CY, "lljit-status", *args],
            cwd=str(ROOT),
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )

    def test_lljit_status_human_summary_uses_real_cy_entrypoint(self):
        result = self._run_status()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Cy LLJIT migration status", result.stdout)
        self.assertIn("complete: false", result.stdout)
        self.assertIn("verified progress:", result.stdout)
        self.assertIn("producer_ir_import_time_isolated: true", result.stdout)
        self.assertIn("remaining major gaps:", result.stdout)
        self.assertIn("producer_codegen_llvmlite_ir_shim", result.stdout)
        self.assertIn("in_process_executable_linker", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_lljit_status_json_uses_real_cy_entrypoint(self):
        result = self._run_status("--json")

        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertFalse(data["completion"]["complete"])
        self.assertIn("runtime_backend_ready", data["gates"])
        self.assertTrue(data["gates"]["producer_ir_import_time_isolated"])
        self.assertTrue(data["producer_ir_import_time_isolation"]["clean"])
        self.assertIn("blockers", data["completion"])
        self.assertIn(
            "in_process_shared_library_linker",
            {blocker["gap"] for blocker in data["completion"]["blockers"]},
        )

    def test_lljit_status_enforce_complete_fails_until_blockers_are_cleared(self):
        result = self._run_status("--enforce-complete")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("complete: false", result.stdout)
        self.assertIn("in_process_executable_linker", result.stdout)
        self.assertIn("hint:", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_lljit_status_producer_plan_prints_top_codegen_files(self):
        result = self._run_status("--producer-plan", "--producer-plan-top-files", "2")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Producer IR shim migration plan:", result.stdout)
        self.assertIn("producer_codegen: 15", result.stdout)
        self.assertIn("Factory boundary methods: 18", result.stdout)
        self.assertIn("Factory boundary methods by migration group:", result.stdout)
        self.assertIn("provider: 1 (_get_ir_backend)", result.stdout)
        self.assertIn("Factory boundary C++ targets:", result.stdout)
        self.assertIn("_create_function: llvm::Function::Create", result.stdout)
        self.assertIn("_ir_builder_at: llvm::IRBuilder<> builder(block)", result.stdout)
        self.assertIn("Provider contract methods: 15", result.stdout)
        self.assertIn("Provider contract methods by migration group:", result.stdout)
        self.assertIn("Provider contract C++ targets:", result.stdout)
        self.assertIn("function: llvm::Function::Create(function_type, linkage, name, module)", result.stdout)
        self.assertIn("cyc/codegen/llvmlite_ir_provider.py: 15 uses, primary_group=type", result.stdout)
        self.assertNotIn("cyc/codegen/types.py", result.stdout)
        self.assertNotIn("cyc/codegen/type_predicates.py", result.stdout)
        self.assertNotIn("cyc/codegen/eh.py: 1 uses", result.stdout)
        self.assertNotIn("cyc/codegen/values.py: 1 uses", result.stdout)
        self.assertNotIn("cyc/codegen/variant.py: 13 uses", result.stdout)
        self.assertNotIn("cyc/codegen/container_set.py: 17 uses", result.stdout)
        self.assertNotIn("cyc/codegen/container_cleanup.py: 17 uses", result.stdout)
        self.assertNotIn("cyc/codegen/objects.py: 19 uses", result.stdout)
        self.assertNotIn("cyc/codegen/vref.py: 25 uses", result.stdout)
        self.assertNotIn("cyc/codegen/container_dict.py: 29 uses", result.stdout)
        self.assertNotIn("cyc/codegen/memory.py: 30 uses", result.stdout)
        self.assertNotIn("cyc/codegen/numeric.py: 31 uses", result.stdout)
        self.assertNotIn("cyc/codegen/container_slice_cleanup.py: 31 uses", result.stdout)
        self.assertNotIn("cyc/codegen/eh.py: 33 uses", result.stdout)
        self.assertNotIn("cyc/codegen/vref_wrappers.py: 33 uses", result.stdout)
        self.assertNotIn("cyc/codegen/container_list.py: 39 uses", result.stdout)
        self.assertNotIn("cyc/codegen/calls.py: 43 uses", result.stdout)
        self.assertNotIn("cyc/codegen/values.py: 42 uses", result.stdout)
        self.assertNotIn("cyc/codegen/vref_tables.py: 44 uses", result.stdout)
        self.assertNotIn("cyc/codegen/container_utils.py: 44 uses", result.stdout)
        self.assertNotIn("cyc/codegen/inline_builtins.py: 54 uses", result.stdout)
        self.assertNotIn("cyc/codegen/vref_wrappers.py: 47 uses", result.stdout)
        self.assertNotIn("cyc/codegen/eh.py: 61 uses", result.stdout)
        self.assertNotIn("cyc/codegen/llvm_gen.py: 54 uses", result.stdout)
        self.assertNotIn("cyc/codegen/types.py: 51 uses", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_lljit_status_linker_details_prints_real_probe_details(self):
        result = self._run_status("--linker-details")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("in-process linker details:", result.stdout)
        self.assertIn("executable:", result.stdout)
        self.assertIn("shared-library:", result.stdout)
        self.assertIn("lld_headers_found:", result.stdout)
        self.assertIn("lld_link_libraries_found:", result.stdout)
        self.assertIn("support_runtime_archive_found:", result.stdout)
        self.assertIn("strict_no_external_linker", result.stdout)
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
