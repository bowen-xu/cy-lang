"""Dependency, runtime composition, and ownership regression tests for the memory codegen family."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.codegen.memory import MemoryCodegenMixin
from cyc.codegen.memory_host import MemoryCodegenMixinBase
from cyc.mir.ir import MirVar
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_CODEGEN_ROOT: Final[Path] = _ROOT / "cyc" / "codegen"
_FACADE_MODULE: Final[str] = "cyc.codegen.memory"
_FRAGMENT_EXPORTS: Final[dict[str, str]] = {
    "memory_dispatch_and_alloca.py": "MemoryCodegenDispatchAndAllocaMixin",
    "memory_load_and_pointers.py": "MemoryCodegenLoadAndPointersMixin",
    "memory_store_and_retain.py": "MemoryCodegenStoreAndRetainMixin",
    "memory_tuple_copy.py": "MemoryCodegenTupleCopyMixin",
}
_FAMILY_MODULES: Final[frozenset[str]] = frozenset(
    {
        _FACADE_MODULE,
        "cyc.codegen.memory_contracts",
        "cyc.codegen.memory_dispatch_and_alloca",
        "cyc.codegen.memory_host",
        "cyc.codegen.memory_load_and_pointers",
        "cyc.codegen.memory_store_and_retain",
        "cyc.codegen.memory_tuple_copy",
    }
)
_EXPECTED_FRAGMENT_ORDER: Final[tuple[str, ...]] = (
    "MemoryCodegenDispatchAndAllocaMixin",
    "MemoryCodegenStoreAndRetainMixin",
    "MemoryCodegenTupleCopyMixin",
    "MemoryCodegenLoadAndPointersMixin",
)
_FORBIDDEN_DYNAMIC_CALLS: Final[frozenset[str]] = frozenset(
    {"getattr", "setattr", "hasattr"}
)
_OWNERSHIP_STORAGE_NAMES: Final[frozenset[str]] = frozenset(
    {
        "_address_value",
        "_callable_env_owned",
        "_callable_env_moved",
        "_tuple_env_owned",
        "_tuple_env_moved",
    }
)


def _syntax_tree(path: Path) -> ast.Module:
    """Parse the specified Python module."""

    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _literal_all(path: Path) -> tuple[str, ...]:
    """Return names declared in the module literal ``__all__``."""

    for node in _syntax_tree(path).body:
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
    raise AssertionError(f"{path} 缺少字面量 __all__")


class MemoryCodegenStructureTests(unittest.TestCase):
    """Verify that the memory facade and responsibility modules maintain unidirectional, explicit composition."""

    def test_facade_is_not_in_an_import_scc(self) -> None:
        """Verify that the memory facade is no longer part of an import SCC."""

        result = audit_compiler_dependencies(_ROOT)
        facade_sccs = tuple(scc for scc in result.sccs if _FACADE_MODULE in scc.members)

        self.assertEqual((), facade_sccs)

    def test_fragments_import_no_facade_and_export_public_mixins(self) -> None:
        """Verify that fragments do not reverse-import the facade and explicitly export public mixins."""

        for filename, mixin_name in _FRAGMENT_EXPORTS.items():
            path = _CODEGEN_ROOT / filename
            imported_modules = {
                node.module
                for node in ast.walk(_syntax_tree(path))
                if isinstance(node, ast.ImportFrom) and node.module is not None
            }
            with self.subTest(filename=filename):
                self.assertNotIn(_FACADE_MODULE, imported_modules)
                self.assertEqual((mixin_name,), _literal_all(path))

    def test_fragments_use_no_dynamic_field_helpers(self) -> None:
        """Verify that memory lowering does not rely on dynamic capability or field probing."""

        for filename in _FRAGMENT_EXPORTS:
            calls = {
                node.func.id
                for node in ast.walk(_syntax_tree(_CODEGEN_ROOT / filename))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            with self.subTest(filename=filename):
                self.assertTrue(_FORBIDDEN_DYNAMIC_CALLS.isdisjoint(calls))

    def test_runtime_host_base_does_not_shadow_composite_methods(self) -> None:
        """Verify that the static host contract does not provide lowering stubs at runtime."""

        shadowing_names = {
            name
            for name in MemoryCodegenMixinBase.__dict__
            if name.startswith(("_emit", "_retain", "_llvm", "_get"))
        }

        self.assertEqual(set(), shadowing_names)
        self.assertEqual(
            _EXPECTED_FRAGMENT_ORDER,
            tuple(base.__name__ for base in MemoryCodegenMixin.__mro__[1:5]),
        )

    def test_family_has_no_python_standard_findings(self) -> None:
        """Verify that the memory family passes the project Python coding standard scan."""

        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY_MODULES
        }

        self.assertEqual({}, findings)

    def test_ownership_storage_is_encapsulated_by_mir_var(self) -> None:
        """Verify that private ownership storage is accessed only within the ``MirVar`` definition module."""

        offenders: set[str] = set()
        for path in (_ROOT / "cyc").rglob("*.py"):
            if path == _ROOT / "cyc" / "mir" / "ir.py":
                continue
            tree = _syntax_tree(path)
            if any(
                isinstance(node, ast.Attribute)
                and node.attr in _OWNERSHIP_STORAGE_NAMES
                for node in ast.walk(tree)
            ):
                offenders.add(str(path.relative_to(_ROOT)))

        self.assertEqual(set(), offenders)

    def test_compiler_gates_scan_public_fragments(self) -> None:
        """Verify that compiler gates still scan public memory fragments after renaming."""

        gate_sources = (_ROOT / "tools" / "compiler_gate_sources.py").read_text(
            encoding="utf-8"
        )
        self.assertIn('"cyc/codegen/memory.py": "memory_*.py"', gate_sources)
        self.assertNotIn("_memory_codegen_", gate_sources)


class MirVarOwnershipTests(unittest.TestCase):
    """Verify ownership marking, querying, and the move-once contract on ``MirVar``."""

    def test_callable_environment_is_consumed_at_most_once(self) -> None:
        """Verify that a callable environment can only be transferred once."""

        value = MirVar(name="%callable")

        self.assertFalse(value.owns_callable_environment)
        value.mark_callable_environment_owned()
        self.assertTrue(value.owns_callable_environment)
        self.assertTrue(value.consume_callable_environment_ownership())
        self.assertTrue(value.callable_environment_was_moved)
        self.assertFalse(value.consume_callable_environment_ownership())

    def test_tuple_environment_is_consumed_at_most_once(self) -> None:
        """Verify that recursive tuple resources can only be transferred once."""

        value = MirVar(name="%tuple")

        self.assertFalse(value.owns_tuple_environment)
        value.mark_tuple_environment_owned()
        self.assertTrue(value.owns_tuple_environment)
        self.assertTrue(value.consume_tuple_environment_ownership())
        self.assertTrue(value.tuple_environment_was_moved)
        self.assertFalse(value.consume_tuple_environment_ownership())

    def test_reinitialization_resets_transfer_without_changing_ownership(self) -> None:
        """Verify that storage re-initialization only resets the transfer state."""

        value = MirVar(name="%reinitialized")
        value.mark_callable_environment_owned()
        value.mark_tuple_environment_owned()
        self.assertTrue(value.consume_callable_environment_ownership())
        self.assertTrue(value.consume_tuple_environment_ownership())

        value.reset_environment_ownership_transfers()

        self.assertTrue(value.owns_callable_environment)
        self.assertTrue(value.owns_tuple_environment)
        self.assertFalse(value.callable_environment_was_moved)
        self.assertFalse(value.tuple_environment_was_moved)

    def test_address_marker_is_public_and_monotonic(self) -> None:
        """Verify that aggregate addresses are marked via the public API."""

        value = MirVar(name="%address")

        self.assertFalse(value.is_address_value)
        value.mark_as_address_value()
        self.assertTrue(value.is_address_value)


if __name__ == "__main__":
    _ = unittest.main()
