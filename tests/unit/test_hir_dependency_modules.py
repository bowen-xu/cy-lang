"""Verify that the dependency pass finds the classes of its modules without scanning them again."""

from __future__ import annotations

import tempfile
import textwrap
from collections.abc import Iterator
from pathlib import Path
from typing import override

from cyc.compiler import compile_file
from cyc.hir.module_dependencies import (
    DependencyModules,
    append_resolved_import_dependencies,
)
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirImport,
    HirModule,
    HirNode,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.provenance import HirProvenance


class _CountingDeclarations(list[HirNode]):
    """A declaration list that counts how often it was read from start to end."""

    def __init__(self, items: list[HirNode]) -> None:
        super().__init__(items)
        self.reads: int = 0

    @override
    def __iter__(self) -> Iterator[HirNode]:
        self.reads += 1
        return super().__iter__()


def test_classes_are_indexed_once_and_again_when_the_module_grows() -> None:
    """The declarations of a module are read once, until the module gains a declaration."""

    first, shadowed = HirClass(name="Point"), HirClass(name="Point")
    declarations = _CountingDeclarations([HirFunction(name="f"), first, shadowed])
    module = HirModule(name="case", declarations=declarations)
    modules = DependencyModules({"case": module})

    assert modules.class_named("Point", "case") is first
    assert modules.class_named("Missing", "case") is None
    assert modules.class_named("Point") is first
    assert declarations.reads == 1

    added = HirClass(name="Line")
    _ = module.declarations.append(added)
    assert modules.class_named("Line", "case") is added
    assert modules.class_named("Line", "case") is added
    assert declarations.reads == 2


def test_a_class_is_looked_up_in_the_named_module_then_in_any_module() -> None:
    """Without a module, the first module in order that declares the class answers."""

    point, other = HirClass(name="Point"), HirClass(name="Point")
    modules = DependencyModules(
        {
            "main": HirModule(name="main", declarations=[point]),
            "lib": HirModule(name="lib", declarations=[other]),
        }
    )

    assert modules.class_named("Point", "lib") is other
    assert modules.class_named("Point", "main") is point
    assert modules.class_named("Point") is point
    assert modules.class_named("Point", "missing") is None
    assert len(modules) == 2
    assert modules["lib"].name == "lib"


def test_append_dependencies_keeps_namespace_class_without_duplicating_snapshot() -> None:
    """Keep a live namespace class in place instead of appending a stale top-level clone."""

    live_method = HirFunction(name="version__iface_slot")
    live_cls = HirClass(
        name="B",
        members=[HirFunction(name="version"), live_method],
    )
    live_cls.provenance = HirProvenance(origin_module_name="dep")
    stale_cls = HirClass(
        name="B",
        members=[HirFunction(name="version")],
    )
    stale_cls.provenance = HirProvenance(origin_module_name="dep")
    live_namespace = HirModule(name="dep", declarations=[live_cls])
    stale_snapshot = HirModule(name="dep", declarations=[stale_cls])
    imp = HirImport(module="dep")
    imp.import_metadata.resolved_modules = (live_namespace,)
    ref_decl = HirVarDecl(name="holder")
    ref_decl.resolved_type = HirUnresolvedType(name="B")
    main_module = HirModule(
        name="case",
        body=[imp],
        declarations=[live_namespace, ref_decl],
    )
    main_module.module_metadata.resolved_import_modules = (stale_snapshot,)

    append_resolved_import_dependencies(main_module)

    top_level_classes = [
        decl for decl in main_module.declarations if isinstance(decl, HirClass)
    ]
    assert top_level_classes == []
    assert live_namespace.declarations == [live_cls]


def test_namespace_import_static_interface_witness_lowers_specialized_slot() -> None:
    """Lower the static @interface witness slot method of a namespace-imported class."""

    source = textwrap.dedent("""
        import dep

        class Versioned:
            @staticmethod
            @interface
            def version(x: int64) -> int64: ...

        class A:
            @staticmethod
            def version(x: int64) -> int64:
                return x + 1

        def call(t: type[Versioned]) -> int64:
            return t.version(5)

        def main() -> int64:
            t: type[Versioned] = A
            return call(t)
    """).lstrip()
    dep_source = textwrap.dedent("""
        class B:
            @staticmethod
            def version(x: int64) -> int64:
                return x + 7
    """).lstrip()
    repo_root = str(Path(__file__).resolve().parents[2])
    with tempfile.TemporaryDirectory() as tmpdir:
        case_path = Path(tmpdir) / "case.cy"
        _ = case_path.write_text(source, encoding="utf-8")
        _ = (Path(tmpdir) / "dep.cy").write_text(dep_source, encoding="utf-8")
        hir = load_semantic_hir(
            str(case_path),
            search_paths=[tmpdir, repo_root],
            compiled={},
            include_entry_declarations=True,
        )
        top_b = [
            decl
            for decl in hir.declarations
            if isinstance(decl, HirClass) and decl.name == "B"
        ]
        assert top_b == []
        ir = compile_file(
            str(case_path),
            search_paths=[tmpdir, repo_root],
            compiled={},
            opt_level=0,
        )
    assert "B__version__iface_s_l_o_t" in ir
