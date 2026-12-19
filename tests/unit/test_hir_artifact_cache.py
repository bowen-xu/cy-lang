"""Unit tests for the disk cache of front-end results derived from compiler-owned inputs."""

from __future__ import annotations

import dataclasses
import enum
import os
import pickle
import shutil
import tempfile
import types
import unittest
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast
from unittest import mock

from cyc.cylib.cyi_exporter import cyi_path_for
from cyc.hir import hir_artifact_cache, modules, std_prelude
from cyc.hir.hir_artifact_cache import load_hir_artifact, store_hir_artifact
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirModule,
    HirNode,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.source_location import SourcePosition, SourceSpan


def _empty_cache_root(testcase: unittest.TestCase) -> Path:
    """Point ``CY_CACHE_DIR`` at a fresh temporary directory for one test and return it."""

    tmp = tempfile.TemporaryDirectory()
    testcase.addCleanup(tmp.cleanup)
    environment = mock.patch.dict(os.environ, {"CY_CACHE_DIR": tmp.name})
    environment.start()
    testcase.addCleanup(environment.stop)
    return Path(tmp.name)


@dataclass(frozen=True, slots=True)
class _BuiltinFixture:
    """An empty cache root, with the process-wide builtin declarations restored afterwards."""

    root: Path


def _builtin_fixture(testcase: unittest.TestCase) -> _BuiltinFixture:
    saved = dict(modules.BUILTINS_HIR)
    modules.BUILTINS_HIR.clear()
    testcase.addCleanup(_restore_builtin_declarations, saved)
    return _BuiltinFixture(root=_empty_cache_root(testcase))


def _restore_builtin_declarations(saved: dict[str, list[HirNode]]) -> None:
    modules.BUILTINS_HIR.clear()
    modules.BUILTINS_HIR.update(saved)


def _compiled_builtin_sources() -> list[str]:
    """Return the builtin sources ``compile_builtins`` parses."""

    return [f"{name}.cy" for name in modules.IMPLICIT_BUILTIN_MODULES]


# Entries are dropped by modification time. Tests set it themselves, in the past, so that
# a run on a filesystem with coarse timestamps cannot make two entries the same age and a
# load, which stamps an entry with the current time, always makes it the most recent one.
_STORED_AT: Final[float] = 1_000_000_000.0
_ENTRY_LIMIT: Final[int] = 4


def _entries(root: Path) -> list[Path]:
    directory = root / "hir-artifacts"
    return sorted(directory.iterdir()) if directory.is_dir() else []


def _store_in_order(root: Path, inputs: str, *, kind: str = "kind") -> list[Path]:
    """Store one artifact per character of ``inputs``, oldest first, and return their paths."""

    stored: list[Path] = []
    for index, input_name in enumerate(inputs):
        before = set(_entries(root))
        store_hir_artifact(kind, (input_name,), index)
        created = [entry for entry in _entries(root) if entry not in before]
        assert len(created) == 1, created
        moment = _STORED_AT + 60 * len(before)
        os.utime(created[0], (moment, moment))
        stored.append(created[0])
    return stored


class HirArtifactCacheTests(unittest.TestCase):
    def test_stored_artifact_loads_in_a_later_lookup(self) -> None:
        _ = _empty_cache_root(self)
        store_hir_artifact("kind", ("input", "at", "/stdlib/std.cyi"), ("payload", 1))

        self.assertEqual(
            load_hir_artifact("kind", ("input", "at", "/stdlib/std.cyi")),
            ("payload", 1),
        )

    def test_missing_artifact_is_a_miss(self) -> None:
        _ = _empty_cache_root(self)

        self.assertIsNone(load_hir_artifact("kind", ("input",)))

    def test_unreadable_artifact_is_a_miss(self) -> None:
        root = _empty_cache_root(self)
        store_hir_artifact("kind", ("input",), ("payload", 1))
        entry = _entries(root)[0]
        complete = entry.read_bytes()
        for payload in (b"", b"not a pickle", complete[: len(complete) // 2]):
            with self.subTest(length=len(payload)):
                _ = entry.write_bytes(payload)

                self.assertIsNone(load_hir_artifact("kind", ("input",)))

    def test_artifacts_are_separated_by_kind_and_by_every_part_of_the_input(
        self,
    ) -> None:
        _ = _empty_cache_root(self)
        store_hir_artifact("kind", ("input",), 1)
        store_hir_artifact("kind-long", ("input",), 2)

        self.assertIsNone(load_hir_artifact("other-kind", ("input",)))
        self.assertIsNone(load_hir_artifact("kind", ("other-input",)))
        self.assertIsNone(load_hir_artifact("kind", ("input", "more")))
        self.assertEqual(load_hir_artifact("kind", ("input",)), 1)
        self.assertEqual(load_hir_artifact("kind-long", ("input",)), 2)

    def test_another_compiler_distribution_does_not_see_the_entry(self) -> None:
        root = _empty_cache_root(self)
        store_hir_artifact("kind", ("input",), 1)
        [previous] = _entries(root)
        with _other_compiler():
            self.assertIsNone(load_hir_artifact("kind", ("input",)))
            store_hir_artifact("kind", ("input",), 2)

        # One entry per artifact: the new compiler replaced the previous one's entry.
        [replacement] = _entries(root)
        self.assertNotEqual(replacement, previous)
        self.assertTrue(replacement.name.endswith("-1-other-compiler.pkl"))
        self.assertIsNone(load_hir_artifact("kind", ("input",)))

    def test_another_format_version_does_not_see_the_entry(self) -> None:
        root = _empty_cache_root(self)
        store_hir_artifact("kind", ("input",), 1)
        [previous] = _entries(root)
        with mock.patch.object(hir_artifact_cache, "_FORMAT", 2):
            self.assertIsNone(load_hir_artifact("kind", ("input",)))
            store_hir_artifact("kind", ("input",), 2)
            self.assertEqual(load_hir_artifact("kind", ("input",)), 2)

        # A name is ``kind``, ``input digest``, ``format``, ``distribution``; only the
        # format differs, and the entry of the old format is gone.
        [replacement] = _entries(root)
        previous_parts = previous.name.split("-")
        replacement_parts = replacement.name.split("-")
        self.assertEqual(len(previous_parts), 4)
        self.assertEqual(replacement_parts[:2], previous_parts[:2])
        self.assertEqual(replacement_parts[2:], ["2", previous_parts[3]])
        self.assertIsNone(load_hir_artifact("kind", ("input",)))

    def test_storing_supersedes_only_entries_of_the_same_artifact(self) -> None:
        root = _empty_cache_root(self)
        store_hir_artifact("kind", ("input",), 1)
        store_hir_artifact("kind", ("other-input",), 10)
        store_hir_artifact("other-kind", ("input",), 100)
        with _other_compiler():
            store_hir_artifact("kind", ("input",), 2)

        self.assertEqual(len(_entries(root)), 3)
        self.assertIsNone(load_hir_artifact("kind", ("input",)))
        self.assertEqual(load_hir_artifact("kind", ("other-input",)), 10)
        self.assertEqual(load_hir_artifact("other-kind", ("input",)), 100)

    def test_entries_beyond_the_limit_of_an_artifact_kind_are_dropped(self) -> None:
        # Every compiler edit and every temporary copy of `std.cylib` adds an entry that
        # nothing asks for again, so their number is bounded: oldest first.
        root = _empty_cache_root(self)
        stored = _store_in_order(root, "abcde")

        self.assertEqual(len(_entries(root)), _ENTRY_LIMIT)
        self.assertFalse(stored[0].exists())
        for index, entry in enumerate(stored[1:], start=1):
            self.assertTrue(entry.exists(), entry.name)
            self.assertEqual(load_hir_artifact("kind", ("abcde"[index],)), index)

    def test_the_limit_counts_the_entries_of_one_artifact_kind(self) -> None:
        root = _empty_cache_root(self)
        stored = _store_in_order(root, "abcd")
        _ = _store_in_order(root, "e", kind="kind-long")

        self.assertTrue(all(entry.exists() for entry in stored))
        self.assertEqual(load_hir_artifact("kind-long", ("e",)), 0)

    def test_a_loaded_entry_outlives_entries_stored_before_it(self) -> None:
        root = _empty_cache_root(self)
        stored = _store_in_order(root, "abcd")
        self.assertEqual(load_hir_artifact("kind", ("a",)), 0)

        _ = _store_in_order(root, "e")

        # "a" was used after "b" was stored, which makes "b" the least recently used entry.
        self.assertFalse(stored[1].exists())
        self.assertTrue(all(entry.exists() for entry in (stored[0], *stored[2:])))
        self.assertEqual(load_hir_artifact("kind", ("a",)), 0)
        self.assertIsNone(load_hir_artifact("kind", ("b",)))
        self.assertEqual(load_hir_artifact("kind", ("c",)), 2)
        self.assertEqual(load_hir_artifact("kind", ("d",)), 3)
        self.assertEqual(load_hir_artifact("kind", ("e",)), 0)

    def test_the_session_switch_turns_the_cache_off(self) -> None:
        # One switch rules the caches out when diagnosing a build problem, without the
        # user having to find and delete what a cache stored.
        root = _empty_cache_root(self)
        store_hir_artifact("kind", ("input",), 1)
        [stored] = _entries(root)
        with mock.patch.dict(os.environ, {"CY_BUILD_CACHE": "0"}):
            self.assertIsNone(load_hir_artifact("kind", ("input",)))
            store_hir_artifact("kind", ("other-input",), 2)

        self.assertEqual(_entries(root), [stored])
        self.assertEqual(load_hir_artifact("kind", ("input",)), 1)
        self.assertIsNone(load_hir_artifact("kind", ("other-input",)))

    def test_unpicklable_artifact_is_not_stored(self) -> None:
        root = _empty_cache_root(self)
        store_hir_artifact("kind", ("input",), lambda: None)

        self.assertIsNone(load_hir_artifact("kind", ("input",)))
        self.assertEqual(_entries(root), [])


def _other_compiler() -> AbstractContextManager[object]:
    """Pretend to be another compiler distribution for the duration of the context."""

    return mock.patch(
        "cyc.hir.hir_artifact_cache.distribution_fingerprint",
        return_value="other-compiler",
    )


class BuiltinDeclarationCacheTests(unittest.TestCase):
    def test_stored_declarations_load_without_compiling_again(self) -> None:
        _ = _builtin_fixture(self)
        modules.compile_builtins()
        self.assertIn("print", modules.BUILTINS_HIR)
        compiled = _describe(modules.BUILTINS_HIR)
        modules.BUILTINS_HIR.clear()

        with mock.patch.object(
            modules, "parse", side_effect=AssertionError("compiled again")
        ):
            modules.compile_builtins()

        self.assertEqual(_describe(modules.BUILTINS_HIR), compiled)

    def test_unusable_entry_falls_back_to_compiling(self) -> None:
        fixture = _builtin_fixture(self)
        modules.compile_builtins()
        _ = _entries(fixture.root)[0].write_bytes(b"garbage")
        modules.BUILTINS_HIR.clear()

        modules.compile_builtins()

        self.assertIn("print", modules.BUILTINS_HIR)

    def test_an_entry_of_bare_declarations_is_a_miss(self) -> None:
        # An earlier compiler stored the declarations without sharing their source locations.
        fixture = _builtin_fixture(self)
        modules.compile_builtins()
        _ = _entries(fixture.root)[0].write_bytes(pickle.dumps({"print": []}))
        modules.BUILTINS_HIR.clear()

        modules.compile_builtins()

        self.assertIn("print", modules.BUILTINS_HIR)
        self.assertTrue(modules.BUILTINS_HIR["print"])

    def test_loads_of_the_stored_declarations_share_source_locations(self) -> None:
        # Building a location is what loading the declarations spends most of their time on.
        _ = _builtin_fixture(self)
        modules.compile_builtins()
        modules.BUILTINS_HIR.clear()
        modules.compile_builtins()
        first = _source_locations(list(modules.BUILTINS_HIR.values()))
        modules.BUILTINS_HIR.clear()

        modules.compile_builtins()

        second = _source_locations(list(modules.BUILTINS_HIR.values()))
        self.assertGreater(len(first), 1000)
        self.assertEqual(second, first)

    def test_only_implicit_builtin_modules_are_compiled(self) -> None:
        # The other files under ``builtins/`` are ordinary imports; compiling them here
        # would only enlarge the stored artifact.
        _ = _builtin_fixture(self)
        modules.compile_builtins()

        self.assertEqual(
            set(modules.BUILTINS_HIR), set(modules.IMPLICIT_BUILTIN_MODULES)
        )

    def test_compiled_once_per_process(self) -> None:
        _ = _builtin_fixture(self)
        with mock.patch.object(modules, "parse", wraps=modules.parse) as parse:
            modules.compile_builtins()
            modules.compile_builtins()

        self.assertEqual(parse.call_count, len(_compiled_builtin_sources()))


class PreludeDeclarationCacheTests(unittest.TestCase):
    def test_stored_declarations_load_without_parsing_again(self) -> None:
        _ = _empty_cache_root(self)
        compiled = _compile_prelude(self)
        std_prelude.clear_std_prelude_cache()

        with mock.patch.object(
            std_prelude, "parse", side_effect=AssertionError("parsed again")
        ):
            loaded = std_prelude.load_std_prelude_declarations()
            again = std_prelude.load_std_prelude_declarations()

        self.assertEqual(loaded, compiled)
        # Later passes annotate the declarations in place, so a load never hands out the
        # objects an earlier load returned.
        for earlier in (compiled, loaded):
            self.assertIsNot(again[0], earlier[0])

    def test_a_stored_declaration_that_cannot_be_loaded_is_a_miss(self) -> None:
        root = _empty_cache_root(self)
        _ = _compile_prelude(self)
        [entry] = _entries(root)
        payload = cast(tuple[tuple[str, bytes], ...], pickle.loads(entry.read_bytes()))
        _ = entry.write_bytes(
            pickle.dumps((*payload[:-1], (payload[-1][0], b"not a declaration")))
        )
        std_prelude.clear_std_prelude_cache()

        with mock.patch.object(std_prelude, "parse", wraps=std_prelude.parse) as parse:
            declarations = std_prelude.load_std_prelude_declarations()

        # The prelude was compiled again, and what it stored is a usable entry.
        self.assertEqual(parse.call_count, 1)
        self.assertEqual(_declaration_names(declarations), _names(payload))
        std_prelude.clear_std_prelude_cache()
        with mock.patch.object(
            std_prelude, "parse", side_effect=AssertionError("parsed again")
        ):
            reloaded = std_prelude.load_std_prelude_declarations()

        self.assertEqual(_declaration_names(reloaded), _names(payload))

    def test_modules_never_share_prelude_nodes(self) -> None:
        # Later passes annotate declarations in place, so a node must not be reachable from
        # two modules. The first module takes what compiling or checking the prelude left;
        # every later one loads its own copies.
        _ = _empty_cache_root(self)
        after_compiling = [HirModule("compiled-first"), HirModule("compiled-second")]
        for module in after_compiling:
            std_prelude.inject_std_prelude(module)
        std_prelude.clear_std_prelude_cache()
        from_stored = [HirModule("stored-first"), HirModule("stored-second")]
        for module in from_stored:
            std_prelude.inject_std_prelude(module)

        owned = [_mutable_objects(module.declarations) for module in after_compiling]
        owned += [_mutable_objects(module.declarations) for module in from_stored]
        self.assertTrue(all(owners for owners in owned))
        for index, first in enumerate(owned):
            for second in owned[index + 1 :]:
                self.assertEqual(first & second, set())

    def test_copies_of_the_prelude_share_its_source_locations(self) -> None:
        # Building a location is what a copy of the prelude spends most of its time on.
        _ = _empty_cache_root(self)
        _ = _compile_prelude(self)
        std_prelude.clear_std_prelude_cache()
        modules = [HirModule("first"), HirModule("second"), HirModule("third")]
        for module in modules:
            std_prelude.inject_std_prelude(module)

        locations = [_source_locations(module.declarations) for module in modules]

        self.assertGreater(len(locations[0]), 1000)
        self.assertEqual(locations[1], locations[0])
        self.assertEqual(locations[2], locations[0])

    def test_same_archive_at_another_path_is_another_artifact(self) -> None:
        # The declarations point at the `.cyi` beside the archive they were read from.
        # Reusing the first archive's declarations for a copy elsewhere would send an
        # editor to a path that may be gone by then.
        _ = _empty_cache_root(self)
        compiled = _compile_prelude(self)
        std_prelude.clear_std_prelude_cache()
        with tempfile.TemporaryDirectory() as tmp:
            copied_cylib = Path(tmp) / "std.cylib"
            _ = shutil.copy2(std_prelude.STD_CYLIB_PATH, copied_cylib)
            with mock.patch.object(
                std_prelude, "parse", wraps=std_prelude.parse
            ) as parse:
                loaded = std_prelude.load_std_prelude_declarations(
                    cylib_path=str(copied_cylib)
                )

        self.assertEqual(parse.call_count, 1)
        self.assertEqual(
            _interface_paths(loaded), {str(copied_cylib.with_suffix(".cyi"))}
        )
        self.assertEqual(
            _interface_paths(compiled), {cyi_path_for(std_prelude.STD_CYLIB_PATH)}
        )


def _names(payload: Sequence[tuple[str, bytes]]) -> list[str]:
    """Return the declaration names of a stored prelude."""

    return [name for name, _pickled in payload]


def _declaration_names(declarations: Sequence[HirNode]) -> list[str]:
    """Return the names of loaded prelude declarations, in order."""

    names: list[str] = []
    for declaration in declarations:
        assert isinstance(declaration, (HirClass, HirFunction, HirVarDecl)), declaration
        names.append(declaration.name)
    return names


_IMMUTABLE: Final[tuple[type[object], ...]] = (
    type(None),
    type(Ellipsis),
    bool,
    int,
    float,
    complex,
    str,
    bytes,
    tuple,
    frozenset,
    enum.Enum,
    type,
    types.FunctionType,
    types.ModuleType,
    # Source locations are immutable values. Every copy of the prelude takes them from
    # one table (``cyc.hir.location_pickle``), so two modules share them by design.
    SourcePosition,
    SourceSpan,
)


def _mutable_objects(roots: Sequence[object]) -> set[int]:
    """Return the ids of the mutable objects reachable from ``roots``.

    Interned values, such as strings, empty tuples and enumeration members, are shared by
    construction and are left out.
    """

    seen: set[int] = set()
    stack: list[object] = list(roots)
    while stack:
        obj = stack.pop()
        if isinstance(obj, _IMMUTABLE) or id(obj) in seen:
            continue
        seen.add(id(obj))
        if isinstance(obj, dict):
            mapping = cast(dict[object, object], obj)
            stack.extend(mapping.keys())
            stack.extend(mapping.values())
        elif isinstance(obj, (list, set)):
            stack.extend(cast(list[object] | set[object], obj))
        else:
            if dataclasses.is_dataclass(obj):
                stack.extend(
                    cast(object, getattr(obj, field.name))
                    for field in dataclasses.fields(obj)
                )
            if hasattr(obj, "__dict__"):
                stack.extend(cast(dict[str, object], obj.__dict__).values())
    return seen


def _source_locations(roots: Sequence[object]) -> set[int]:
    """Return the ids of the source locations reachable from ``roots``."""

    seen: set[int] = set()
    locations: set[int] = set()
    stack: list[object] = list(roots)
    while stack:
        obj = stack.pop()
        if isinstance(obj, (SourcePosition, SourceSpan)):
            locations.add(id(obj))
        if isinstance(obj, _IMMUTABLE) or id(obj) in seen:
            continue
        seen.add(id(obj))
        if isinstance(obj, dict):
            mapping = cast(dict[object, object], obj)
            stack.extend(mapping.keys())
            stack.extend(mapping.values())
        elif isinstance(obj, (list, set)):
            stack.extend(cast(list[object] | set[object], obj))
        else:
            if dataclasses.is_dataclass(obj):
                stack.extend(
                    cast(object, getattr(obj, field.name))
                    for field in dataclasses.fields(obj)
                )
            if hasattr(obj, "__dict__"):
                stack.extend(cast(dict[str, object], obj.__dict__).values())
    return locations


def _compile_prelude(testcase: unittest.TestCase) -> Sequence[HirNode]:
    """Compile the std prelude into the test's cache root and return the declarations."""

    # An earlier test may have left declarations in the process-wide cache; without this
    # the lookup would reuse them and store nothing for the next lookup to find.
    std_prelude.clear_std_prelude_cache()
    testcase.addCleanup(std_prelude.clear_std_prelude_cache)
    return std_prelude.load_std_prelude_declarations()


def _describe(
    declarations: Mapping[str, Sequence[HirNode]],
) -> dict[str, list[tuple[object, ...]]]:
    """Summarize builtin declarations by the facts a module's later passes read from them.

    Analyzed declarations form cyclic graphs, so dataclass equality recurses forever, and
    they contain identity-ordered sets, so re-serializing two equal graphs can yield
    different bytes. The summary therefore lists names and types without following
    references out of a declaration.
    """

    summary: dict[str, list[tuple[object, ...]]] = {}
    for module, decls in declarations.items():
        rows: list[tuple[object, ...]] = []
        for decl in decls:
            # The builtin modules declare functions only.
            function = cast(HirFunction, decl)
            rows.append(
                (
                    type(decl).__name__,
                    function.name,
                    function.provenance.builtin_module,
                    [
                        (
                            _type_name(param.type_annotation),
                            _type_name(param.resolved_type),
                        )
                        for param in function.params
                    ],
                    _type_name(function.return_type),
                    [type(statement).__name__ for statement in function.body],
                )
            )
        summary[module] = rows
    return summary


def _interface_paths(declarations: Sequence[HirNode]) -> set[str]:
    """Return the interface files the declarations' provenance points at."""

    return {
        decl.provenance.origin_source_path
        for decl in declarations
        if decl.provenance.origin_source_path
    }


def _type_name(node: HirType | None) -> str | None:
    if node is None:
        return None
    label = node.name if isinstance(node, (HirUnresolvedType, HirClass)) else ""
    return f"{type(node).__name__}:{label}"


if __name__ == "__main__":
    unittest.main()
