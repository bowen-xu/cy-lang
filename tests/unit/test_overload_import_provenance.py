"""Imported dependencies should preserve the overload ABI already resolved in the source module."""

from pathlib import Path

from cyc.compiler import run_post_inference_hir_passes
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirClass, HirFunction

_ROOT = Path(__file__).resolve().parents[2]
_FIXTURES = _ROOT / "tests" / "fixtures" / "import_overload_provenance"


def test_post_inference_keeps_imported_and_local_overload_names() -> None:
    module = load_semantic_hir(
        str(_FIXTURES / "entry.cy"),
        search_paths=[str(_FIXTURES), str(_ROOT)],
        compiled={},
        include_entry_declarations=True,
    )
    imported = next(
        decl
        for decl in module.declarations
        if isinstance(decl, HirFunction)
        and decl.source_name == "choose"
        and decl.provenance.imported_dependency
    )
    imported_name = imported.name
    box = next(
        decl
        for decl in module.declarations
        if isinstance(decl, HirClass) and decl.name == "Box"
    )
    assert box.provenance.imported_dependency
    methods = tuple(
        (member, member.name)
        for member in box.members
        if isinstance(member, HirFunction) and member.source_name == "value"
    )
    assert len(methods) == 2
    _ = run_post_inference_hir_passes(module)
    assert imported.name == imported_name
    assert all(method.name == name for method, name in methods)
    assert any(
        isinstance(member, HirFunction)
        and member.source_name == "identity"
        and member.specialization.is_generated_instance()
        for member in box.members
    )
    assert [
        decl.name
        for decl in module.declarations
        if isinstance(decl, HirFunction)
        and decl.source_name == "choose"
        and not decl.provenance.imported_dependency
    ] == ["choose__ov1", "choose__ov2"]
