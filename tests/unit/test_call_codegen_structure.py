"""Dependency, MRO, and source-reader regression tests for the calls codegen family."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.calls import CallCodegenMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.compiler_gate_sources import read_gate_source
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_CODEGEN_ROOT: Final[Path] = _ROOT / "cyc" / "codegen"
_FACADE_MODULE: Final[str] = "cyc.codegen.calls"
_HOST_MODULE: Final[str] = "cyc.codegen.call_codegen_host"
_FRAGMENT_EXPORTS: Final[dict[str, str]] = {
    "call_codegen_callable_lifecycle.py": "CallCodegenCallableLifecycleMixin",
    "call_codegen_callable_thunks.py": "CallCodegenCallableThunksMixin",
    "call_codegen_closure_capture_lifecycle.py": (
        "CallCodegenClosureCaptureLifecycleMixin"
    ),
    "call_codegen_closure_environment.py": "CallCodegenClosureEnvironmentMixin",
    "call_codegen_closure_capture_release.py": (
        "CallCodegenClosureCaptureReleaseMixin"
    ),
    "call_codegen_closure_metadata.py": "CallCodegenClosureMetadataMixin",
    "call_codegen_direct_invocation.py": "CallCodegenDirectInvocationMixin",
    "call_codegen_dispatch_and_string_builtins.py": (
        "CallCodegenDispatchAndStringBuiltinsMixin"
    ),
    "call_codegen_string_builtins.py": "CallCodegenStringBuiltinsMixin",
    "call_codegen_utf8_operations.py": "CallCodegenUtf8OperationsMixin",
    "call_codegen_unicode_operations.py": "CallCodegenUnicodeOperationsMixin",
    "call_codegen_union_thunk_dispatch.py": "CallCodegenUnionThunkDispatchMixin",
}
_FAMILY_MODULES: Final[frozenset[str]] = frozenset(
    {
        _FACADE_MODULE,
        _HOST_MODULE,
        "cyc.codegen.call_codegen_contracts",
        *(f"cyc.codegen.{Path(filename).stem}" for filename in _FRAGMENT_EXPORTS),
    }
)
_EXPECTED_FRAGMENT_ORDER: Final[tuple[str, ...]] = (
    "CallCodegenDispatchAndStringBuiltinsMixin",
    "CallCodegenUtf8OperationsMixin",
    "CallCodegenStringBuiltinsMixin",
    "CallCodegenUnicodeOperationsMixin",
    "CallCodegenDirectInvocationMixin",
    "CallCodegenCallableThunksMixin",
    "CallCodegenUnionThunkDispatchMixin",
    "CallCodegenClosureEnvironmentMixin",
    "CallCodegenClosureMetadataMixin",
    "CallCodegenClosureCaptureReleaseMixin",
    "CallCodegenCallableLifecycleMixin",
    "CallCodegenClosureCaptureLifecycleMixin",
)
_OLD_FRAGMENT_FILES: Final[tuple[str, ...]] = (
    "_call_codegen_callable_lifecycle_01.py",
    "_call_codegen_callable_lifecycle_02.py",
    "_call_codegen_callable_thunks_01.py",
    "_call_codegen_callable_thunks_02.py",
    "_call_codegen_closure_metadata_01.py",
    "_call_codegen_direct_and_grounded_01.py",
    "_call_codegen_dispatch_and_strings_01.py",
    "_call_codegen_dispatch_and_strings_02.py",
)
_FORBIDDEN_DYNAMIC_CALLS: Final[frozenset[str]] = frozenset(
    {"getattr", "setattr", "hasattr"}
)


def _syntax_tree(path: Path) -> ast.Module:
    """Parse the specified Python module."""

    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _imported_modules(tree: ast.Module) -> frozenset[str]:
    """Return the set of absolute imports in the module."""

    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return frozenset(modules)


def _literal_all(tree: ast.Module) -> tuple[str, ...]:
    """Return the literal ``__all__`` declaration of the module."""

    for node in tree.body:
        if not isinstance(node, ast.AnnAssign):
            continue
        if not isinstance(node.target, ast.Name) or node.target.id != "__all__":
            continue
        if not isinstance(node.value, (ast.List, ast.Tuple)):
            break
        return tuple(
            element.value
            for element in node.value.elts
            if isinstance(element, ast.Constant) and isinstance(element.value, str)
        )
    raise AssertionError("模块缺少字面量 __all__ 声明")


class CallCodegenStructureTests(unittest.TestCase):
    """Verify the calls facade maintains unidirectional, explicit composition with public responsibility modules."""

    def test_family_is_absent_from_import_sccs(self) -> None:
        """Verify the calls family no longer belongs to an import SCC."""

        result = audit_compiler_dependencies(_ROOT)
        family_sccs = tuple(
            scc for scc in result.sccs if _FAMILY_MODULES.intersection(scc.members)
        )
        self.assertEqual((), family_sccs)

    def test_fragments_import_public_host_but_not_facade(self) -> None:
        """Verify responsibility modules depend only on the public host without reverse-importing the facade."""

        for filename, export_name in _FRAGMENT_EXPORTS.items():
            tree = _syntax_tree(_CODEGEN_ROOT / filename)
            imported_modules = _imported_modules(tree)
            with self.subTest(filename=filename):
                self.assertNotIn(_FACADE_MODULE, imported_modules)
                self.assertIn(_HOST_MODULE, imported_modules)
                self.assertEqual((export_name,), _literal_all(tree))

    def test_family_uses_no_dynamic_field_helpers(self) -> None:
        """Verify the calls family does not rely on dynamic capability or field probing."""

        family_files = (*_FRAGMENT_EXPORTS, "call_codegen_contracts.py")
        for filename in family_files:
            tree = _syntax_tree(_CODEGEN_ROOT / filename)
            calls = {
                node.func.id
                for node in ast.walk(tree)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            with self.subTest(filename=filename):
                self.assertTrue(_FORBIDDEN_DYNAMIC_CALLS.isdisjoint(calls))

    def test_runtime_host_does_not_shadow_composite_methods(self) -> None:
        """Verify the runtime-empty host does not shadow composite calls methods."""

        runtime_capabilities = {
            name
            for name in CallCodegenHost.__dict__
            if not (name.startswith("__") and name.endswith("__"))
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertEqual(
            _EXPECTED_FRAGMENT_ORDER,
            tuple(base.__name__ for base in CallCodegenMixin.__mro__[1:13]),
        )
        self.assertIs(CallCodegenHost, CallCodegenMixin.__mro__[13])

    def test_host_stub_declares_static_capabilities_only(self) -> None:
        """Verify static capabilities exist only on the public host stub."""

        runtime_source = (_CODEGEN_ROOT / "call_codegen_host.py").read_text(
            encoding="utf-8"
        )
        stub_source = (_CODEGEN_ROOT / "call_codegen_host.pyi").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("def _closure_capture_metadata(", runtime_source)
        self.assertIn("def _closure_capture_metadata(", stub_source)
        self.assertNotIn("TYPE_CHECKING", runtime_source + stub_source)
        self.assertNotIn("# pyright:", runtime_source + stub_source)

    def test_old_private_fragment_paths_are_absent(self) -> None:
        """Verify legacy private module paths and imports are completely removed from production code."""

        for filename in _OLD_FRAGMENT_FILES:
            with self.subTest(filename=filename):
                self.assertFalse((_CODEGEN_ROOT / filename).exists())
        production_source = "\n".join(
            path.read_text(encoding="utf-8")
            for path in sorted(_CODEGEN_ROOT.glob("*.py"))
        )
        self.assertNotIn("_call_codegen_", production_source)

    def test_compiler_gates_scan_public_implementation_fragments(self) -> None:
        """Verify the gate hits the new responsibility implementation while excluding contracts, host, and stub."""

        source = read_gate_source(_ROOT, "cyc/codegen/calls.py")
        readers = (_ROOT / "tools" / "compiler_gate_sources.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("def _emit_callable_copy_value(", source)
        self.assertIn("def _emit_callable_union_dispatch_thunk(", source)
        self.assertNotIn("class ClosureCaptureMetadata", source)
        self.assertNotIn("class CallCodegenHost", source)
        self.assertNotIn("call_codegen_host.pyi", source)
        self.assertIn(
            '"cyc/codegen/calls.py": "call_codegen_*.py"',
            readers,
        )
        self.assertNotIn("_call_codegen_*.py", readers)

    def test_family_has_no_python_standard_findings(self) -> None:
        """Verify the calls family passes the project Python coding standard scan."""

        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY_MODULES
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
