"""Verify what a clone of an HIR subtree keeps by identity and what it copies."""

from __future__ import annotations

import copy
import functools
import tempfile
from collections.abc import Mapping
from pathlib import Path

from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import (
    HirBinOp,
    HirCall,
    HirClass,
    HirFunction,
    HirModule,
    HirNameRef,
    HirReturn,
    HirVarDecl,
)
from cyc.hir.traversal import clone_hir_subtree

_ROOT = Path(__file__).resolve().parents[2]
_SOURCE = """
counter: int64 = 0

def helper(x: int64) -> int64:
    return x + 1

class Point:
    x: int64
    y: int64

    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

class Shape:
    origin: Point

    def __init__(self):
        self.origin = Point(0, 0)

    def width(self) -> int64:
        return self.origin.x

    def moved(self, dx: int64) -> Point:
        return Point(helper(self.width() + dx), counter)
"""

type _Declarations = Mapping[str, HirClass | HirFunction | HirVarDecl]


@functools.cache
def _inferred() -> HirModule:
    """Infer the source once, as the only module of a temporary directory."""

    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary) / "case.cy"
        _ = path.write_text(_SOURCE, encoding="utf-8")
        return load_semantic_hir(
            str(path), search_paths=[temporary, str(_ROOT)], compiled={}
        )


def _declarations(module: HirModule) -> _Declarations:
    """Return the functions, classes and global variables the source declares, by name."""

    return {
        decl.name: decl
        for decl in module.declarations
        if isinstance(decl, HirClass | HirFunction | HirVarDecl)
        and not decl.provenance.is_std_prelude
    }


def _class_table(module: HirModule) -> dict[str, HirClass]:
    """Return the classes a module declares as a class table, as inference passes one."""

    return {
        decl.name: decl
        for decl in module.declarations
        if isinstance(decl, HirClass) and not decl.provenance.is_std_prelude
    }


def _class(declared: _Declarations, name: str) -> HirClass:
    """Return the class declared under a name."""

    cls = declared[name]
    assert isinstance(cls, HirClass)
    return cls


def _method(cls: HirClass, name: str) -> HirFunction:
    """Return the method a class declares under a source name."""

    return next(
        member
        for member in cls.members
        if isinstance(member, HirFunction) and member.source_name == name
    )


def _construction(function: HirFunction) -> HirCall:
    """Return the call that constructs a value at the end of ``function``."""

    statement = function.body[-1]
    assert isinstance(statement, HirReturn)
    call = statement.value
    assert isinstance(call, HirCall)
    return call


def test_a_function_clone_keeps_the_declarations_around_it() -> None:
    """A clone of a function copies the function and keeps what it refers to in the module."""

    declared = _declarations(_inferred())
    point = _class(declared, "Point")
    shape = _class(declared, "Shape")
    helper = declared["helper"]
    counter = declared["counter"]
    assert isinstance(helper, HirFunction)
    assert isinstance(counter, HirVarDecl)
    moved = _method(shape, "moved")
    clone = clone_hir_subtree(
        moved, module=_inferred(), classes=_class_table(_inferred())
    )
    construction = _construction(clone)
    helper_call = construction.args[0]
    counter_ref = construction.args[1]

    assert clone is not moved
    assert construction is not _construction(moved)
    assert construction.resolved_ctor is _method(point, "__init__")
    assert isinstance(helper_call, HirCall)
    assert helper_call.resolved_func is helper
    assert isinstance(counter_ref, HirNameRef)
    assert counter_ref.resolved_def is counter
    # The scope of the function is inside the subtree; the class around it is not.
    assert clone.scope is not None and moved.scope is not None
    assert clone.scope is not moved.scope
    assert clone.scope.parent is moved.scope.parent
    assert clone.params[0] is not moved.params[0]


def test_a_class_clone_copies_its_members_and_keeps_what_they_refer_to() -> None:
    """A clone of a class copies its members and keeps the declarations they refer to."""

    declared = _declarations(_inferred())
    point = _class(declared, "Point")
    shape = _class(declared, "Shape")
    width = _method(shape, "width")
    clone = clone_hir_subtree(
        shape, module=_inferred(), classes=_class_table(_inferred())
    )
    cloned_width = _method(clone, "width")
    construction = _construction(_method(clone, "moved"))
    helper_call = construction.args[0]
    assert isinstance(helper_call, HirCall)
    width_call = helper_call.args[0]
    assert isinstance(width_call, HirBinOp)
    method_call = width_call.left
    assert isinstance(method_call, HirCall)

    assert clone is not shape
    assert all(
        member is not original
        for member, original in zip(clone.members, shape.members, strict=True)
    )
    # A member of a class around the subtree is kept.
    assert construction.resolved_ctor is _method(point, "__init__")
    # A method of the cloned class is part of the subtree: it is copied, and the other
    # copied method calls the copy.
    assert cloned_width is not width
    assert method_call.resolved_func is cloned_width
    assert clone.scope is not None and shape.scope is not None
    assert clone.scope is not shape.scope
    assert clone.scope.parent is shape.scope.parent


def test_a_deep_copy_outside_a_clone_copies_the_declarations_too() -> None:
    """Only a clone keeps declarations; a plain deep copy copies them."""

    shape = _class(_declarations(_inferred()), "Shape")
    moved = _method(shape, "moved")
    copied = copy.deepcopy(moved)

    assert _construction(copied).resolved_ctor is not _construction(moved).resolved_ctor
