"""Verify the class-interface runtime name caches that vref dispatch tables are built from."""

from __future__ import annotations

import tempfile
from collections.abc import Mapping
from pathlib import Path

from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirClass

_ROOT = Path(__file__).resolve().parents[2]
_SOURCE = """
class Shape:
    @interface
    def area(self) -> float64:
        return 0.0

class Square(Shape):
    side: float64

    def __init__(self, side: float64):
        self.side = side

    def area(self) -> float64:
        return self.side * self.side

class UnitSquare(Square):
    pass

class Polygon:
    count: int64

    def __init__(self, count: int64):
        self.count = count

    def area(self) -> float64:
        return 1.5

class Plain:
    value: int64

    def __init__(self):
        self.value = 7

class Box[T]:
    type Item = T

    @interface
    def get(self) -> Item: ...

class IntBox(Box[int64]):
    def get(self) -> int64:
        return 5

def area_of(item: vref[Shape]) -> float64:
    return item.area()

def get_of(item: vref[Box[Item = int64]]) -> int64:
    return item.get()

def main() -> float64:
    return area_of(vref[Shape](Square(2.0))) + area_of(vref[Shape](Polygon(3)))
"""


def _runtime_names(source: str) -> Mapping[str, tuple[list[str], dict[str, list[str]]]]:
    """Return the runtime name caches of every class a source declares.

    Args:
        source: Cy source of one module.

    Returns:
        For each declared class, its runtime class names and its runtime class names by
        keyed interface.
    """

    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary) / "case.cy"
        _ = path.write_text(source, encoding="utf-8")
        module = load_semantic_hir(
            str(path), search_paths=[temporary, str(_ROOT)], compiled={}
        )
    return {
        decl.name: (
            list(decl.runtime_class_names),
            {
                key: list(names)
                for key, names in decl.runtime_class_names_by_key.items()
            },
        )
        for decl in module.declarations
        if isinstance(decl, HirClass)
    }


def test_runtime_names_list_subclasses_and_structural_matches() -> None:
    """An interface lists its subclasses in name order and the classes that satisfy it."""

    names = _runtime_names(_SOURCE)
    assert names["Shape"] == (["Polygon", "Shape", "Square", "UnitSquare"], {})
    assert names["Square"] == (["Square", "UnitSquare"], {})
    assert names["UnitSquare"] == (["UnitSquare"], {})
    assert names["Polygon"] == (["Polygon"], {})
    assert names["Plain"] == (["Plain"], {})


def test_runtime_names_are_listed_per_keyed_interface() -> None:
    """A keyed interface lists the classes bound to it, for an open binding as well."""

    names = _runtime_names(_SOURCE)
    assert names["Box"] == (
        ["Box", "IntBox"],
        {"Box__Item_Unresolved(T)": ["Box"], "Box__Item_int64": ["IntBox"]},
    )
    assert names["IntBox"] == (["IntBox"], {})
    assert names["Box__int64"] == (
        ["Box__int64", "IntBox"],
        {"Box__int64__Item_int64": ["Box__int64", "IntBox"]},
    )
