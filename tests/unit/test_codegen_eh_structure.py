"""Codegen zero-cost EH 职责模块的静态结构测试。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.codegen.eh import EHCodegenMixin
from cyc.codegen.eh_codegen_host import EHCodegenHost
from tools.compiler_dependency_audit import audit_compiler_dependencies

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE_MODULE: Final[str] = "cyc.codegen.eh"
_FACADE_PATH: Final[Path] = _ROOT / "cyc" / "codegen" / "eh.py"
_HOST_PATH: Final[Path] = _ROOT / "cyc" / "codegen" / "eh_codegen_host.py"
_RESPONSIBILITY_MODULES: Final[frozenset[str]] = frozenset(
    {
        "cyc.codegen.eh_catch_fields",
        "cyc.codegen.eh_invoke_resolution",
        "cyc.codegen.eh_personality_and_landingpad",
        "cyc.codegen.eh_terminator_dispatch",
    }
)
_RESPONSIBILITY_TYPES: Final[frozenset[str]] = frozenset(
    {
        "EHCatchFieldAccessMixin",
        "EHInvokeResolutionMixin",
        "EHPersonalityAndLandingPadMixin",
        "EHTerminatorDispatchMixin",
    }
)


class CodegenEHStructureTests(unittest.TestCase):
    """验证 EH facade、责任闭包与 runtime host 的单向边界。"""

    def test_facade_only_composes_public_responsibility_types(self) -> None:
        """确认 facade 仅组合公开 EH responsibility mixin。"""

        tree = ast.parse(
            _FACADE_PATH.read_text(encoding="utf-8"),
            filename=str(_FACADE_PATH),
        )
        imported_types = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module in _RESPONSIBILITY_MODULES
            for alias in node.names
        }
        self.assertEqual(_RESPONSIBILITY_TYPES, imported_types)
        facade_methods = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertEqual(set(), facade_methods)

    def test_responsibility_modules_do_not_import_each_other(self) -> None:
        """确认四个 EH 责任闭包仅经 host contract 协作。"""

        for module_name in _RESPONSIBILITY_MODULES:
            module_path = _ROOT / Path(*module_name.split(".")).with_suffix(".py")
            tree = ast.parse(
                module_path.read_text(encoding="utf-8"),
                filename=str(module_path),
            )
            sibling_imports = {
                node.module
                for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom)
                and node.module in _RESPONSIBILITY_MODULES
            }
            self.assertEqual(set(), sibling_imports, module_name)

    def test_runtime_host_does_not_shadow_composite_capabilities(self) -> None:
        """确认 runtime host 不提供会改变 MRO 行为的 method。"""

        tree = ast.parse(
            _HOST_PATH.read_text(encoding="utf-8"),
            filename=str(_HOST_PATH),
        )
        runtime_methods = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertEqual(set(), runtime_methods)
        self.assertNotIn(EHCodegenHost, EHCodegenMixin.__bases__)

    def test_eh_facade_is_not_in_an_import_scc(self) -> None:
        """确认 EH facade 不属于非平凡 import SCC。"""

        result = audit_compiler_dependencies(_ROOT)
        facade_sccs = tuple(
            component
            for component in result.sccs
            if _FACADE_MODULE in component.members
        )
        self.assertEqual((), facade_sccs)


if __name__ == "__main__":
    _ = unittest.main()
