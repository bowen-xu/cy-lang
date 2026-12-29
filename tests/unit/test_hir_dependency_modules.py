"""Verify that the dependency pass finds the classes of its modules without scanning them again."""

from __future__ import annotations

from collections.abc import Iterator
from typing import override

from cyc.hir.module_dependencies import DependencyModules
from cyc.hir.nodes import HirClass, HirFunction, HirModule, HirNode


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
