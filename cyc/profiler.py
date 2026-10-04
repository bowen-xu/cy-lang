"""Optional compiler profiling and JSON-first pipeline snapshots."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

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
    "SCHEMA_VERSION",
    "CompilerProfileConfig",
    "CompilerProfiler",
    "NullCompilerProfiler",
    "build_snapshot",
    "create_compiler_profiler",
]


@dataclass(frozen=True)
class CompilerProfileConfig:
    """描述 compiler profiler 是否启用及其输出位置和 snapshot 级别。"""

    enabled: bool = False
    output_dir: str = ".cy-profile"
    snapshots: str = "summary"


class NullCompilerProfiler:
    """未启用 profiling 时使用的无副作用 profiler 实现。"""

    enabled: bool = False

    @contextmanager
    def stage(self, name: str, **meta: object) -> Generator[None, None, None]:
        """提供与真实 profiler 兼容的空阶段上下文。"""

        _ = name, meta
        yield

    def event(self, name: str, **meta: object) -> None:
        """忽略 profiling 事件。"""

        _ = name, meta

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """忽略 snapshot 请求。"""

        _ = name, obj, kind, meta

    def artifact(
        self,
        name: str,
        content: str | bytes,
        *,
        suffix: str = ".txt",
        meta: dict[str, object] | None = None,
    ) -> None:
        """忽略 artifact 写入并返回空结果。"""

        _ = name, content, suffix, meta

    def finish(self, *, status: str = "ok", error: str | None = None) -> None:
        """忽略 profiling 完成事件。"""

        _ = status, error


NULL_COMPILER_PROFILER = NullCompilerProfiler()


def create_compiler_profiler(
    *,
    command: str,
    filepath: str,
    opt_level: int,
    config: CompilerProfileConfig | None = None,
) -> CompilerProfiler | NullCompilerProfiler:
    """按配置创建真实或空 profiler。"""

    config = config or CompilerProfileConfig()
    if not config.enabled:
        return NULL_COMPILER_PROFILER
    return CompilerProfiler(
        command=command,
        filepath=filepath,
        opt_level=opt_level,
        config=config,
    )


class CompilerProfiler:
    """记录编译阶段、事件、snapshot 与 artifact 的 JSON-first profiler。"""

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
        """初始化一次 compiler profiling run 的输出目录和计数器。"""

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
        """记录一个可嵌套的编译阶段及其耗时和错误状态。"""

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
        """记录当前阶段中的结构化 profiler 事件。"""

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
        """序列化并登记一个 HIR、MIR 或 LLVM snapshot。"""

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
        """写入一个 profiler artifact 并返回其稳定元数据。"""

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
        """写入本次 profiling run 的 JSON 与文本摘要。"""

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
