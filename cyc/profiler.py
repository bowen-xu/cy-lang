"""Optional compiler profiling and JSON-first pipeline snapshots."""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cyc._profile_snapshots import (
    SCHEMA_VERSION,
    _file_sha256,
    _json_safe,
    _now_iso,
    _relpath,
    _safe_name,
    _write_json,
    build_snapshot,
)
from cyc._profile_snapshots import (
    _base_snapshot as _base_snapshot,
)
from cyc._profile_snapshots import (
    _hir_decl_kind as _hir_decl_kind,
)
from cyc._profile_snapshots import (
    _hir_decl_node as _hir_decl_node,
)
from cyc._profile_snapshots import (
    _hir_scope_summary as _hir_scope_summary,
)
from cyc._profile_snapshots import (
    _mir_instr_summary as _mir_instr_summary,
)
from cyc._profile_snapshots import (
    _mir_operand_summary as _mir_operand_summary,
)
from cyc._profile_snapshots import (
    _mir_var_name as _mir_var_name,
)
from cyc._profile_snapshots import (
    _overload_count as _overload_count,
)
from cyc._profile_snapshots import (
    _simple_names as _simple_names,
)
from cyc._profile_snapshots import (
    _snapshot_hir as _snapshot_hir,
)
from cyc._profile_snapshots import (
    _snapshot_llvm_ir as _snapshot_llvm_ir,
)
from cyc._profile_snapshots import (
    _snapshot_mir as _snapshot_mir,
)
from cyc._profile_snapshots import (
    _type_text as _type_text,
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
    enabled: bool = False
    output_dir: str = ".cy-profile"
    snapshots: str = "summary"


class NullCompilerProfiler:
    enabled = False

    @contextmanager
    def stage(self, name: str, **meta):
        yield

    def event(self, name: str, **meta) -> None:
        return None

    def snapshot(self, name: str, obj: Any, *, kind: str, meta: dict[str, Any] | None = None) -> None:
        return None

    def artifact(self, name: str, content: str | bytes, *, suffix: str = ".txt", meta: dict[str, Any] | None = None):
        return None

    def finish(self, *, status: str = "ok", error: str | None = None) -> None:
        return None


NULL_COMPILER_PROFILER = NullCompilerProfiler()


def create_compiler_profiler(
    *,
    command: str,
    filepath: str,
    opt_level: int,
    config: CompilerProfileConfig | None = None,
):
    config = config or CompilerProfileConfig()
    if not config.enabled:
        return NULL_COMPILER_PROFILER
    return CompilerProfiler(command=command, filepath=filepath, opt_level=opt_level, config=config)


class CompilerProfiler:
    enabled = True

    def __init__(self, *, command: str, filepath: str, opt_level: int, config: CompilerProfileConfig):
        self.command = command
        self.filepath = os.path.abspath(filepath)
        self.opt_level = opt_level
        self.config = config
        self.started_at = _now_iso()
        self._started_perf = time.perf_counter()
        self._stage_stack: list[int] = []
        self._stage_counter = 0
        self._snapshot_counter = 0
        self._artifact_counter = 0
        self.stages: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.snapshots: list[dict[str, Any]] = []
        self.artifacts: list[dict[str, Any]] = []

        module = _safe_name(Path(filepath).stem or "module")
        run_name = f"{datetime.now(UTC).strftime('%Y-%m-%dT%H-%M-%S')}-{os.getpid()}-{module}"
        self.run_dir = Path(config.output_dir).expanduser().resolve() / "runs" / run_name
        self.snapshots_dir = self.run_dir / "snapshots"
        self.artifacts_dir = self.run_dir / "artifacts"
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._update_latest_link()

    @contextmanager
    def stage(self, name: str, **meta):
        stage_id = self._stage_counter
        self._stage_counter += 1
        parent_id = self._stage_stack[-1] if self._stage_stack else None
        started_at = _now_iso()
        started_perf = time.perf_counter()
        record = {
            "id": stage_id,
            "name": name,
            "parent_id": parent_id,
            "started_at": started_at,
            "duration_ms": None,
            "meta": _json_safe(meta),
        }
        self.stages.append(record)
        self._stage_stack.append(stage_id)
        try:
            yield
            record["status"] = "ok"
        except Exception as exc:
            record["status"] = "error"
            record["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            record["duration_ms"] = round((time.perf_counter() - started_perf) * 1000.0, 3)
            self._stage_stack.pop()

    def event(self, name: str, **meta) -> None:
        self.events.append(
            {
                "name": name,
                "at_ms": round((time.perf_counter() - self._started_perf) * 1000.0, 3),
                "stage_id": self._stage_stack[-1] if self._stage_stack else None,
                "meta": _json_safe(meta),
            }
        )

    def snapshot(self, name: str, obj: Any, *, kind: str, meta: dict[str, Any] | None = None) -> None:
        if self.config.snapshots == "off":
            return
        self._snapshot_counter += 1
        base = f"{self._snapshot_counter:03d}-{_safe_name(name)}"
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
            _write_json(path, data)
        stat = path.stat()
        entry = {
            "name": name,
            "kind": kind,
            "path": _relpath(path, self.run_dir),
            "sha256": _file_sha256(path),
            "size": stat.st_size,
            "meta": _json_safe(meta or {}),
        }
        self.snapshots.append(entry)

    def artifact(
        self,
        name: str,
        content: str | bytes,
        *,
        suffix: str = ".txt",
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._artifact_counter += 1
        path = self.artifacts_dir / f"{self._artifact_counter:03d}-{_safe_name(name)}{suffix}"
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        stat = path.stat()
        entry = {
            "name": name,
            "path": _relpath(path, self.run_dir),
            "sha256": _file_sha256(path),
            "size": stat.st_size,
            "meta": _json_safe(meta or {}),
        }
        self.artifacts.append(entry)
        return entry

    def finish(self, *, status: str = "ok", error: str | None = None) -> None:
        finished_at = _now_iso()
        profile = {
            "schema_version": SCHEMA_VERSION,
            "command": self.command,
            "input": self.filepath,
            "opt_level": self.opt_level,
            "status": status,
            "error": error,
            "started_at": self.started_at,
            "finished_at": finished_at,
            "duration_ms": round((time.perf_counter() - self._started_perf) * 1000.0, 3),
            "stages": self.stages,
            "events": self.events,
            "snapshots": self.snapshots,
            "artifacts": self.artifacts,
        }
        _write_json(self.run_dir / "profile.json", profile)
        self._write_text_summary(profile)

    def _update_latest_link(self) -> None:
        latest = self.run_dir.parent.parent / "latest"
        try:
            if latest.is_symlink() or latest.exists():
                latest.unlink()
            latest.symlink_to(self.run_dir)
        except OSError:
            latest.write_text(str(self.run_dir), encoding="utf-8")

    def _write_text_summary(self, profile: dict[str, Any]) -> None:
        lines = [
            f"command: {profile['command']}",
            f"input: {profile['input']}",
            f"status: {profile['status']}",
            f"duration_ms: {profile['duration_ms']}",
            "",
            "stages:",
        ]
        for stage in profile["stages"]:
            indent = "  " if stage["parent_id"] is not None else ""
            lines.append(f"{indent}- {stage['name']}: {stage['duration_ms']} ms")
        (self.run_dir / "profile.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
