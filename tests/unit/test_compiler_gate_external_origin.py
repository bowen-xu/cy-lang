"""验证外部容器类型来源 gate 的行为探针。"""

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
from tools.compiler_gate_probe_contract import compile_gate_file_with_provider


class ExternalOriginGateTests(unittest.TestCase):
    """验证真实编译链和错误来源结果都被 gate 覆盖。"""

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
