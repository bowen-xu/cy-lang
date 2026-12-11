"""Verify that class methods carry their declaring owner at the HIR stage."""

from __future__ import annotations

import tempfile
from pathlib import Path

from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirClass, HirFunction


def test_class_and_generic_instance_keep_distinct_method_owner() -> None:
    source = """
class First:
    def __init__(self):
        pass
    def value(self) -> int64:
        return 20
class Box[T]:
    def __init__(self):
        pass
    def value(self) -> int64:
        return 22
def main() -> int64:
    first = First()
    second = Box[int64]()
    return first.value() + second.value()
"""
    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary) / "case.cy"
        _ = path.write_text(source, encoding="utf-8")
        module = load_semantic_hir(
            str(path), search_paths=[temporary, "."], compiled={}
        )
    classes = {
        decl.name: decl for decl in module.declarations if isinstance(decl, HirClass)
    }
    for name in ("First", "Box", "Box__int64"):
        cls = classes[name]
        methods = [m for m in cls.members if isinstance(m, HirFunction)]
        for method in methods:
            assert method.symbol_identity.owner_name == name
