"""Answers the class walks keep for every path that reaches none of their classes."""

from __future__ import annotations

import sys
import unittest
from collections import Counter
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Final, TypeAlias, cast
from unittest import mock

from cyc.hir.nodes import (
    HirClass,
    HirFuncType,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.mir import callable_storage_abi, runtime_vref_targets
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    CallableStorageAbiResolver,
    clean_callable_storage_abi_for_type,
)
from cyc.mir.class_walk_entries import ClassWalkEntries
from cyc.mir.runtime_vref_targets import (
    RuntimeVrefTargetResolver,
    runtime_vref_targets_of_type,
)

__all__: list[str] = [
    "ClassWalkEntriesTests",
    "StorageWalkClassEntriesTests",
    "VrefWalkClassEntriesTests",
]

# CPython's default. A process that compiled a program has a higher one.
_DEFAULT_LIMIT: Final[int] = 1000
_INT64: Final = HirPrimitiveType(kind=PrimitiveKind.INT64)
_CALLBACK: Final = HirFuncType(params=[_INT64], return_type=_INT64)
_STORAGE_CLASS: Final[str] = "_walk_storage_class"
_VREF_CLASS: Final[str] = "_vref_class_parts"
_ClassEntry: TypeAlias = Callable[..., object]
_ClassParts: TypeAlias = Callable[
    [HirClass, frozenset[str]], list[tuple[HirType | None, frozenset[str]]]
]
_NONE: Final[frozenset[str]] = frozenset()
_USER_FIELDS: Final[str] = (
    "fields(target=fields(callback=callable(clean)), callback=callable(clean))"
)


class ClassWalkEntriesTests(unittest.TestCase):
    """The rule that makes the answer of a class walk hold for a path."""

    def test_an_answer_holds_for_a_path_that_reaches_none_of_its_classes(self) -> None:
        entries: ClassWalkEntries[str] = ClassWalkEntries()
        entries.keep(
            "Node", "fields(next=none)", frozenset({"Node", "Tree"}), _NONE, _NONE
        )

        kept = entries.answer("Node", frozenset({"Leaf"}))

        self.assertEqual(kept, ("fields(next=none)", frozenset({"Node", "Tree"})))

    def test_an_answer_is_not_used_on_a_path_that_reaches_one_of_its_classes(
        self,
    ) -> None:
        # The walk would stop at that class where the kept one entered it.
        entries: ClassWalkEntries[str] = ClassWalkEntries()
        entries.keep(
            "Node", "fields(next=none)", frozenset({"Node", "Tree"}), _NONE, _NONE
        )

        self.assertIsNone(entries.answer("Node", frozenset({"Tree"})))
        self.assertIsNone(entries.answer("Node", frozenset({"Tree", "Leaf"})))
        self.assertIsNone(entries.answer("Leaf", _NONE))

    def test_a_walk_that_stopped_on_a_class_of_its_path_is_not_kept(self) -> None:
        entries: ClassWalkEntries[str] = ClassWalkEntries()
        entries.keep(
            "Tree",
            "none",
            frozenset({"Tree", "Node"}),
            frozenset({"Node"}),
            frozenset({"Node"}),
        )

        self.assertIsNone(entries.answer("Tree", _NONE))

    def test_a_class_of_the_walks_own_recursion_keeps_the_answer_from_that_path(
        self,
    ) -> None:
        # The walk stopped at its own class, which is not on the path it started on, so
        # the answer holds for any other path but one that holds that class.
        entries: ClassWalkEntries[str] = ClassWalkEntries()
        entries.keep(
            "Node", "fields(next=none)", frozenset({"Node"}), frozenset({"Node"}), _NONE
        )

        self.assertEqual(
            entries.answer("Node", frozenset({"Tree"})),
            ("fields(next=none)", frozenset({"Node"})),
        )
        self.assertIsNone(entries.answer("Node", frozenset({"Node"})))


class StorageWalkClassEntriesTests(unittest.TestCase):
    """The storage walk keeps one answer per class for the paths it holds on."""

    def test_the_resolver_answers_what_the_plain_walk_answers(self) -> None:
        classes = _model()
        resolver = CallableStorageAbiResolver(classes=classes)

        for typ in _questions():
            with self.subTest(typ=repr(typ)):
                self.assertEqual(
                    _describe(resolver.for_type(typ)),
                    _describe(
                        clean_callable_storage_abi_for_type(typ, classes=classes)
                    ),
                )

    def test_the_answers_for_recursive_classes(self) -> None:
        resolver = CallableStorageAbiResolver(classes=_model())
        node = _nominal("Node")
        expected: list[tuple[HirType, str | None]] = [
            (_nominal("Holder"), f"fields(user={_USER_FIELDS})"),
            (_nominal("User"), _USER_FIELDS),
            (
                _nominal("Target"),
                "fields(owner=ref(fields(callback=callable(clean))), callback=callable(clean))",
            ),
            (_ptr("User"), f"ref({_USER_FIELDS})"),
            (node, "fields(callback=callable(clean))"),
            (_ptr("Node"), "ref(fields(callback=callable(clean)))"),
            (_ptr("Tree"), None),
            (
                _tuple(node, _ptr("Tree")),
                "tuple(fields(callback=callable(clean)), none)",
            ),
            (_CALLBACK, "callable(clean)"),
            (_INT64, None),
        ]

        for typ, description in expected:
            with self.subTest(typ=repr(typ)):
                self.assertEqual(_describe(resolver.for_type(typ)), description)

    def test_a_class_is_entered_again_only_where_its_kept_answer_does_not_hold(
        self,
    ) -> None:
        resolver = CallableStorageAbiResolver(classes=_model())
        entries: Counter[str] = Counter()
        original = cast("_ClassEntry", getattr(callable_storage_abi, _STORAGE_CLASS))

        def counting(cls: HirClass, **rest: object) -> object:
            entries[cls.name] += 1
            return original(cls, **rest)

        with mock.patch.object(callable_storage_abi, _STORAGE_CLASS, counting):
            for typ in (
                _nominal("Holder"),
                _nominal("User"),
                _nominal("Target"),
                _ptr("User"),
            ):
                _ = resolver.for_type(typ)

        # Holder enters User and Target on its paths. The walk under Target stopped on
        # User, which is on the path of that walk, so its answer is kept for no path
        # and the question for Target enters it again. The walk under User stopped on
        # nothing of its path, so the question for User takes its answer and enters
        # nothing. Target reaches User on a path with Target, which that walk came to,
        # so User is entered once more. The last question enters nothing.
        self.assertEqual(entries, Counter({"Holder": 1, "User": 2, "Target": 2}))

    def test_a_level_of_a_nested_instance_is_entered_once(self) -> None:
        classes, levels = _nested_instances(depth=5)
        resolver = CallableStorageAbiResolver(classes=classes)
        entries: Counter[str] = Counter()
        original = cast("_ClassEntry", getattr(callable_storage_abi, _STORAGE_CLASS))

        def counting(cls: HirClass, **rest: object) -> object:
            entries[cls.name] += 1
            return original(cls, **rest)

        with mock.patch.object(callable_storage_abi, _STORAGE_CLASS, counting):
            _ = [resolver.for_type(typ) for typ in levels]

        # The outermost level enters all five on its way down. Each of the others was
        # entered on the path of the levels above it, and such a path reaches no class
        # below, so the other four questions enter nothing.
        self.assertEqual(sum(entries.values()), 5)
        self.assertEqual(len(entries), 5)


class VrefWalkClassEntriesTests(unittest.TestCase):
    """The vref target walk keeps one answer per class for the paths it holds on."""

    def test_the_resolver_answers_what_the_plain_walk_answers(self) -> None:
        classes = _model()
        resolver = _vref_resolver(classes)

        for typ in _questions():
            with self.subTest(typ=repr(typ)):
                self.assertEqual(
                    resolver.for_type(typ),
                    runtime_vref_targets_of_type(
                        typ,
                        classes=classes,
                        protocol_runtime_key=_no_key,
                        canonical_type=_same_type,
                    ),
                )

    def test_the_answers_for_recursive_classes(self) -> None:
        resolver = _vref_resolver(_model())
        node = _nominal("Node")
        both = frozenset({"User", "Target"})
        expected: list[tuple[HirType, frozenset[str]]] = [
            (_nominal("Holder"), both),
            (_nominal("User"), both),
            (_nominal("Target"), both),
            (_ptr("User"), both),
            (node, frozenset({"Node"})),
            (_ptr("Node"), frozenset({"Node"})),
            (_ptr("Tree"), frozenset({"Node"})),
            (_tuple(node, _ptr("Tree")), frozenset({"Node"})),
            (_CALLBACK, _NONE),
            (_INT64, _NONE),
        ]

        for typ, targets in expected:
            with self.subTest(typ=repr(typ)):
                self.assertEqual(resolver.for_type(typ), targets)

    def test_a_class_is_entered_again_only_where_its_kept_answer_does_not_hold(
        self,
    ) -> None:
        resolver = _vref_resolver(_model())
        entries: Counter[str] = Counter()
        original = cast("_ClassParts", getattr(runtime_vref_targets, _VREF_CLASS))

        def counting(
            cls: HirClass, entered: frozenset[str]
        ) -> list[tuple[HirType | None, frozenset[str]]]:
            entries[cls.name] += 1
            return original(cls, entered)

        with mock.patch.object(runtime_vref_targets, _VREF_CLASS, counting):
            for typ in (
                _nominal("Holder"),
                _nominal("User"),
                _nominal("Target"),
                _ptr("User"),
            ):
                _ = resolver.for_type(typ)

        # For the same reasons as in the storage walk.
        self.assertEqual(entries, Counter({"Holder": 1, "User": 2, "Target": 2}))

    def test_the_targets_of_a_class_depend_on_the_classes_already_entered(self) -> None:
        target = _nominal("Target")

        # From Target the walk reaches User, which reaches Target again and stops
        # there. With User already entered it stops at User instead, and the vref that
        # User mentions is not a target of this walk.
        with_path = runtime_vref_targets_of_type(
            target,
            classes=_model(),
            protocol_runtime_key=_no_key,
            canonical_type=_same_type,
            seen_classes={"User"},
        )
        without_path = runtime_vref_targets_of_type(
            target,
            classes=_model(),
            protocol_runtime_key=_no_key,
            canonical_type=_same_type,
        )

        self.assertEqual(with_path, frozenset({"Target"}))
        self.assertEqual(without_path, frozenset({"User", "Target"}))

    def test_a_deeply_nested_type_is_walked_without_recursion(self) -> None:
        # The walk keeps one frame per nesting level on a list. On the interpreter stack,
        # a type nested this deep would overflow at the limit CPython starts with.
        typ: HirType = _vref("Node")
        for _ in range(20_000):
            typ = HirRefType(inner=typ)

        with _recursion_limit(_DEFAULT_LIMIT):
            targets = runtime_vref_targets_of_type(
                typ,
                classes=_model(),
                protocol_runtime_key=_no_key,
                canonical_type=_same_type,
            )

        self.assertEqual(targets, frozenset({"Node"}))


@contextmanager
def _recursion_limit(limit: int) -> Generator[None, None, None]:
    """Run a block with the interpreter recursion limit set to ``limit``."""

    original = sys.getrecursionlimit()
    sys.setrecursionlimit(limit)
    try:
        yield
    finally:
        sys.setrecursionlimit(original)


def _model() -> dict[str, HirClass]:
    """Return recursive classes and two that refer to each other.

    ``Node`` points at itself and mentions its own vref, ``Tree`` holds two pointers to
    itself, ``User`` holds a ``Target`` that points back and mentions its own vref, and
    ``Holder`` holds a ``User``.
    """

    return {
        cls.name: cls
        for cls in (
            _class(
                "Node",
                {
                    "next": _ptr("Node"),
                    "callback": _CALLBACK,
                    "dispatch": _vref("Node"),
                },
            ),
            _class(
                "Tree",
                {"left": _ptr("Tree"), "right": _ptr("Tree"), "kids": _vref("Node")},
            ),
            _class("Holder", {"user": _nominal("User")}),
            _class(
                "User",
                {
                    "target": _nominal("Target"),
                    "callback": _CALLBACK,
                    "dispatch": _vref("User"),
                },
            ),
            _class(
                "Target",
                {
                    "owner": _ptr("User"),
                    "callback": _CALLBACK,
                    "dispatch": _vref("Target"),
                },
            ),
        )
    }


def _nested_instances(depth: int) -> tuple[dict[str, HirClass], list[HirType]]:
    """Return generic instances ``box__box__…`` that store the next level in two fields."""

    classes: dict[str, HirClass] = {}
    names: list[str] = []
    inner_name = "fn"
    inner_type: HirType = _CALLBACK
    for _ in range(depth):
        name = f"box__{inner_name}"
        classes[name] = _class(name, {"first": inner_type, "second": inner_type})
        names.append(name)
        inner_name, inner_type = name, _nominal(name)
    # Outermost first, one fresh object per level as the front end produces them.
    return classes, [_nominal(name) for name in reversed(names)]


def _class(name: str, fields: dict[str, HirType]) -> HirClass:
    cls = HirClass(name=name)
    cls.direct_field_types = dict(fields)
    cls.field_types = dict(fields)
    return cls


def _questions() -> list[HirType]:
    """Return types to ask about, the ones that keep answers for the others first."""

    node = _nominal("Node")
    return [
        _nominal("Holder"),
        _nominal("User"),
        _nominal("Target"),
        _ptr("User"),
        node,
        _ptr("Node"),
        _ptr("Tree"),
        _tuple(node, _ptr("Tree")),
        _CALLBACK,
        _INT64,
    ]


def _vref_resolver(classes: dict[str, HirClass]) -> RuntimeVrefTargetResolver:
    return RuntimeVrefTargetResolver(
        classes=classes,
        protocol_runtime_key=_no_key,
        canonical_type=_same_type,
    )


def _no_key(_inner: HirType | None) -> str | None:
    return None


def _same_type(typ: HirType | None) -> HirType | None:
    return typ


def _nominal(name: str) -> HirUnresolvedType:
    return HirUnresolvedType(name=name)


def _ptr(name: str) -> HirPtrType:
    return HirPtrType(inner=_nominal(name))


def _vref(name: str) -> HirVrefType:
    return HirVrefType(inner=_nominal(name))


def _tuple(*elements: HirType) -> HirTupleType:
    return HirTupleType(elements=list(elements))


def _describe(abi: CallableStorageAbi | None) -> str | None:
    return abi.describe() if abi is not None else None


if __name__ == "__main__":
    unittest.main()
