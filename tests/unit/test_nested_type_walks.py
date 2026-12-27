"""Cost of the walks over the types of a nested container: once per type, not once per use."""

from __future__ import annotations

import tempfile
import unittest
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Final, TypeAlias, cast
from unittest import mock

from cyc.compiler import compile_file
from cyc.hir.nodes import HirClass, HirType
from cyc.hir.semantic_analysis import function_context
from cyc.hir.type_identity import structural_type_key
from cyc.mir import (
    callable_storage_abi,
    function_zero_cost_eligibility,
    runtime_vref_targets,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["NestedTypeWalkTests"]

_STORAGE_WALK: Final[str] = "_walk_clean_callable_storage_abi"
_FIELD_TYPES: Final[str] = "_class_field_types"
_CONTAINS_WALK: Final[str] = "_type_walk_contains_runtime_callable_storage"
_STORAGE_CLASS: Final[str] = "_walk_storage_class"
_VREF_WALK_TYPE: Final[str] = "_VrefWalk"
_VREF_WALK: Final[str] = "_start"
_VREF_CLASS: Final[str] = "_vref_class_parts"
_REACHABILITY_WALK: Final[str] = "_collect_reachable_hir_modules"
_StorageWalk: TypeAlias = Callable[..., CallableStorageAbi | None]
_FieldTypes: TypeAlias = Callable[..., list[tuple[str, HirType]]]
_ContainsWalk: TypeAlias = Callable[..., bool]
_VrefStart: TypeAlias = Callable[..., object]
_VrefClassParts: TypeAlias = Callable[..., list[tuple[HirType | None, frozenset[str]]]]


class NestedTypeWalkTests(unittest.TestCase):
    """The walks over the types of a nested container are done once per type, not once per use."""

    def test_a_type_is_not_walked_again_for_every_value_of_that_type(self) -> None:
        # Lowering asks for the storage ABI of a type for every MIR value and codegen
        # again for every LLVM type. One walk per ask follows the whole nesting below
        # the type again, once per value of every nesting level.
        for depth in (3, 10):
            with self.subTest(depth):
                # Two: lowering and codegen keep a resolver of their own.
                self.assertLessEqual(_most_storage_walks(depth), 2)

    def test_the_field_types_of_a_class_are_read_once_per_resolver(self) -> None:
        # The storage ABI walk read the ordered field types of a class and its bases,
        # with the class linearization, every time it entered the class.
        for depth in (3, 10):
            with self.subTest(depth):
                self.assertLessEqual(_most_field_type_reads(depth), 2)

    def test_whether_a_type_contains_a_callable_storage_is_walked_once(self) -> None:
        # The zero-cost checks ask whether a type contains a callable storage for many
        # types and for the same type many times, and every walk followed the nesting
        # below the type again.
        for depth in (3, 10):
            with self.subTest(depth):
                self.assertLessEqual(_most_contains_walks(depth), 2)

    def test_the_vref_targets_of_a_type_are_collected_once(self) -> None:
        # Module preparation used to collect the targets of every declared type and of
        # every expression type three times over, each time with a full walk per type.
        for depth in (3, 10):
            with self.subTest(depth):
                self.assertEqual(_most_vref_walks(depth), 1)

    def test_the_storage_walk_enters_a_class_once(self) -> None:
        # Every level of the nesting reaches the class of each level below it, each
        # time on the path of the levels in between, and the walk entered the class on
        # every one of them: 13 times at depth 3 and 55 at depth 10. The answer of the
        # first walk is now kept for every path that reaches none of the classes that
        # walk came to. Two: lowering and codegen keep a resolver of their own.
        for depth in (3, 10):
            with self.subTest(depth):
                self.assertLessEqual(_most_storage_class_entries(depth), 2)

    def test_the_vref_target_walk_enters_a_class_once(self) -> None:
        # The same, with a class entered 1,418 times at depth 3 and 6,346 at depth 10.
        for depth in (3, 10):
            with self.subTest(depth):
                self.assertLessEqual(_most_vref_class_entries(depth), 1)

    def test_the_import_graph_is_walked_once_per_module(self) -> None:
        shallow = _reachability_walks(depth=3)
        deep = _reachability_walks(depth=10)

        # Every class inference enters the scope that looks the origin module up in the
        # modules the root can reach, and module preparation asks for every pair of
        # classes. A walk per lookup grows with the square of the number of classes,
        # which grows with the nesting depth.
        self.assertGreater(shallow, 0)
        self.assertEqual(deep, shallow)


def _most_storage_walks(depth: int) -> int:
    """Return how often one type under one cycle-guard path was walked while compiling."""

    counts: Counter[object] = Counter()
    original = cast("_StorageWalk", getattr(callable_storage_abi, _STORAGE_WALK))

    def counting(
        typ: HirType | None, *, seen_classes: frozenset[str], **rest: object
    ) -> CallableStorageAbi | None:
        counts[(structural_type_key(typ), seen_classes)] += 1
        return original(typ, seen_classes=seen_classes, **rest)

    with tempfile.TemporaryDirectory() as tmpdir:
        with mock.patch.object(
            callable_storage_abi, _STORAGE_WALK, side_effect=counting
        ):
            _compile(_nested_list_program(depth), tmpdir)
        return max(counts.values(), default=0)


def _most_vref_walks(depth: int) -> int:
    """Return how often one type was walked on one path for its vref targets while compiling."""

    counts: Counter[tuple[int, frozenset[str]]] = Counter()
    walk_type = cast("type", getattr(runtime_vref_targets, _VREF_WALK_TYPE))
    start = cast("_VrefStart", getattr(walk_type, _VREF_WALK))

    def counting(walk: object, typ: HirType, path: frozenset[str]) -> object:
        counts[(id(typ), path)] += 1
        return start(walk, typ, path)

    with tempfile.TemporaryDirectory() as tmpdir:
        with mock.patch.object(walk_type, _VREF_WALK, counting):
            _compile(_nested_list_program(depth), tmpdir)
        return max(counts.values(), default=0)


def _most_storage_class_entries(depth: int) -> int:
    """Return how often the storage walk entered one class while compiling."""

    counts: Counter[str] = Counter()
    original = cast("_StorageWalk", getattr(callable_storage_abi, _STORAGE_CLASS))

    def counting(cls: HirClass, **rest: object) -> CallableStorageAbi | None:
        counts[cls.name] += 1
        return original(cls, **rest)

    with tempfile.TemporaryDirectory() as tmpdir:
        with mock.patch.object(callable_storage_abi, _STORAGE_CLASS, counting):
            _compile(_nested_list_program(depth), tmpdir)
        return max(counts.values(), default=0)


def _most_vref_class_entries(depth: int) -> int:
    """Return how often the vref target walk entered one class while compiling."""

    counts: Counter[str] = Counter()
    original = cast("_VrefClassParts", getattr(runtime_vref_targets, _VREF_CLASS))

    def counting(
        cls: HirClass, entered: frozenset[str]
    ) -> list[tuple[HirType | None, frozenset[str]]]:
        counts[cls.name] += 1
        return original(cls, entered)

    with tempfile.TemporaryDirectory() as tmpdir:
        with mock.patch.object(runtime_vref_targets, _VREF_CLASS, counting):
            _compile(_nested_list_program(depth), tmpdir)
        return max(counts.values(), default=0)


def _most_field_type_reads(depth: int) -> int:
    """Return how often the field types of one class were read while compiling."""

    counts: Counter[int] = Counter()
    original = cast(_FieldTypes, getattr(callable_storage_abi, _FIELD_TYPES))

    def counting(
        cls: HirClass, classes: Mapping[str, HirClass]
    ) -> list[tuple[str, HirType]]:
        counts[id(cls)] += 1
        return original(cls, classes)

    with tempfile.TemporaryDirectory() as tmpdir:
        with mock.patch.object(
            callable_storage_abi, _FIELD_TYPES, side_effect=counting
        ):
            _compile(_nested_list_program(depth), tmpdir)
        return max(counts.values(), default=0)


def _most_contains_walks(depth: int) -> int:
    """Return how often one type was walked for the callable storage it contains."""

    counts: Counter[object] = Counter()
    original = cast(
        _ContainsWalk, getattr(function_zero_cost_eligibility, _CONTAINS_WALK)
    )

    def counting(typ: HirType | None, **kwargs: object) -> bool:
        counts[structural_type_key(typ) if typ is not None else None] += 1
        return original(typ, **kwargs)

    with tempfile.TemporaryDirectory() as tmpdir:
        with mock.patch.object(
            function_zero_cost_eligibility, _CONTAINS_WALK, side_effect=counting
        ):
            _compile(_nested_list_program(depth), tmpdir)
        return max(counts.values(), default=0)


def _reachability_walks(depth: int) -> int:
    """Return how often the import graph was collected while compiling a nested-list program."""

    with tempfile.TemporaryDirectory() as tmpdir:
        with mock.patch.object(
            function_context,
            _REACHABILITY_WALK,
            autospec=True,
            side_effect=getattr(function_context, _REACHABILITY_WALK),
        ) as walk:
            _compile(_nested_list_program(depth), tmpdir)
        return walk.call_count


def _compile(program: str, tmpdir: str) -> None:
    source = Path(tmpdir) / "main.cy"
    _ = source.write_text(program, encoding="utf-8")
    _ = compile_file(str(source), search_paths=[tmpdir], compiled={})


def _nested_list_program(depth: int) -> str:
    return (
        "def main() -> int64:\n"
        "    x: int64 = 3\n"
        f"    value: {'list[' * depth}int64{']' * depth} = {'[' * depth}x{']' * depth}\n"
        "    return x\n"
    )


if __name__ == "__main__":
    unittest.main()
