"""Optional compiler profiling, JSON-first pipeline snapshots, and streamed stage progress."""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, TextIO, cast

from cyc.profile_snapshots import (
    SCHEMA_VERSION,
    build_snapshot,
    file_sha256,
    json_safe,
    now_iso,
    relpath,
    safe_name,
    write_json,
)

__all__: list[str] = [
    "NULL_COMPILER_PROFILER",
    "PROGRESS_LINE_PREFIX",
    "SCHEMA_VERSION",
    "CompilerProfileConfig",
    "CompilerProfiler",
    "NullCompilerProfiler",
    "StreamProgressCompilerProfiler",
    "build_snapshot",
    "create_compiler_profiler",
]

# Every streamed stage line is ``PROGRESS_LINE_PREFIX`` followed by one JSON object on stderr.
# Front ends (such as the DAP adapter) match this exact prefix, so it is a stable contract.
PROGRESS_LINE_PREFIX: Final[str] = "##cy-progress##"


@dataclass(frozen=True)
class CompilerProfileConfig:
    """Describe profiler enablement, its output location, snapshot level, and progress streaming.

    Attributes:
        enabled: Record a full on-disk profile with :class:`CompilerProfiler`.
        output_dir: Root directory that receives profiling runs.
        snapshots: Snapshot verbosity: ``off``, ``summary``, or ``full``.
        progress: Stream top-level stage progress lines to stderr instead of recording a
            profile. Ignored when ``enabled`` is set, because recording wins.
    """

    enabled: bool = False
    output_dir: str = ".cy-profile"
    snapshots: str = "summary"
    progress: bool = False


class NullCompilerProfiler:
    """No-op profiler implementation used when profiling is disabled."""

    enabled: bool = False

    @contextmanager
    def stage(self, name: str, **meta: object) -> Generator[None, None, None]:
        """Provide a no-op phase context compatible with the real profiler."""

        _ = name, meta
        yield

    def event(self, name: str, **meta: object) -> None:
        """Ignore a profiling event."""

        _ = name, meta

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """Ignore a snapshot request."""

        _ = name, obj, kind, meta

    def artifact(
        self,
        name: str,
        content: str | bytes,
        *,
        suffix: str = ".txt",
        meta: dict[str, object] | None = None,
    ) -> None:
        """Ignore an artifact write and return an empty result."""

        _ = name, content, suffix, meta

    def finish(self, *, status: str = "ok", error: str | None = None) -> None:
        """Ignore profiling completion."""

        _ = status, error


NULL_COMPILER_PROFILER = NullCompilerProfiler()


class StreamProgressCompilerProfiler:
    """Emit machine-readable top-level stage progress lines on a text stream.

    Selected by ``CY_PROGRESS=1`` for interactive front ends such as the DAP adapter: the
    compiler keeps its default behavior, but every top-level pipeline stage announces its
    start on stderr as one :data:`PROGRESS_LINE_PREFIX` line followed by a JSON object with
    ``stage`` and ``meta`` keys. Nested stages are suppressed so the stream stays low-volume
    and stable; nothing is recorded and no files are written.
    """

    # Only ``CompilerProfiler`` owns on-disk profile output, so recording stays disabled.
    enabled: bool = False

    _stream: TextIO | None
    _depth: int

    def __init__(self, *, stream: TextIO | None = None) -> None:
        """Bind the profiler to an output stream, defaulting to the process stderr."""

        self._stream = stream
        self._depth = 0

    @contextmanager
    def stage(self, name: str, **meta: object) -> Generator[None, None, None]:
        """Announce top-level stages on entry and track nesting depth for suppression."""

        if self._depth == 0:
            self._write_stage(name, meta)
        self._depth += 1
        try:
            yield
        finally:
            self._depth -= 1

    def event(self, name: str, **meta: object) -> None:
        """Ignore a profiling event; progress streaming reports stages only."""

        _ = name, meta

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """Ignore a snapshot request."""

        _ = name, obj, kind, meta

    def artifact(
        self,
        name: str,
        content: str | bytes,
        *,
        suffix: str = ".txt",
        meta: dict[str, object] | None = None,
    ) -> None:
        """Ignore an artifact write."""

        _ = name, content, suffix, meta

    def finish(self, *, status: str = "ok", error: str | None = None) -> None:
        """Ignore profiling completion."""

        _ = status, error

    def _write_stage(self, name: str, meta: Mapping[str, object]) -> None:
        payload = json.dumps(
            {"stage": name, "meta": json_safe(meta)}, ensure_ascii=False
        )
        stream = sys.stderr if self._stream is None else self._stream
        stream.write(f"{PROGRESS_LINE_PREFIX}{payload}\n")
        stream.flush()


def create_compiler_profiler(
    *,
    command: str,
    filepath: str,
    opt_level: int,
    config: CompilerProfileConfig | None = None,
) -> CompilerProfiler | NullCompilerProfiler | StreamProgressCompilerProfiler:
    """Create a recording, progress-streaming, or no-op profiler based on configuration."""

    config = config or CompilerProfileConfig()
    if config.enabled:
        return CompilerProfiler(
            command=command,
            filepath=filepath,
            opt_level=opt_level,
            config=config,
        )
    if config.progress:
        return StreamProgressCompilerProfiler()
    return NULL_COMPILER_PROFILER


class CompilerProfiler:
    """JSON-first profiler that records compiler phases, events, snapshots, and artifacts."""

    enabled: bool = True
    command: str
    filepath: str
    opt_level: int
    config: CompilerProfileConfig
    started_at: str
    _started_perf: float
    _stage_counter: int
    _snapshot_counter: int
    _artifact_counter: int
    run_dir: Path
    snapshots_dir: Path
    artifacts_dir: Path

    def __init__(
        self,
        *,
        command: str,
        filepath: str,
        opt_level: int,
        config: CompilerProfileConfig,
    ) -> None:
        """Initialize the output directory and counters for a compiler profiling run."""

        self.command = command
        self.filepath = os.path.abspath(filepath)
        self.opt_level = opt_level
        self.config = config
        self.started_at = now_iso()
        self._started_perf = time.perf_counter()
        self._stage_stack: list[int] = []
        self._stage_counter = 0
        self._snapshot_counter = 0
        self._artifact_counter = 0
        self.stages: list[dict[str, object]] = []
        self.events: list[dict[str, object]] = []
        self.snapshots: list[dict[str, object]] = []
        self.artifacts: list[dict[str, object]] = []

        module = safe_name(Path(filepath).stem or "module")
        run_name = (
            f"{datetime.now(UTC).strftime('%Y-%m-%dT%H-%M-%S')}-{os.getpid()}-{module}"
        )
        self.run_dir = (
            Path(config.output_dir).expanduser().resolve() / "runs" / run_name
        )
        self.snapshots_dir = self.run_dir / "snapshots"
        self.artifacts_dir = self.run_dir / "artifacts"
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._update_latest_link()

    @contextmanager
    def stage(self, name: str, **meta: object) -> Generator[None, None, None]:
        """Record a nestable compiler phase along with its duration and error status."""

        stage_id = self._stage_counter
        self._stage_counter += 1
        parent_id = self._stage_stack[-1] if self._stage_stack else None
        started_at = now_iso()
        started_perf = time.perf_counter()
        record = {
            "id": stage_id,
            "name": name,
            "parent_id": parent_id,
            "started_at": started_at,
            "duration_ms": None,
            "meta": json_safe(meta),
        }
        self.stages.append(record)
        self._stage_stack.append(stage_id)
        try:
            yield
            record["status"] = "ok"
        finally:
            active_exception = sys.exc_info()[1]
            if active_exception is not None:
                record["status"] = "error"
                record["error"] = (
                    f"{type(active_exception).__name__}: {active_exception}"
                )
            record["duration_ms"] = round(
                (time.perf_counter() - started_perf) * 1000.0, 3
            )
            _ = self._stage_stack.pop()

    def event(self, name: str, **meta: object) -> None:
        """Record a structured profiler event in the current phase."""

        self.events.append(
            {
                "name": name,
                "at_ms": round((time.perf_counter() - self._started_perf) * 1000.0, 3),
                "stage_id": self._stage_stack[-1] if self._stage_stack else None,
                "meta": json_safe(meta),
            }
        )

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """Serialize and register an HIR, MIR, or LLVM snapshot."""

        if self.config.snapshots == "off":
            return
        self._snapshot_counter += 1
        base = f"{self._snapshot_counter:03d}-{safe_name(name)}"
        path = self.snapshots_dir / f"{base}.json"
        with self.stage(f"snapshot.{name}", kind=kind):
            data = build_snapshot(
                name=name,
                obj=obj,
                kind=kind,
                level=self.config.snapshots,
                meta=meta or {},
                profiler=self,
            )
            write_json(path, data)
        stat = path.stat()
        entry = {
            "name": name,
            "kind": kind,
            "path": relpath(path, self.run_dir),
            "sha256": file_sha256(path),
            "size": stat.st_size,
            "meta": json_safe(meta or {}),
        }
        self.snapshots.append(entry)

    def artifact(
        self,
        name: str,
        content: str | bytes,
        *,
        suffix: str = ".txt",
        meta: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """Write a profiler artifact and return its stable metadata."""

        self._artifact_counter += 1
        path = (
            self.artifacts_dir
            / f"{self._artifact_counter:03d}-{safe_name(name)}{suffix}"
        )
        if isinstance(content, bytes):
            _ = path.write_bytes(content)
        else:
            _ = path.write_text(content, encoding="utf-8")
        stat = path.stat()
        entry = {
            "name": name,
            "path": relpath(path, self.run_dir),
            "sha256": file_sha256(path),
            "size": stat.st_size,
            "meta": json_safe(meta or {}),
        }
        self.artifacts.append(entry)
        return entry

    def finish(self, *, status: str = "ok", error: str | None = None) -> None:
        """Write the JSON and text summaries for this profiling run."""

        finished_at = now_iso()
        profile = {
            "schema_version": SCHEMA_VERSION,
            "command": self.command,
            "input": self.filepath,
            "opt_level": self.opt_level,
            "status": status,
            "error": error,
            "started_at": self.started_at,
            "finished_at": finished_at,
            "duration_ms": round(
                (time.perf_counter() - self._started_perf) * 1000.0, 3
            ),
            "stages": self.stages,
            "events": self.events,
            "snapshots": self.snapshots,
            "artifacts": self.artifacts,
        }
        write_json(self.run_dir / "profile.json", profile)
        self._write_text_summary(profile)

    def _update_latest_link(self) -> None:
        latest = self.run_dir.parent.parent / "latest"
        try:
            if latest.is_symlink() or latest.exists():
                latest.unlink()
            latest.symlink_to(self.run_dir)
        except OSError:
            _ = latest.write_text(str(self.run_dir), encoding="utf-8")

    def _write_text_summary(self, profile: Mapping[str, object]) -> None:
        lines = [
            f"command: {profile['command']}",
            f"input: {profile['input']}",
            f"status: {profile['status']}",
            f"duration_ms: {profile['duration_ms']}",
            "",
            "stages:",
        ]
        for stage in cast(list[dict[str, object]], profile["stages"]):
            indent = "  " if stage["parent_id"] is not None else ""
            lines.append(f"{indent}- {stage['name']}: {stage['duration_ms']} ms")
        _ = (self.run_dir / "profile.txt").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
