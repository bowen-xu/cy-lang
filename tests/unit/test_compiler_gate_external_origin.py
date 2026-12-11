"""Behavioral probes verifying the external container type origin gate."""

from __future__ import annotations

import unittest
from functools import partial
from pathlib import Path
from unittest.mock import patch

from tests.unit.codegen_ir_helpers import create_test_ir_backend_provider
from tools.compiler_gate_external_origin import (
    external_origin_reaches_cleanup,
    external_origin_runtime_container_only,
)
from tools.compiler_gate_probe_contract import (
    compile_gate_file_with_provider,
    llvm_reachable_cleanup_ir,
)


class ExternalOriginGateTests(unittest.TestCase):
    """Verifies that both the real compilation pipeline and invalid-origin outcomes are covered by the gate."""

    def test_container_origin_probe_rejects_missing_metadata(self) -> None:
        self.assertTrue(external_origin_runtime_container_only())
        with patch(
            "tools.compiler_gate_external_origin.collect_external_dependency_value_type_origins",
            return_value={},
        ):
            self.assertFalse(external_origin_runtime_container_only())

    def test_external_cleanup_probe_uses_arbitrary_module_and_type(self) -> None:
        root = Path(__file__).resolve().parents[2]
        compiler = partial(
            compile_gate_file_with_provider,
            ir_backend_provider=create_test_ir_backend_provider(),
        )
        self.assertTrue(external_origin_reaches_cleanup(root, compiler))

    def test_external_cleanup_probe_rejects_missing_call(self) -> None:
        def incomplete_compiler(
            filepath: str,
            *,
            search_paths: list[str],
            compiled: dict[str, object],
            externalize_imported_dependencies: bool = False,
            opt_level: str | int | None = 0,
        ) -> str:
            _ = (
                filepath,
                search_paths,
                compiled,
                externalize_imported_dependencies,
                opt_level,
            )
            return 'declare void @"freight__Crate____del__"(ptr)'

        self.assertFalse(
            external_origin_reaches_cleanup(Path.cwd(), incomplete_compiler)
        )


class ReachableCleanupGateTests(unittest.TestCase):
    """Accepts only cleanups reachable from the caller to avoid treating unrelated functions as evidence."""

    def test_reachable_wrappers_and_unrelated_functions(self) -> None:
        ir = """
define void @root() {
  invoke void @__cy_container_owner_dtor_a(ptr %slot) to label %done unwind label %error
}
define internal void @__cy_container_owner_dtor_a(ptr %slot) {
  call void @__cy_list_dtor_b(ptr %slot)
}
define internal void @__cy_list_dtor_b(ptr %slot) {
  call void @cy_list_free(ptr %slot)
  invoke void @__cy_set_dtor_c(ptr %slot) to label %done unwind label %error
}
define internal void @__cy_set_dtor_c(ptr %slot) {
  call void @cy_set_free(ptr %slot)
  invoke void @__cy_dtor_variant_d(ptr %slot) to label %done unwind label %error
}
define internal void @__cy_dtor_variant_d(ptr %slot) {
  call void @variant_member_cleanup()
}
define internal void @unrelated() {
  call void @wrong_cleanup()
}
"""
        result = llvm_reachable_cleanup_ir(
            ir,
            ir[
                ir.index("define void @root") : ir.index(
                    "define internal void @__cy_container"
                )
            ],
        )
        self.assertIn("call void @cy_list_free", result)
        self.assertIn("call void @cy_set_free", result)
        self.assertIn("call void @variant_member_cleanup", result)
        self.assertNotIn("wrong_cleanup", result)

    def test_quoted_wrapper_and_missing_definition(self) -> None:
        ir = """
define void @"root"() {
  call void @"__cy_container_owner_dtor_a"(i8* null)
  call void @"__cy_container_owner_dtor_missing"(i8* null)
}
define internal void @"__cy_container_owner_dtor_a"(i8* %slot) {
  call void @"cy_list_free"(i8* null)
}
"""
        root = ir[: ir.index("define internal void")]
        result = llvm_reachable_cleanup_ir(ir, root)
        self.assertIn('call void @"cy_list_free"', result)
        self.assertEqual(
            result.count('define internal void @"__cy_container_owner_dtor_a"'), 1
        )

    def test_wrapper_lookup_uses_exact_symbol_and_handles_cycle(self) -> None:
        ir = """
define void @root() {
  call void @__cy_list_dtor_a(ptr null)
}
define internal void @__cy_list_dtor_ab(ptr %slot) {
  call void @wrong_cleanup()
}
define internal void @__cy_list_dtor_a(ptr %slot) {
  call void @__cy_list_dtor_a(ptr %slot)
  call void @cy_list_free(ptr %slot)
}
"""
        root = ir[: ir.index("define internal void")]
        result = llvm_reachable_cleanup_ir(ir, root)
        self.assertIn("call void @cy_list_free", result)
        self.assertNotIn("wrong_cleanup", result)
        self.assertEqual(result.count("define internal void @__cy_list_dtor_a("), 1)
