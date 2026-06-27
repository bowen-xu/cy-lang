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
        self.assertRegex(result.stdout, r"complete: (true|false)")
        self.assertIn("verified progress:", result.stdout)
        self.assertIn("producer_ir_import_time_isolated: true", result.stdout)
        self.assertIn("remaining major gaps:", result.stdout)
        if "complete: true" in result.stdout:
            self.assertIn("  none", result.stdout)
        else:
            self.assertIn("in_process_executable_linker", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_lljit_status_json_uses_real_cy_entrypoint(self):
        result = self._run_status("--json")

        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertIsInstance(data["completion"]["complete"], bool)
        self.assertIn("runtime_backend_ready", data["gates"])
        self.assertTrue(data["gates"]["producer_ir_import_time_isolated"])
        self.assertTrue(data["producer_ir_import_time_isolation"]["clean"])
        self.assertIn("blockers", data["completion"])
        if data["completion"]["complete"]:
            self.assertEqual(data["completion"]["blockers"], [])
        else:
            self.assertIn(
                "in_process_shared_library_linker",
                {blocker["gap"] for blocker in data["completion"]["blockers"]},
            )

    def test_lljit_status_enforce_complete_fails_until_blockers_are_cleared(self):
        result = self._run_status("--enforce-complete")

        if "complete: true" in result.stdout:
            self.assertEqual(result.returncode, 0, result.stdout)
            self.assertIn("remaining major gaps:", result.stdout)
            self.assertIn("  none", result.stdout)
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("complete: false", result.stdout)
            self.assertIn("in_process_executable_linker", result.stdout)
            self.assertIn("hint:", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_lljit_status_producer_plan_prints_top_codegen_files(self):
        result = self._run_status("--producer-plan", "--producer-plan-top-files", "2")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Producer IR shim migration plan:", result.stdout)
        self.assertIn("Total uses: 0", result.stdout)
        self.assertIn("Files: 0", result.stdout)
        self.assertNotIn("producer_codegen:", result.stdout)
        self.assertNotIn("tests: 369", result.stdout)
        self.assertNotIn("tooling: 123", result.stdout)
        self.assertIn("Factory boundary methods: 90", result.stdout)
        self.assertIn("Factory boundary methods by migration group:", result.stdout)
        self.assertIn("provider: 1 (_get_ir_backend)", result.stdout)
        self.assertIn("Factory boundary C++ targets:", result.stdout)
        self.assertIn("_append_basic_block: llvm::BasicBlock::Create(context, name, function)", result.stdout)
        self.assertIn("_current_block: llvm::IRBuilder<>::GetInsertBlock()", result.stdout)
        self.assertIn("_current_function: llvm::IRBuilder<>::GetInsertBlock()->getParent()", result.stdout)
        self.assertIn("_block_is_terminated: llvm::BasicBlock::getTerminator() != nullptr", result.stdout)
        self.assertIn("_block_name: llvm::BasicBlock::getName()", result.stdout)
        self.assertIn("_branch: llvm::IRBuilder<>::CreateBr(target_block)", result.stdout)
        self.assertIn(
            "_cbranch: llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)",
            result.stdout,
        )
        self.assertIn("_ret: llvm::IRBuilder<>::CreateRet(value)", result.stdout)
        self.assertIn("_ret_void: llvm::IRBuilder<>::CreateRetVoid()", result.stdout)
        self.assertIn("_unreachable: llvm::IRBuilder<>::CreateUnreachable()", result.stdout)
        self.assertIn("_gep_value: llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)", result.stdout)
        self.assertIn("_create_function: llvm::Function::Create", result.stdout)
        self.assertIn("_function_type_arg_types: llvm::FunctionType::params() iteration", result.stdout)
        self.assertIn("_function_type_return_type: llvm::FunctionType::getReturnType()", result.stdout)
        self.assertIn("_function_args: llvm::Function::args() iteration", result.stdout)
        self.assertIn("_function_arg_types: llvm::Function::getFunctionType()->params() iteration", result.stdout)
        self.assertIn("_function_return_type: llvm::Function::getFunctionType()->getReturnType()", result.stdout)
        self.assertIn("_get_global: llvm::Module::getNamedValue(name) with required-symbol error handling", result.stdout)
        self.assertIn("_find_global: llvm::Module::getNamedValue(name)", result.stdout)
        self.assertIn("_module_ir: llvm::Module::print(raw_string_ostream)", result.stdout)
        self.assertIn("_set_module_triple: llvm::Module::setTargetTriple(triple)", result.stdout)
        self.assertIn("_set_linkage: llvm::GlobalValue::setLinkage(linkage)", result.stdout)
        self.assertIn("_set_global_constant: llvm::GlobalVariable::setConstant(is_constant)", result.stdout)
        self.assertIn("_set_initializer: llvm::GlobalVariable::setInitializer(initializer)", result.stdout)
        self.assertIn("_ir_builder_at: llvm::IRBuilder<> builder(block)", result.stdout)
        self.assertIn("Provider contract methods: 88", result.stdout)
        self.assertIn("Provider contract methods by migration group:", result.stdout)
        self.assertIn("Provider contract C++ targets:", result.stdout)
        self.assertIn("append_basic_block: llvm::BasicBlock::Create(context, name, function)", result.stdout)
        self.assertIn("builder_current_block: llvm::IRBuilder<>::GetInsertBlock()", result.stdout)
        self.assertIn("builder_current_function: llvm::IRBuilder<>::GetInsertBlock()->getParent()", result.stdout)
        self.assertIn("block_is_terminated: llvm::BasicBlock::getTerminator() != nullptr", result.stdout)
        self.assertIn("block_name: llvm::BasicBlock::getName()", result.stdout)
        self.assertIn("builder_branch: llvm::IRBuilder<>::CreateBr(target_block)", result.stdout)
        self.assertIn(
            "builder_conditional_branch: llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)",
            result.stdout,
        )
        self.assertIn("builder_return: llvm::IRBuilder<>::CreateRet(value)", result.stdout)
        self.assertIn("builder_return_void: llvm::IRBuilder<>::CreateRetVoid()", result.stdout)
        self.assertIn("builder_unreachable: llvm::IRBuilder<>::CreateUnreachable()", result.stdout)
        self.assertIn("bitcast_value: llvm::ConstantExpr::getBitCast(value, target_type)", result.stdout)
        self.assertIn("gep_value: llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)", result.stdout)
        self.assertIn("function: llvm::Function::Create(function_type, linkage, name, module)", result.stdout)
        self.assertIn("function_type_arg_types: llvm::FunctionType::params() iteration", result.stdout)
        self.assertIn("function_type_return_type: llvm::FunctionType::getReturnType()", result.stdout)
        self.assertIn("function_args: llvm::Function::args() iteration", result.stdout)
        self.assertIn("function_arg_types: llvm::Function::getFunctionType()->params() iteration", result.stdout)
        self.assertIn("function_return_type: llvm::Function::getFunctionType()->getReturnType()", result.stdout)
        self.assertIn("get_global: llvm::Module::getNamedValue(name) with required-symbol error handling", result.stdout)
        self.assertIn("find_global: llvm::Module::getNamedValue(name)", result.stdout)
        self.assertIn("module_ir: llvm::Module::print(raw_string_ostream)", result.stdout)
        self.assertIn("set_module_triple: llvm::Module::setTargetTriple(triple)", result.stdout)
        self.assertIn("set_linkage: llvm::GlobalValue::setLinkage(linkage)", result.stdout)
        self.assertIn("set_global_constant: llvm::GlobalVariable::setConstant(is_constant)", result.stdout)
        self.assertIn("set_initializer: llvm::GlobalVariable::setInitializer(initializer)", result.stdout)
        self.assertNotIn("cyc/codegen/llvmlite_ir_provider.py", result.stdout)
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
        self.assertIn("cxx_standard_library:", result.stdout)
        self.assertIn("clang_rt_osx_library:", result.stdout)
        self.assertIn("support_runtime_archive_found:", result.stdout)
        self.assertIn("planned_args:", result.stdout)
        self.assertIn("ld64.lld", result.stdout)
        self.assertIn("strict_no_external_linker", result.stdout)
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
