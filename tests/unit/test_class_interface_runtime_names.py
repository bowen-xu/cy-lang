"""Verify the class-interface runtime name caches that vref dispatch tables are built from."""

from __future__ import annotations

import functools
import tempfile
from collections import defaultdict
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Final, Protocol, cast
from unittest import mock

from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirClass, HirModule, HirType
from cyc.hir.semantic_analysis.protocol_class_surfaces import (
    ProtocolClassSurfaceMixin,
)
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

_ROOT = Path(__file__).resolve().parents[2]
_SATISFIES: Final[str] = "_class_satisfies_resolved_class_interface"
_TABLE_INFERRED: Final[str] = "protocol_inference_class_table_inferred"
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

type _RuntimeNames = Mapping[str, tuple[list[str], dict[str, list[str]]]]
type _Satisfies = Callable[..., bool | None]


class _Target(Protocol):
    """A class interface resolved to the class it names."""

    cls: HirClass


def _load(source: str, temporary: str) -> HirModule:
    """Infer a source as the only module of a temporary directory."""

    path = Path(temporary) / "case.cy"
    _ = path.write_text(source, encoding="utf-8")
    return load_semantic_hir(
        str(path), search_paths=[temporary, str(_ROOT)], compiled={}
    )


def _names_of(module: HirModule) -> _RuntimeNames:
    """Return the runtime name caches of every class a module declares."""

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


@functools.cache
def _inferred() -> tuple[_RuntimeNames, Mapping[str, set[str]]]:
    """Infer the source once.

    Returns:
        The runtime name caches of its classes, and for each class used as an interface the
        classes it was checked against.
    """

    checked: defaultdict[str, set[str]] = defaultdict(set)
    satisfies = cast(_Satisfies, getattr(ProtocolClassSurfaceMixin, _SATISFIES))

    def counting(
        self: object, actual_cls: HirClass, target: _Target, interface_type: HirType
    ) -> bool | None:
        checked[target.cls.name].add(actual_cls.name)
        return satisfies(self, actual_cls, target, interface_type)

    with (
        tempfile.TemporaryDirectory() as temporary,
        mock.patch.object(
            ProtocolClassSurfaceMixin,
            _SATISFIES,
            autospec=True,
            side_effect=counting,
        ),
    ):
        module = _load(_SOURCE, temporary)
    return _names_of(module), dict(checked)


def test_runtime_names_list_subclasses_and_structural_matches() -> None:
    """An interface lists its subclasses in name order and the classes that satisfy it."""

    names, _ = _inferred()
    assert names["Shape"] == (["Polygon", "Shape", "Square", "UnitSquare"], {})
    assert names["Square"] == (["Square", "UnitSquare"], {})
    assert names["UnitSquare"] == (["UnitSquare"], {})
    assert names["Polygon"] == (["Polygon"], {})
    assert names["Plain"] == (["Plain"], {})


def test_runtime_names_are_listed_per_keyed_interface() -> None:
    """A keyed interface lists the classes bound to it, for an open binding as well."""

    names, _ = _inferred()
    assert names["Box"] == (
        ["Box", "IntBox"],
        {"Box__Item_Unresolved(T)": ["Box"], "Box__Item_int64": ["IntBox"]},
    )
    assert names["IntBox"] == (["IntBox"], {})
    assert names["Box__int64"] == (
        ["Box__int64", "IntBox"],
        {"Box__int64__Item_int64": ["Box__int64", "IntBox"]},
    )


def test_a_class_interface_is_checked_against_its_subclasses_only() -> None:
    """Only a subclass satisfies the interface of a class that is not an interface."""

    _, checked = _inferred()
    assert checked["Square"] == {"Square", "UnitSquare"}
    assert checked["Polygon"] == {"Polygon"}
    assert checked["Plain"] == {"Plain"}
    assert checked["IntBox"] == {"IntBox"}


def test_an_interface_is_checked_against_every_class() -> None:
    """Any class can satisfy an interface structurally, so every class of the table is."""

    _, checked = _inferred()
    declared = {
        "Shape",
        "Square",
        "UnitSquare",
        "Polygon",
        "Plain",
        "Box",
        "IntBox",
        "Box__int64",
    }
    for interface in ("Shape", "Box", "Box__int64"):
        assert declared <= checked[interface]
        assert len(checked[interface]) > 2 * len(checked["Square"])


def test_runtime_names_are_the_same_while_a_class_is_not_inferred() -> None:
    """Every class is checked while one is not inferred yet; the lists are the same."""

    with (
        tempfile.TemporaryDirectory() as temporary,
        mock.patch.object(TypeInferrer, _TABLE_INFERRED, return_value=False),
    ):
        module = _load(_SOURCE, temporary)
    assert _names_of(module) == _inferred()[0]
