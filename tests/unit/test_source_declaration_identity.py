"""Verify that provenance declaration identity does not depend on the Python object identity of the copied object."""

from __future__ import annotations

import copy
import tempfile
from pathlib import Path

from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirClass, HirFunction, HirGenericParam, HirModule
from cyc.hir.provenance import HirProvenance, SourceDeclarationIdentity
from cyc.hir.semantic_analysis.variables import (
    _same_generic_class_template,  # pyright: ignore[reportPrivateUsage]  # Verify conservative boundary for unknown provenance.
)
from cyc.hir.traversal import walk_hir


def test_absent_source_metadata_has_no_identity() -> None:
    provenance = HirProvenance(origin_module_name="dep", module_order=0)
    assert provenance.source_declaration_identity() is None


def test_source_identity_survives_copies_and_distinguishes_declarations() -> None:
    source = (
        "class Box:\n"
        + "    def first(self) -> int64:\n        return 1\n"
        + "    def second(self) -> int64:\n        return 2\n"
    )
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        for name in ("left", "right"):
            _ = (directory / f"{name}.cy").write_text(source, encoding="utf-8")
        entry = directory / "main.cy"
        _ = entry.write_text(
            "import left as first\n"
            + "import left as again\n"
            + "import right as second\n"
            + "def main() -> int64:\n    return 0\n",
            encoding="utf-8",
        )
        module = load_semantic_hir(str(entry), search_paths=[tmp, "."], compiled={})
    namespaces = {
        decl.name: decl for decl in module.declarations if isinstance(decl, HirModule)
    }
    first = next(
        decl for decl in namespaces["first"].declarations if isinstance(decl, HirClass)
    )
    again = next(
        decl for decl in namespaces["again"].declarations if isinstance(decl, HirClass)
    )
    second = next(
        decl for decl in namespaces["second"].declarations if isinstance(decl, HirClass)
    )
    assert first is not again
    first_identity = first.provenance.source_declaration_identity()
    assert first_identity is not None
    assert first_identity == again.provenance.source_declaration_identity()
    assert (
        first_identity == copy.deepcopy(first).provenance.source_declaration_identity()
    )
    assert first_identity != second.provenance.source_declaration_identity()
    members = [member for member in first.members if isinstance(member, HirFunction)]
    first_method = members[0].provenance.source_declaration_identity()
    second_method = members[1].provenance.source_declaration_identity()
    assert first_method is not None and second_method is not None
    assert first_identity != first_method != second_method


def test_same_module_name_from_different_files_has_distinct_source_identity() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        identities: list[SourceDeclarationIdentity | None] = []
        for folder in ("one", "two"):
            directory = root / folder
            directory.mkdir()
            source = directory / "dep.cy"
            _ = source.write_text("class Box:\n    value: int64\n", encoding="utf-8")
            module = load_semantic_hir(
                str(source), search_paths=[str(directory), "."], compiled={}
            )
            cls = next(
                decl
                for decl in module.declarations
                if isinstance(decl, HirClass) and decl.name == "Box"
            )
            identities.append(cls.provenance.source_declaration_identity())
        assert identities[0] is not None and identities[1] is not None
        assert identities[0] != identities[1]


def test_source_identity_is_not_a_generic_instance_identity() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "main.cy"
        _ = path.write_text(
            "class Box[T]:\n"
            + "    value: T\n"
            + "    def __init__(self, value: T):\n        self.value = value\n"
            + "def main() -> int64:\n"
            + "    first = Box[int64](1)\n"
            + "    second = Box[bool](True)\n"
            + "    return 42\n",
            encoding="utf-8",
        )
        module = load_semantic_hir(str(path), search_paths=[tmp, "."], compiled={})
    classes = [decl for decl in module.declarations if isinstance(decl, HirClass)]
    template = next(cls for cls in classes if cls.name == "Box")
    instances = [cls for cls in classes if cls.is_generic_class_instance]
    assert {cls.name for cls in instances} == {"Box__int64", "Box__bool"}
    identity = template.provenance.source_declaration_identity()
    assert identity is not None
    assert all(
        cls.provenance.source_declaration_identity() == identity for cls in instances
    )


def test_source_identity_distinguishes_versions_of_same_file() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "dep.cy"
        identities: list[SourceDeclarationIdentity | None] = []
        for field_type in ("int64", "bool"):
            _ = path.write_text(
                f"class Box:\n    value: {field_type}\n", encoding="utf-8"
            )
            module = load_semantic_hir(str(path), search_paths=[tmp, "."], compiled={})
            cls = next(
                decl
                for decl in module.declarations
                if isinstance(decl, HirClass) and decl.name == "Box"
            )
            identities.append(cls.provenance.source_declaration_identity())
        assert identities[0] is not None and identities[1] is not None
        assert identities[0].source_path == identities[1].source_path
        assert identities[0].module_order == identities[1].module_order
        assert identities[0] != identities[1]


def test_nested_function_without_provenance_has_unknown_identity() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "main.cy"
        _ = path.write_text(
            "def outer() -> int64:\n"
            + "    def inner() -> int64:\n        return 1\n"
            + "    return inner()\n"
            + "def main() -> int64:\n    return outer()\n",
            encoding="utf-8",
        )
        module = load_semantic_hir(str(path), search_paths=[tmp, "."], compiled={})
    inner = next(
        node
        for node in walk_hir(module.declarations)
        if isinstance(node, HirFunction) and node.name == "inner"
    )
    assert inner.provenance.source_declaration_identity() is None


def test_template_matching_is_conservative_for_unknown_and_instances() -> None:
    original = HirClass(name="Box", generic_params=[HirGenericParam("T")])
    clone = copy.deepcopy(original)
    assert _same_generic_class_template(original, original)
    assert not _same_generic_class_template(original, clone)

    original.provenance.origin_module_name = "dep"
    original.provenance.origin_source_path = "/source/dep.cy"
    original.provenance.origin_source_digest = "digest-1"
    original.provenance.module_order = 0
    clone = copy.deepcopy(original)
    assert _same_generic_class_template(original, clone)
    clone.provenance.origin_source_path = "/other/dep.cy"
    assert not _same_generic_class_template(original, clone)
    clone.provenance.origin_source_path = original.provenance.origin_source_path
    clone.provenance.origin_source_digest = "digest-2"
    assert not _same_generic_class_template(original, clone)
    clone.provenance.origin_source_digest = original.provenance.origin_source_digest
    clone.is_generic_class_instance = True
    assert not _same_generic_class_template(original, clone)
    clone.is_generic_class_instance = False
    clone.generic_params.clear()
    assert not _same_generic_class_template(original, clone)
