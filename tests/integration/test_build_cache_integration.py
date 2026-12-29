"""Integration tests for target-level incremental builds across real ``cy build``/``cy run`` processes.

Every test drives the published CLI in a subprocess with its own ``CY_CACHE_DIR`` and
asserts on the two user-visible signals: the ``Up to date:`` line on stderr and the
bytes of the artifact.
"""

from __future__ import annotations

import dataclasses
import os
import subprocess
import tempfile
import unittest
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import ClassVar, override

from cyc.cache import BuildTarget, DependencyTarget, TargetStore
from cyc.cache.target_stamp import (
    BUILD_KIND,
    STAMP_SCHEMA,
    ArtifactDigest,
    TargetIdentity,
    decode_stamp,
    encode_stamp,
)
from cyc.compilation_inputs import file_sha256

ROOT = Path(__file__).resolve().parents[2]
CY = str(ROOT / "cy")

HELLO_SOURCE = 'def main() -> int64:\n    print("Hello, Cy!")\n    return 0\n'
IMPORTING_SOURCE = "import helper\n\n\ndef main() -> int64:\n    print(helper.double(21))\n    return 0\n"
DOUBLER_SOURCE = "def double(x: int64) -> int64:\n    return x * 2\n"
TRIPLER_SOURCE = "def double(x: int64) -> int64:\n    return x * 3\n"
DEPENDENCY_SOURCE = "def init_bonus() -> int64:\n    print(99)\n    return 99\n\nbonus: int64 = init_bonus()\n"
BROKEN_SOURCE = "def main() -> int64:\n    return unknown_name\n"
UP_TO_DATE = "Up to date:"
COMPILING = "Compiling "
MATCHES = "Inputs, options, toolchain, and artifacts are what the build stamp recorded."
VERIFIED = "Verified:"
MISMATCH = "Cache mismatch:"
PARALLEL_BUILD_COUNT = 4


def _cli_environment(cache_dir: Path, **extra: str) -> dict[str, str]:
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["CY_CACHE_DIR"] = str(cache_dir)
    env.update(extra)
    return env


def _artifact_output(artifact: Path) -> str:
    run = subprocess.run([str(artifact)], text=True, capture_output=True, check=False)
    assert run.returncode == 0, run.stderr
    return run.stdout


class _CachedCliProject(unittest.TestCase):
    """Shared fixture: one warm cache for the class and a fresh project directory per test."""

    _class_tmp: ClassVar[tempfile.TemporaryDirectory[str]]
    cache_dir: ClassVar[Path]

    @classmethod
    @override
    def setUpClass(cls) -> None:
        # One cache for the whole class: the first build materializes the `std` prelude,
        # which every later test then reuses.
        cls._class_tmp = tempfile.TemporaryDirectory(prefix="cy-build-cache-")
        cls.cache_dir = Path(cls._class_tmp.name) / "cache"
        # Keep the daily automatic trim from running in the middle of the tests.
        _ = Path(cls.cache_dir, "targets").mkdir(parents=True)
        _ = Path(cls.cache_dir, "targets", ".last-trim").touch()

    @classmethod
    @override
    def tearDownClass(cls) -> None:
        cls._class_tmp.cleanup()

    def _new_project(self) -> Path:
        project = Path(self._class_tmp.name, self.id().rsplit(".", 1)[-1])
        _ = project.mkdir()
        return project

    def _cy(
        self,
        *args: str,
        cwd: Path,
        cache_dir: Path | None = None,
        env: Mapping[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [CY, *args],
            cwd=str(cwd),
            env=dict(env)
            if env is not None
            else _cli_environment(cache_dir or self.cache_dir),
            text=True,
            capture_output=True,
            check=False,
        )

    def _build(
        self, project: Path, *args: str, cwd: Path | None = None
    ) -> subprocess.CompletedProcess[str]:
        result = self._cy("build", *args, cwd=cwd or project)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Built:", result.stdout)
        return result

    def _write(self, project: Path, relative: str, source: str) -> Path:
        path = project / relative
        _ = path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
        return path

    def _stamp_for(self, output: Path) -> Path:
        for stamp_path in sorted(
            Path(self.cache_dir, "targets", "build").glob("*.json")
        ):
            if decode_stamp(stamp_path.read_bytes()).identity.output_path == str(
                output
            ):
                return stamp_path
        self.fail(f"no build stamp recorded for {output}")

    def _dependency_object_for(self, dependency: Path) -> Path | None:
        """Return the object the cache holds for ``dependency``, if any."""

        for stamp_path in sorted(
            Path(self.cache_dir, "targets", "dependency").glob("*.json")
        ):
            stamp = decode_stamp(stamp_path.read_bytes())
            if stamp.identity.entry_path == str(dependency):
                return stamp_path.with_name(stamp_path.stem + ".o")
        return None

    def _assert_rebuilt(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertNotIn(UP_TO_DATE, result.stderr)

    def _hello_project(self) -> tuple[Path, Path, Path]:
        project = self._new_project()
        source = self._write(project, "main.cy", HELLO_SOURCE)
        return project, source, project / "hello"


class BuildCacheIntegrationTests(_CachedCliProject):
    def test_unchanged_target_is_up_to_date_and_keeps_its_bytes(self) -> None:
        project, source, artifact = self._hello_project()

        _ = self._build(project, str(source), "-o", str(artifact))
        digest = artifact.read_bytes()
        second = self._build(project, str(source), "-o", str(artifact))

        self.assertIn(UP_TO_DATE, second.stderr)
        self.assertEqual(artifact.read_bytes(), digest)
        self.assertEqual(_artifact_output(artifact), "Hello, Cy!\n")

    def test_default_output_path_is_tracked_too(self) -> None:
        project = self._new_project()
        source = self._write(project, "main.cy", HELLO_SOURCE)
        artifact = project / "main"

        _ = self._build(project, str(source))
        second = self._build(project, str(source))

        self.assertIn(f"{UP_TO_DATE} {artifact}", second.stderr)

    def test_editing_the_entry_rebuilds(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))

        _ = source.write_text(
            HELLO_SOURCE.replace("Hello", "Goodbye"), encoding="utf-8"
        )
        second = self._build(project, str(source), "-o", str(artifact))

        self._assert_rebuilt(second)
        self.assertEqual(_artifact_output(artifact), "Goodbye, Cy!\n")

    def test_editing_an_imported_module_rebuilds(self) -> None:
        project = self._new_project()
        source = self._write(project, "main.cy", IMPORTING_SOURCE)
        helper = self._write(project, "helper.cy", DOUBLER_SOURCE)
        artifact = project / "app"
        _ = self._build(project, str(source), "-o", str(artifact))
        self.assertEqual(_artifact_output(artifact), "42\n")

        _ = helper.write_text(DOUBLER_SOURCE.replace("* 2", "* 4"), encoding="utf-8")
        second = self._build(project, str(source), "-o", str(artifact))

        self._assert_rebuilt(second)
        self.assertEqual(_artifact_output(artifact), "84\n")

    def test_new_module_shadowing_an_import_rebuilds(self) -> None:
        project = self._new_project()
        source = self._write(project, "src/main.cy", IMPORTING_SOURCE)
        _ = self._write(project, "helper.cy", DOUBLER_SOURCE)
        artifact = project / "app"
        _ = self._build(project, str(source), "-o", str(artifact))
        self.assertEqual(_artifact_output(artifact), "42\n")

        # ``src/`` precedes the working directory on the search path, so this new file
        # now satisfies the import instead of ``./helper.cy``.
        _ = self._write(project, "src/helper.cy", TRIPLER_SOURCE)
        second = self._build(project, str(source), "-o", str(artifact))

        self._assert_rebuilt(second)
        self.assertEqual(_artifact_output(artifact), "63\n")

    def test_changed_options_rebuild(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))
        variants: Sequence[tuple[str, ...]] = (
            ("-O2",),
            ("-g",),
            ("--typeflow-return-gate", "audit"),
        )
        for variant in variants:
            with self.subTest(variant=variant):
                rebuilt = self._build(
                    project, *variant, str(source), "-o", str(artifact)
                )
                self._assert_rebuilt(rebuilt)
                cached = self._build(
                    project, *variant, str(source), "-o", str(artifact)
                )
                self.assertIn(UP_TO_DATE, cached.stderr)

    def test_working_directory_takes_part_in_the_target_identity(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))
        elsewhere = project / "elsewhere"
        _ = elsewhere.mkdir()

        second = self._build(project, str(source), "-o", str(artifact), cwd=elsewhere)

        self._assert_rebuilt(second)

    def test_force_build_rebuilds_an_up_to_date_target(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))
        digest = artifact.read_bytes()

        forced = self._build(project, str(source), "-o", str(artifact), "--force-build")

        self._assert_rebuilt(forced)
        self.assertEqual(artifact.read_bytes(), digest)

    def test_forced_build_records_what_it_built(self) -> None:
        project, source, artifact = self._hello_project()

        _ = self._build(project, str(source), "-o", str(artifact), "--force-build")

        self.assertIn(
            UP_TO_DATE, self._build(project, str(source), "-o", str(artifact)).stderr
        )
        self.assertEqual(_artifact_output(artifact), "Hello, Cy!\n")

    def test_forced_build_records_the_options_it_was_given(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))

        _ = self._build(
            project, "-O2", str(source), "-o", str(artifact), "--force-build"
        )
        stamp = decode_stamp(self._stamp_for(artifact).read_bytes())

        self.assertEqual(stamp.key_factors["opt_level"], "2")
        self.assertIn(
            UP_TO_DATE,
            self._build(project, "-O2", str(source), "-o", str(artifact)).stderr,
        )
        self._assert_rebuilt(self._build(project, str(source), "-o", str(artifact)))

    def test_failed_forced_build_leaves_the_previous_stamp(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))
        stamp = self._stamp_for(artifact).read_bytes()

        _ = source.write_text(BROKEN_SOURCE, encoding="utf-8")
        failed = self._cy(
            "build", str(source), "-o", str(artifact), "--force-build", cwd=project
        )
        self.assertEqual(failed.returncode, 1)

        _ = source.write_text(HELLO_SOURCE, encoding="utf-8")
        self.assertEqual(self._stamp_for(artifact).read_bytes(), stamp)
        self.assertIn(
            UP_TO_DATE, self._build(project, str(source), "-o", str(artifact)).stderr
        )

    def test_forced_build_records_the_dependency_sources(self) -> None:
        project = self._new_project()
        source = self._write(project, "main.cy", HELLO_SOURCE)
        dependency = self._write(project, "dep.cy", DEPENDENCY_SOURCE)
        artifact = project / "with-dep"
        command = (
            "--dependency-source",
            str(dependency),
            str(source),
            "-o",
            str(artifact),
        )

        _ = self._build(project, *command, "--force-build")
        self.assertIn(UP_TO_DATE, self._build(project, *command).stderr)

        _ = dependency.write_text(
            DEPENDENCY_SOURCE.replace("99", "77"), encoding="utf-8"
        )
        rebuilt = self._build(project, *command)

        self._assert_rebuilt(rebuilt)
        self.assertEqual(_artifact_output(artifact), "77\nHello, Cy!\n")

    def test_deleted_or_modified_artifact_rebuilds(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))

        _ = artifact.write_bytes(b"not a program")
        modified = self._build(project, str(source), "-o", str(artifact))
        self._assert_rebuilt(modified)
        _ = artifact.unlink()
        deleted = self._build(project, str(source), "-o", str(artifact))
        self._assert_rebuilt(deleted)
        self.assertEqual(_artifact_output(artifact), "Hello, Cy!\n")

    def test_debug_build_verifies_every_sidecar(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, "-g", str(source), "-o", str(artifact))
        cached = self._build(project, "-g", str(source), "-o", str(artifact))
        self.assertIn(UP_TO_DATE, cached.stderr)
        sidecars = (
            project / ".cy-debug" / "hello.o",
            Path(f"{artifact}.cy-debug.json"),
        )
        for sidecar in sidecars:
            with self.subTest(sidecar=sidecar):
                _ = sidecar.unlink()
                rebuilt = self._build(project, "-g", str(source), "-o", str(artifact))
                self._assert_rebuilt(rebuilt)
                self.assertTrue(sidecar.exists())
        _ = sidecars[1].write_text("{}", encoding="utf-8")
        self._assert_rebuilt(
            self._build(project, "-g", str(source), "-o", str(artifact))
        )

    def test_dependency_source_change_rebuilds(self) -> None:
        project = self._new_project()
        source = self._write(project, "main.cy", HELLO_SOURCE)
        dependency = self._write(project, "dep.cy", DEPENDENCY_SOURCE)
        artifact = project / "with-dep"
        command = (
            "--dependency-source",
            str(dependency),
            str(source),
            "-o",
            str(artifact),
        )
        _ = self._build(project, *command)
        self.assertEqual(_artifact_output(artifact), "99\nHello, Cy!\n")
        self.assertIn(UP_TO_DATE, self._build(project, *command).stderr)

        _ = dependency.write_text(
            DEPENDENCY_SOURCE.replace("99", "77"), encoding="utf-8"
        )
        rebuilt = self._build(project, *command)

        self._assert_rebuilt(rebuilt)
        self.assertEqual(_artifact_output(artifact), "77\nHello, Cy!\n")

    def test_unchanged_dependency_source_keeps_its_object(self) -> None:
        project = self._new_project()
        source = self._write(project, "main.cy", HELLO_SOURCE)
        dependency = self._write(project, "dep.cy", DEPENDENCY_SOURCE)
        artifact = project / "with-dep"
        command = (
            "--dependency-source",
            str(dependency),
            str(source),
            "-o",
            str(artifact),
        )
        _ = self._build(project, *command)
        object_path = self._dependency_object_for(dependency)
        self.assertIsNotNone(object_path)
        assert object_path is not None
        emitted = object_path.stat()

        _ = source.write_text(HELLO_SOURCE.replace("Hello", "Hi"), encoding="utf-8")
        rebuilt = self._build(project, *command)

        self._assert_rebuilt(rebuilt)
        self.assertEqual(_artifact_output(artifact), "99\nHi, Cy!\n")
        # The program was linked again, with the object the first build emitted.
        kept = object_path.stat()
        self.assertEqual(
            (kept.st_ino, kept.st_mtime_ns), (emitted.st_ino, emitted.st_mtime_ns)
        )

    def test_dependency_object_is_emitted_again_when_the_cache_is_off(self) -> None:
        project = self._new_project()
        source = self._write(project, "main.cy", HELLO_SOURCE)
        dependency = self._write(project, "dep.cy", DEPENDENCY_SOURCE)
        artifact = project / "with-dep"
        command = (
            "--dependency-source",
            str(dependency),
            str(source),
            "-o",
            str(artifact),
        )
        env = _cli_environment(self.cache_dir, CY_BUILD_CACHE="0")
        for _ in range(2):
            result = self._cy("build", *command, cwd=project, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(UP_TO_DATE, result.stderr)
        self.assertEqual(_artifact_output(artifact), "99\nHello, Cy!\n")
        self.assertIsNone(self._dependency_object_for(dependency))

    def test_emit_kinds_are_tracked_as_separate_targets(self) -> None:
        project, source, artifact = self._hello_project()
        obj = project / "hello.o"
        _ = self._build(project, str(source), "-o", str(artifact))
        _ = self._build(project, "--emit", "object", str(source), "-o", str(obj))

        self.assertIn(
            UP_TO_DATE, self._build(project, str(source), "-o", str(artifact)).stderr
        )
        self.assertIn(
            UP_TO_DATE,
            self._build(
                project, "--emit", "object", str(source), "-o", str(obj)
            ).stderr,
        )

    def test_failed_build_leaves_the_previous_artifact_usable(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))
        digest = artifact.read_bytes()

        _ = source.write_text(BROKEN_SOURCE, encoding="utf-8")
        failed = self._cy("build", str(source), "-o", str(artifact), cwd=project)
        self.assertEqual(failed.returncode, 1)
        self.assertEqual(artifact.read_bytes(), digest)

        _ = source.write_text(HELLO_SOURCE, encoding="utf-8")
        restored = self._build(project, str(source), "-o", str(artifact))

        self.assertIn(UP_TO_DATE, restored.stderr)

    def test_corrupt_or_outdated_stamps_fall_back_to_rebuilding(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))
        stamp_path = self._stamp_for(artifact)
        stamp = decode_stamp(stamp_path.read_bytes())
        original = encode_stamp(stamp)
        payloads: Sequence[bytes] = [
            original[: len(original) // 2],
            b"\x00\x01not json",
            encode_stamp(dataclasses.replace(stamp, schema=STAMP_SCHEMA + 1)),
            encode_stamp(dataclasses.replace(stamp, key="0" * 64)),
        ]
        for payload in payloads:
            with self.subTest(payload=payload[:24]):
                _ = stamp_path.write_bytes(payload)
                result = self._build(project, str(source), "-o", str(artifact))
                self._assert_rebuilt(result)
                cached = self._build(project, str(source), "-o", str(artifact))
                self.assertIn(UP_TO_DATE, cached.stderr)

    def test_concurrent_builds_of_one_target_all_succeed(self) -> None:
        project, source, artifact = self._hello_project()
        command = [CY, "build", str(source), "-o", str(artifact)]
        processes = [
            subprocess.Popen(
                command,
                cwd=str(project),
                env=_cli_environment(self.cache_dir),
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            for _ in range(PARALLEL_BUILD_COUNT)
        ]
        outputs = [process.communicate() for process in processes]

        self.assertEqual(
            [process.returncode for process in processes], [0] * len(processes)
        )
        for stdout, _stderr in outputs:
            self.assertIn("Built:", stdout)
        self.assertEqual(_artifact_output(artifact), "Hello, Cy!\n")
        self.assertIn(
            UP_TO_DATE, self._build(project, str(source), "-o", str(artifact)).stderr
        )

    def test_build_cache_can_be_turned_off_for_a_session(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))

        disabled = self._cy(
            "build",
            str(source),
            "-o",
            str(artifact),
            cwd=project,
            env=_cli_environment(self.cache_dir, CY_BUILD_CACHE="0"),
        )

        self._assert_rebuilt(disabled)

    def test_progress_stream_reports_the_up_to_date_stage(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))

        cached = self._cy(
            "build",
            str(source),
            "-o",
            str(artifact),
            cwd=project,
            env=_cli_environment(self.cache_dir, CY_PROGRESS="1"),
        )

        self.assertEqual(cached.returncode, 0, cached.stderr)
        self.assertIn('"stage": "build.up_to_date"', cached.stderr)


class RunCacheIntegrationTests(_CachedCliProject):
    def test_run_reuses_the_linked_image_of_an_unchanged_target(self) -> None:
        project = self._new_project()
        source = self._write(project, "main.cy", HELLO_SOURCE)

        first = self._cy("run", str(source), cwd=project)
        second = self._cy("run", str(source), cwd=project)

        for result in (first, second):
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "Hello, Cy!\n")
            self.assertIn("exit code: 0", result.stderr)
        self.assertIn(COMPILING, first.stderr)
        self.assertNotIn(UP_TO_DATE, first.stderr)
        self.assertIn(UP_TO_DATE, second.stderr)
        self.assertNotIn(COMPILING, second.stderr)

    def test_run_recompiles_after_the_source_changes(self) -> None:
        project = self._new_project()
        source = self._write(project, "main.cy", HELLO_SOURCE)
        _ = self._cy("run", str(source), cwd=project)

        _ = source.write_text(
            HELLO_SOURCE.replace("Hello", "Goodbye"), encoding="utf-8"
        )
        second = self._cy("run", str(source), cwd=project)

        self.assertEqual(second.stdout, "Goodbye, Cy!\n")
        self.assertIn(COMPILING, second.stderr)

    def test_forced_run_records_its_image(self) -> None:
        project = self._new_project()
        source = self._write(project, "main.cy", HELLO_SOURCE)

        first = self._cy("run", str(source), "--force-build", cwd=project)
        second = self._cy("run", str(source), cwd=project)

        for result in (first, second):
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "Hello, Cy!\n")
        self.assertIn(COMPILING, first.stderr)
        self.assertNotIn(UP_TO_DATE, first.stderr)
        self.assertIn(UP_TO_DATE, second.stderr)
        self.assertNotIn(COMPILING, second.stderr)

    def test_run_reports_program_failures_unchanged(self) -> None:
        project = self._new_project()
        source = self._write(project, "main.cy", BROKEN_SOURCE)

        first = self._cy("run", str(source), cwd=project)
        second = self._cy("run", str(source), cwd=project)

        for result in (first, second):
            self.assertEqual(result.returncode, 1)
            self.assertIn("error:", result.stderr)


class CacheExplainAndVerifyIntegrationTests(_CachedCliProject):
    """``--explain`` and ``--verify-cache`` through the published command line."""

    def test_build_explains_what_matched_and_what_changed(self) -> None:
        project, source, artifact = self._hello_project()
        first = self._build(project, "--explain", str(source), "-o", str(artifact))
        self.assertIn(f"Rebuilding {artifact}: no build stamp", first.stderr)

        kept = self._build(project, "--explain", str(source), "-o", str(artifact))

        self.assertIn(f"{UP_TO_DATE} {artifact}", kept.stderr)
        self.assertIn(MATCHES, kept.stderr)
        self.assertEqual(kept.stdout, f"Built: {artifact}\n")

        _ = source.write_text(
            HELLO_SOURCE.replace("Hello", "Goodbye"), encoding="utf-8"
        )
        rebuilt = self._build(project, "--explain", str(source), "-o", str(artifact))

        self.assertIn(f"Rebuilding {artifact}: input changed:", rebuilt.stderr)
        self.assertEqual(_artifact_output(artifact), "Goodbye, Cy!\n")

    def test_build_explains_changed_options(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))

        rebuilt = self._build(
            project, "--explain", "-O2", str(source), "-o", str(artifact)
        )

        self.assertIn(
            f"Rebuilding {artifact}: build options changed: opt_level", rebuilt.stderr
        )

    def test_build_explains_a_cache_that_is_off(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))

        explained = self._cy(
            "build",
            "--explain",
            str(source),
            "-o",
            str(artifact),
            cwd=project,
            env=_cli_environment(self.cache_dir, CY_BUILD_CACHE="0"),
        )

        self.assertEqual(explained.returncode, 0, explained.stderr)
        self.assertIn(
            f"Rebuilding {artifact}: the build cache is off (CY_BUILD_CACHE=0)",
            explained.stderr,
        )

    def test_build_explains_a_forced_rebuild_and_records_it(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))

        forced = self._build(
            project, "--explain", "--force-build", str(source), "-o", str(artifact)
        )
        kept = self._build(project, "--explain", str(source), "-o", str(artifact))

        self.assertIn(f"Rebuilding {artifact}: a rebuild was forced", forced.stderr)
        self.assertNotIn(UP_TO_DATE, forced.stderr)
        self.assertIn(f"{UP_TO_DATE} {artifact}", kept.stderr)

    def test_build_verification_rebuilds_in_place_and_keeps_the_stamp(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))
        stamp = self._stamp_for(artifact).read_bytes()
        built_at = artifact.stat().st_mtime_ns

        verified = self._build(
            project, "--verify-cache", str(source), "-o", str(artifact)
        )

        self.assertIn(VERIFIED, verified.stderr)
        self._assert_rebuilt(verified)
        self.assertGreater(artifact.stat().st_mtime_ns, built_at)
        self.assertEqual(_artifact_output(artifact), "Hello, Cy!\n")
        self.assertEqual(self._stamp_for(artifact).read_bytes(), stamp)
        self.assertIn(
            UP_TO_DATE, self._build(project, str(source), "-o", str(artifact)).stderr
        )

    def test_build_verification_reports_an_artifact_no_rebuild_produces(self) -> None:
        project, source, artifact = self._hello_project()
        _ = self._build(project, str(source), "-o", str(artifact))
        # Replace the artifact and have the stamp record the replacement, so that the
        # target counts as up to date although no build makes this file.
        _ = artifact.write_bytes(artifact.read_bytes() + b"tampered")
        stamp_path = self._stamp_for(artifact)
        stamp = decode_stamp(stamp_path.read_bytes())
        _ = stamp_path.write_bytes(
            encode_stamp(
                dataclasses.replace(
                    stamp,
                    artifacts=tuple(
                        ArtifactDigest(
                            path=item.path, sha256=file_sha256(item.path) or ""
                        )
                        for item in stamp.artifacts
                    ),
                )
            )
        )
        self.assertIn(
            UP_TO_DATE, self._build(project, str(source), "-o", str(artifact)).stderr
        )

        verified = self._cy(
            "build", "--verify-cache", str(source), "-o", str(artifact), cwd=project
        )

        self.assertEqual(verified.returncode, 1)
        self.assertIn(f"{MISMATCH} {artifact} differs", verified.stderr)
        self.assertNotIn("Built:", verified.stdout)
        # The stamp was left as it was, so it no longer describes the rebuilt artifact.
        self._assert_rebuilt(self._build(project, str(source), "-o", str(artifact)))

    def test_build_verification_refuses_what_it_cannot_compare(self) -> None:
        project, source, _artifact = self._hello_project()
        for arguments, message in (
            (("--force-build",), "leave out --force-build"),
            (("--emit", "static-archive"), "static archive"),
        ):
            with self.subTest(arguments=arguments):
                refused = self._cy(
                    "build", "--verify-cache", *arguments, str(source), cwd=project
                )

                self.assertEqual(refused.returncode, 1)
                self.assertIn(message, refused.stderr)
        self.assertEqual([path.name for path in project.iterdir()], ["main.cy"])

    def test_run_explains_what_matched_and_verifies_the_image(self) -> None:
        project = self._new_project()
        source = self._write(project, "main.cy", HELLO_SOURCE)
        first = self._cy("run", "--explain", str(source), cwd=project)
        self.assertIn(f"Rebuilding {source}: no build stamp", first.stderr)

        kept = self._cy("run", "--explain", str(source), cwd=project)
        verified = self._cy("run", "--verify-cache", str(source), cwd=project)

        self.assertIn(f"{UP_TO_DATE} {source}", kept.stderr)
        self.assertIn(MATCHES, kept.stderr)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        self.assertIn(COMPILING, verified.stderr)
        self.assertIn(VERIFIED, verified.stderr)
        self.assertEqual(verified.stdout, "Hello, Cy!\n")
        self.assertIn(UP_TO_DATE, self._cy("run", str(source), cwd=project).stderr)


class CacheCommandIntegrationTests(unittest.TestCase):
    def _new_cache_dir(self) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="cy-cache-command-")
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name) / "cache"

    def _cache(self, cache_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [CY, "cache", *args],
            env=_cli_environment(cache_dir),
            text=True,
            capture_output=True,
            check=False,
        )

    def _given_one_stamp_whose_artifact_is_gone(self, cache_dir: Path) -> None:
        entry = cache_dir.parent / "gone.cy"
        _ = entry.write_text(HELLO_SOURCE, encoding="utf-8")
        artifact = cache_dir.parent / "gone"
        _ = artifact.write_bytes(b"binary")
        target = BuildTarget(
            identity=TargetIdentity(
                kind=BUILD_KIND,
                entry_path=str(entry),
                output_path=str(artifact),
                working_directory=str(cache_dir.parent),
            ),
            key_factors={},
            store=TargetStore(root=str(Path(cache_dir, "targets"))),
        )
        target.inputs.record_file(str(entry), "a" * 64, is_source_text=True)
        self.assertTrue(target.record((str(artifact),)))
        _ = entry.unlink()
        _ = artifact.unlink()

    def _given_one_dependency_stamp_whose_source_is_gone(self, cache_dir: Path) -> Path:
        source = cache_dir.parent / "gone-dep.cy"
        _ = source.write_text(DOUBLER_SOURCE, encoding="utf-8")
        target = DependencyTarget(
            source_path=str(source),
            key_factors={},
            store=TargetStore(root=str(Path(cache_dir, "targets"))),
        )
        target.inputs.record_file(str(source), "a" * 64, is_source_text=True)
        object_path, sidecar_path = target.artifact_paths
        _ = Path(object_path).parent.mkdir(parents=True, exist_ok=True)
        _ = Path(object_path).write_bytes(b"object")
        _ = Path(sidecar_path).write_text("interface", encoding="utf-8")
        self.assertTrue(target.record())
        _ = source.unlink()
        return Path(object_path)

    def test_status_lists_the_cache_root_and_its_directories(self) -> None:
        cache_dir = self._new_cache_dir()
        _ = Path(cache_dir, "targets", "build").mkdir(parents=True)
        _ = Path(cache_dir, "targets", "build", "stamp.json").write_text(
            "{}", encoding="utf-8"
        )

        status = self._cache(cache_dir, "status")

        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn(f"cache root: {cache_dir}", status.stdout)
        self.assertRegex(status.stdout, r"targets\s+1 files")

    def test_prune_drops_stamps_of_removed_targets(self) -> None:
        cache_dir = self._new_cache_dir()
        self._given_one_stamp_whose_artifact_is_gone(cache_dir)

        pruned = self._cache(cache_dir, "prune")

        self.assertEqual(pruned.returncode, 0, pruned.stderr)
        self.assertIn("Removed 1 stale build stamp(s)", pruned.stdout)
        self.assertEqual(list(Path(cache_dir, "targets", "build").glob("*.json")), [])

    def test_prune_drops_dependency_stamps_of_removed_sources(self) -> None:
        cache_dir = self._new_cache_dir()
        object_path = self._given_one_dependency_stamp_whose_source_is_gone(cache_dir)

        pruned = self._cache(cache_dir, "prune")

        self.assertEqual(pruned.returncode, 0, pruned.stderr)
        self.assertIn("Removed 1 stale build stamp(s)", pruned.stdout)
        self.assertEqual(list(Path(cache_dir, "targets", "dependency").glob("*")), [])
        self.assertFalse(object_path.exists())

    def test_clear_removes_every_cache_directory(self) -> None:
        cache_dir = self._new_cache_dir()
        _ = Path(cache_dir, "targets", "build").mkdir(parents=True)
        _ = Path(cache_dir, "unrelated").mkdir()

        cleared = self._cache(cache_dir, "clear")
        status = self._cache(cache_dir, "status")

        self.assertEqual(cleared.returncode, 0, cleared.stderr)
        self.assertIn("Removed: ", cleared.stdout)
        self.assertIn("targets", cleared.stdout)
        self.assertIn("(empty)", status.stdout)
        self.assertTrue(Path(cache_dir, "unrelated").is_dir())

    def test_unknown_subcommand_explains_the_usage(self) -> None:
        for args in (("purge",), ("prune", "--days", "soon")):
            with self.subTest(args=args):
                result = self._cache(self._new_cache_dir(), *args)
                self.assertEqual(result.returncode, 1)
                self.assertIn("cy cache expects one of", result.stderr)


if __name__ == "__main__":
    unittest.main()
