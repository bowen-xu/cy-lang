"""Unit tests for the opt-in compiler stage progress stream selected by ``CY_PROGRESS``."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from collections.abc import Generator
from contextlib import contextmanager, redirect_stderr
from pathlib import Path
from unittest.mock import patch

from cyc.main_options import parse_common_args
from cyc.profiler import (
    NULL_COMPILER_PROFILER,
    PROGRESS_LINE_PREFIX,
    CompilerProfileConfig,
    CompilerProfiler,
    StreamProgressCompilerProfiler,
    create_compiler_profiler,
)


def _stages(stream: io.StringIO) -> list[str]:
    """Return the stage names of the progress-marker lines captured in a stream."""

    payloads = [
        json.loads(line[len(PROGRESS_LINE_PREFIX) :])
        for line in stream.getvalue().splitlines()
        if line.startswith(PROGRESS_LINE_PREFIX)
    ]
    return [str(payload["stage"]) for payload in payloads]


@contextmanager
def _stderr_lines() -> Generator[list[str], None, None]:
    """Capture stderr and expose the list that receives its lines once the block exits."""

    lines: list[str] = []
    stream = io.StringIO()
    with redirect_stderr(stream):
        yield lines
    lines.extend(stream.getvalue().splitlines())


class CompilerProgressFactoryTests(unittest.TestCase):
    def test_create_compiler_profiler_defaults_to_the_no_op_profiler(self) -> None:
        profiler = create_compiler_profiler(
            command="build", filepath="main.cy", opt_level=0, config=None
        )

        self.assertIs(profiler, NULL_COMPILER_PROFILER)

    def test_create_compiler_profiler_streams_progress_when_requested(self) -> None:
        config = CompilerProfileConfig(progress=True)

        profiler = create_compiler_profiler(
            command="build", filepath="main.cy", opt_level=0, config=config
        )

        self.assertIsInstance(profiler, StreamProgressCompilerProfiler)

    def test_create_compiler_profiler_prefers_recording_over_progress(self) -> None:
        with tempfile.TemporaryDirectory() as output_dir:
            config = CompilerProfileConfig(
                enabled=True, output_dir=output_dir, progress=True
            )

            profiler = create_compiler_profiler(
                command="build", filepath="main.cy", opt_level=0, config=config
            )

            self.assertIsInstance(profiler, CompilerProfiler)

    def test_progress_env_var_enables_progress_streaming(self) -> None:
        with patch.dict(os.environ, {"CY_PROGRESS": "1"}):
            _, options = parse_common_args(["main.cy"])

        self.assertIsNotNone(options.profile_config)
        assert options.profile_config is not None
        self.assertTrue(options.profile_config.progress)
        self.assertFalse(options.profile_config.enabled)

    def test_progress_is_disabled_by_default(self) -> None:
        with patch.dict(os.environ, {"CY_PROGRESS": ""}):
            _, options = parse_common_args(["main.cy"])

        assert options.profile_config is not None
        self.assertFalse(options.profile_config.progress)

    def test_recording_env_var_wins_over_progress_streaming(self) -> None:
        with tempfile.TemporaryDirectory() as output_dir:
            env = {"CY_PROGRESS": "1", "CY_PROFILE": "1", "CY_PROFILE_DIR": output_dir}
            with patch.dict(os.environ, env):
                _, options = parse_common_args(["main.cy"])
                assert options.profile_config is not None
                profiler = create_compiler_profiler(
                    command="build",
                    filepath="main.cy",
                    opt_level=0,
                    config=options.profile_config,
                )

            self.assertIsInstance(profiler, CompilerProfiler)


class StreamProgressCompilerProfilerTests(unittest.TestCase):
    def test_top_level_stages_are_streamed_as_json_lines(self) -> None:
        stream = io.StringIO()
        profiler = StreamProgressCompilerProfiler(stream=stream)

        with profiler.stage("hir.load_semantic", module="hello"):
            pass
        with profiler.stage("mir.lower"):
            pass

        self.assertEqual(_stages(stream), ["hir.load_semantic", "mir.lower"])
        first_payload = json.loads(
            stream.getvalue().splitlines()[0][len(PROGRESS_LINE_PREFIX) :]
        )
        self.assertEqual(first_payload["meta"], {"module": "hello"})

    def test_nested_stages_are_suppressed(self) -> None:
        stream = io.StringIO()
        profiler = StreamProgressCompilerProfiler(stream=stream)

        # Three levels of nesting: only the outermost stage may be streamed.
        with (
            profiler.stage("hir.load_semantic"),
            profiler.stage("parse.cst"),
            profiler.stage("source.read"),
        ):
            pass
        with profiler.stage("mir.lower"):
            pass

        self.assertEqual(_stages(stream), ["hir.load_semantic", "mir.lower"])

    def test_failed_nested_stage_restores_the_nesting_depth(self) -> None:
        stream = io.StringIO()
        profiler = StreamProgressCompilerProfiler(stream=stream)

        # The failure happens one level below the streamed top-level stage.
        with (
            self.assertRaises(ValueError),
            profiler.stage("hir.load_semantic"),
            profiler.stage("parse.cst"),
        ):
            raise ValueError("boom")
        # The failure must not leave the profiler stuck at depth 1, or this top-level
        # stage would be treated as nested and silently dropped.
        with profiler.stage("llvm.optimize"), profiler.stage("nested.detail"):
            pass

        self.assertEqual(_stages(stream), ["hir.load_semantic", "llvm.optimize"])

    def test_non_json_safe_metadata_is_normalized(self) -> None:
        stream = io.StringIO()
        profiler = StreamProgressCompilerProfiler(stream=stream)

        with profiler.stage("build.link_exe", output=Path("/tmp/out"), flags={"-g"}):
            pass

        payload = json.loads(stream.getvalue()[len(PROGRESS_LINE_PREFIX) :])
        meta = payload["meta"]
        self.assertEqual(meta["output"], "/tmp/out")
        self.assertEqual(sorted(meta["flags"]), ["-g"])

    def test_other_profiler_hooks_are_no_ops(self) -> None:
        stream = io.StringIO()
        profiler = StreamProgressCompilerProfiler(stream=stream)

        profiler.event("compile.cache_hit")
        profiler.snapshot("hir.after_load_semantic", object(), kind="hir")
        profiler.artifact("llvm", "; ModuleID = 'x'", suffix=".ll")
        profiler.finish(status="error", error="boom")

        self.assertEqual(stream.getvalue(), "")

    def test_progress_lines_default_to_stderr(self) -> None:
        profiler = StreamProgressCompilerProfiler()

        with _stderr_lines() as lines, profiler.stage("llvm.optimize"):
            pass

        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith(f"{PROGRESS_LINE_PREFIX}{{"))


if __name__ == "__main__":
    unittest.main()
