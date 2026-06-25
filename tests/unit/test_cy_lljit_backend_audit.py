import ast
import importlib
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cyc.codegen.ir_backend_registry import PRODUCER_BACKEND_ENV
from tools.audit_cy_lljit_backend import (
    BackendMigrationHit,
    CURRENT_ALLOWED_HITS,
    CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_IMPORTS,
    CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_SYMBOLS,
    CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS,
    format_producer_ir_migration_plan,
    format_migration_summary,
    current_allowed_inventory,
    cy_lljit_migration_status_dict,
    external_build_tool_hits,
    external_build_tool_summary_dict,
    external_build_tools_allowed,
    main as audit_main,
    migration_summary_dict,
    producer_ir_factory_methods,
    producer_ir_factory_migration_groups,
    producer_ir_factory_migration_groups_allowed,
    producer_ir_factory_migration_targets,
    producer_ir_factory_migration_targets_allowed,
    producer_ir_migration_plan_dict,
    producer_ir_provider_contract_methods,
    producer_ir_provider_migration_groups,
    producer_ir_provider_migration_groups_allowed,
    producer_ir_provider_migration_targets,
    producer_ir_provider_migration_targets_allowed,
    producer_ir_shim_exports,
    producer_ir_shim_exports_allowed,
    producer_ir_shim_factory_surface_only,
    producer_ir_shim_import_boundary_allowed,
    producer_ir_shim_import_summary_dict,
    producer_ir_import_time_isolation_dict,
    producer_ir_shim_migration_groups,
    producer_ir_shim_migration_groups_allowed,
    producer_ir_shim_migration_targets,
    producer_ir_shim_migration_targets_allowed,
    producer_ir_surface_allowed,
    producer_ir_surface_summary_dict,
    scan_producer_ir_shim_imports,
    scan_producer_ir_surface,
    scan_cy_lljit_backend_migration,
    scan_support_ir_cache_api_definitions,
    scan_support_ir_hot_path,
    scan_support_ir_file_references,
    support_ir_cache_api_definitions_allowed,
    support_ir_cache_api_summary_dict,
    support_ir_hot_path_allowed,
    support_ir_file_references_allowed,
    support_ir_file_reference_summary_dict,
    support_ir_hot_path_summary_dict,
)


def _top_level_defined_names(path: Path) -> set[str]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name != "*":
                    names.add(alias.asname or alias.name)
    return names


def _patched_capability_reports(*, runtime_available: bool, linker_available: bool) -> ExitStack:
    stack = ExitStack()
    stack.enter_context(
        patch(
            "tools.audit_cy_lljit_backend.producer_ir_import_time_isolation_dict",
            return_value={
                "clean": True,
                "targets": [
                    {
                        "module": "cyc.compiler",
                        "imported": True,
                        "error": None,
                        "loaded_forbidden_modules": [],
                        "clean": True,
                        "returncode": 0,
                        "stderr": "",
                    },
                    {
                        "module": "cyc.codegen.llvm_gen",
                        "imported": True,
                        "error": None,
                        "loaded_forbidden_modules": [],
                        "clean": True,
                        "returncode": 0,
                        "stderr": "",
                    },
                    {
                        "module": "cyc.codegen.ir_factory",
                        "imported": True,
                        "error": None,
                        "loaded_forbidden_modules": [],
                        "clean": True,
                        "returncode": 0,
                        "stderr": "",
                    },
                ],
                "forbidden_modules": [
                    "cyc.codegen.ir",
                    "cyc.codegen.llvmlite_ir_provider",
                    "llvmlite.ir",
                ],
                "leaked_modules": [],
                "failed_imports": [],
            },
        )
    )
    stack.enter_context(
        patch(
            "cyc.jit_backend.check_lljit_backend_capabilities",
            return_value=SimpleNamespace(
                available=runtime_available,
                runtime_symbols=runtime_available,
                runtime_metadata=runtime_available,
                eh_supported=True if runtime_available else False,
                eh_runtime_symbols=True if runtime_available else False,
                cy_runtime_eh=True if runtime_available else False,
                missing=() if runtime_available else ("lljit",),
                message="ok" if runtime_available else "missing lljit",
            ),
        )
    )
    linker_report = SimpleNamespace(
        available=linker_available,
        backend="lljit",
        missing=() if linker_available else ("in_process_lld",),
        message="ok" if linker_available else "in-process LLD unavailable",
        artifact_kind="executable",
        strict_no_external_linker=True,
        details={
            "lld_config_found": linker_available,
            "lld_headers_found": linker_available,
            "lld_link_libraries_found": linker_available,
        },
        diagnostic_hint="" if linker_available else "install LLD development files",
    )
    shared_report = SimpleNamespace(
        **{
            **linker_report.__dict__,
            "artifact_kind": "shared-library",
        }
    )
    stack.enter_context(
        patch(
            "cyc.build_backend.check_in_process_linker_capabilities",
            return_value=linker_report,
        )
    )
    stack.enter_context(
        patch(
            "cyc.build_backend.check_in_process_shared_library_linker_capabilities",
            return_value=shared_report,
        )
    )
    return stack


class CyLLJITBackendAuditTests(unittest.TestCase):
    def test_migration_status_reports_current_gates_and_major_gaps(self):
        root = Path(__file__).resolve().parents[2]

        with _patched_capability_reports(runtime_available=True, linker_available=False):
            status = cy_lljit_migration_status_dict(root)

        self.assertFalse(status["completion"]["complete"])
        self.assertEqual(status["source_audit"]["total"], 1)
        self.assertEqual(status["external_build_tools"]["total"], 0)
        self.assertTrue(status["gates"]["source_inventory_current"])
        self.assertTrue(status["gates"]["external_build_tools_clean"])
        self.assertTrue(status["gates"]["producer_ir_import_time_isolated"])
        self.assertTrue(status["gates"]["support_ir_clean"])
        self.assertTrue(status["gates"]["runtime_backend_ready"])
        self.assertTrue(status["gates"]["eh_available"])
        self.assertFalse(status["gates"]["executable_linker_available"])
        self.assertFalse(status["gates"]["shared_library_linker_available"])
        self.assertTrue(status["gates"]["blocked_by_lld"])
        self.assertEqual(
            status["producer_ir_shim_imports"]["by_scope"].get("producer_codegen", 0),
            0,
        )
        self.assertNotIn("cyc/codegen/llvmlite_ir_provider.py", status["producer_ir_shim_imports"]["by_path"])
        self.assertTrue(status["producer_ir_import_time_isolation"]["clean"])
        producer_backend = status["capabilities"]["producer_backend"]
        self.assertEqual(producer_backend["backend"], "llvmlite")
        self.assertEqual(producer_backend["cache_key"], "llvmlite-ir-provider")
        self.assertFalse(producer_backend["native_replacement"])
        self.assertEqual(producer_backend["missing"], ["native_ir_provider"])
        self.assertEqual(status["producer_ir_import_time_isolation"]["leaked_modules"], [])
        self.assertEqual(status["producer_ir_import_time_isolation"]["failed_imports"], [])
        progress = status["completion"]["progress"]
        self.assertEqual(progress["completed"], 7)
        self.assertEqual(progress["total"], 10)
        self.assertEqual(progress["percent"], 70.0)
        self.assertTrue(progress["items"]["producer_ir_surface_current"]["complete"])
        self.assertTrue(progress["items"]["producer_ir_import_time_isolated"]["complete"])
        self.assertFalse(progress["items"]["producer_codegen_replaced"]["complete"])
        self.assertFalse(progress["items"]["in_process_executable_linker"]["complete"])
        self.assertFalse(progress["items"]["in_process_shared_library_linker"]["complete"])
        self.assertTrue(status["gates"]["producer_ir_factory_surface_only"])
        self.assertIn("producer_codegen_llvmlite_ir_shim", status["completion"]["remaining_major_gaps"])
        self.assertIn("in_process_executable_linker", status["completion"]["remaining_major_gaps"])
        self.assertIn("in_process_shared_library_linker", status["completion"]["remaining_major_gaps"])
        blockers = {blocker["gap"]: blocker for blocker in status["completion"]["blockers"]}
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["producer_backend"],
            producer_backend,
        )
        self.assertNotIn("IRBuilder", blockers["producer_codegen_llvmlite_ir_shim"]["shim_exports"])
        self.assertTrue(blockers["producer_codegen_llvmlite_ir_shim"]["shim_factory_surface_only"])
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["migration_targets"]["create_ir_builder_at"],
            "llvm::IRBuilder<> builder(block)",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["migration_groups"]["create_ir_builder_at"],
            "builder",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["function"],
            "llvm::Function::Create(function_type, linkage, name, module)",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_groups"]["function"],
            "module_function",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["module_ir"],
            "llvm::Module::print(raw_string_ostream)",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["get_global"],
            "llvm::Module::getNamedValue(name) with required-symbol error handling",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["bitcast_value"],
            "llvm::ConstantExpr::getBitCast(value, target_type)",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["gep_value"],
            "llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["set_linkage"],
            "llvm::GlobalValue::setLinkage(linkage)",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["append_basic_block"],
            "llvm::BasicBlock::Create(context, name, function)",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["function_args"],
            "llvm::Function::args() iteration",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["function_arg_types"],
            "llvm::Function::getFunctionType()->params() iteration",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["function_return_type"],
            "llvm::Function::getFunctionType()->getReturnType()",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["builder_branch"],
            "llvm::IRBuilder<>::CreateBr(target_block)",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"][
                "builder_conditional_branch"
            ],
            "llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["builder_return"],
            "llvm::IRBuilder<>::CreateRet(value)",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"]["builder_return_void"],
            "llvm::IRBuilder<>::CreateRetVoid()",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_targets"][
                "builder_unreachable"
            ],
            "llvm::IRBuilder<>::CreateUnreachable()",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_groups"]["set_linkage"],
            "module_function",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_groups"]["append_basic_block"],
            "builder",
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_migration_groups"]["builder_branch"],
            "builder",
        )
        self.assertIn(
            "function",
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_methods"],
        )
        self.assertIn(
            "module_ir",
            blockers["producer_codegen_llvmlite_ir_shim"]["provider_contract_methods"],
        )
        producer_plan = blockers["producer_codegen_llvmlite_ir_shim"]["migration_plan"]
        self.assertEqual(producer_plan["total_uses"], 0)
        self.assertNotIn("producer_codegen", producer_plan["by_scope"])
        self.assertEqual(producer_plan["producer_codegen"]["uses"], 0)
        self.assertEqual(producer_plan["producer_codegen"]["top_files"], [])
        executable_blocker = blockers["in_process_executable_linker"]
        self.assertEqual(executable_blocker["artifact_kind"], "executable")
        self.assertEqual(executable_blocker["diagnostic_hint"], "install LLD development files")
        self.assertFalse(executable_blocker["details"]["lld_headers_found"])
        self.assertTrue(executable_blocker["strict_no_external_linker"])
        shared_blocker = blockers["in_process_shared_library_linker"]
        self.assertEqual(shared_blocker["artifact_kind"], "shared-library")
        self.assertEqual(shared_blocker["diagnostic_hint"], "install LLD development files")
        self.assertFalse(shared_blocker["details"]["lld_link_libraries_found"])

    def test_migration_status_reports_native_producer_selection_as_unimplemented(self):
        root = Path(__file__).resolve().parents[2]

        with patch.dict(os.environ, {PRODUCER_BACKEND_ENV: "native"}):
            with patch(
                "cyc.codegen.native_ir_provider.native_ir_builder_probe_report",
                return_value={
                    "available": True,
                    "ok": True,
                    "message": "native C++ LLVM IRBuilder probe succeeded",
                    "module_ir_bytes": 128,
                },
            ):
                with _patched_capability_reports(runtime_available=True, linker_available=True):
                    status = cy_lljit_migration_status_dict(root)

        producer_backend = status["capabilities"]["producer_backend"]
        self.assertEqual(producer_backend["backend"], "native")
        self.assertEqual(producer_backend["cache_key"], "native-ir-provider")
        self.assertEqual(producer_backend["missing"], ["native_ir_provider_methods"])
        self.assertEqual(
            producer_backend["native_cpp_ir_builder_probe"]["message"],
            "native C++ LLVM IRBuilder probe succeeded",
        )
        self.assertIn("provider skeleton is available", producer_backend["message"])
        blockers = {blocker["gap"]: blocker for blocker in status["completion"]["blockers"]}
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["producer_backend"],
            producer_backend,
        )

    def test_migration_status_reports_external_build_tool_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc").mkdir()
            (root / "cyc" / "support.py").write_text(
                "import subprocess\nsubprocess.run(['ld', '-o', 'program', 'main.o'])\n",
                encoding="utf-8",
            )

            with _patched_capability_reports(runtime_available=True, linker_available=True):
                status = cy_lljit_migration_status_dict(root)

        self.assertFalse(status["gates"]["external_build_tools_clean"])
        self.assertEqual(status["external_build_tools"]["total"], 1)
        self.assertIn("external_build_tool_subprocess", status["completion"]["remaining_major_gaps"])

    def test_migration_status_cli_writes_json(self):
        root = Path(__file__).resolve().parents[2]

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "status.json"
            with _patched_capability_reports(runtime_available=True, linker_available=False):
                with redirect_stdout(StringIO()):
                    exit_code = audit_main(
                        [
                            "--root",
                            str(root),
                            "--migration-status-json",
                            str(output),
                        ]
                    )
            data = json.loads(output.read_text(encoding="utf-8"))

        self.assertEqual(0, exit_code)
        self.assertEqual(data["source_audit"]["total"], 1)
        self.assertTrue(data["gates"]["runtime_backend_ready"])
        self.assertTrue(data["gates"]["external_build_tools_clean"])
        self.assertTrue(data["gates"]["producer_ir_import_time_isolated"])
        self.assertTrue(data["producer_ir_import_time_isolation"]["clean"])
        self.assertFalse(data["completion"]["complete"])
        self.assertIn("blockers", data["completion"])
        blockers = {blocker["gap"]: blocker for blocker in data["completion"]["blockers"]}
        self.assertIn(
            "in_process_executable_linker",
            set(blockers),
        )
        self.assertEqual(
            blockers["producer_codegen_llvmlite_ir_shim"]["migration_plan"]["by_scope"].get("producer_codegen", 0),
            0,
        )

    def test_enforce_complete_fails_with_machine_readable_blockers(self):
        root = Path(__file__).resolve().parents[2]

        with _patched_capability_reports(runtime_available=True, linker_available=False):
            stdout = StringIO()
            with redirect_stdout(stdout):
                exit_code = audit_main(
                    [
                        "--root",
                        str(root),
                        "--enforce-complete",
                    ]
                )

        output = stdout.getvalue()
        self.assertEqual(1, exit_code)
        self.assertIn("Cy LLJIT migration is incomplete", output)
        self.assertIn("producer_codegen_llvmlite_ir_shim", output)
        self.assertIn("in_process_executable_linker", output)
        self.assertIn("install LLD development files", output)

    def test_enforce_complete_passes_when_all_status_gates_are_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for directory in ("cyc", "tools", "tests"):
                (root / directory).mkdir()
            (root / "cyc" / "__init__.py").write_text("", encoding="utf-8")
            (root / "cyc" / "compiler.py").write_text("", encoding="utf-8")
            (root / "cyc" / "codegen").mkdir()
            (root / "cyc" / "codegen" / "__init__.py").write_text("", encoding="utf-8")
            (root / "cyc" / "codegen" / "llvm_gen.py").write_text("", encoding="utf-8")
            (root / "cyc" / "codegen" / "ir_factory.py").write_text("", encoding="utf-8")
            with _patched_capability_reports(runtime_available=True, linker_available=True):
                stdout = StringIO()
                with redirect_stdout(stdout):
                    exit_code = audit_main(
                        [
                            "--root",
                            str(root),
                            "--enforce-complete",
                        ]
                    )

        self.assertEqual(0, exit_code, stdout.getvalue())
        self.assertIn("Total: 0", stdout.getvalue())

    def test_codegen_ir_shim_has_explicit_supported_surface(self):
        root = Path(__file__).resolve().parents[2]
        shim_path = root / "cyc" / "codegen" / "ir.py"
        used_symbols = {use.symbol for use in scan_producer_ir_surface(root)}
        shim_exports = producer_ir_shim_exports(root)
        shim_defined_names = _top_level_defined_names(shim_path)

        self.assertLessEqual(used_symbols, set(shim_exports))
        self.assertEqual(frozenset(shim_exports), CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS)
        self.assertTrue(producer_ir_shim_exports_allowed(shim_exports))
        self.assertTrue(producer_ir_shim_factory_surface_only(shim_exports))
        self.assertTrue(all(symbol.startswith("create_") for symbol in shim_exports))
        self.assertNotIn("backend_classes", shim_exports)
        migration_targets = producer_ir_shim_migration_targets(root)
        migration_groups = producer_ir_shim_migration_groups(root)
        self.assertEqual(frozenset(migration_targets), frozenset(shim_exports))
        self.assertTrue(producer_ir_shim_migration_targets_allowed(shim_exports, migration_targets))
        self.assertEqual(frozenset(migration_groups), frozenset(shim_exports))
        self.assertTrue(producer_ir_shim_migration_groups_allowed(shim_exports, migration_groups))
        self.assertEqual(migration_targets["create_ir_builder_at"], "llvm::IRBuilder<> builder(block)")
        self.assertIn("llvm::Module", migration_targets["create_module"])
        self.assertEqual(migration_groups["create_ir_builder_at"], "builder")
        self.assertEqual(migration_groups["create_int_type"], "type")
        for removed_export in (
            "ArrayType",
            "Constant",
            "DoubleType",
            "FloatType",
            "Function",
            "FunctionType",
            "GlobalVariable",
            "IntType",
            "IRBuilder",
            "LiteralStructType",
            "Module",
            "PointerType",
            "VoidType",
        ):
            self.assertNotIn(removed_export, shim_exports)
            self.assertNotIn(removed_export, shim_defined_names)
        self.assertNotIn("AllocaInstr", shim_defined_names)
        self.assertNotIn("CatchClause", shim_defined_names)
        self.assertNotIn("Type", shim_defined_names)
        self.assertNotIn("UndefValue", shim_defined_names)
        self.assertNotIn("Value", shim_defined_names)
        self.assertNotIn("IRBuilder", used_symbols)
        self.assertEqual(used_symbols, set())
        self.assertNotIn("create_catch_clause", used_symbols)

    def test_codegen_ir_migration_manifest_import_is_legacy_provider_free(self):
        forbidden_modules = [
            "cyc.codegen.ir",
            "cyc.codegen.llvmlite_ir_provider",
            "llvmlite.ir",
        ]
        saved_modules = {name: sys.modules.pop(name, None) for name in forbidden_modules}
        try:
            manifest = importlib.import_module("cyc.codegen.ir_migration_manifest")

            self.assertEqual(
                tuple(sorted(manifest.IR_BUILDER_LEGACY_EXPORTS)),
                producer_ir_shim_exports(Path(__file__).resolve().parents[2]),
            )
            for name in forbidden_modules:
                self.assertNotIn(name, sys.modules)
        finally:
            sys.modules.pop("cyc.codegen.ir_migration_manifest", None)
            for name, module in saved_modules.items():
                if module is not None:
                    sys.modules[name] = module

    def test_codegen_ir_legacy_facade_import_is_provider_free(self):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                textwrap.dedent(
                    """
                    import importlib
                    import json
                    import sys

                    importlib.import_module("cyc.codegen.ir")
                    print(json.dumps({
                        "shim": "cyc.codegen.ir" in sys.modules,
                        "provider": "cyc.codegen.llvmlite_ir_provider" in sys.modules,
                        "llvmlite_ir": "llvmlite.ir" in sys.modules,
                    }, sort_keys=True))
                    """
                ),
            ],
            cwd=str(Path(__file__).resolve().parents[2]),
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        self.assertEqual(
            json.loads(result.stdout),
            {"llvmlite_ir": False, "provider": False, "shim": True},
        )

    def test_producer_ir_shim_factory_surface_rejects_raw_exports(self):
        self.assertTrue(producer_ir_shim_factory_surface_only(("create_int_type",)))
        self.assertFalse(producer_ir_shim_factory_surface_only(("create_int_type", "IRBuilder")))

    def test_producer_ir_surface_summary_tracks_direct_and_alias_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codegen_dir = root / "cyc" / "codegen"
            codegen_dir.mkdir(parents=True)
            (codegen_dir / "uses.py").write_text(
                textwrap.dedent(
                    """
                    from cyc.codegen import ir as ll
                    from cyc.codegen.ir import create_constant

                    def build(block):
                        return ll.create_ir_builder_at(block), create_constant
                    """
                ),
                encoding="utf-8",
            )

            uses = scan_producer_ir_surface(root)
            data = producer_ir_surface_summary_dict(uses)

        self.assertEqual(data["symbols"]["create_ir_builder_at"], 1)
        self.assertEqual(data["symbols"]["create_constant"], 1)
        self.assertEqual(data["by_access"]["direct_import"], 1)
        self.assertEqual(data["by_access"]["module_alias:ll"], 1)
        self.assertTrue(producer_ir_surface_allowed(uses))

    def test_current_producer_ir_shim_import_boundary_has_no_runtime_imports(self):
        root = Path(__file__).resolve().parents[2]

        imports = scan_producer_ir_shim_imports(root)
        data = producer_ir_shim_import_summary_dict(imports)

        self.assertEqual(0, data["total"])
        self.assertEqual(set(CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_IMPORTS), {item.path for item in imports})
        self.assertTrue(producer_ir_shim_import_boundary_allowed(imports))
        self.assertNotIn("cyc/codegen/llvmlite_ir_provider.py", data["by_path"])

    def test_producer_ir_import_time_isolation_keeps_shim_lazy(self):
        root = Path(__file__).resolve().parents[2]

        report = producer_ir_import_time_isolation_dict(root)

        self.assertTrue(report["clean"], report)
        self.assertEqual(report["leaked_modules"], [])
        self.assertEqual(report["failed_imports"], [])
        self.assertEqual(
            {target["module"] for target in report["targets"]},
            {
                "cyc.compiler",
                "cyc.codegen.llvm_gen",
                "cyc.codegen.ir_backend_registry",
                "cyc.codegen.ir_factory",
            },
        )
        for target in report["targets"]:
            self.assertTrue(target["imported"], target)
            self.assertTrue(target["clean"], target)
            self.assertEqual(target["loaded_forbidden_modules"], [])
        self.assertEqual(
            report["forbidden_modules"],
            [
                "cyc.codegen.ir",
                "cyc.codegen.llvmlite_ir_provider",
                "llvmlite.ir",
            ],
        )

    def test_producer_ir_shim_import_boundary_rejects_extra_codegen_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codegen_dir = root / "cyc" / "codegen"
            codegen_dir.mkdir(parents=True)
            (codegen_dir / "llvmlite_ir_provider.py").write_text(
                "from cyc.codegen import ir as ll\n",
                encoding="utf-8",
            )
            (codegen_dir / "numeric.py").write_text(
                "from cyc.codegen import ir as ll\n\nVALUE = 1\n",
                encoding="utf-8",
            )

            imports = scan_producer_ir_shim_imports(root)

        self.assertFalse(producer_ir_shim_import_boundary_allowed(imports))
        self.assertEqual(
            {"cyc/codegen/llvmlite_ir_provider.py", "cyc/codegen/numeric.py"},
            {item.path for item in imports if item.scope == "producer_codegen"},
        )

    def test_producer_ir_shim_import_boundary_rejects_tests_and_tools_imports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc" / "codegen").mkdir(parents=True)
            (root / "tests").mkdir()
            (root / "tools").mkdir()
            (root / "tests" / "test_ir.py").write_text(
                "from cyc.codegen import ir as ll\n",
                encoding="utf-8",
            )
            (root / "tools" / "inspect_ir.py").write_text(
                "import cyc.codegen.ir as ll\n",
                encoding="utf-8",
            )

            imports = scan_producer_ir_shim_imports(root)

        self.assertFalse(producer_ir_shim_import_boundary_allowed(imports))
        self.assertEqual({"tests", "tooling"}, {item.scope for item in imports})

    def test_producer_codegen_surface_rejects_raw_constructor_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codegen_dir = root / "cyc" / "codegen"
            codegen_dir.mkdir(parents=True)
            (codegen_dir / "uses.py").write_text(
                textwrap.dedent(
                    """
                    from cyc.codegen import ir as ll

                    def build():
                        return ll.IntType(64)
                    """
                ),
                encoding="utf-8",
            )
            tests_dir = root / "tests"
            tests_dir.mkdir()
            (tests_dir / "test_uses.py").write_text(
                textwrap.dedent(
                    """
                    from cyc.codegen import ir as ll

                    def build_test():
                        return ll.IntType(64)
                    """
                ),
                encoding="utf-8",
            )

            uses = scan_producer_ir_surface(root)

        self.assertIn("IntType", {use.symbol for use in uses})
        self.assertNotIn("IntType", CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_SYMBOLS)
        self.assertFalse(producer_ir_surface_allowed(uses))

    def test_producer_ir_surface_rejects_unknown_symbols_and_star_imports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codegen_dir = root / "cyc" / "codegen"
            codegen_dir.mkdir(parents=True)
            (codegen_dir / "uses.py").write_text(
                textwrap.dedent(
                    """
                    from cyc.codegen import ir as ll
                    from cyc.codegen.ir import *

                    def build(block):
                        return ll.UndefValue(block)
                    """
                ),
                encoding="utf-8",
            )

            uses = scan_producer_ir_surface(root)

        self.assertFalse(producer_ir_surface_allowed(uses))
        self.assertIn("*", {use.symbol for use in uses})
        self.assertIn("UndefValue", {use.symbol for use in uses})

    def test_producer_ir_shim_exports_reject_unknown_symbols(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codegen_dir = root / "cyc" / "codegen"
            codegen_dir.mkdir(parents=True)
            (codegen_dir / "ir_migration_manifest.py").write_text(
                "IR_BUILDER_LEGACY_EXPORTS = ('IRBuilder', 'UndefValue')\n",
                encoding="utf-8",
            )

            exports = producer_ir_shim_exports(root)

        self.assertEqual(exports, ("IRBuilder", "UndefValue"))
        self.assertFalse(producer_ir_shim_exports_allowed(exports))

    def test_producer_ir_shim_migration_targets_reject_missing_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codegen_dir = root / "cyc" / "codegen"
            codegen_dir.mkdir(parents=True)
            (codegen_dir / "ir_migration_manifest.py").write_text(
                textwrap.dedent(
                    """
                    from types import MappingProxyType

                    IR_BUILDER_LEGACY_EXPORTS = ("IRBuilder", "Module")
                    IR_BUILDER_MIGRATION_TARGETS = MappingProxyType({
                        "IRBuilder": "llvm::IRBuilder<>",
                    })
                    """
                ),
                encoding="utf-8",
            )

            exports = producer_ir_shim_exports(root)
            targets = producer_ir_shim_migration_targets(root)

        self.assertEqual(exports, ("IRBuilder", "Module"))
        self.assertEqual(targets, {"IRBuilder": "llvm::IRBuilder<>"})
        self.assertFalse(producer_ir_shim_migration_targets_allowed(exports, targets))

    def test_producer_ir_shim_migration_groups_reject_missing_or_unknown_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codegen_dir = root / "cyc" / "codegen"
            codegen_dir.mkdir(parents=True)
            (codegen_dir / "ir_migration_manifest.py").write_text(
                textwrap.dedent(
                    """
                    from types import MappingProxyType

                    IR_BUILDER_LEGACY_EXPORTS = ("IRBuilder", "Module")
                    IR_BUILDER_MIGRATION_GROUPS = MappingProxyType({
                        "IRBuilder": "not-a-group",
                    })
                    """
                ),
                encoding="utf-8",
            )

            exports = producer_ir_shim_exports(root)
            groups = producer_ir_shim_migration_groups(root)

        self.assertEqual(exports, ("IRBuilder", "Module"))
        self.assertEqual(groups, {"IRBuilder": "not-a-group"})
        self.assertFalse(producer_ir_shim_migration_groups_allowed(exports, groups))

    def test_producer_ir_surface_summary_includes_migration_targets_and_groups(self):
        root = Path(__file__).resolve().parents[2]

        data = producer_ir_surface_summary_dict(scan_producer_ir_surface(root), root=root)

        self.assertIn("shim_migration_targets", data)
        self.assertIn("shim_migration_groups", data)
        self.assertIn("factory_methods", data)
        self.assertIn("factory_method_migration_targets", data)
        self.assertIn("factory_method_migration_groups", data)
        self.assertIn("provider_contract_methods", data)
        self.assertIn("provider_contract_migration_targets", data)
        self.assertIn("provider_contract_migration_groups", data)
        self.assertIn("by_migration_group", data)
        self.assertTrue(data["shim_factory_surface_only"])
        self.assertNotIn("IRBuilder", data["shim_migration_targets"])
        self.assertNotIn("IRBuilder", data["shim_migration_groups"])
        self.assertEqual(data["factory_method_migration_groups"]["_ir_builder_at"], "builder")
        self.assertIn("llvm::IRBuilder<>", data["factory_method_migration_targets"]["_ir_builder_at"])
        self.assertEqual(data["provider_contract_migration_groups"]["function"], "module_function")
        self.assertIn("llvm::Function::Create", data["provider_contract_migration_targets"]["function"])
        self.assertEqual(data["by_migration_group"], {})

    def test_producer_ir_factory_method_handoff_is_explicit(self):
        root = Path(__file__).resolve().parents[2]

        methods = producer_ir_factory_methods(root)
        targets = producer_ir_factory_migration_targets(root)
        groups = producer_ir_factory_migration_groups(root)
        factory_source = (root / "cyc" / "codegen" / "ir_factory.py").read_text(encoding="utf-8")

        self.assertIn("_create_module", methods)
        self.assertIn("_ir_builder_at", methods)
        self.assertIn("_catch_clause", methods)
        for class_name in (
            "LLVMIRTypeFactoryMixin",
            "LLVMIRModuleFactoryMixin",
            "LLVMIRBuilderFactoryMixin",
            "LLVMIRConstantFactoryMixin",
            "LLVMIREHFactoryMixin",
        ):
            self.assertIn(f"class {class_name}", factory_source)
        self.assertEqual(set(targets), set(methods))
        self.assertEqual(set(groups), set(methods))
        self.assertTrue(producer_ir_factory_migration_targets_allowed(methods, targets))
        self.assertTrue(producer_ir_factory_migration_groups_allowed(methods, groups))
        self.assertEqual(groups["_create_module"], "module_function")
        self.assertEqual(groups["_const"], "constant")
        self.assertEqual(groups["_catch_clause"], "eh")
        self.assertEqual(groups["_get_ir_backend"], "provider")
        self.assertIn("llvm::Module", targets["_create_module"])
        self.assertIn("llvm::Constant", targets["_const"])
        self.assertIn("dependency injection", targets["_get_ir_backend"])
        incomplete_targets = dict(targets)
        incomplete_targets.pop("_const")
        self.assertFalse(producer_ir_factory_migration_targets_allowed(methods, incomplete_targets))
        bad_groups = dict(groups)
        bad_groups["_const"] = "not-a-group"
        self.assertFalse(producer_ir_factory_migration_groups_allowed(methods, bad_groups))

    def test_producer_ir_provider_contract_handoff_is_explicit(self):
        root = Path(__file__).resolve().parents[2]

        methods = producer_ir_provider_contract_methods(root)
        targets = producer_ir_provider_migration_targets(root)
        groups = producer_ir_provider_migration_groups(root)

        self.assertEqual(len(methods), 85)
        self.assertIn("cache_key", methods)
        self.assertIn("builder_alloca", methods)
        self.assertIn("builder_load", methods)
        self.assertIn("builder_store", methods)
        self.assertIn("builder_position_at_end", methods)
        self.assertIn("builder_extract_value", methods)
        self.assertIn("builder_insert_value", methods)
        self.assertIn("builder_select", methods)
        self.assertIn("builder_phi", methods)
        self.assertIn("builder_call", methods)
        for method in (
            "builder_add",
            "builder_sub",
            "builder_mul",
            "builder_sdiv",
            "builder_udiv",
            "builder_srem",
            "builder_urem",
            "builder_fadd",
            "builder_fsub",
            "builder_fmul",
            "builder_fdiv",
            "builder_and_",
            "builder_or_",
            "builder_xor",
            "builder_shl",
            "builder_lshr",
            "builder_ashr",
            "builder_not_",
            "builder_icmp_signed",
            "builder_icmp_unsigned",
            "builder_fcmp_ordered",
        ):
            self.assertIn(method, methods)
        for method in (
            "builder_inttoptr",
            "builder_ptrtoint",
            "builder_zext",
            "builder_sext",
            "builder_trunc",
            "builder_sitofp",
            "builder_uitofp",
            "builder_fptrunc",
            "builder_fpext",
        ):
            self.assertIn(method, methods)
        self.assertIn("append_basic_block", methods)
        self.assertIn("builder_current_block", methods)
        self.assertIn("builder_current_function", methods)
        self.assertIn("block_is_terminated", methods)
        self.assertIn("block_name", methods)
        self.assertIn("builder_branch", methods)
        self.assertIn("builder_conditional_branch", methods)
        self.assertIn("builder_return", methods)
        self.assertIn("builder_return_void", methods)
        self.assertIn("builder_unreachable", methods)
        for method in (
            "builder_invoke",
            "builder_landingpad",
            "builder_resume",
            "builder_switch",
        ):
            self.assertIn(method, methods)
        self.assertIn("builder_bitcast", methods)
        self.assertIn("builder_gep", methods)
        self.assertIn("function_type_arg_types", methods)
        self.assertIn("function_type_return_type", methods)
        self.assertIn("function_args", methods)
        self.assertIn("function_arg_types", methods)
        self.assertIn("function_return_type", methods)
        self.assertIn("bitcast_value", methods)
        self.assertIn("gep_value", methods)
        self.assertIn("set_module_triple", methods)
        self.assertIn("set_linkage", methods)
        self.assertIn("set_global_constant", methods)
        self.assertIn("set_initializer", methods)
        self.assertIn("function", methods)
        self.assertIn("get_global", methods)
        self.assertIn("find_global", methods)
        self.assertIn("module_ir", methods)
        self.assertIn("builder_at", methods)
        self.assertIn("catch_clause", methods)
        self.assertEqual(set(targets), set(methods))
        self.assertEqual(set(groups), set(methods))
        self.assertTrue(producer_ir_provider_migration_targets_allowed(methods, targets))
        self.assertTrue(producer_ir_provider_migration_groups_allowed(methods, groups))
        self.assertEqual(groups["bitcast_value"], "constant")
        self.assertEqual(groups["gep_value"], "constant")
        self.assertEqual(groups["builder_alloca"], "builder")
        self.assertEqual(groups["builder_load"], "builder")
        self.assertEqual(groups["builder_store"], "builder")
        self.assertEqual(groups["builder_position_at_end"], "builder")
        self.assertEqual(groups["builder_extract_value"], "builder")
        self.assertEqual(groups["builder_insert_value"], "builder")
        self.assertEqual(groups["builder_select"], "builder")
        self.assertEqual(groups["builder_phi"], "builder")
        self.assertEqual(groups["builder_call"], "builder")
        for method in (
            "builder_add",
            "builder_sub",
            "builder_mul",
            "builder_sdiv",
            "builder_udiv",
            "builder_srem",
            "builder_urem",
            "builder_fadd",
            "builder_fsub",
            "builder_fmul",
            "builder_fdiv",
            "builder_and_",
            "builder_or_",
            "builder_xor",
            "builder_shl",
            "builder_lshr",
            "builder_ashr",
            "builder_not_",
            "builder_icmp_signed",
            "builder_icmp_unsigned",
            "builder_fcmp_ordered",
        ):
            self.assertEqual(groups[method], "builder")
        for method in (
            "builder_inttoptr",
            "builder_ptrtoint",
            "builder_zext",
            "builder_sext",
            "builder_trunc",
            "builder_sitofp",
            "builder_uitofp",
            "builder_fptrunc",
            "builder_fpext",
        ):
            self.assertEqual(groups[method], "builder")
        self.assertEqual(groups["append_basic_block"], "builder")
        self.assertEqual(groups["builder_current_block"], "builder")
        self.assertEqual(groups["builder_current_function"], "builder")
        self.assertEqual(groups["block_is_terminated"], "builder")
        self.assertEqual(groups["block_name"], "builder")
        self.assertEqual(groups["builder_branch"], "builder")
        self.assertEqual(groups["builder_conditional_branch"], "builder")
        self.assertEqual(groups["builder_return"], "builder")
        self.assertEqual(groups["builder_return_void"], "builder")
        self.assertEqual(groups["builder_unreachable"], "builder")
        for method in (
            "builder_invoke",
            "builder_landingpad",
            "builder_resume",
            "builder_switch",
        ):
            self.assertEqual(groups[method], "builder")
        self.assertEqual(groups["builder_bitcast"], "builder")
        self.assertEqual(groups["builder_gep"], "builder")
        self.assertEqual(groups["function_type_arg_types"], "type")
        self.assertEqual(groups["function_type_return_type"], "type")
        self.assertEqual(groups["function_args"], "module_function")
        self.assertEqual(groups["function_arg_types"], "module_function")
        self.assertEqual(groups["function_return_type"], "module_function")
        self.assertEqual(groups["function"], "module_function")
        self.assertEqual(groups["get_global"], "module_function")
        self.assertEqual(groups["find_global"], "module_function")
        self.assertEqual(groups["module_ir"], "module_function")
        self.assertEqual(groups["set_module_triple"], "module_function")
        self.assertEqual(groups["set_linkage"], "module_function")
        self.assertEqual(groups["set_global_constant"], "module_function")
        self.assertEqual(groups["set_initializer"], "module_function")
        self.assertEqual(groups["cache_key"], "provider")
        self.assertEqual(groups["constant"], "constant")
        self.assertEqual(groups["catch_clause"], "eh")
        self.assertIn("cache configuration discriminator", targets["cache_key"])
        self.assertEqual(targets["builder_alloca"], "llvm::IRBuilder<>::CreateAlloca(type, nullptr, name)")
        self.assertEqual(targets["builder_load"], "llvm::IRBuilder<>::CreateLoad(pointee_type, ptr, name)")
        self.assertEqual(targets["builder_store"], "llvm::IRBuilder<>::CreateStore(value, ptr)")
        self.assertEqual(targets["builder_position_at_end"], "llvm::IRBuilder<>::SetInsertPoint(block)")
        self.assertEqual(targets["builder_extract_value"], "llvm::IRBuilder<>::CreateExtractValue(aggregate, index, name)")
        self.assertEqual(
            targets["builder_insert_value"],
            "llvm::IRBuilder<>::CreateInsertValue(aggregate, value, index, name)",
        )
        self.assertEqual(
            targets["builder_select"],
            "llvm::IRBuilder<>::CreateSelect(condition, true_value, false_value, name)",
        )
        self.assertEqual(targets["builder_phi"], "llvm::IRBuilder<>::CreatePHI(type, reserved_values, name)")
        self.assertEqual(targets["builder_call"], "llvm::IRBuilder<>::CreateCall(callee, args, name)")
        self.assertEqual(targets["builder_add"], "llvm::IRBuilder<>::CreateAdd(lhs, rhs, name)")
        self.assertEqual(targets["builder_sdiv"], "llvm::IRBuilder<>::CreateSDiv(lhs, rhs, name)")
        self.assertEqual(targets["builder_fadd"], "llvm::IRBuilder<>::CreateFAdd(lhs, rhs, name)")
        self.assertEqual(targets["builder_and_"], "llvm::IRBuilder<>::CreateAnd(lhs, rhs, name)")
        self.assertEqual(targets["builder_not_"], "llvm::IRBuilder<>::CreateNot(value, name)")
        self.assertEqual(
            targets["builder_icmp_signed"],
            "llvm::IRBuilder<>::CreateICmp(signed_predicate, lhs, rhs, name)",
        )
        self.assertEqual(
            targets["builder_icmp_unsigned"],
            "llvm::IRBuilder<>::CreateICmp(unsigned_predicate, lhs, rhs, name)",
        )
        self.assertEqual(
            targets["builder_fcmp_ordered"],
            "llvm::IRBuilder<>::CreateFCmp(ordered_predicate, lhs, rhs, name)",
        )
        self.assertEqual(targets["builder_inttoptr"], "llvm::IRBuilder<>::CreateIntToPtr(value, target_type, name)")
        self.assertEqual(targets["builder_ptrtoint"], "llvm::IRBuilder<>::CreatePtrToInt(value, target_type, name)")
        self.assertEqual(targets["builder_zext"], "llvm::IRBuilder<>::CreateZExt(value, target_type, name)")
        self.assertEqual(targets["builder_trunc"], "llvm::IRBuilder<>::CreateTrunc(value, target_type, name)")
        self.assertEqual(targets["builder_sitofp"], "llvm::IRBuilder<>::CreateSIToFP(value, target_type, name)")
        self.assertEqual(targets["builder_fpext"], "llvm::IRBuilder<>::CreateFPExt(value, target_type, name)")
        self.assertEqual(targets["append_basic_block"], "llvm::BasicBlock::Create(context, name, function)")
        self.assertEqual(targets["builder_current_block"], "llvm::IRBuilder<>::GetInsertBlock()")
        self.assertEqual(targets["builder_current_function"], "llvm::IRBuilder<>::GetInsertBlock()->getParent()")
        self.assertEqual(targets["block_is_terminated"], "llvm::BasicBlock::getTerminator() != nullptr")
        self.assertEqual(targets["block_name"], "llvm::BasicBlock::getName()")
        self.assertEqual(targets["builder_branch"], "llvm::IRBuilder<>::CreateBr(target_block)")
        self.assertEqual(
            targets["builder_conditional_branch"],
            "llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)",
        )
        self.assertEqual(targets["builder_return"], "llvm::IRBuilder<>::CreateRet(value)")
        self.assertEqual(targets["builder_return_void"], "llvm::IRBuilder<>::CreateRetVoid()")
        self.assertEqual(targets["builder_unreachable"], "llvm::IRBuilder<>::CreateUnreachable()")
        self.assertEqual(
            targets["builder_invoke"],
            "llvm::IRBuilder<>::CreateInvoke(callee, normal_block, unwind_block, args, name)",
        )
        self.assertEqual(
            targets["builder_landingpad"],
            "llvm::IRBuilder<>::CreateLandingPad(type, clauses, cleanup, name)",
        )
        self.assertEqual(targets["builder_resume"], "llvm::IRBuilder<>::CreateResume(value)")
        self.assertEqual(targets["builder_switch"], "llvm::IRBuilder<>::CreateSwitch(value, default_block)")
        self.assertEqual(targets["builder_bitcast"], "llvm::IRBuilder<>::CreateBitCast(value, target_type, name)")
        self.assertEqual(targets["builder_gep"], "llvm::IRBuilder<>::CreateGEP(pointee_type, value, indices, name)")
        self.assertEqual(targets["function_type_arg_types"], "llvm::FunctionType::params() iteration")
        self.assertEqual(targets["function_type_return_type"], "llvm::FunctionType::getReturnType()")
        self.assertEqual(targets["function_args"], "llvm::Function::args() iteration")
        self.assertEqual(targets["function_arg_types"], "llvm::Function::getFunctionType()->params() iteration")
        self.assertEqual(targets["function_return_type"], "llvm::Function::getFunctionType()->getReturnType()")
        self.assertEqual(targets["bitcast_value"], "llvm::ConstantExpr::getBitCast(value, target_type)")
        self.assertEqual(targets["gep_value"], "llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)")
        self.assertIn("llvm::Function::Create", targets["function"])
        self.assertEqual(targets["find_global"], "llvm::Module::getNamedValue(name)")
        self.assertEqual(targets["get_global"], "llvm::Module::getNamedValue(name) with required-symbol error handling")
        self.assertEqual(targets["module_ir"], "llvm::Module::print(raw_string_ostream)")
        self.assertEqual(targets["set_module_triple"], "llvm::Module::setTargetTriple(triple)")
        self.assertEqual(targets["set_linkage"], "llvm::GlobalValue::setLinkage(linkage)")
        self.assertEqual(targets["set_global_constant"], "llvm::GlobalVariable::setConstant(is_constant)")
        self.assertEqual(targets["set_initializer"], "llvm::GlobalVariable::setInitializer(initializer)")
        self.assertIn("llvm::Constant", targets["constant"])
        incomplete_targets = dict(targets)
        incomplete_targets.pop("constant")
        self.assertFalse(producer_ir_provider_migration_targets_allowed(methods, incomplete_targets))
        bad_groups = dict(groups)
        bad_groups["constant"] = "not-a-group"
        self.assertFalse(producer_ir_provider_migration_groups_allowed(methods, bad_groups))

    def test_producer_ir_migration_plan_groups_symbols_files_and_targets(self):
        root = Path(__file__).resolve().parents[2]

        data = producer_ir_migration_plan_dict(scan_producer_ir_surface(root), root=root)

        self.assertEqual(data["total"], 0)
        self.assertEqual(data["file_count"], 0)
        self.assertEqual(data["group_order"], [])
        self.assertEqual(data["groups"], [])
        self.assertEqual(data["scopes"], [])
        self.assertEqual(data["by_migration_group"], {})
        self.assertEqual(data["by_scope"], {})
        self.assertEqual(data["by_scope_migration_group"], {})
        self.assertNotIn("producer_codegen", data["by_scope"])
        self.assertNotIn("producer_codegen:type", data["by_scope_migration_group"])
        self.assertNotIn("producer_codegen:module_function", data["by_scope_migration_group"])
        self.assertNotIn("producer_codegen:builder", data["by_scope_migration_group"])
        self.assertNotIn("producer_codegen:constant", data["by_scope_migration_group"])
        self.assertNotIn("producer_codegen:eh", data["by_scope_migration_group"])
        self.assertEqual(len(data["factory_methods"]), 87)
        self.assertEqual(data["factory_method_migration_groups"]["_alloca"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_load"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_store"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_position_at_end"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_extract_value"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_insert_value"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_select"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_phi"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_call"], "builder")
        for method in (
            "_add",
            "_sub",
            "_mul",
            "_sdiv",
            "_udiv",
            "_srem",
            "_urem",
            "_fadd",
            "_fsub",
            "_fmul",
            "_fdiv",
            "_and_",
            "_or_",
            "_xor",
            "_shl",
            "_lshr",
            "_ashr",
            "_not_",
            "_icmp_signed",
            "_icmp_unsigned",
            "_fcmp_ordered",
        ):
            self.assertEqual(data["factory_method_migration_groups"][method], "builder")
        for method in (
            "_inttoptr",
            "_ptrtoint",
            "_zext",
            "_sext",
            "_trunc",
            "_sitofp",
            "_uitofp",
            "_fptrunc",
            "_fpext",
        ):
            self.assertEqual(data["factory_method_migration_groups"][method], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_bitcast_value"], "constant")
        self.assertEqual(data["factory_method_migration_groups"]["_gep_value"], "constant")
        self.assertEqual(data["factory_method_migration_groups"]["_append_basic_block"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_current_block"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_current_function"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_block_is_terminated"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_block_name"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_branch"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_cbranch"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_ret"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_ret_void"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_unreachable"], "builder")
        for method in (
            "_invoke",
            "_landingpad",
            "_resume",
            "_switch",
        ):
            self.assertEqual(data["factory_method_migration_groups"][method], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_bitcast"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_gep"], "builder")
        self.assertEqual(data["factory_method_migration_groups"]["_function_type_arg_types"], "type")
        self.assertEqual(data["factory_method_migration_groups"]["_function_type_return_type"], "type")
        self.assertEqual(data["factory_method_migration_groups"]["_function_args"], "module_function")
        self.assertEqual(data["factory_method_migration_groups"]["_function_arg_types"], "module_function")
        self.assertEqual(data["factory_method_migration_groups"]["_function_return_type"], "module_function")
        self.assertEqual(data["factory_method_migration_groups"]["_create_function"], "module_function")
        self.assertEqual(data["factory_method_migration_groups"]["_get_global"], "module_function")
        self.assertEqual(data["factory_method_migration_groups"]["_find_global"], "module_function")
        self.assertEqual(data["factory_method_migration_groups"]["_module_ir"], "module_function")
        self.assertEqual(data["factory_method_migration_groups"]["_set_module_triple"], "module_function")
        self.assertEqual(data["factory_method_migration_groups"]["_set_linkage"], "module_function")
        self.assertEqual(data["factory_method_migration_groups"]["_set_global_constant"], "module_function")
        self.assertEqual(data["factory_method_migration_groups"]["_set_initializer"], "module_function")
        self.assertEqual(data["factory_method_migration_groups"]["_get_ir_backend"], "provider")
        self.assertIn(
            "llvm::Function::Create",
            data["factory_method_migration_targets"]["_create_function"],
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_module_ir"],
            "llvm::Module::print(raw_string_ostream)",
        )
        self.assertIn(
            "dependency injection",
            data["factory_method_migration_targets"]["_get_ir_backend"],
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_alloca"],
            "llvm::IRBuilder<>::CreateAlloca(type, nullptr, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_load"],
            "llvm::IRBuilder<>::CreateLoad(pointee_type, ptr, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_store"],
            "llvm::IRBuilder<>::CreateStore(value, ptr)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_position_at_end"],
            "llvm::IRBuilder<>::SetInsertPoint(block)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_extract_value"],
            "llvm::IRBuilder<>::CreateExtractValue(aggregate, index, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_insert_value"],
            "llvm::IRBuilder<>::CreateInsertValue(aggregate, value, index, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_select"],
            "llvm::IRBuilder<>::CreateSelect(condition, true_value, false_value, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_phi"],
            "llvm::IRBuilder<>::CreatePHI(type, reserved_values, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_call"],
            "llvm::IRBuilder<>::CreateCall(callee, args, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_add"],
            "llvm::IRBuilder<>::CreateAdd(lhs, rhs, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_sdiv"],
            "llvm::IRBuilder<>::CreateSDiv(lhs, rhs, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_fadd"],
            "llvm::IRBuilder<>::CreateFAdd(lhs, rhs, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_and_"],
            "llvm::IRBuilder<>::CreateAnd(lhs, rhs, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_not_"],
            "llvm::IRBuilder<>::CreateNot(value, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_icmp_signed"],
            "llvm::IRBuilder<>::CreateICmp(signed_predicate, lhs, rhs, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_inttoptr"],
            "llvm::IRBuilder<>::CreateIntToPtr(value, target_type, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_zext"],
            "llvm::IRBuilder<>::CreateZExt(value, target_type, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_sitofp"],
            "llvm::IRBuilder<>::CreateSIToFP(value, target_type, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_bitcast_value"],
            "llvm::ConstantExpr::getBitCast(value, target_type)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_gep_value"],
            "llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_append_basic_block"],
            "llvm::BasicBlock::Create(context, name, function)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_current_block"],
            "llvm::IRBuilder<>::GetInsertBlock()",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_current_function"],
            "llvm::IRBuilder<>::GetInsertBlock()->getParent()",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_block_is_terminated"],
            "llvm::BasicBlock::getTerminator() != nullptr",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_block_name"],
            "llvm::BasicBlock::getName()",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_branch"],
            "llvm::IRBuilder<>::CreateBr(target_block)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_cbranch"],
            "llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_ret"],
            "llvm::IRBuilder<>::CreateRet(value)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_ret_void"],
            "llvm::IRBuilder<>::CreateRetVoid()",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_unreachable"],
            "llvm::IRBuilder<>::CreateUnreachable()",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_invoke"],
            "llvm::IRBuilder<>::CreateInvoke(callee, normal_block, unwind_block, args, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_landingpad"],
            "llvm::IRBuilder<>::CreateLandingPad(type, clauses, cleanup, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_resume"],
            "llvm::IRBuilder<>::CreateResume(value)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_switch"],
            "llvm::IRBuilder<>::CreateSwitch(value, default_block)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_bitcast"],
            "llvm::IRBuilder<>::CreateBitCast(value, target_type, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_gep"],
            "llvm::IRBuilder<>::CreateGEP(pointee_type, value, indices, name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_function_type_arg_types"],
            "llvm::FunctionType::params() iteration",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_function_type_return_type"],
            "llvm::FunctionType::getReturnType()",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_function_args"],
            "llvm::Function::args() iteration",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_function_arg_types"],
            "llvm::Function::getFunctionType()->params() iteration",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_function_return_type"],
            "llvm::Function::getFunctionType()->getReturnType()",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_get_global"],
            "llvm::Module::getNamedValue(name) with required-symbol error handling",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_find_global"],
            "llvm::Module::getNamedValue(name)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_set_linkage"],
            "llvm::GlobalValue::setLinkage(linkage)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_set_global_constant"],
            "llvm::GlobalVariable::setConstant(is_constant)",
        )
        self.assertEqual(
            data["factory_method_migration_targets"]["_set_initializer"],
            "llvm::GlobalVariable::setInitializer(initializer)",
        )
        self.assertEqual(len(data["provider_contract_methods"]), 85)
        self.assertEqual(data["provider_contract_migration_groups"]["builder_alloca"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_load"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_store"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_position_at_end"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_extract_value"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_insert_value"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_select"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_phi"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_call"], "builder")
        for method in (
            "builder_add",
            "builder_sub",
            "builder_mul",
            "builder_sdiv",
            "builder_udiv",
            "builder_srem",
            "builder_urem",
            "builder_fadd",
            "builder_fsub",
            "builder_fmul",
            "builder_fdiv",
            "builder_and_",
            "builder_or_",
            "builder_xor",
            "builder_shl",
            "builder_lshr",
            "builder_ashr",
            "builder_not_",
            "builder_icmp_signed",
            "builder_icmp_unsigned",
            "builder_fcmp_ordered",
        ):
            self.assertEqual(data["provider_contract_migration_groups"][method], "builder")
        for method in (
            "builder_inttoptr",
            "builder_ptrtoint",
            "builder_zext",
            "builder_sext",
            "builder_trunc",
            "builder_sitofp",
            "builder_uitofp",
            "builder_fptrunc",
            "builder_fpext",
        ):
            self.assertEqual(data["provider_contract_migration_groups"][method], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["bitcast_value"], "constant")
        self.assertEqual(data["provider_contract_migration_groups"]["gep_value"], "constant")
        self.assertEqual(data["provider_contract_migration_groups"]["append_basic_block"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_current_block"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_current_function"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["block_is_terminated"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["block_name"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_branch"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_conditional_branch"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_return"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_return_void"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_unreachable"], "builder")
        for method in (
            "builder_invoke",
            "builder_landingpad",
            "builder_resume",
            "builder_switch",
        ):
            self.assertEqual(data["provider_contract_migration_groups"][method], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_bitcast"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["builder_gep"], "builder")
        self.assertEqual(data["provider_contract_migration_groups"]["function_type_arg_types"], "type")
        self.assertEqual(data["provider_contract_migration_groups"]["function_type_return_type"], "type")
        self.assertEqual(data["provider_contract_migration_groups"]["function_args"], "module_function")
        self.assertEqual(data["provider_contract_migration_groups"]["function_arg_types"], "module_function")
        self.assertEqual(data["provider_contract_migration_groups"]["function_return_type"], "module_function")
        self.assertEqual(data["provider_contract_migration_groups"]["cache_key"], "provider")
        self.assertEqual(data["provider_contract_migration_groups"]["set_linkage"], "module_function")
        self.assertEqual(data["provider_contract_migration_groups"]["set_global_constant"], "module_function")
        self.assertEqual(data["provider_contract_migration_groups"]["set_initializer"], "module_function")
        self.assertIn(
            "cache configuration discriminator",
            data["provider_contract_migration_targets"]["cache_key"],
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_alloca"],
            "llvm::IRBuilder<>::CreateAlloca(type, nullptr, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_load"],
            "llvm::IRBuilder<>::CreateLoad(pointee_type, ptr, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_store"],
            "llvm::IRBuilder<>::CreateStore(value, ptr)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_position_at_end"],
            "llvm::IRBuilder<>::SetInsertPoint(block)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_extract_value"],
            "llvm::IRBuilder<>::CreateExtractValue(aggregate, index, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_insert_value"],
            "llvm::IRBuilder<>::CreateInsertValue(aggregate, value, index, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_select"],
            "llvm::IRBuilder<>::CreateSelect(condition, true_value, false_value, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_phi"],
            "llvm::IRBuilder<>::CreatePHI(type, reserved_values, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_call"],
            "llvm::IRBuilder<>::CreateCall(callee, args, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_add"],
            "llvm::IRBuilder<>::CreateAdd(lhs, rhs, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_sdiv"],
            "llvm::IRBuilder<>::CreateSDiv(lhs, rhs, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_fadd"],
            "llvm::IRBuilder<>::CreateFAdd(lhs, rhs, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_and_"],
            "llvm::IRBuilder<>::CreateAnd(lhs, rhs, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_not_"],
            "llvm::IRBuilder<>::CreateNot(value, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_icmp_signed"],
            "llvm::IRBuilder<>::CreateICmp(signed_predicate, lhs, rhs, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_inttoptr"],
            "llvm::IRBuilder<>::CreateIntToPtr(value, target_type, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_zext"],
            "llvm::IRBuilder<>::CreateZExt(value, target_type, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_sitofp"],
            "llvm::IRBuilder<>::CreateSIToFP(value, target_type, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["set_linkage"],
            "llvm::GlobalValue::setLinkage(linkage)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["gep_value"],
            "llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_current_function"],
            "llvm::IRBuilder<>::GetInsertBlock()->getParent()",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_current_block"],
            "llvm::IRBuilder<>::GetInsertBlock()",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["block_is_terminated"],
            "llvm::BasicBlock::getTerminator() != nullptr",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["block_name"],
            "llvm::BasicBlock::getName()",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_branch"],
            "llvm::IRBuilder<>::CreateBr(target_block)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_conditional_branch"],
            "llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_return"],
            "llvm::IRBuilder<>::CreateRet(value)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_return_void"],
            "llvm::IRBuilder<>::CreateRetVoid()",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_unreachable"],
            "llvm::IRBuilder<>::CreateUnreachable()",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_invoke"],
            "llvm::IRBuilder<>::CreateInvoke(callee, normal_block, unwind_block, args, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_landingpad"],
            "llvm::IRBuilder<>::CreateLandingPad(type, clauses, cleanup, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_resume"],
            "llvm::IRBuilder<>::CreateResume(value)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_switch"],
            "llvm::IRBuilder<>::CreateSwitch(value, default_block)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_bitcast"],
            "llvm::IRBuilder<>::CreateBitCast(value, target_type, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["builder_gep"],
            "llvm::IRBuilder<>::CreateGEP(pointee_type, value, indices, name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["function_type_arg_types"],
            "llvm::FunctionType::params() iteration",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["function_type_return_type"],
            "llvm::FunctionType::getReturnType()",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["function_args"],
            "llvm::Function::args() iteration",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["function_arg_types"],
            "llvm::Function::getFunctionType()->params() iteration",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["function_return_type"],
            "llvm::Function::getFunctionType()->getReturnType()",
        )
        self.assertEqual(data["provider_contract_migration_groups"]["function"], "module_function")
        self.assertEqual(data["provider_contract_migration_groups"]["get_global"], "module_function")
        self.assertEqual(data["provider_contract_migration_groups"]["find_global"], "module_function")
        self.assertEqual(data["provider_contract_migration_groups"]["module_ir"], "module_function")
        self.assertEqual(data["provider_contract_migration_groups"]["set_module_triple"], "module_function")
        self.assertIn(
            "llvm::Function::Create",
            data["provider_contract_migration_targets"]["function"],
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["bitcast_value"],
            "llvm::ConstantExpr::getBitCast(value, target_type)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["get_global"],
            "llvm::Module::getNamedValue(name) with required-symbol error handling",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["find_global"],
            "llvm::Module::getNamedValue(name)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["module_ir"],
            "llvm::Module::print(raw_string_ostream)",
        )
        self.assertEqual(
            data["provider_contract_migration_targets"]["set_module_triple"],
            "llvm::Module::setTargetTriple(triple)",
        )
        self.assertEqual(data["unmapped_symbols"], [])
        self.assertEqual(set(data["unused_exports"]), set(data["shim_exports"]))

    def test_producer_ir_migration_plan_format_is_production_focused(self):
        root = Path(__file__).resolve().parents[2]
        data = producer_ir_migration_plan_dict(scan_producer_ir_surface(root), root=root)

        text = format_producer_ir_migration_plan(data, top_files=3)

        self.assertIn("Producer IR shim migration plan:", text)
        self.assertIn("Total uses: 0", text)
        self.assertIn("Files: 0", text)
        self.assertNotIn("producer_codegen:", text)
        self.assertNotIn("type: 202", text)
        self.assertNotIn("tooling: 123", text)
        self.assertNotIn("tests: 369", text)
        self.assertIn("Factory boundary methods: 87", text)
        self.assertIn("Factory boundary methods by migration group:", text)
        self.assertIn("provider: 1 (_get_ir_backend)", text)
        self.assertIn("_create_module", text)
        self.assertIn("Factory boundary C++ targets:", text)
        self.assertIn("_alloca: llvm::IRBuilder<>::CreateAlloca(type, nullptr, name)", text)
        self.assertIn("_load: llvm::IRBuilder<>::CreateLoad(pointee_type, ptr, name)", text)
        self.assertIn("_store: llvm::IRBuilder<>::CreateStore(value, ptr)", text)
        self.assertIn("_position_at_end: llvm::IRBuilder<>::SetInsertPoint(block)", text)
        self.assertIn("_extract_value: llvm::IRBuilder<>::CreateExtractValue(aggregate, index, name)", text)
        self.assertIn(
            "_insert_value: llvm::IRBuilder<>::CreateInsertValue(aggregate, value, index, name)",
            text,
        )
        self.assertIn("_select: llvm::IRBuilder<>::CreateSelect(condition, true_value, false_value, name)", text)
        self.assertIn("_phi: llvm::IRBuilder<>::CreatePHI(type, reserved_values, name)", text)
        self.assertIn("_call: llvm::IRBuilder<>::CreateCall(callee, args, name)", text)
        self.assertIn("_add: llvm::IRBuilder<>::CreateAdd(lhs, rhs, name)", text)
        self.assertIn("_sdiv: llvm::IRBuilder<>::CreateSDiv(lhs, rhs, name)", text)
        self.assertIn("_and_: llvm::IRBuilder<>::CreateAnd(lhs, rhs, name)", text)
        self.assertIn("_icmp_signed: llvm::IRBuilder<>::CreateICmp(signed_predicate, lhs, rhs, name)", text)
        self.assertIn("_inttoptr: llvm::IRBuilder<>::CreateIntToPtr(value, target_type, name)", text)
        self.assertIn("_zext: llvm::IRBuilder<>::CreateZExt(value, target_type, name)", text)
        self.assertIn("_sitofp: llvm::IRBuilder<>::CreateSIToFP(value, target_type, name)", text)
        self.assertIn("_append_basic_block: llvm::BasicBlock::Create(context, name, function)", text)
        self.assertIn("_current_block: llvm::IRBuilder<>::GetInsertBlock()", text)
        self.assertIn("_current_function: llvm::IRBuilder<>::GetInsertBlock()->getParent()", text)
        self.assertIn("_block_is_terminated: llvm::BasicBlock::getTerminator() != nullptr", text)
        self.assertIn("_block_name: llvm::BasicBlock::getName()", text)
        self.assertIn("_branch: llvm::IRBuilder<>::CreateBr(target_block)", text)
        self.assertIn("_cbranch: llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)", text)
        self.assertIn("_ret: llvm::IRBuilder<>::CreateRet(value)", text)
        self.assertIn("_ret_void: llvm::IRBuilder<>::CreateRetVoid()", text)
        self.assertIn("_unreachable: llvm::IRBuilder<>::CreateUnreachable()", text)
        self.assertIn("_invoke: llvm::IRBuilder<>::CreateInvoke(callee, normal_block, unwind_block, args, name)", text)
        self.assertIn("_landingpad: llvm::IRBuilder<>::CreateLandingPad(type, clauses, cleanup, name)", text)
        self.assertIn("_resume: llvm::IRBuilder<>::CreateResume(value)", text)
        self.assertIn("_switch: llvm::IRBuilder<>::CreateSwitch(value, default_block)", text)
        self.assertIn("_bitcast: llvm::IRBuilder<>::CreateBitCast(value, target_type, name)", text)
        self.assertIn("_gep: llvm::IRBuilder<>::CreateGEP(pointee_type, value, indices, name)", text)
        self.assertIn("_bitcast_value: llvm::ConstantExpr::getBitCast(value, target_type)", text)
        self.assertIn("_gep_value: llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)", text)
        self.assertIn("_create_function: llvm::Function::Create", text)
        self.assertIn("_function_type_arg_types: llvm::FunctionType::params() iteration", text)
        self.assertIn("_function_type_return_type: llvm::FunctionType::getReturnType()", text)
        self.assertIn("_function_args: llvm::Function::args() iteration", text)
        self.assertIn("_function_arg_types: llvm::Function::getFunctionType()->params() iteration", text)
        self.assertIn("_function_return_type: llvm::Function::getFunctionType()->getReturnType()", text)
        self.assertIn("_get_global: llvm::Module::getNamedValue(name) with required-symbol error handling", text)
        self.assertIn("_find_global: llvm::Module::getNamedValue(name)", text)
        self.assertIn("_module_ir: llvm::Module::print(raw_string_ostream)", text)
        self.assertIn("_set_module_triple: llvm::Module::setTargetTriple(triple)", text)
        self.assertIn("_set_linkage: llvm::GlobalValue::setLinkage(linkage)", text)
        self.assertIn("_set_global_constant: llvm::GlobalVariable::setConstant(is_constant)", text)
        self.assertIn("_set_initializer: llvm::GlobalVariable::setInitializer(initializer)", text)
        self.assertIn("_ir_builder_at: llvm::IRBuilder<> builder(block)", text)
        self.assertIn("Provider contract methods: 85", text)
        self.assertIn("provider: 1 (cache_key)", text)
        self.assertIn("Provider contract methods by migration group:", text)
        self.assertIn("Provider contract C++ targets:", text)
        self.assertIn("builder_alloca: llvm::IRBuilder<>::CreateAlloca(type, nullptr, name)", text)
        self.assertIn("builder_load: llvm::IRBuilder<>::CreateLoad(pointee_type, ptr, name)", text)
        self.assertIn("builder_store: llvm::IRBuilder<>::CreateStore(value, ptr)", text)
        self.assertIn("builder_position_at_end: llvm::IRBuilder<>::SetInsertPoint(block)", text)
        self.assertIn("builder_extract_value: llvm::IRBuilder<>::CreateExtractValue(aggregate, index, name)", text)
        self.assertIn(
            "builder_insert_value: llvm::IRBuilder<>::CreateInsertValue(aggregate, value, index, name)",
            text,
        )
        self.assertIn(
            "builder_select: llvm::IRBuilder<>::CreateSelect(condition, true_value, false_value, name)",
            text,
        )
        self.assertIn("builder_phi: llvm::IRBuilder<>::CreatePHI(type, reserved_values, name)", text)
        self.assertIn("builder_call: llvm::IRBuilder<>::CreateCall(callee, args, name)", text)
        self.assertIn("builder_add: llvm::IRBuilder<>::CreateAdd(lhs, rhs, name)", text)
        self.assertIn("builder_sdiv: llvm::IRBuilder<>::CreateSDiv(lhs, rhs, name)", text)
        self.assertIn("builder_and_: llvm::IRBuilder<>::CreateAnd(lhs, rhs, name)", text)
        self.assertIn(
            "builder_icmp_signed: llvm::IRBuilder<>::CreateICmp(signed_predicate, lhs, rhs, name)",
            text,
        )
        self.assertIn("builder_inttoptr: llvm::IRBuilder<>::CreateIntToPtr(value, target_type, name)", text)
        self.assertIn("builder_zext: llvm::IRBuilder<>::CreateZExt(value, target_type, name)", text)
        self.assertIn("builder_sitofp: llvm::IRBuilder<>::CreateSIToFP(value, target_type, name)", text)
        self.assertIn("append_basic_block: llvm::BasicBlock::Create(context, name, function)", text)
        self.assertIn("builder_current_block: llvm::IRBuilder<>::GetInsertBlock()", text)
        self.assertIn("builder_current_function: llvm::IRBuilder<>::GetInsertBlock()->getParent()", text)
        self.assertIn("block_is_terminated: llvm::BasicBlock::getTerminator() != nullptr", text)
        self.assertIn("block_name: llvm::BasicBlock::getName()", text)
        self.assertIn("builder_branch: llvm::IRBuilder<>::CreateBr(target_block)", text)
        self.assertIn(
            "builder_conditional_branch: llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)",
            text,
        )
        self.assertIn("builder_return: llvm::IRBuilder<>::CreateRet(value)", text)
        self.assertIn("builder_return_void: llvm::IRBuilder<>::CreateRetVoid()", text)
        self.assertIn("builder_unreachable: llvm::IRBuilder<>::CreateUnreachable()", text)
        self.assertIn(
            "builder_invoke: llvm::IRBuilder<>::CreateInvoke(callee, normal_block, unwind_block, args, name)",
            text,
        )
        self.assertIn(
            "builder_landingpad: llvm::IRBuilder<>::CreateLandingPad(type, clauses, cleanup, name)",
            text,
        )
        self.assertIn("builder_resume: llvm::IRBuilder<>::CreateResume(value)", text)
        self.assertIn("builder_switch: llvm::IRBuilder<>::CreateSwitch(value, default_block)", text)
        self.assertIn("builder_bitcast: llvm::IRBuilder<>::CreateBitCast(value, target_type, name)", text)
        self.assertIn("builder_gep: llvm::IRBuilder<>::CreateGEP(pointee_type, value, indices, name)", text)
        self.assertIn("bitcast_value: llvm::ConstantExpr::getBitCast(value, target_type)", text)
        self.assertIn("gep_value: llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)", text)
        self.assertIn("function: llvm::Function::Create(function_type, linkage, name, module)", text)
        self.assertIn("function_type_arg_types: llvm::FunctionType::params() iteration", text)
        self.assertIn("function_type_return_type: llvm::FunctionType::getReturnType()", text)
        self.assertIn("function_args: llvm::Function::args() iteration", text)
        self.assertIn("function_arg_types: llvm::Function::getFunctionType()->params() iteration", text)
        self.assertIn("function_return_type: llvm::Function::getFunctionType()->getReturnType()", text)
        self.assertIn("get_global: llvm::Module::getNamedValue(name) with required-symbol error handling", text)
        self.assertIn("find_global: llvm::Module::getNamedValue(name)", text)
        self.assertIn("module_ir: llvm::Module::print(raw_string_ostream)", text)
        self.assertIn("set_module_triple: llvm::Module::setTargetTriple(triple)", text)
        self.assertIn("set_linkage: llvm::GlobalValue::setLinkage(linkage)", text)
        self.assertIn("set_global_constant: llvm::GlobalVariable::setConstant(is_constant)", text)
        self.assertIn("set_initializer: llvm::GlobalVariable::setInitializer(initializer)", text)
        self.assertIn("builder_at: llvm::IRBuilder<> builder(block)", text)
        self.assertNotIn("Top producer codegen files:", text)
        self.assertNotIn("cyc/codegen/llvmlite_ir_provider.py", text)
        self.assertNotIn("cyc/codegen/types.py", text)
        self.assertNotIn("cyc/codegen/type_predicates.py", text)
        self.assertNotIn("cyc/codegen/eh.py", text)
        self.assertNotIn("cyc/codegen/values.py", text)
        self.assertNotIn("cyc/codegen/llvm_gen.py", text)
        self.assertNotIn("cyc/codegen/variant.py", text)
        self.assertNotIn("cyc/codegen/externs.py", text)
        self.assertNotIn("cyc/codegen/container_set.py: 17 uses", text)
        self.assertNotIn("cyc/codegen/container_cleanup.py: 17 uses", text)
        self.assertNotIn("cyc/codegen/objects.py: 19 uses", text)
        self.assertNotIn("cyc/codegen/vref.py: 25 uses", text)
        self.assertNotIn("cyc/codegen/container_dict.py: 29 uses", text)
        self.assertNotIn("cyc/codegen/numeric.py: 31 uses", text)
        self.assertNotIn("cyc/codegen/memory.py: 30 uses", text)
        self.assertNotIn("cyc/codegen/container_slice_cleanup.py: 31 uses", text)
        self.assertNotIn("cyc/codegen/eh.py: 33 uses", text)
        self.assertNotIn("cyc/codegen/vref_wrappers.py: 33 uses", text)
        self.assertNotIn("cyc/codegen/container_list.py: 39 uses", text)
        self.assertNotIn("cyc/codegen/calls.py: 43 uses", text)
        self.assertNotIn("cyc/codegen/values.py: 42 uses", text)
        self.assertNotIn("cyc/codegen/vref_tables.py: 44 uses", text)
        self.assertNotIn("cyc/codegen/container_utils.py: 44 uses", text)
        self.assertNotIn("cyc/codegen/inline_builtins.py: 54 uses", text)
        self.assertNotIn("cyc/codegen/vref_wrappers.py: 47 uses", text)
        self.assertNotIn("cyc/codegen/container_cleanup.py: 50 uses", text)
        self.assertNotIn("cyc/codegen/eh.py: 61 uses", text)
        self.assertNotIn("cyc/codegen/llvm_gen.py: 54 uses", text)
        self.assertNotIn("cyc/codegen/types.py: 51 uses", text)

    def test_cli_prints_producer_ir_migration_plan(self):
        root = Path(__file__).resolve().parents[2]
        stdout = StringIO()

        with redirect_stdout(stdout):
            exit_code = audit_main(
                [
                    "--root",
                    str(root),
                    "--print-producer-ir-migration-plan",
                    "--producer-ir-plan-top-files",
                    "2",
                ]
            )

        output = stdout.getvalue()
        self.assertEqual(0, exit_code)
        self.assertIn("Producer IR shim migration plan:", output)
        self.assertIn("Factory boundary methods: 87", output)
        self.assertIn("Factory boundary methods by migration group:", output)
        self.assertIn("provider: 1 (_get_ir_backend)", output)
        self.assertIn("Factory boundary C++ targets:", output)
        self.assertIn("_alloca: llvm::IRBuilder<>::CreateAlloca(type, nullptr, name)", output)
        self.assertIn("_load: llvm::IRBuilder<>::CreateLoad(pointee_type, ptr, name)", output)
        self.assertIn("_store: llvm::IRBuilder<>::CreateStore(value, ptr)", output)
        self.assertIn("_position_at_end: llvm::IRBuilder<>::SetInsertPoint(block)", output)
        self.assertIn("_extract_value: llvm::IRBuilder<>::CreateExtractValue(aggregate, index, name)", output)
        self.assertIn(
            "_insert_value: llvm::IRBuilder<>::CreateInsertValue(aggregate, value, index, name)",
            output,
        )
        self.assertIn("_select: llvm::IRBuilder<>::CreateSelect(condition, true_value, false_value, name)", output)
        self.assertIn("_phi: llvm::IRBuilder<>::CreatePHI(type, reserved_values, name)", output)
        self.assertIn("_call: llvm::IRBuilder<>::CreateCall(callee, args, name)", output)
        self.assertIn("_add: llvm::IRBuilder<>::CreateAdd(lhs, rhs, name)", output)
        self.assertIn("_sdiv: llvm::IRBuilder<>::CreateSDiv(lhs, rhs, name)", output)
        self.assertIn("_and_: llvm::IRBuilder<>::CreateAnd(lhs, rhs, name)", output)
        self.assertIn("_icmp_signed: llvm::IRBuilder<>::CreateICmp(signed_predicate, lhs, rhs, name)", output)
        self.assertIn("_inttoptr: llvm::IRBuilder<>::CreateIntToPtr(value, target_type, name)", output)
        self.assertIn("_zext: llvm::IRBuilder<>::CreateZExt(value, target_type, name)", output)
        self.assertIn("_sitofp: llvm::IRBuilder<>::CreateSIToFP(value, target_type, name)", output)
        self.assertIn("_append_basic_block: llvm::BasicBlock::Create(context, name, function)", output)
        self.assertIn("_current_block: llvm::IRBuilder<>::GetInsertBlock()", output)
        self.assertIn("_current_function: llvm::IRBuilder<>::GetInsertBlock()->getParent()", output)
        self.assertIn("_block_is_terminated: llvm::BasicBlock::getTerminator() != nullptr", output)
        self.assertIn("_block_name: llvm::BasicBlock::getName()", output)
        self.assertIn("_branch: llvm::IRBuilder<>::CreateBr(target_block)", output)
        self.assertIn("_cbranch: llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)", output)
        self.assertIn("_ret: llvm::IRBuilder<>::CreateRet(value)", output)
        self.assertIn("_ret_void: llvm::IRBuilder<>::CreateRetVoid()", output)
        self.assertIn("_unreachable: llvm::IRBuilder<>::CreateUnreachable()", output)
        self.assertIn("_invoke: llvm::IRBuilder<>::CreateInvoke(callee, normal_block, unwind_block, args, name)", output)
        self.assertIn("_landingpad: llvm::IRBuilder<>::CreateLandingPad(type, clauses, cleanup, name)", output)
        self.assertIn("_resume: llvm::IRBuilder<>::CreateResume(value)", output)
        self.assertIn("_switch: llvm::IRBuilder<>::CreateSwitch(value, default_block)", output)
        self.assertIn("_bitcast: llvm::IRBuilder<>::CreateBitCast(value, target_type, name)", output)
        self.assertIn("_gep: llvm::IRBuilder<>::CreateGEP(pointee_type, value, indices, name)", output)
        self.assertIn("_bitcast_value: llvm::ConstantExpr::getBitCast(value, target_type)", output)
        self.assertIn("_gep_value: llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)", output)
        self.assertIn("_create_module: std::make_unique<llvm::Module>(name, context)", output)
        self.assertIn("_function_type_arg_types: llvm::FunctionType::params() iteration", output)
        self.assertIn("_function_type_return_type: llvm::FunctionType::getReturnType()", output)
        self.assertIn("_function_args: llvm::Function::args() iteration", output)
        self.assertIn("_function_arg_types: llvm::Function::getFunctionType()->params() iteration", output)
        self.assertIn("_function_return_type: llvm::Function::getFunctionType()->getReturnType()", output)
        self.assertIn("_get_global: llvm::Module::getNamedValue(name) with required-symbol error handling", output)
        self.assertIn("_find_global: llvm::Module::getNamedValue(name)", output)
        self.assertIn("_module_ir: llvm::Module::print(raw_string_ostream)", output)
        self.assertIn("_set_module_triple: llvm::Module::setTargetTriple(triple)", output)
        self.assertIn("_set_linkage: llvm::GlobalValue::setLinkage(linkage)", output)
        self.assertIn("_set_global_constant: llvm::GlobalVariable::setConstant(is_constant)", output)
        self.assertIn("_set_initializer: llvm::GlobalVariable::setInitializer(initializer)", output)
        self.assertIn("_const: llvm::Constant / llvm::ConstantInt", output)
        self.assertIn("Provider contract methods: 85", output)
        self.assertIn("provider: 1 (cache_key)", output)
        self.assertIn("Provider contract methods by migration group:", output)
        self.assertIn("Provider contract C++ targets:", output)
        self.assertIn("builder_alloca: llvm::IRBuilder<>::CreateAlloca(type, nullptr, name)", output)
        self.assertIn("builder_load: llvm::IRBuilder<>::CreateLoad(pointee_type, ptr, name)", output)
        self.assertIn("builder_store: llvm::IRBuilder<>::CreateStore(value, ptr)", output)
        self.assertIn("builder_position_at_end: llvm::IRBuilder<>::SetInsertPoint(block)", output)
        self.assertIn("builder_extract_value: llvm::IRBuilder<>::CreateExtractValue(aggregate, index, name)", output)
        self.assertIn(
            "builder_insert_value: llvm::IRBuilder<>::CreateInsertValue(aggregate, value, index, name)",
            output,
        )
        self.assertIn(
            "builder_select: llvm::IRBuilder<>::CreateSelect(condition, true_value, false_value, name)",
            output,
        )
        self.assertIn("builder_phi: llvm::IRBuilder<>::CreatePHI(type, reserved_values, name)", output)
        self.assertIn("builder_call: llvm::IRBuilder<>::CreateCall(callee, args, name)", output)
        self.assertIn("builder_add: llvm::IRBuilder<>::CreateAdd(lhs, rhs, name)", output)
        self.assertIn("builder_sdiv: llvm::IRBuilder<>::CreateSDiv(lhs, rhs, name)", output)
        self.assertIn("builder_and_: llvm::IRBuilder<>::CreateAnd(lhs, rhs, name)", output)
        self.assertIn(
            "builder_icmp_signed: llvm::IRBuilder<>::CreateICmp(signed_predicate, lhs, rhs, name)",
            output,
        )
        self.assertIn("builder_inttoptr: llvm::IRBuilder<>::CreateIntToPtr(value, target_type, name)", output)
        self.assertIn("builder_zext: llvm::IRBuilder<>::CreateZExt(value, target_type, name)", output)
        self.assertIn("builder_sitofp: llvm::IRBuilder<>::CreateSIToFP(value, target_type, name)", output)
        self.assertIn("append_basic_block: llvm::BasicBlock::Create(context, name, function)", output)
        self.assertIn("builder_current_block: llvm::IRBuilder<>::GetInsertBlock()", output)
        self.assertIn("builder_current_function: llvm::IRBuilder<>::GetInsertBlock()->getParent()", output)
        self.assertIn("builder_bitcast: llvm::IRBuilder<>::CreateBitCast(value, target_type, name)", output)
        self.assertIn("builder_gep: llvm::IRBuilder<>::CreateGEP(pointee_type, value, indices, name)", output)
        self.assertIn("block_is_terminated: llvm::BasicBlock::getTerminator() != nullptr", output)
        self.assertIn("block_name: llvm::BasicBlock::getName()", output)
        self.assertIn("builder_branch: llvm::IRBuilder<>::CreateBr(target_block)", output)
        self.assertIn(
            "builder_conditional_branch: llvm::IRBuilder<>::CreateCondBr(condition, true_block, false_block)",
            output,
        )
        self.assertIn("builder_return: llvm::IRBuilder<>::CreateRet(value)", output)
        self.assertIn("builder_return_void: llvm::IRBuilder<>::CreateRetVoid()", output)
        self.assertIn("builder_unreachable: llvm::IRBuilder<>::CreateUnreachable()", output)
        self.assertIn(
            "builder_invoke: llvm::IRBuilder<>::CreateInvoke(callee, normal_block, unwind_block, args, name)",
            output,
        )
        self.assertIn(
            "builder_landingpad: llvm::IRBuilder<>::CreateLandingPad(type, clauses, cleanup, name)",
            output,
        )
        self.assertIn("builder_resume: llvm::IRBuilder<>::CreateResume(value)", output)
        self.assertIn("builder_switch: llvm::IRBuilder<>::CreateSwitch(value, default_block)", output)
        self.assertIn("bitcast_value: llvm::ConstantExpr::getBitCast(value, target_type)", output)
        self.assertIn("gep_value: llvm::ConstantExpr::getGetElementPtr(pointee_type, value, indices)", output)
        self.assertIn("function: llvm::Function::Create(function_type, linkage, name, module)", output)
        self.assertIn("function_type_arg_types: llvm::FunctionType::params() iteration", output)
        self.assertIn("function_type_return_type: llvm::FunctionType::getReturnType()", output)
        self.assertIn("function_args: llvm::Function::args() iteration", output)
        self.assertIn("function_arg_types: llvm::Function::getFunctionType()->params() iteration", output)
        self.assertIn("function_return_type: llvm::Function::getFunctionType()->getReturnType()", output)
        self.assertIn("get_global: llvm::Module::getNamedValue(name) with required-symbol error handling", output)
        self.assertIn("find_global: llvm::Module::getNamedValue(name)", output)
        self.assertIn("module_ir: llvm::Module::print(raw_string_ostream)", output)
        self.assertIn("set_module_triple: llvm::Module::setTargetTriple(triple)", output)
        self.assertIn("set_linkage: llvm::GlobalValue::setLinkage(linkage)", output)
        self.assertIn("set_global_constant: llvm::GlobalVariable::setConstant(is_constant)", output)
        self.assertIn("set_initializer: llvm::GlobalVariable::setInitializer(initializer)", output)
        self.assertNotIn("cyc/codegen/llvmlite_ir_provider.py", output)
        self.assertNotIn("cyc/codegen/types.py", output)
        self.assertNotIn("cyc/codegen/type_predicates.py", output)
        self.assertNotIn("cyc/codegen/externs.py: 3 uses", output)
        self.assertNotIn("cyc/codegen/variant.py: 13 uses", output)
        self.assertNotIn("cyc/codegen/container_set.py: 17 uses", output)
        self.assertNotIn("cyc/codegen/container_cleanup.py: 17 uses", output)
        self.assertNotIn("cyc/codegen/objects.py: 19 uses", output)
        self.assertNotIn("cyc/codegen/vref.py: 25 uses", output)
        self.assertNotIn("cyc/codegen/container_dict.py: 29 uses", output)
        self.assertNotIn("cyc/codegen/memory.py: 30 uses", output)
        self.assertNotIn("cyc/codegen/numeric.py: 31 uses", output)
        self.assertNotIn("cyc/codegen/container_slice_cleanup.py: 31 uses", output)
        self.assertNotIn("cyc/codegen/eh.py: 33 uses", output)
        self.assertNotIn("cyc/codegen/container_list.py: 39 uses", output)
        self.assertNotIn("cyc/codegen/calls.py: 43 uses", output)
        self.assertNotIn("cyc/codegen/values.py: 42 uses", output)
        self.assertNotIn("cyc/codegen/vref_tables.py: 44 uses", output)
        self.assertNotIn("cyc/codegen/container_utils.py: 44 uses", output)
        self.assertNotIn("cyc/codegen/inline_builtins.py: 54 uses", output)
        self.assertNotIn("cyc/codegen/vref_wrappers.py: 47 uses", output)
        self.assertNotIn("cyc/codegen/eh.py: 61 uses", output)
        self.assertNotIn("cyc/codegen/llvm_gen.py: 54 uses", output)
        self.assertNotIn("cyc/codegen/types.py: 51 uses", output)

    def test_current_backend_inventory_scopes_runtime_backend_dependencies(self):
        root = Path(__file__).resolve().parents[2]

        hits = scan_cy_lljit_backend_migration(root)
        runtime_hits = [hit for hit in hits if hit.scope == "runtime_backend"]
        legacy_hits = [hit for hit in hits if hit.scope == "legacy_backend"]

        binding_paths = {
            hit.path
            for hit in runtime_hits
            if hit.kind == "llvmlite_binding_import"
        }
        mcjit_paths = {
            hit.path
            for hit in legacy_hits
            if hit.kind == "mcjit_create_compiler"
        }
        legacy_binding_paths = {
            hit.path
            for hit in legacy_hits
            if hit.kind == "llvmlite_binding_import"
        }
        compiler_symbols = {
            hit.symbol
            for hit in runtime_hits
            if hit.path == "cyc/support.py" and hit.kind == "compiler_subprocess"
        }
        legacy_compiler_symbols = {
            hit.symbol
            for hit in legacy_hits
            if hit.path == "cyc/legacy_llvm_backend.py" and hit.kind == "compiler_subprocess"
        }

        self.assertEqual(set(), binding_paths)
        self.assertEqual(set(), legacy_binding_paths)
        self.assertEqual(set(), mcjit_paths)
        self.assertEqual(set(), compiler_symbols)
        self.assertEqual(set(), legacy_compiler_symbols)

    def test_current_inventory_has_no_external_build_tools(self):
        root = Path(__file__).resolve().parents[2]

        hits = scan_cy_lljit_backend_migration(root)
        data = external_build_tool_summary_dict(hits)

        self.assertEqual(external_build_tool_hits(hits), ())
        self.assertTrue(external_build_tools_allowed(hits))
        self.assertEqual(data["total"], 0)

    def test_current_inventory_has_only_the_transitional_codegen_ir_shim(self):
        root = Path(__file__).resolve().parents[2]

        hits = scan_cy_lljit_backend_migration(root)

        self.assertEqual(
            list(CURRENT_ALLOWED_HITS),
            [
                (hit.path, hit.kind, hit.symbol, hit.scope)
                for hit in hits
            ],
        )
        self.assertTrue(current_allowed_inventory(hits))

    def test_current_support_ir_hot_path_has_no_non_test_calls(self):
        root = Path(__file__).resolve().parents[2]

        hits = scan_support_ir_hot_path(root)

        self.assertTrue(support_ir_hot_path_allowed(hits))
        self.assertEqual([hit for hit in hits if hit.scope != "tests"], [])

    def test_current_support_ir_cache_api_has_no_non_test_definitions(self):
        root = Path(__file__).resolve().parents[2]

        hits = scan_support_ir_cache_api_definitions(root)

        self.assertTrue(support_ir_cache_api_definitions_allowed(hits))
        self.assertEqual([hit for hit in hits if hit.scope != "tests"], [])

    def test_support_ir_cache_api_rejects_runtime_definition(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc").mkdir()
            (root / "cyc" / "support.py").write_text(
                "def ensure_support_ir():\n    raise RuntimeError('removed')\n",
                encoding="utf-8",
            )

            hits = scan_support_ir_cache_api_definitions(root)
            data = support_ir_cache_api_summary_dict(hits)

        self.assertFalse(support_ir_cache_api_definitions_allowed(hits))
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["by_name"]["ensure_support_ir"], 1)
        self.assertEqual(hits[0].scope, "runtime_backend")

    def test_support_ir_hot_path_rejects_runtime_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc").mkdir()
            (root / "cyc" / "support.py").write_text(
                "def run():\n    return ensure_support_ir()\n",
                encoding="utf-8",
            )

            hits = scan_support_ir_hot_path(root)

        self.assertFalse(support_ir_hot_path_allowed(hits))
        self.assertEqual(hits[0].scope, "runtime_backend")
        self.assertEqual(hits[0].call, "ensure_support_ir")

    def test_support_ir_hot_path_summary_reports_scopes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_dir = root / "tests" / "unit"
            test_dir.mkdir(parents=True)
            (test_dir / "test_support.py").write_text(
                "def test_guard():\n    ensure_support_ir()\n",
                encoding="utf-8",
            )

            hits = scan_support_ir_hot_path(root)
            data = support_ir_hot_path_summary_dict(hits)

        self.assertEqual(data["total"], 1)
        self.assertEqual(data["by_scope"]["tests"], 1)
        self.assertTrue(support_ir_hot_path_allowed(hits))

    def test_current_support_ir_file_references_are_only_allowed_guards(self):
        root = Path(__file__).resolve().parents[2]

        hits = scan_support_ir_file_references(root)

        self.assertTrue(support_ir_file_references_allowed(hits))

    def test_support_ir_file_references_reject_runtime_direct_reads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc").mkdir()
            (root / "cyc" / "support.py").write_text(
                "def run():\n    return open('support/support.ll').read()\n",
                encoding="utf-8",
            )

            hits = scan_support_ir_file_references(root)

        self.assertFalse(support_ir_file_references_allowed(hits))
        self.assertEqual(hits[0].scope, "runtime_backend")
        self.assertEqual(hits[0].literal, "support/support.ll")

    def test_support_ir_file_references_reject_removed_ensure_support_ir_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc").mkdir()
            (root / "cyc" / "support.py").write_text(
                "def ensure_support_ir():\n    return open('support/support.ll').read()\n",
                encoding="utf-8",
            )

            hits = scan_support_ir_file_references(root)
            data = support_ir_file_reference_summary_dict(hits)

        self.assertFalse(support_ir_file_references_allowed(hits))
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["by_scope"]["runtime_backend"], 1)

    def test_current_producer_inventory_tracks_llvmlite_ir_codegen(self):
        root = Path(__file__).resolve().parents[2]

        hits = scan_cy_lljit_backend_migration(root)
        producer_hits = [hit for hit in hits if hit.scope == "producer_codegen"]
        ir_paths = {
            hit.path
            for hit in producer_hits
            if hit.kind == "llvmlite_ir_import"
        }
        ir_symbols = {
            hit.symbol
            for hit in producer_hits
            if hit.kind == "llvmlite_ir_import"
        }
        binding_paths = {
            hit.path
            for hit in producer_hits
            if hit.kind == "llvmlite_binding_import"
        }

        self.assertEqual({"cyc/codegen/llvmlite_ir_provider.py"}, ir_paths)
        self.assertEqual({"llvmlite.ir"}, ir_symbols)
        self.assertEqual(set(), binding_paths)

    def test_summary_reports_scope_kind_counts(self):
        hits = (
            BackendMigrationHit(
                path="cyc/support.py",
                line=1,
                column=0,
                kind="llvmlite_binding_import",
                symbol="llvmlite.binding",
                scope="runtime_backend",
                text="import llvmlite.binding as llvm",
            ),
            BackendMigrationHit(
                path="cyc/codegen/llvm_gen.py",
                line=2,
                column=0,
                kind="llvmlite_ir_import",
                symbol="llvmlite.ir",
                scope="producer_codegen",
                text="import llvmlite.ir as ll",
            ),
        )

        data = migration_summary_dict(hits)
        summary = format_migration_summary(hits)

        self.assertEqual(data["total"], 2)
        self.assertEqual(data["by_kind"]["llvmlite_binding_import"], 1)
        self.assertEqual(data["by_scope"]["runtime_backend"], 1)
        self.assertEqual(data["by_scope_kind"]["producer_codegen:llvmlite_ir_import"], 1)
        self.assertIn("Cy LLJIT backend migration source audit:", summary)
        self.assertIn("By kind:", summary)

    def test_scanner_detects_backend_patterns_in_temp_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc" / "codegen").mkdir(parents=True)
            (root / "tools").mkdir()
            (root / "tests").mkdir()
            (root / "cyc" / "support.py").write_text(
                textwrap.dedent(
                    """
                    import subprocess
                    import os
                    import llvmlite.binding as llvm

                    def compile_module(mod, target_machine):
                        engine = llvm.create_mcjit_compiler(mod, target_machine)
                        subprocess.run(["clang++", "input.o", "-o", "a.out"])
                        subprocess.check_call(["/usr/bin/clang", "-c", "input.c"])
                        subprocess.run("c++ input.o -o a.out", shell=True)
                        subprocess.run(["xcrun", "--sdk", "macosx", "clang++", "input.o"])
                        subprocess.run(["ld", "-o", "a.out", "input.o"])
                        subprocess.run(["llvm-ar", "rcs", "libinput.a", "input.o"])
                        subprocess.run(["ranlib", "libinput.a"])
                        subprocess.run(["xcrun", "ld64", "-o", "a.out", "input.o"])
                        os.system("clang -S -emit-llvm support.cpp")
                        return engine
                    """
                ),
                encoding="utf-8",
            )
            (root / "cyc" / "optimization.py").write_text(
                "from llvmlite import binding\n",
                encoding="utf-8",
            )
            (root / "cyc" / "codegen" / "llvm_gen.py").write_text(
                "import llvmlite.ir as ll\nfrom llvmlite.ir.instructions import CatchClause\n",
                encoding="utf-8",
            )

            hits = scan_cy_lljit_backend_migration(root)

        scoped_kinds = {(hit.scope, hit.kind, hit.symbol) for hit in hits}
        self.assertIn(
            ("runtime_backend", "llvmlite_binding_import", "llvmlite.binding"),
            scoped_kinds,
        )
        self.assertIn(
            ("runtime_backend", "mcjit_create_compiler", "llvm.create_mcjit_compiler"),
            scoped_kinds,
        )
        self.assertIn(
            ("runtime_backend", "compiler_subprocess", "clang++"),
            scoped_kinds,
        )
        self.assertIn(
            ("runtime_backend", "compiler_subprocess", "clang"),
            scoped_kinds,
        )
        self.assertIn(
            ("runtime_backend", "compiler_subprocess", "c++"),
            scoped_kinds,
        )
        self.assertIn(
            ("runtime_backend", "compiler_subprocess", "ld"),
            scoped_kinds,
        )
        self.assertIn(
            ("runtime_backend", "compiler_subprocess", "llvm-ar"),
            scoped_kinds,
        )
        self.assertIn(
            ("runtime_backend", "compiler_subprocess", "ranlib"),
            scoped_kinds,
        )
        self.assertIn(
            ("runtime_backend", "compiler_subprocess", "ld64"),
            scoped_kinds,
        )
        self.assertIn(
            ("producer_codegen", "llvmlite_ir_import", "llvmlite.ir"),
            scoped_kinds,
        )
        self.assertIn(
            ("producer_codegen", "llvmlite_ir_import", "llvmlite.ir.instructions.CatchClause"),
            scoped_kinds,
        )

    def test_empty_tree_has_no_hits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc").mkdir()

            hits = scan_cy_lljit_backend_migration(root)

        self.assertEqual(hits, ())
        self.assertFalse(current_allowed_inventory(hits))

    def test_cli_enforces_current_inventory(self):
        root = Path(__file__).resolve().parents[2]

        with redirect_stdout(StringIO()):
            exit_code = audit_main(
                [
                    "--root",
                    str(root),
                    "--enforce-current-inventory",
                ]
            )

        self.assertEqual(0, exit_code)

    def test_cli_enforces_no_external_build_tools(self):
        root = Path(__file__).resolve().parents[2]

        with redirect_stdout(StringIO()):
            exit_code = audit_main(
                [
                    "--root",
                    str(root),
                    "--enforce-no-external-build-tools",
                ]
            )

        self.assertEqual(0, exit_code)

    def test_cli_writes_external_build_tool_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc").mkdir()
            (root / "cyc" / "support.py").write_text(
                "import subprocess\nsubprocess.run(['ld', '-o', 'program', 'main.o'])\n",
                encoding="utf-8",
            )
            output = root / "external-tools.json"

            with redirect_stdout(StringIO()):
                exit_code = audit_main(
                    [
                        "--root",
                        str(root),
                        "--external-build-tools-json",
                        str(output),
                    ]
                )
            data = json.loads(output.read_text(encoding="utf-8"))

        self.assertEqual(0, exit_code)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["by_symbol"], {"ld": 1})
        self.assertEqual(data["by_scope"], {"runtime_backend": 1})

    def test_cli_enforces_current_producer_ir_surface(self):
        root = Path(__file__).resolve().parents[2]

        with redirect_stdout(StringIO()):
            exit_code = audit_main(
                [
                    "--root",
                    str(root),
                    "--enforce-producer-ir-surface",
                ]
            )

        self.assertEqual(0, exit_code)

    def test_cli_enforces_no_support_ir_hot_path(self):
        root = Path(__file__).resolve().parents[2]

        with redirect_stdout(StringIO()):
            exit_code = audit_main(
                [
                    "--root",
                    str(root),
                    "--enforce-no-support-ir-hot-path",
                ]
            )

        self.assertEqual(0, exit_code)

    def test_cli_enforces_no_support_ir_file_references(self):
        root = Path(__file__).resolve().parents[2]

        with redirect_stdout(StringIO()):
            exit_code = audit_main(
                [
                    "--root",
                    str(root),
                    "--enforce-no-support-ir-file-references",
                ]
            )

        self.assertEqual(0, exit_code)

    def test_cli_enforces_no_support_ir_cache_api(self):
        root = Path(__file__).resolve().parents[2]

        with redirect_stdout(StringIO()):
            exit_code = audit_main(
                [
                    "--root",
                    str(root),
                    "--enforce-no-support-ir-cache-api",
                ]
            )

        self.assertEqual(0, exit_code)

    def test_cli_rejects_support_ir_hot_path_runtime_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc").mkdir()
            (root / "cyc" / "support.py").write_text(
                "def run():\n    return ensure_support_ir()\n",
                encoding="utf-8",
            )

            with redirect_stdout(StringIO()):
                exit_code = audit_main(
                    [
                        "--root",
                        str(root),
                        "--enforce-no-support-ir-hot-path",
                    ]
                )

        self.assertEqual(1, exit_code)

    def test_cli_rejects_support_ir_cache_api_runtime_definition(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc").mkdir()
            (root / "cyc" / "support.py").write_text(
                "def ensure_support_ir():\n    return 'support/support.ll'\n",
                encoding="utf-8",
            )

            with redirect_stdout(StringIO()):
                exit_code = audit_main(
                    [
                        "--root",
                        str(root),
                        "--enforce-no-support-ir-cache-api",
                    ]
                )

        self.assertEqual(1, exit_code)

    def test_cli_rejects_support_ir_file_reference_runtime_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc").mkdir()
            (root / "cyc" / "support.py").write_text(
                "def run():\n    return open('support/support.ll').read()\n",
                encoding="utf-8",
            )

            with redirect_stdout(StringIO()):
                exit_code = audit_main(
                    [
                        "--root",
                        str(root),
                        "--enforce-no-support-ir-file-references",
                    ]
                )

        self.assertEqual(1, exit_code)

    def test_cli_rejects_unknown_producer_ir_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codegen_dir = root / "cyc" / "codegen"
            codegen_dir.mkdir(parents=True)
            (codegen_dir / "uses.py").write_text(
                "from cyc.codegen import ir as ll\nvalue = ll.UndefValue\n",
                encoding="utf-8",
            )

            with redirect_stdout(StringIO()):
                exit_code = audit_main(
                    [
                        "--root",
                        str(root),
                        "--enforce-producer-ir-surface",
                    ]
                )

        self.assertEqual(1, exit_code)

    def test_cli_rejects_extra_producer_ir_shim_import_even_without_symbol_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codegen_dir = root / "cyc" / "codegen"
            codegen_dir.mkdir(parents=True)
            (codegen_dir / "ir_factory.py").write_text(
                "from cyc.codegen import ir as ll\n",
                encoding="utf-8",
            )
            (codegen_dir / "numeric.py").write_text(
                "from cyc.codegen import ir as ll\n\nVALUE = 1\n",
                encoding="utf-8",
            )

            with redirect_stdout(StringIO()):
                exit_code = audit_main(
                    [
                        "--root",
                        str(root),
                        "--enforce-producer-ir-surface",
                    ]
                )

        self.assertEqual(1, exit_code)

    def test_cli_rejects_expanded_producer_ir_shim_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codegen_dir = root / "cyc" / "codegen"
            codegen_dir.mkdir(parents=True)
            (codegen_dir / "ir.py").write_text(
                "__all__ = ['IRBuilder', 'UndefValue']\n",
                encoding="utf-8",
            )
            (codegen_dir / "uses.py").write_text(
                "from cyc.codegen import ir as ll\nvalue = ll.IRBuilder\n",
                encoding="utf-8",
            )

            with redirect_stdout(StringIO()):
                exit_code = audit_main(
                    [
                        "--root",
                        str(root),
                        "--enforce-producer-ir-surface",
                    ]
                )

        self.assertEqual(1, exit_code)

    def test_cli_rejects_missing_producer_ir_shim_migration_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            codegen_dir = root / "cyc" / "codegen"
            codegen_dir.mkdir(parents=True)
            (codegen_dir / "ir.py").write_text(
                textwrap.dedent(
                    """
                    from types import MappingProxyType

                    __all__ = ["IRBuilder", "Module"]
                    IR_BUILDER_MIGRATION_TARGETS = MappingProxyType({
                        "IRBuilder": "llvm::IRBuilder<>",
                        "Module": "llvm::Module",
                    })
                    IR_BUILDER_MIGRATION_GROUPS = MappingProxyType({
                        "IRBuilder": "builder",
                    })
                    """
                ),
                encoding="utf-8",
            )
            (codegen_dir / "uses.py").write_text(
                "from cyc.codegen import ir as ll\nvalue = ll.IRBuilder\n",
                encoding="utf-8",
            )

            with redirect_stdout(StringIO()):
                exit_code = audit_main(
                    [
                        "--root",
                        str(root),
                        "--enforce-producer-ir-surface",
                    ]
                )

        self.assertEqual(1, exit_code)

    def test_cli_rejects_non_current_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc" / "codegen").mkdir(parents=True)
            (root / "cyc" / "codegen" / "other.py").write_text(
                "import llvmlite.ir as ll\n",
                encoding="utf-8",
            )

            with redirect_stdout(StringIO()):
                exit_code = audit_main(
                    [
                        "--root",
                        str(root),
                        "--enforce-current-inventory",
                    ]
                )

        self.assertEqual(1, exit_code)

    def test_cli_rejects_external_build_tool_subprocess(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "cyc").mkdir()
            (root / "cyc" / "support.py").write_text(
                "import subprocess\nsubprocess.run(['llvm-ar', 'rcs', 'libmain.a', 'main.o'])\n",
                encoding="utf-8",
            )

            with redirect_stdout(StringIO()):
                exit_code = audit_main(
                    [
                        "--root",
                        str(root),
                        "--enforce-no-external-build-tools",
                    ]
                )

        self.assertEqual(1, exit_code)

    def test_scanner_ignores_mock_assertions_about_compiler_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_dir = root / "tests" / "unit"
            test_dir.mkdir(parents=True)
            (test_dir / "test_mock.py").write_text(
                textwrap.dedent(
                    """
                    def test_mocked_run(run):
                        run.assert_called_once_with(["clang++", "module.o"])
                        run.assert_any_call(["ld", "-o", "program", "module.o"])
                        run.assert_any_call(["llvm-ar", "rcs", "libmodule.a", "module.o"])
                    """
                ),
                encoding="utf-8",
            )

            hits = scan_cy_lljit_backend_migration(root)

        self.assertEqual([hit for hit in hits if hit.kind == "compiler_subprocess"], [])


if __name__ == "__main__":
    unittest.main()
