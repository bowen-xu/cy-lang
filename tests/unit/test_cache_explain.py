"""The options that explain why the build cache was used, skipped, or verified."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from collections.abc import Iterator, Sequence
from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from typing import NamedTuple
from unittest import mock

from cyc import main as cli
from cyc.cache import BuildTarget, Freshness, TargetStore
from cyc.cache.target_stamp import (
    BUILD_KIND,
    RUN_KIND,
    STAMP_SCHEMA,
    ArtifactDigest,
    BuildStamp,
    TargetIdentity,
)
from cyc.compilation_inputs import CompilationInputs, file_sha256, source_text_sha256
from cyc.main_cache import changed_cached_artifact, check_cache_options
from cyc.main_models import CommonCompilerOptions, DependencySourceArtifacts
from cyc.main_options import parse_common_args

__all__: list[str] = [
    "BuildDecisionTests",
    "CacheOptionTests",
    "ChangedCachedArtifactTests",
    "CurrentStampTests",
    "RunDecisionTests",
]

_MATCHES = (
    "Inputs, options, toolchain, and artifacts are what the build stamp recorded."
)
_CACHE_OFF = "the build cache is off (CY_BUILD_CACHE=0)"
_VERIFIED = "Verified:"
_MISMATCH = "Cache mismatch:"
_IMAGE = "define i64 @main() {\nret i64 0\n}"


@dataclass
class _Target:
    """Stand in for the driver's target: what a check answers and what was recorded."""

    stamp: BuildStamp | None = None
    reason: str = "no build stamp"
    image: str | None = None
    inputs: CompilationInputs = field(default_factory=CompilationInputs)
    recorded: list[tuple[str, ...]] = field(default_factory=list)
    images: list[str] = field(default_factory=list)
    # How many times a command asked for the stamp, which a forced build never does.
    consulted: int = 0

    def current_stamp(self) -> BuildStamp | None:
        self.consulted += 1
        return self.stamp

    def check(self) -> Freshness:
        return Freshness(self.stamp is not None, self.reason)

    def stored_run_image(self, _stamp: BuildStamp) -> str | None:
        return self.image

    def record(self, artifacts: Sequence[str]) -> bool:
        self.recorded.append(tuple(artifacts))
        return True

    def save_run_image(self, image: str) -> str:
        self.images.append(image)
        return f"/cache/{len(self.images)}.ll"

    def trim_cache(self) -> None:
        return None


class _Streams(NamedTuple):
    """What a command printed while its standard streams were captured."""

    out: StringIO
    err: StringIO


def _capture(stack: ExitStack) -> _Streams:
    """Capture the standard streams for as long as ``stack`` stays open."""

    streams = _Streams(StringIO(), StringIO())
    _ = stack.enter_context(redirect_stdout(streams.out))
    _ = stack.enter_context(redirect_stderr(streams.err))
    return streams


@contextmanager
def _inside(directory: Path) -> Iterator[None]:
    """Make ``directory`` the working directory, for relative paths."""

    previous = os.getcwd()
    os.chdir(directory)
    try:
        yield
    finally:
        os.chdir(previous)


def _identity(kind: str, entry: Path, output: str | None) -> TargetIdentity:
    return TargetIdentity(
        kind=kind,
        entry_path=str(entry),
        output_path=output if output is not None else str(entry.with_name("main")),
        working_directory=str(entry.parent),
    )


def _stamp(identity: TargetIdentity, artifacts: Sequence[Path]) -> BuildStamp:
    return BuildStamp(
        schema=STAMP_SCHEMA,
        identity=identity,
        key="key",
        key_factors={},
        inputs=CompilationInputs(),
        artifacts=tuple(
            ArtifactDigest(
                path=str(path),
                sha256=file_sha256(str(path)) or "",
            )
            for path in artifacts
        ),
    )


def _invoke(*arguments: str) -> tuple[int, str, str]:
    """Run the command line with ``arguments``; return its exit code and its streams."""

    streams = _Streams(StringIO(), StringIO())
    code = 0
    with (
        mock.patch.object(sys, "argv", ["cyc.main", *arguments]),
        redirect_stdout(streams.out),
        redirect_stderr(streams.err),
    ):
        try:
            cli.main()
        except SystemExit as exit:
            code = exit.code if isinstance(exit.code, int) else 1
    return code, streams.out.getvalue(), streams.err.getvalue()


class CurrentStampTests(unittest.TestCase):
    def test_the_stamp_comes_back_only_while_what_it_records_is_current(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            entry = Path(tmpdir, "main.cy")
            _ = entry.write_text(
                "def main() -> int64:\n    return 1\n", encoding="utf-8"
            )
            artifact = Path(tmpdir, "main")
            _ = artifact.write_bytes(b"binary")
            store = TargetStore(root=str(Path(tmpdir, "targets")))
            identity = _identity(BUILD_KIND, entry, str(artifact))
            target = BuildTarget(
                identity=identity, key_factors={"opt_level": "0"}, store=store
            )
            target.inputs.record_file(
                str(entry), source_text_sha256(str(entry)) or "", is_source_text=True
            )
            self.assertTrue(target.record((str(artifact),)))

            stamp = target.current_stamp()

            self.assertEqual(stamp, store.load_stamp(identity))

            _ = artifact.write_bytes(b"another binary")

            self.assertIsNone(target.current_stamp())

    def test_a_stored_image_is_read_through_its_stamp(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TargetStore(root=str(Path(tmpdir, "targets")))
            identity = TargetIdentity(
                kind=RUN_KIND,
                entry_path="/proj/main.cy",
                output_path="",
                working_directory="/proj",
            )
            target = BuildTarget(identity=identity, key_factors={}, store=store)
            image_path = target.save_run_image(_IMAGE)
            current = _stamp(identity, (Path(image_path),))
            gone = _stamp(identity, (Path(tmpdir, "gone.ll"),))

            self.assertEqual(target.stored_run_image(current), _IMAGE)
            self.assertIsNone(target.stored_run_image(gone))


class ChangedCachedArtifactTests(unittest.TestCase):
    def _recorded(self, root: Path) -> tuple[ArtifactDigest, ...]:
        """Return what a build of ``main`` and one debug sidecar recorded."""

        artifact = root / "main"
        _ = artifact.write_bytes(b"binary")
        sidecar = root / "main.cy-debug.json"
        _ = sidecar.write_text("{}", encoding="utf-8")
        identity = _identity(BUILD_KIND, root / "main.cy", str(artifact))
        return _stamp(identity, (artifact, sidecar)).artifacts

    def test_an_artifact_is_reproduced_when_the_rebuild_wrote_the_same_bytes(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            # ``abspath`` resolves the symbolic link a temporary directory may be behind.
            root = Path(tmpdir).resolve()
            recorded = self._recorded(root)
            with _inside(root):
                changed = changed_cached_artifact(
                    recorded, ("main", "main.cy-debug.json")
                )

        self.assertIsNone(changed)

    def test_an_artifact_written_differently_or_not_at_all_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            # ``abspath`` resolves the symbolic link a temporary directory may be behind.
            root = Path(tmpdir).resolve()
            recorded = self._recorded(root)
            _ = (root / "main").write_bytes(b"other")
            with _inside(root):
                differently = changed_cached_artifact(
                    recorded, ("main", "main.cy-debug.json")
                )
                partly = changed_cached_artifact(recorded, ("main.cy-debug.json",))
                sidecar_only = changed_cached_artifact(recorded[1:], ())

        self.assertEqual(differently, str(root / "main"))
        self.assertEqual(partly, str(root / "main"))
        self.assertEqual(sidecar_only, str(root / "main.cy-debug.json"))


class CacheOptionTests(unittest.TestCase):
    def test_the_common_parser_accepts_both_options(self) -> None:
        _arguments, explained = parse_common_args(
            ["main.cy", "--explain", "--verify-cache"]
        )
        _arguments, plain = parse_common_args(["main.cy"])

        self.assertTrue(explained.explain)
        self.assertTrue(explained.verify_cache)
        self.assertFalse(plain.explain)
        self.assertFalse(plain.verify_cache)

    def test_only_build_and_run_take_the_options(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir, "main.cy")
            _ = source.write_text(
                "def main() -> int64:\n    return 0\n", encoding="utf-8"
            )
            for option in ("--explain", "--verify-cache"):
                with self.subTest(option=option):
                    code, _out, err = _invoke("ir", option, str(source))

                    self.assertEqual(code, 1)
                    self.assertEqual(
                        err.splitlines()[0],
                        "--explain and --verify-cache belong to build and run",
                    )

    def test_verifying_does_not_combine_with_a_forced_rebuild(self) -> None:
        with ExitStack() as stack:
            streams = _capture(stack)
            with self.assertRaises(SystemExit) as raised:
                check_cache_options(
                    CommonCompilerOptions(verify_cache=True, force_build=True)
                )

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("leave out --force-build", streams.err.getvalue())

    def test_verifying_needs_the_build_cache(self) -> None:
        with (
            mock.patch.dict(os.environ, {"CY_BUILD_CACHE": "0"}),
            ExitStack() as stack,
        ):
            streams = _capture(stack)
            with self.assertRaises(SystemExit) as raised:
                check_cache_options(CommonCompilerOptions(verify_cache=True))

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("--verify-cache needs the build cache", streams.err.getvalue())
        with (
            mock.patch.dict(os.environ, {"CY_BUILD_CACHE": "0"}),
            ExitStack() as stack,
        ):
            _streams = _capture(stack)
            check_cache_options(CommonCompilerOptions(force_build=True))

    def test_a_static_archive_is_never_compared(self) -> None:
        with ExitStack() as stack:
            streams = _capture(stack)
            with self.assertRaises(SystemExit) as raised:
                check_cache_options(
                    CommonCompilerOptions(verify_cache=True), emit="static-archive"
                )

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("static archive", streams.err.getvalue())
        with ExitStack() as stack:
            _streams = _capture(stack)
            check_cache_options(CommonCompilerOptions(verify_cache=True), emit="object")
            check_cache_options(
                CommonCompilerOptions(force_build=True), emit="static-archive"
            )

    def test_the_command_line_forces_a_rebuild_through_force_build(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            source = Path(tmpdir, "main.cy")
            _ = source.write_text(
                "def main() -> int64:\n    return 0\n", encoding="utf-8"
            )
            for command, function in (("build", "build_file"), ("run", "run_file")):
                for forced in (False, True):
                    with self.subTest(command=command, forced=forced):
                        option = ("--force-build",) if forced else ()
                        with (
                            mock.patch.object(
                                sys,
                                "argv",
                                ["cyc.main", command, *option, str(source)],
                            ),
                            mock.patch(f"cyc.main.{function}") as called,
                        ):
                            cli.main()

                        self.assertEqual(called.call_count, 1)
                        self.assertEqual(called.call_args.kwargs["force_build"], forced)
                        self.assertNotIn("target_cache", called.call_args.kwargs)


class _DecisionTests(unittest.TestCase):
    """One source file, one artifact, and a compile that is mocked away."""

    root: Path
    source: Path
    artifact: Path

    def __init__(self, methodName: str = "runTest") -> None:
        super().__init__(methodName)
        self.root = self.source = self.artifact = Path()

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "main.cy"
        _ = self.source.write_text(
            "def main() -> int64:\n    return 0\n", encoding="utf-8"
        )
        self.artifact = self.root / "main"
        _ = self.artifact.write_bytes(b"binary")

    def _kept(self, kind: str, **parts: object) -> _Target:
        """Return a target whose stamp is current."""

        artifacts = (self.artifact,) if kind == BUILD_KIND else ()
        target = _Target(
            stamp=_stamp(_identity(kind, self.source, None), artifacts), reason=""
        )
        for name, value in parts.items():
            setattr(target, name, value)
        return target

    def _run(self, stack: ExitStack, target: _Target) -> mock.Mock:
        """Let ``run`` find ``target``; the compile ends in the image ``linked-ir``."""

        _ = stack.enter_context(
            mock.patch("cyc.main_cache.run_target_for", return_value=target)
        )
        _ = stack.enter_context(
            mock.patch("cyc.compiler.compile_file", return_value="main-ir")
        )
        _ = stack.enter_context(
            mock.patch("cyc.support.link_support_into_module", return_value="linked-ir")
        )
        return stack.enter_context(
            mock.patch("cyc.support.execute_linked_ir", return_value=0)
        )

    def _build(
        self, stack: ExitStack, target: _Target | None, *, writes: bytes = b"binary"
    ) -> mock.Mock:
        """Let ``build`` find ``target``; the link ends by writing ``writes``."""

        _ = stack.enter_context(
            mock.patch("cyc.main_cache.build_target_for", return_value=target)
        )
        _ = stack.enter_context(
            mock.patch("cyc.build_backend.require_in_process_linker", return_value=None)
        )
        compile_file = stack.enter_context(
            mock.patch("cyc.compiler.compile_file", return_value="main-ir")
        )

        def link(*_args: object, **_kwargs: object) -> str:
            _ = self.artifact.write_bytes(writes)
            return str(self.artifact)

        _ = stack.enter_context(
            mock.patch("cyc.support.compile_to_exe", side_effect=link)
        )
        for name in (
            "_dependency_source_import_artifacts",
            "_dependency_source_artifacts",
        ):
            _ = stack.enter_context(
                mock.patch(f"cyc.main.{name}", return_value=DependencySourceArtifacts())
            )
        return compile_file


class BuildDecisionTests(_DecisionTests):
    def test_an_explained_kept_target_says_what_matched(self) -> None:
        with ExitStack() as stack:
            compile_file = self._build(stack, self._kept(BUILD_KIND))
            streams = _capture(stack)
            cli.build_file(str(self.source), str(self.artifact), explain=True)

        self.assertEqual(
            streams.err.getvalue().splitlines(),
            [f"Up to date: {self.artifact}", _MATCHES],
        )
        self.assertEqual(streams.out.getvalue(), f"Built: {self.artifact}\n")
        compile_file.assert_not_called()

    def test_without_explain_a_kept_target_says_nothing_more(self) -> None:
        with ExitStack() as stack:
            _compile_file = self._build(stack, self._kept(BUILD_KIND))
            streams = _capture(stack)
            cli.build_file(str(self.source), str(self.artifact))

        self.assertEqual(
            streams.err.getvalue().splitlines(), [f"Up to date: {self.artifact}"]
        )

    def test_an_explained_rebuild_names_what_changed(self) -> None:
        target = _Target(reason=f"input changed: {self.source}")
        with ExitStack() as stack:
            compile_file = self._build(stack, target)
            streams = _capture(stack)
            cli.build_file(str(self.source), str(self.artifact), explain=True)

        self.assertEqual(
            streams.err.getvalue().splitlines(),
            [f"Rebuilding {self.artifact}: input changed: {self.source}"],
        )
        self.assertEqual(compile_file.call_count, 1)
        self.assertEqual(target.recorded, [(str(self.artifact),)])

    def test_an_explained_rebuild_names_why_nothing_was_cached(self) -> None:
        forced = f"Rebuilding {self.artifact}: a rebuild was forced"
        with ExitStack() as stack:
            _compile_file = self._build(stack, None)
            streams = _capture(stack)
            cli.build_file(
                str(self.source), str(self.artifact), target_cache=False, explain=True
            )
            forced_lines = streams.err.getvalue().splitlines()
        with (
            mock.patch.dict(os.environ, {"CY_BUILD_CACHE": "0"}),
            ExitStack() as stack,
        ):
            _compile_file = self._build(stack, self._kept(BUILD_KIND))
            streams = _capture(stack)
            cli.build_file(str(self.source), str(self.artifact), explain=True)
            off_lines = streams.err.getvalue().splitlines()

        self.assertEqual(forced_lines, [forced])
        self.assertEqual(off_lines, [f"Rebuilding {self.artifact}: {_CACHE_OFF}"])

    def test_a_forced_build_skips_the_check_and_records_what_it_built(self) -> None:
        target = self._kept(BUILD_KIND)
        with ExitStack() as stack:
            compile_file = self._build(stack, target)
            streams = _capture(stack)
            cli.build_file(
                str(self.source), str(self.artifact), force_build=True, explain=True
            )

        self.assertEqual(
            streams.err.getvalue().splitlines(),
            [f"Rebuilding {self.artifact}: a rebuild was forced"],
        )
        self.assertEqual(streams.out.getvalue(), f"Built: {self.artifact}\n")
        self.assertEqual(compile_file.call_count, 1)
        self.assertEqual(target.consulted, 0)
        self.assertEqual(target.recorded, [(str(self.artifact),)])

    def test_a_forced_build_with_the_target_cache_off_records_nothing(self) -> None:
        target = self._kept(BUILD_KIND)
        with ExitStack() as stack:
            compile_file = self._build(stack, target)
            streams = _capture(stack)
            cli.build_file(
                str(self.source),
                str(self.artifact),
                target_cache=False,
                force_build=True,
                explain=True,
            )

        self.assertEqual(
            streams.err.getvalue().splitlines(),
            [f"Rebuilding {self.artifact}: a rebuild was forced"],
        )
        self.assertEqual(compile_file.call_count, 1)
        self.assertEqual(target.consulted, 0)
        self.assertEqual(target.recorded, [])

    def test_verifying_rebuilds_a_kept_target_and_leaves_its_stamp_alone(self) -> None:
        target = self._kept(BUILD_KIND)
        with ExitStack() as stack:
            compile_file = self._build(stack, target)
            streams = _capture(stack)
            cli.build_file(str(self.source), str(self.artifact), verify_cache=True)

        self.assertEqual(compile_file.call_count, 1)
        self.assertIsNone(compile_file.call_args.kwargs["input_sink"])
        self.assertEqual(target.recorded, [])
        self.assertEqual(
            streams.err.getvalue().splitlines(),
            ["Verified: the rebuilt artifacts match the build cache"],
        )
        self.assertEqual(streams.out.getvalue(), f"Built: {self.artifact}\n")

    def test_verifying_reports_an_artifact_that_a_rebuild_wrote_differently(
        self,
    ) -> None:
        with ExitStack() as stack:
            _compile_file = self._build(
                stack, self._kept(BUILD_KIND), writes=b"another binary"
            )
            streams = _capture(stack)
            with self.assertRaises(SystemExit) as raised:
                cli.build_file(str(self.source), str(self.artifact), verify_cache=True)

        self.assertEqual(raised.exception.code, 1)
        self.assertEqual(
            streams.err.getvalue().splitlines(),
            [
                f"{_MISMATCH} {self.artifact} differs from the artifact the cache "
                + "recorded"
            ],
        )
        self.assertEqual(streams.out.getvalue(), "")

    def test_verifying_a_target_that_would_be_rebuilt_records_it_as_usual(self) -> None:
        target = _Target()
        with ExitStack() as stack:
            compile_file = self._build(stack, target)
            streams = _capture(stack)
            cli.build_file(str(self.source), str(self.artifact), verify_cache=True)

        self.assertEqual(compile_file.call_count, 1)
        self.assertIs(compile_file.call_args.kwargs["input_sink"], target.inputs)
        self.assertEqual(target.recorded, [(str(self.artifact),)])
        self.assertNotIn(_VERIFIED, streams.err.getvalue())

    def test_an_explained_verification_says_so(self) -> None:
        with ExitStack() as stack:
            _compile_file = self._build(stack, self._kept(BUILD_KIND))
            streams = _capture(stack)
            cli.build_file(
                str(self.source),
                str(self.artifact),
                explain=True,
                verify_cache=True,
            )

        self.assertEqual(
            streams.err.getvalue().splitlines(),
            [
                f"Rebuilding {self.artifact}: the cached build is being verified",
                "Verified: the rebuilt artifacts match the build cache",
            ],
        )


class RunDecisionTests(_DecisionTests):
    def test_an_explained_kept_target_runs_its_image_and_says_what_matched(
        self,
    ) -> None:
        with ExitStack() as stack:
            execute = self._run(stack, self._kept(RUN_KIND, image="linked-ir"))
            streams = _capture(stack)
            cli.run_file(str(self.source), explain=True)

        execute.assert_called_once()
        self.assertEqual(
            streams.err.getvalue().splitlines(),
            [f"Up to date: {self.source}", _MATCHES, "exit code: 0"],
        )

    def test_an_explained_rebuild_names_what_changed(self) -> None:
        target = _Target(reason=f"input changed: {self.source}")
        with ExitStack() as stack:
            _execute = self._run(stack, target)
            streams = _capture(stack)
            cli.run_file(str(self.source), explain=True)

        self.assertEqual(
            streams.err.getvalue().splitlines(),
            [
                f"Compiling {self.source}...",
                f"Rebuilding {self.source}: input changed: {self.source}",
                "exit code: 0",
            ],
        )
        self.assertEqual(target.images, ["linked-ir"])

    def test_an_explained_rebuild_names_why_nothing_was_cached(self) -> None:
        with ExitStack() as stack:
            _execute = self._run(stack, self._kept(RUN_KIND, image="linked-ir"))
            streams = _capture(stack)
            cli.run_file(str(self.source), target_cache=False, explain=True)
            forced = streams.err.getvalue().splitlines()

        self.assertEqual(
            forced,
            [
                f"Compiling {self.source}...",
                f"Rebuilding {self.source}: a rebuild was forced",
                "exit code: 0",
            ],
        )

    def test_a_forced_run_skips_the_check_and_records_its_image(self) -> None:
        target = self._kept(RUN_KIND, image="linked-ir")
        with ExitStack() as stack:
            _execute = self._run(stack, target)
            streams = _capture(stack)
            cli.run_file(str(self.source), force_build=True, explain=True)

        self.assertEqual(
            streams.err.getvalue().splitlines(),
            [
                f"Compiling {self.source}...",
                f"Rebuilding {self.source}: a rebuild was forced",
                "exit code: 0",
            ],
        )
        self.assertEqual(target.consulted, 0)
        self.assertEqual(target.images, ["linked-ir"])
        self.assertEqual(len(target.recorded), 1)

    def test_verifying_rebuilds_the_image_compares_it_and_keeps_the_stamp(self) -> None:
        target = self._kept(RUN_KIND, image="linked-ir")
        with ExitStack() as stack:
            _compile_file = self._run(stack, target)
            streams = _capture(stack)
            cli.run_file(str(self.source), verify_cache=True)

        self.assertEqual(target.images, [])
        self.assertEqual(
            streams.err.getvalue().splitlines(),
            [
                f"Compiling {self.source}...",
                "Verified: the rebuilt image matches the build cache",
                "exit code: 0",
            ],
        )

    def test_verifying_reports_an_image_that_differs_and_runs_nothing(self) -> None:
        with ExitStack() as stack:
            execute = self._run(stack, self._kept(RUN_KIND, image="another image"))
            streams = _capture(stack)
            with self.assertRaises(SystemExit) as raised:
                cli.run_file(str(self.source), verify_cache=True)

        self.assertEqual(raised.exception.code, 1)
        execute.assert_not_called()
        self.assertEqual(
            streams.err.getvalue().splitlines(),
            [
                f"Compiling {self.source}...",
                f"{_MISMATCH} the image rebuilt for {self.source} differs from the "
                + "image the cache recorded",
            ],
        )

    def test_verifying_a_target_that_would_be_rebuilt_records_it_as_usual(self) -> None:
        target = _Target()
        with ExitStack() as stack:
            _execute = self._run(stack, target)
            streams = _capture(stack)
            cli.run_file(str(self.source), verify_cache=True)

        self.assertEqual(target.images, ["linked-ir"])
        self.assertNotIn(_VERIFIED, streams.err.getvalue())


if __name__ == "__main__":
    unittest.main()
