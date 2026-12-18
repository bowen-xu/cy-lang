"""Unit tests for the build driver: stamps, the target store, and the per-target coordinator."""

from __future__ import annotations

import dataclasses
import os
import tempfile
import time
import unittest
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest import mock

from cyc import cache_root as cyc_root
from cyc import support
from cyc.cache import BuildTarget, DependencyTarget, Freshness, TargetStore
from cyc.cache.compiler_identity import native_toolchain_fingerprint
from cyc.cache.target_stamp import (
    BUILD_KIND,
    RUN_KIND,
    STAMP_SCHEMA,
    ArtifactDigest,
    BuildStamp,
    StampFormatError,
    TargetIdentity,
    changed_key_factors,
    compute_target_key,
    decode_stamp,
    encode_stamp,
)
from cyc.cache_root import CACHE_ROOT_ENV, cy_cache_root, mark_cache_entry_used
from cyc.compilation_inputs import CompilationInputs, file_sha256, source_text_sha256
from cyc.cylib.archive import CylibArchive
from cyc.cylib.link_plan import _materialize_objects
from cyc.cylib.loader import cylib_cache_root, materialize_template

_ENTRY_SOURCE = "def main() -> int64:\n    return helper.double(21)\n"
_HELPER_SOURCE = "def double(x: int64) -> int64:\n    return x * 2\n"
_TRIPLER_SOURCE = "def triple(x: int64) -> int64:\n    return x * 3\n"


@dataclass(frozen=True, slots=True)
class _StoreFixture:
    """A temporary cache root together with the target store living in it."""

    root: Path
    store: TargetStore


def _store_fixture(testcase: unittest.TestCase) -> _StoreFixture:
    tmp = tempfile.TemporaryDirectory()
    testcase.addCleanup(tmp.cleanup)
    root = Path(tmp.name)
    return _StoreFixture(root=root, store=TargetStore(root=str(root / "targets")))


def _identity(kind: str = BUILD_KIND, entry: str = "/proj/main.cy") -> TargetIdentity:
    return TargetIdentity(
        kind=kind, entry_path=entry, output_path="/proj/main", working_directory="/proj"
    )


def _stamp(
    identity: TargetIdentity | None = None,
    *,
    inputs: CompilationInputs | None = None,
    artifacts: tuple[ArtifactDigest, ...] = (),
    schema: int = STAMP_SCHEMA,
    key: str = "key",
) -> BuildStamp:
    return BuildStamp(
        schema=schema,
        identity=identity if identity is not None else _identity(),
        key=key,
        key_factors={"opt_level": "0"},
        inputs=inputs if inputs is not None else CompilationInputs(),
        artifacts=artifacts,
    )


def _artifact_digest(path: Path) -> ArtifactDigest:
    return ArtifactDigest(path=str(path), sha256=file_sha256(str(path)) or "missing")


def _record_source(inputs: CompilationInputs, path: Path) -> None:
    inputs.record_file(
        str(path), source_text_sha256(str(path)) or "missing", is_source_text=True
    )


def _write(root: Path, relative: str, payload: str) -> Path:
    path = root / relative
    _ = path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(payload, encoding="utf-8")
    return path


def _age(path: Path) -> None:
    """Give ``path`` the modification time of an entry unused for forty days."""

    expired = time.time() - 40 * 86_400
    os.utime(path, (expired, expired))


def _archive() -> CylibArchive:
    """Return the parts of a provider archive that the content-keyed caches are keyed by."""

    parts = SimpleNamespace(
        path="/lib/a.cylib",
        fingerprint="f" * 64,
        template_source="def f(): int64\n",
    )
    return cast(CylibArchive, cast(object, parts))


class CacheRootTests(unittest.TestCase):
    def test_every_entry_point_shares_one_policy(self) -> None:
        # ``cyc.support`` exposes a legacy alias and the `.cylib` loader has its own name;
        # delegating both to one definition must not introduce mutual recursion.
        with mock.patch.dict(os.environ, {"CY_CACHE_DIR": "/custom/cache"}):
            self.assertEqual(cy_cache_root(), "/custom/cache")
            self.assertEqual(cylib_cache_root(), "/custom/cache")
            self.assertEqual(support.cy_cache_root(), "/custom/cache")

        with mock.patch.dict(os.environ, {}, clear=True):
            expected = os.path.join(
                Path(cyc_root.__file__).parent.parent, ".cache", "cy"
            )
            self.assertEqual(cy_cache_root(), expected)
            self.assertEqual(cylib_cache_root(), expected)
            self.assertEqual(support.cy_cache_root(), expected)


class CacheEntryUseTests(unittest.TestCase):
    """Pruning drops a content-keyed entry by its age, so using one refreshes it."""

    def test_an_entry_is_stamped_once_a_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            entry = Path(tmpdir) / "entry"
            _ = entry.mkdir()
            _age(entry)

            self.assertTrue(mark_cache_entry_used(str(entry)))
            self.assertLess(time.time() - entry.stat().st_mtime, 60)
            self.assertFalse(mark_cache_entry_used(str(entry)))

    def test_an_entry_that_cannot_be_stamped_is_reported(self) -> None:
        self.assertFalse(mark_cache_entry_used("/nonexistent-cache/entry"))

    def test_materializing_a_template_records_a_use(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.dict(os.environ, {CACHE_ROOT_ENV: tmpdir}),
        ):
            archive = _archive()
            first = materialize_template(archive, "a.b")
            entry = Path(first.source_path).parent.parent
            _age(entry)

            second = materialize_template(archive, "a.b")

            self.assertEqual(second.source_path, first.source_path)
            self.assertLess(time.time() - entry.stat().st_mtime, 60)

    def test_materializing_objects_records_a_use(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            mock.patch.dict(os.environ, {CACHE_ROOT_ENV: tmpdir}),
        ):
            objects = {"a/base": b"object"}
            first = _materialize_objects(_archive(), objects)
            entry = Path(first[0]).parent
            _age(entry)

            second = _materialize_objects(_archive(), objects)

            self.assertEqual(second, first)
            self.assertLess(time.time() - entry.stat().st_mtime, 60)


class TargetStampTests(unittest.TestCase):
    def test_stamp_id_is_stable_and_separates_targets(self) -> None:
        self.assertEqual(_identity().stamp_id(), _identity().stamp_id())
        self.assertNotEqual(
            _identity().stamp_id(), _identity(entry="/proj/other.cy").stamp_id()
        )
        self.assertNotEqual(_identity().stamp_id(), _identity(kind=RUN_KIND).stamp_id())
        self.assertEqual(len(_identity().stamp_id()), 32)

    def test_target_key_ignores_factor_order_and_follows_every_value(self) -> None:
        first = compute_target_key({"a": "1", "b": "2"})

        self.assertEqual(first, compute_target_key({"b": "2", "a": "1"}))
        self.assertNotEqual(first, compute_target_key({"a": "1", "b": "3"}))
        self.assertNotEqual(first, compute_target_key({"a": "1", "b": "2", "c": ""}))

    def test_changed_key_factors_names_only_differing_factors(self) -> None:
        changed = changed_key_factors(
            {"a": "1", "b": "2"}, {"a": "1", "b": "9", "c": "3"}
        )

        self.assertEqual(changed, ["b", "c"])

    def test_stamp_round_trip_preserves_every_field(self) -> None:
        inputs = CompilationInputs()
        inputs.record_file("/proj/main.cy", "a" * 64, is_source_text=True)
        inputs.record_import("helper", ["/proj"], "/proj/helper.cy")
        stamp = _stamp(
            inputs=inputs,
            artifacts=(ArtifactDigest(path="/proj/main", sha256="b" * 64),),
        )

        self.assertEqual(decode_stamp(encode_stamp(stamp)), stamp)

    def test_decode_stamp_rejects_malformed_documents(self) -> None:
        valid = encode_stamp(_stamp())
        without_artifacts = dataclasses.replace(_stamp())
        payloads: Sequence[bytes] = [
            b"",
            b"not json",
            b"[]",
            valid.replace(b'"key": "key"', b'"key": 7'),
            valid.replace(b'"schema": 1', b'"schema": "1"'),
            encode_stamp(without_artifacts).replace(
                b'"artifacts": []', b'"artifacts": {}'
            ),
        ]
        for payload in payloads:
            with (
                self.subTest(payload=payload[:40]),
                self.assertRaises(StampFormatError),
            ):
                _ = decode_stamp(payload)


class TargetStoreCheckTests(unittest.TestCase):
    def test_target_without_stamp_is_stale(self) -> None:
        fixture = _store_fixture(self)

        freshness = fixture.store.check(_identity(), key="key", key_factors={})

        self.assertEqual(freshness, Freshness(False, "no build stamp"))

    def test_recorded_target_is_fresh_until_an_input_changes(self) -> None:
        fixture = _store_fixture(self)
        entry = _write(fixture.root, "main.cy", _ENTRY_SOURCE)
        helper = _write(fixture.root, "helper.cy", _HELPER_SOURCE)
        artifact = _write(fixture.root, "main", "binary")
        inputs = CompilationInputs()
        for path in (entry, helper):
            _record_source(inputs, path)
        inputs.record_import("helper", [str(fixture.root)], str(helper))
        fixture.store.write_stamp(
            _stamp(inputs=inputs, artifacts=(_artifact_digest(artifact),))
        )

        fresh = fixture.store.check(
            _identity(), key="key", key_factors={"opt_level": "0"}
        )
        self.assertEqual(fresh, Freshness(True, ""))

        _ = helper.write_text(_HELPER_SOURCE.replace("* 2", "* 3"), encoding="utf-8")

        stale = fixture.store.check(
            _identity(), key="key", key_factors={"opt_level": "0"}
        )
        self.assertEqual(stale, Freshness(False, f"input changed: {helper}"))

    def test_changed_key_reports_the_factors_that_moved(self) -> None:
        fixture = _store_fixture(self)
        fixture.store.write_stamp(_stamp())

        freshness = fixture.store.check(
            _identity(), key="other", key_factors={"opt_level": "2"}
        )

        self.assertEqual(
            freshness, Freshness(False, "build options changed: opt_level")
        )

    def test_line_ending_only_edit_keeps_the_target_fresh(self) -> None:
        fixture = _store_fixture(self)
        entry = _write(fixture.root, "main.cy", _ENTRY_SOURCE)
        inputs = CompilationInputs()
        _record_source(inputs, entry)
        fixture.store.write_stamp(_stamp(inputs=inputs))

        _ = entry.write_bytes(_ENTRY_SOURCE.replace("\n", "\r\n").encode("utf-8"))

        freshness = fixture.store.check(_identity(), key="key", key_factors={})
        self.assertEqual(freshness, Freshness(True, ""))

    def test_missing_or_modified_artifact_is_stale(self) -> None:
        fixture = _store_fixture(self)
        artifact = _write(fixture.root, "main", "binary")
        fixture.store.write_stamp(_stamp(artifacts=(_artifact_digest(artifact),)))

        _ = artifact.write_text("replaced", encoding="utf-8")
        modified = fixture.store.check(_identity(), key="key", key_factors={})
        _ = artifact.unlink()
        missing = fixture.store.check(_identity(), key="key", key_factors={})

        self.assertEqual(modified, Freshness(False, f"artifact changed: {artifact}"))
        self.assertEqual(missing, Freshness(False, f"artifact changed: {artifact}"))

    def test_new_module_shadowing_an_import_is_stale(self) -> None:
        fixture = _store_fixture(self)
        early = fixture.root / "early"
        late = fixture.root / "late"
        _ = late.mkdir()
        resolved = _write(fixture.root, "late/helper.cy", _HELPER_SOURCE)
        _ = early.mkdir()
        inputs = CompilationInputs()
        inputs.record_import("helper", [str(early), str(late)], str(resolved))
        fixture.store.write_stamp(_stamp(inputs=inputs))
        key_factors: dict[str, str] = {}
        self.assertTrue(
            fixture.store.check(
                _identity(), key="key", key_factors=key_factors
            ).is_fresh
        )

        _ = _write(fixture.root, "early/helper.cy", _HELPER_SOURCE)

        freshness = fixture.store.check(_identity(), key="key", key_factors=key_factors)
        self.assertEqual(
            freshness, Freshness(False, "import resolution changed: helper")
        )

    def test_unparsable_stamp_counts_as_absent(self) -> None:
        fixture = _store_fixture(self)
        stamp_path = (
            Path(fixture.store.root) / BUILD_KIND / f"{_identity().stamp_id()}.json"
        )
        _ = stamp_path.parent.mkdir(parents=True)
        for payload in (b"{truncated", b"\xff\xfe"):
            with self.subTest(payload=payload):
                _ = stamp_path.write_bytes(payload)
                freshness = fixture.store.check(_identity(), key="key", key_factors={})
                self.assertEqual(freshness, Freshness(False, "no build stamp"))

    def test_future_schema_is_never_fresh(self) -> None:
        fixture = _store_fixture(self)
        fixture.store.write_stamp(_stamp(schema=STAMP_SCHEMA + 1))

        freshness = fixture.store.check(_identity(), key="key", key_factors={})

        self.assertFalse(freshness.is_fresh)
        self.assertIn("schema", freshness.reason)


class BuildTargetTests(unittest.TestCase):
    def _target(
        self, fixture: _StoreFixture, explicit_inputs: tuple[str, ...] = ()
    ) -> BuildTarget:
        return BuildTarget(
            identity=_identity(entry=str(fixture.root / "main.cy")),
            key_factors={"opt_level": "0"},
            explicit_inputs=explicit_inputs,
            store=fixture.store,
        )

    def test_record_then_check_round_trip(self) -> None:
        fixture = _store_fixture(self)
        entry = _write(fixture.root, "main.cy", _ENTRY_SOURCE)
        artifact = _write(fixture.root, "main", "binary")
        target = self._target(fixture)
        _record_source(target.inputs, entry)

        self.assertFalse(target.check().is_fresh)
        self.assertTrue(target.record((str(artifact),)))
        self.assertEqual(target.check(), Freshness(True, ""))

    def test_record_refuses_incomplete_or_empty_input_reports(self) -> None:
        fixture = _store_fixture(self)
        artifact = _write(fixture.root, "main", "binary")
        empty = self._target(fixture)
        incomplete = self._target(fixture)
        incomplete.inputs.record_file(str(artifact), "x" * 64)
        incomplete.inputs.mark_incomplete("override")

        self.assertFalse(empty.record((str(artifact),)))
        self.assertFalse(incomplete.record((str(artifact),)))
        identity = _identity(entry=str(fixture.root / "main.cy"))
        self.assertIsNone(fixture.store.load_stamp(identity))

    def test_record_refuses_missing_artifacts_and_keeps_the_previous_stamp(
        self,
    ) -> None:
        fixture = _store_fixture(self)
        entry = _write(fixture.root, "main.cy", _ENTRY_SOURCE)
        artifact = _write(fixture.root, "main", "binary")
        target = self._target(fixture)
        _record_source(target.inputs, entry)
        self.assertTrue(target.record((str(artifact),)))

        self.assertFalse(
            target.record((str(artifact), str(fixture.root / "missing.o")))
        )
        self.assertTrue(target.check().is_fresh)

    def test_unreadable_explicit_input_makes_the_target_uncacheable(self) -> None:
        fixture = _store_fixture(self)
        artifact = _write(fixture.root, "main", "binary")
        target = self._target(fixture, explicit_inputs=(str(fixture.root / "dep.cy"),))

        self.assertFalse(target.record((str(artifact),)))

    def test_explicit_inputs_take_part_in_freshness(self) -> None:
        fixture = _store_fixture(self)
        dependency = _write(fixture.root, "dep.ll", "declare i64 @dep()")
        artifact = _write(fixture.root, "main", "binary")
        entry = _write(fixture.root, "main.cy", _ENTRY_SOURCE)
        target = self._target(fixture, explicit_inputs=(str(dependency),))
        _record_source(target.inputs, entry)
        self.assertTrue(target.record((str(artifact),)))

        _ = dependency.write_text("declare i64 @dep2()", encoding="utf-8")

        self.assertEqual(
            target.check(), Freshness(False, f"input changed: {dependency}")
        )

    def test_run_image_is_reused_only_while_fresh(self) -> None:
        fixture = _store_fixture(self)
        entry = _write(fixture.root, "main.cy", "def main() -> int64:\n    return 42\n")
        image = "define i64 @main() {\nret i64 42\n}"
        run_identity = TargetIdentity(
            kind=RUN_KIND,
            entry_path=str(entry),
            output_path="",
            working_directory=str(fixture.root),
        )
        target = BuildTarget(identity=run_identity, key_factors={}, store=fixture.store)
        _record_source(target.inputs, entry)
        self.assertTrue(target.record((target.save_run_image(image),)))

        self.assertEqual(target.cached_run_image(), image)

        _ = entry.write_text("def main() -> int64:\n    return 43\n", encoding="utf-8")

        self.assertIsNone(target.cached_run_image())

    def test_empty_input_report_never_produces_a_reusable_stamp(self) -> None:
        fixture = _store_fixture(self)
        artifact = _write(fixture.root, "main", "binary")
        target = self._target(fixture)

        self.assertFalse(target.record((str(artifact),)))
        self.assertFalse(target.check().is_fresh)


class DependencyTargetTests(unittest.TestCase):
    def _target(
        self, fixture: _StoreFixture, entry: Path, opt_level: str = "0"
    ) -> DependencyTarget:
        return DependencyTarget(
            source_path=str(entry),
            key_factors={"opt_level": opt_level},
            store=fixture.store,
        )

    def _emit(self, target: DependencyTarget, entry: Path) -> None:
        # Stand in for the compile and emission of a build: the compile reports the
        # source it read, then the object and its sidecar are written.
        _record_source(target.inputs, entry)
        object_path, sidecar_path = target.artifact_paths
        _ = Path(object_path).parent.mkdir(parents=True, exist_ok=True)
        _ = Path(object_path).write_bytes(b"object")
        _ = Path(sidecar_path).write_text("interface", encoding="utf-8")
        self.assertTrue(target.record())

    def test_record_then_reuse_round_trip(self) -> None:
        fixture = _store_fixture(self)
        entry = _write(fixture.root, "dep.cy", _ENTRY_SOURCE)
        target = self._target(fixture, entry)
        self._emit(target, entry)

        reused = self._target(fixture, entry).reuse()

        assert reused is not None
        object_path, _ = target.artifact_paths
        self.assertEqual(reused.object_path, object_path)
        self.assertEqual(reused.interface_abi_ir, "interface")
        self.assertEqual(list(reused.inputs.files), [str(entry)])
        self.assertTrue(
            object_path.startswith(str(Path(fixture.store.root, "dependency")))
        )

    def test_nothing_is_reused_before_a_build_recorded_it(self) -> None:
        fixture = _store_fixture(self)
        entry = _write(fixture.root, "dep.cy", _ENTRY_SOURCE)
        target = self._target(fixture, entry)

        self.assertIsNone(target.reuse())
        # A target whose compile never reported what it read cannot be recorded.
        self.assertFalse(target.record())
        self.assertIsNone(self._target(fixture, entry).reuse())

    def test_edited_source_or_missing_artifact_ends_reuse(self) -> None:
        for change in ("source", "object", "interface"):
            with self.subTest(change):
                fixture = _store_fixture(self)
                entry = _write(fixture.root, "dep.cy", _ENTRY_SOURCE)
                target = self._target(fixture, entry)
                self._emit(target, entry)
                object_path, sidecar_path = target.artifact_paths
                if change == "source":
                    _ = entry.write_text(_TRIPLER_SOURCE, encoding="utf-8")
                else:
                    removed = object_path if change == "object" else sidecar_path
                    _ = Path(removed).unlink()

                self.assertIsNone(self._target(fixture, entry).reuse())

    def test_changed_options_end_reuse(self) -> None:
        fixture = _store_fixture(self)
        entry = _write(fixture.root, "dep.cy", _ENTRY_SOURCE)
        self._emit(self._target(fixture, entry), entry)

        self.assertIsNone(self._target(fixture, entry, opt_level="2").reuse())

    def test_prune_drops_the_stamp_and_artifacts_of_a_removed_source(self) -> None:
        fixture = _store_fixture(self)
        entry = _write(fixture.root, "dep.cy", _ENTRY_SOURCE)
        target = self._target(fixture, entry)
        self._emit(target, entry)
        _ = entry.unlink()

        report = fixture.store.prune()

        self.assertEqual(report.removed_stamps, 1)
        object_path, sidecar_path = target.artifact_paths
        self.assertFalse(Path(object_path).exists())
        self.assertFalse(Path(sidecar_path).exists())
        self.assertIsNone(self._target(fixture, entry).reuse())


class CacheMaintenanceTests(unittest.TestCase):
    def _record_target(
        self, fixture: _StoreFixture, identity: TargetIdentity, artifact: Path
    ) -> None:
        entry = _write(fixture.root, "main.cy", _ENTRY_SOURCE)
        inputs = CompilationInputs()
        _record_source(inputs, entry)
        fixture.store.write_stamp(
            BuildStamp(
                schema=STAMP_SCHEMA,
                identity=identity,
                key="key",
                key_factors={},
                inputs=inputs,
                artifacts=(_artifact_digest(artifact),),
            )
        )

    def test_status_measures_only_known_directories(self) -> None:
        fixture = _store_fixture(self)
        _ = _write(fixture.root, "targets/build/stamp.json", "{}")
        _ = _write(fixture.root, "unrelated/keep.txt", "x")

        status = fixture.store.status()

        self.assertEqual(status.root, str(fixture.root))
        self.assertEqual([entry.name for entry in status.directories], ["targets"])
        self.assertEqual(status.directories[0].file_count, 1)

    def test_prune_drops_stamps_of_removed_targets_and_unused_cache_entries(
        self,
    ) -> None:
        fixture = _store_fixture(self)
        live_artifact = _write(fixture.root, "live", "binary")
        removed_artifact = _write(fixture.root, "removed", "binary")
        live = TargetIdentity(
            BUILD_KIND, str(fixture.root / "main.cy"), str(live_artifact), "/p"
        )
        removed = TargetIdentity(
            BUILD_KIND, str(fixture.root / "main.cy"), str(removed_artifact), "/p"
        )
        self._record_target(fixture, live, live_artifact)
        self._record_target(fixture, removed, removed_artifact)
        _ = removed_artifact.unlink()
        unused: list[Path] = []
        kept: list[Path] = []
        for cache, relative, stale in (
            ("dependency-objects", "old/dep.o", True),
            ("cylib-templates", "old/mod.cy", True),
            ("cylib-objects", "old/a.o", True),
            ("cyd", "lib-old/lib.cyd", True),
            ("cylib-templates", "new/mod.cy", False),
            ("cylib-objects", "new/a.o", False),
            # This cache bounds itself and keeps entries that are still current.
            ("hir-artifacts", "prelude-entry.pkl", False),
        ):
            path = _write(fixture.root, f"{cache}/{relative}", "x")
            if stale:
                _age(path.parent)
                unused.append(path.parent)
            else:
                kept.append(path)
        # A build that was killed while emitting a dependency object leaves it half written.
        stale_partial = _write(
            fixture.root, "targets/dependency/dep.o.42.partial", "half"
        )
        fresh_partial = _write(
            fixture.root, "targets/dependency/dep.o.43.partial", "half"
        )
        _age(stale_partial)

        report = fixture.store.prune(days=30)

        self.assertEqual(report.removed_stamps, 1)
        # The entries are named by content and belong to no stamp: one that was not used
        # for the prune age is dropped, and every other cache of that kind the same way.
        self.assertEqual(report.removed_directories, len(unused))
        self.assertEqual(report.removed_dependency_directories, len(unused))
        self.assertGreaterEqual(report.freed_bytes, len(unused) + len("half"))
        self.assertIsNotNone(fixture.store.load_stamp(live))
        self.assertIsNone(fixture.store.load_stamp(removed))
        for entry in unused:
            self.assertFalse(entry.exists(), entry)
        for path in kept:
            self.assertTrue(path.exists(), path)
        self.assertFalse(stale_partial.exists())
        self.assertTrue(fresh_partial.exists())

    def test_prune_removes_cached_artifacts_that_no_stamp_refers_to(self) -> None:
        fixture = _store_fixture(self)
        entry = _write(fixture.root, "main.cy", _ENTRY_SOURCE)
        live = TargetIdentity(RUN_KIND, str(entry), "/proj/main", "/p")
        kept_image = _write(fixture.root, f"targets/run/{live.stamp_id()}.ll", "image")
        orphan_image = _write(fixture.root, "targets/run/orphan.ll", "image")
        orphan_object = _write(fixture.root, "targets/dependency/orphan.o", "object")
        orphan_sidecar = _write(
            fixture.root, "targets/dependency/orphan.interface.ll", "ir"
        )
        fresh_image = _write(fixture.root, "targets/run/fresh.ll", "image")
        fixture.store.write_stamp(
            _stamp(live, artifacts=(_artifact_digest(kept_image),))
        )
        for path in (orphan_image, orphan_object, orphan_sidecar):
            _age(path)

        # A run image is stored before its stamp and a dependency object before its
        # own. A build killed in between leaves the artifact without a stamp, and no
        # freshness check reads it again.
        report = fixture.store.prune(days=30)

        self.assertEqual(report.removed_stamps, 0)
        self.assertGreater(report.freed_bytes, 0)
        self.assertTrue(kept_image.exists())
        self.assertTrue(fresh_image.exists())
        for path in (orphan_image, orphan_object, orphan_sidecar):
            self.assertFalse(path.exists())

    def test_prune_removes_unparsable_stamps(self) -> None:
        fixture = _store_fixture(self)
        store_root = Path(fixture.store.root)
        stamp_path = _write(
            store_root, f"{BUILD_KIND}/{_identity().stamp_id()}.json", "{"
        )
        _ = stamp_path.write_text("{broken", encoding="utf-8")

        report = fixture.store.prune()

        self.assertEqual(report.removed_stamps, 1)
        self.assertFalse(stamp_path.exists())

    def test_trim_runs_at_most_once_a_day(self) -> None:
        fixture = _store_fixture(self)
        live_artifact = _write(fixture.root, "live", "binary")
        gone_artifact = _write(fixture.root, "gone", "binary")
        entry = str(fixture.root / "main.cy")
        live = TargetIdentity(BUILD_KIND, entry, str(live_artifact), "/p")
        gone = TargetIdentity(BUILD_KIND, entry, str(gone_artifact), "/p")
        self._record_target(fixture, live, live_artifact)
        self._record_target(fixture, gone, gone_artifact)
        _ = gone_artifact.unlink()

        first = fixture.store.trim_if_due()
        second = fixture.store.trim_if_due()

        self.assertIsNotNone(first)
        assert first is not None
        self.assertEqual(first.removed_stamps, 1)
        self.assertIsNone(second)
        self.assertIsNotNone(fixture.store.load_stamp(live))

    def test_clear_removes_known_directories_only(self) -> None:
        fixture = _store_fixture(self)
        keep = _write(fixture.root, "unrelated/keep.txt", "x")
        _ = _write(fixture.root, "targets/build/stamp.json", "{}")
        _ = _write(fixture.root, "cylib-templates/.keep", "")

        removed = fixture.store.clear()

        self.assertEqual(removed, ("cylib-templates", "targets"))
        self.assertTrue(keep.exists())
        self.assertEqual(fixture.store.clear(), ())


class NativeToolchainFingerprintTests(unittest.TestCase):
    def test_covers_every_component(self) -> None:
        fingerprint = native_toolchain_fingerprint()

        self.assertEqual(
            sorted(fingerprint),
            ["native_library", "support_archive", "system_libraries"],
        )
        for digest in fingerprint.values():
            self.assertEqual(len(digest), 64)
            _ = int(digest, 16)


if __name__ == "__main__":
    unittest.main()
