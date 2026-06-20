"""Optional compiler profiling and JSON-first pipeline snapshots."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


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
        run_name = f"{datetime.now().strftime('%Y-%m-%dT%H-%M-%S')}-{os.getpid()}-{module}"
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


def build_snapshot(
    *,
    name: str,
    obj: Any,
    kind: str,
    level: str,
    meta: dict[str, Any],
    profiler: CompilerProfiler,
) -> dict[str, Any]:
    if kind == "hir":
        data = _snapshot_hir(name, obj, level=level)
    elif kind == "mir":
        data = _snapshot_mir(name, obj, level=level)
    elif kind == "llvm-ir":
        data = _snapshot_llvm_ir(name, str(obj), profiler=profiler)
    else:
        data = _base_snapshot(kind=kind, stage=name)
        data["summary"] = {"python_type": type(obj).__name__}
    data["meta"] = _json_safe(meta)
    return data


def _base_snapshot(*, kind: str, stage: str, module: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": kind,
        "stage": stage,
        "module": module or {},
        "summary": {},
        "nodes": [],
        "edges": [],
        "indexes": {},
        "artifacts": [],
    }


def _snapshot_hir(name: str, hir_module: Any, *, level: str) -> dict[str, Any]:
    module = {
        "name": getattr(hir_module, "name", None),
        "path": getattr(hir_module, "_source_path", None),
        "is_entry": getattr(hir_module, "_include_entry_declarations", None),
    }
    data = _base_snapshot(kind="hir", stage=name, module=module)
    declarations = list(getattr(hir_module, "declarations", []) or [])
    body = list(getattr(hir_module, "body", []) or [])
    imports = list(getattr(hir_module, "imports", []) or [])
    nodes = []
    edges = []
    by_kind: dict[str, list[str]] = {}
    by_name: dict[str, list[str]] = {}

    for index, decl in enumerate(declarations):
        node = _hir_decl_node(hir_module, decl, index)
        nodes.append(node)
        by_kind.setdefault(node["kind"], []).append(node["id"])
        if node.get("name"):
            by_name.setdefault(node["name"], []).append(node["id"])
        if node.get("parent_id"):
            edges.append({"from": node["parent_id"], "to": node["id"], "kind": "contains"})

    if getattr(hir_module, "scope", None) is not None:
        scope_node, scope_edges = _hir_scope_summary(hir_module, hir_module.scope)
        nodes.append(scope_node)
        edges.extend(scope_edges)

    data["summary"] = {
        "declaration_count": len(declarations),
        "body_count": len(body),
        "import_count": len(imports),
        "scope_symbol_count": len(getattr(getattr(hir_module, "scope", None), "symbols", {}) or {}),
        "scope_overload_count": len(getattr(getattr(hir_module, "scope", None), "overloads", {}) or {}),
    }
    data["nodes"] = nodes
    data["edges"] = edges
    data["indexes"] = {"by_kind": by_kind, "by_name": by_name}
    if level == "full":
        data["full"] = _json_safe(hir_module, max_depth=5)
    return data


def _hir_decl_node(hir_module: Any, decl: Any, index: int) -> dict[str, Any]:
    module_name = getattr(hir_module, "name", "module")
    origin = getattr(decl, "_origin_module_name", module_name)
    name = getattr(decl, "source_name", None) or getattr(decl, "name", None) or f"decl_{index}"
    kind = _hir_decl_kind(decl)
    node = {
        "id": f"hir:{module_name}:decl:{origin}:{name}:{getattr(decl, '_module_order', index)}",
        "kind": kind,
        "name": name,
        "internal_name": getattr(decl, "name", None),
        "origin_module": origin,
        "module_order": getattr(decl, "_module_order", index),
        "type": _type_text(getattr(decl, "resolved_type", None) or getattr(decl, "type_annotation", None)),
        "decorators": _simple_names(getattr(decl, "decorators", []) or []),
        "generic_params": _json_safe(getattr(decl, "generic_params", []) or []),
    }
    if hasattr(decl, "params"):
        node["params"] = [
            {
                "name": getattr(param, "name", None),
                "type": _type_text(getattr(param, "resolved_type", None) or getattr(param, "type_annotation", None)),
            }
            for param in getattr(decl, "params", []) or []
        ]
        node["return_type"] = _type_text(getattr(decl, "return_type", None))
        node["is_overload"] = bool(getattr(decl, "is_overload", False))
    if hasattr(decl, "members"):
        node["member_count"] = len(getattr(decl, "members", []) or [])
        node["fields"] = [
            getattr(member, "name", None)
            for member in getattr(decl, "members", []) or []
            if _hir_decl_kind(member) == "var"
        ]
        node["methods"] = [
            getattr(member, "source_name", None) or getattr(member, "name", None)
            for member in getattr(decl, "members", []) or []
            if _hir_decl_kind(member) == "function"
        ]
    if hasattr(decl, "_resolved_imports"):
        node["resolved_imports"] = _simple_names(getattr(decl, "_resolved_imports", []) or [])
    return node


def _hir_scope_summary(hir_module: Any, scope: Any) -> tuple[dict[str, Any], list[dict[str, str]]]:
    module_name = getattr(hir_module, "name", "module")
    scope_id = f"hir:{module_name}:scope:module"
    symbols = getattr(scope, "symbols", {}) or {}
    overloads = getattr(scope, "overloads", {}) or {}
    node = {
        "id": scope_id,
        "kind": "scope",
        "name": "module",
        "symbols": sorted(str(name) for name in symbols.keys()),
        "overloads": {
            str(name): _overload_count(candidates)
            for name, candidates in sorted(overloads.items(), key=lambda item: str(item[0]))
        },
        "overload_kinds": {
            str(name): getattr(candidates, "kind", None)
            for name, candidates in sorted(overloads.items(), key=lambda item: str(item[0]))
        },
    }
    edges = []
    for name, target in symbols.items():
        target_name = getattr(target, "source_name", None) or getattr(target, "name", None)
        if target_name:
            edges.append({"from": scope_id, "to": str(target_name), "kind": "binds", "label": str(name)})
    return node, edges


def _overload_count(value: Any) -> int:
    funcs = getattr(value, "funcs", None)
    if funcs is not None:
        return len(funcs)
    try:
        return len(value or [])
    except TypeError:
        return 1


def _snapshot_mir(name: str, mir_module: Any, *, level: str) -> dict[str, Any]:
    module = {"name": getattr(mir_module, "name", None)}
    data = _base_snapshot(kind="mir", stage=name, module=module)
    nodes = []
    edges = []
    functions = list(getattr(mir_module, "functions", []) or [])
    global_vars = list(getattr(mir_module, "global_vars", []) or [])
    instruction_count = 0
    block_count = 0
    eh_region_count = 0
    for func in functions:
        func_id = f"mir:{mir_module.name}:func:{func.name}"
        blocks = getattr(func, "blocks", {}) or {}
        exception_mode = getattr(func, "exception_lowering_mode", None)
        uses_legacy_exception_state = (
            getattr(exception_mode, "name", None) == "LEGACY_STATE"
            and any(
                getattr(param, "name", None) == "%__cy_legacy_exc_state"
                for param in getattr(func, "params", []) or []
            )
        )
        nodes.append(
            {
                "id": func_id,
                "kind": "function",
                "name": getattr(func, "name", None),
                "param_count": len(getattr(func, "params", []) or []),
                "return_type": _type_text(getattr(func, "return_type", None)),
                "uses_explicit_exception_state_abi": uses_legacy_exception_state,
                "exception_lowering_mode": _type_text(exception_mode),
                "personality": getattr(func, "personality", None),
                "block_count": len(blocks),
                "eh_region_count": len(getattr(func, "eh_regions", []) or []),
            }
        )
        eh_region_count += len(getattr(func, "eh_regions", []) or [])
        for block_label, block in blocks.items():
            block_count += 1
            block_id = f"{func_id}:block:{block_label}"
            instructions = list(getattr(block, "instructions", []) or [])
            terminator = getattr(block, "terminator", None)
            instruction_count += len(instructions) + (1 if terminator is not None else 0)
            nodes.append(
                {
                    "id": block_id,
                    "kind": "basic_block",
                    "name": block_label,
                    "function": getattr(func, "name", None),
                    "instruction_count": len(instructions),
                    "terminator": _mir_instr_summary(terminator),
                    "predecessors": list(getattr(block, "predecessors", []) or []),
                }
            )
            edges.append({"from": func_id, "to": block_id, "kind": "contains"})
            for pred in getattr(block, "predecessors", []) or []:
                edges.append({"from": f"{func_id}:block:{pred}", "to": block_id, "kind": "cfg"})
            if level == "full":
                for idx, instr in enumerate(instructions):
                    instr_id = f"{block_id}:instr:{idx}"
                    nodes.append({"id": instr_id, "kind": "instruction", **_mir_instr_summary(instr)})
                    edges.append({"from": block_id, "to": instr_id, "kind": "contains"})
    data["summary"] = {
        "function_count": len(functions),
        "global_var_count": len(global_vars),
        "block_count": block_count,
        "instruction_count": instruction_count,
        "eh_region_count": eh_region_count,
    }
    data["nodes"] = nodes
    data["edges"] = edges
    data["indexes"] = {
        "by_kind": {
            "function": [node["id"] for node in nodes if node["kind"] == "function"],
            "basic_block": [node["id"] for node in nodes if node["kind"] == "basic_block"],
        }
    }
    return data


def _mir_instr_summary(instr: Any) -> dict[str, Any] | None:
    if instr is None:
        return None
    return {
        "opcode": getattr(getattr(instr, "opcode", None), "name", _type_text(getattr(instr, "opcode", None))),
        "dest": _mir_var_name(getattr(instr, "dest", None)),
        "lhs": _mir_operand_summary(getattr(instr, "lhs", None)),
        "rhs": _mir_operand_summary(getattr(instr, "rhs", None)),
    }


def _snapshot_llvm_ir(name: str, ir: str, *, profiler: CompilerProfiler) -> dict[str, Any]:
    artifact = profiler.artifact(name, ir, suffix=".ll", meta={"kind": "llvm-ir"})
    data = _base_snapshot(kind="llvm-ir", stage=name)
    functions = re.findall(r'^\s*define\b[^\n@]*@"?([^"(\s]+)"?\(', ir, flags=re.MULTILINE)
    declares = re.findall(r'^\s*declare\b[^\n@]*@"?([^"(\s]+)"?\(', ir, flags=re.MULTILINE)
    data["summary"] = {
        "line_count": ir.count("\n") + 1,
        "byte_count": len(ir.encode("utf-8")),
        "function_count": len(functions),
        "declaration_count": len(declares),
        "call_count": len(re.findall(r"\bcall\b", ir)),
        "invoke_count": len(re.findall(r"\binvoke\b", ir)),
        "landingpad_count": len(re.findall(r"\blandingpad\b", ir)),
        "personality_count": len(re.findall(r"\bpersonality\b", ir)),
    }
    data["nodes"] = [{"id": f"llvm:function:{name}", "kind": "function", "name": name} for name in functions]
    data["indexes"] = {"functions": functions, "declarations": declares}
    data["artifacts"] = [artifact]
    return data


def _hir_decl_kind(obj: Any) -> str:
    name = type(obj).__name__
    if name == "HirFunction":
        return "function"
    if name == "HirClass":
        return "class"
    if name == "HirProtocol":
        return "protocol"
    if name == "HirVarDecl":
        return "var"
    if name == "HirTypeAlias":
        return "type_alias"
    if name == "HirImport":
        return "import"
    return name.removeprefix("Hir").lower()


def _simple_names(values: list[Any]) -> list[str]:
    result = []
    for value in values:
        name = getattr(value, "source_name", None) or getattr(value, "name", None)
        if name is None:
            name = _type_text(value)
        result.append(name)
    return result


def _type_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return str(value)
    if isinstance(value, Enum):
        return str(value.name).lower()
    try:
        text = str(value)
    except Exception:
        text = type(value).__name__
    if re.search(r"<.* object at 0x[0-9a-fA-F]+>", text):
        return type(value).__name__
    return text


def _mir_var_name(value: Any) -> str | None:
    if value is None:
        return None
    return getattr(value, "name", None) or _type_text(value)


def _mir_operand_summary(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    return {
        "kind": getattr(value, "kind", None),
        "value": _json_safe(getattr(value, "value", None), max_depth=2),
        "type": _type_text(getattr(value, "type", None)),
    }


def _json_safe(value: Any, *, max_depth: int = 4, _seen: set[int] | None = None) -> Any:
    if _seen is None:
        _seen = set()
    if max_depth < 0:
        return {"type": type(value).__name__}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {
            str(_json_safe(key, max_depth=max_depth - 1, _seen=_seen)): _json_safe(
                item,
                max_depth=max_depth - 1,
                _seen=_seen,
            )
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_json_safe(item, max_depth=max_depth - 1, _seen=_seen) for item in list(value)]
    if isinstance(value, Enum):
        return str(value.name).lower()
    object_id = id(value)
    if object_id in _seen:
        return {"type": type(value).__name__, "cycle": True}
    _seen.add(object_id)
    try:
        if dataclasses.is_dataclass(value):
            result = {"type": type(value).__name__}
            for field in dataclasses.fields(value):
                if field.name.startswith("_"):
                    continue
                item = getattr(value, field.name, None)
                if callable(item):
                    continue
                result[field.name] = _json_safe(item, max_depth=max_depth - 1, _seen=_seen)
            return result
        text = _type_text(value)
        return {"type": type(value).__name__, "text": text}
    finally:
        _seen.discard(object_id)


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _relpath(path: Path, root: Path) -> str:
    return os.path.relpath(path, root)


def _safe_name(value: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-")
    return clean or "snapshot"


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="milliseconds")
