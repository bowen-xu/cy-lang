"""HIR, MIR, and LLVM snapshot serialization for the compiler pipeline."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
from collections.abc import Iterable, Mapping, Sized
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Protocol, cast

__all__: list[str] = [
    "SCHEMA_VERSION",
    "build_snapshot",
    "file_sha256",
    "json_safe",
    "now_iso",
    "relpath",
    "safe_name",
    "snapshot_hir",
    "snapshot_mir",
    "write_json",
]

SCHEMA_VERSION = 1


def _optional_attribute(node: object, name: str, default: object = None) -> object:
    """Read an optional field from an external profile snapshot node.

    HIR/MIR snapshots serve multiple semantic phases whose field sets may
    vary across phases or compatibility versions. Centralize dynamic lookups
    at this serialization boundary instead of scattering compatibility probes
    across snapshot logic.
    """

    try:
        return cast(object, getattr(node, name))
    except AttributeError:
        return default


def _as_list(value: object) -> list[object]:
    """Narrow an external HIR/MIR container to an iterable list."""

    if value is None:
        return []
    return list(cast(Iterable[object], value))


def _as_mapping(value: object) -> Mapping[object, object]:
    """Narrow an external HIR/MIR map to a read-only mapping view."""

    if value is None:
        return {}
    return cast(Mapping[object, object], value)


def _safe_len(value: object, *, fallback: int = 0) -> int:
    """Read the length of a compatibility object, using a stable fallback for non-sized external fields."""

    return len(value) if isinstance(value, Sized) else fallback


def _optional_text(node: object, name: str, default: str | None = None) -> str | None:
    """Read a text-like compatibility field while preserving missing-value semantics."""

    value = _optional_attribute(node, name, default)
    return value if isinstance(value, str) else default


class _SnapshotArtifactWriter(Protocol):
    """Describe the minimal boundary required when writing an LLVM snapshot artifact."""

    def artifact(
        self,
        name: str,
        content: str | bytes,
        *,
        suffix: str = ".txt",
        meta: dict[str, object] | None = None,
    ) -> dict[str, object]:
        """Write a text or binary artifact associated with a snapshot."""

        ...


def build_snapshot(
    *,
    name: str,
    obj: object,
    kind: str,
    level: str,
    meta: dict[str, object],
    profiler: _SnapshotArtifactWriter,
) -> dict[str, object]:
    """Serialize an HIR, MIR, or LLVM IR snapshot with a structured summary."""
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


def _base_snapshot(
    *, kind: str, stage: str, module: dict[str, object] | None = None
) -> dict[str, object]:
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


def _snapshot_hir(name: str, hir_module: object, *, level: str) -> dict[str, object]:
    module = {
        "name": _optional_attribute(hir_module, "name", None),
        "path": _optional_attribute(hir_module, "source_path", None),
        "is_entry": _optional_attribute(hir_module, "include_entry_declarations", None),
    }
    data = _base_snapshot(kind="hir", stage=name, module=module)
    declarations = _as_list(_optional_attribute(hir_module, "declarations", []))
    body = _as_list(_optional_attribute(hir_module, "body", []))
    imports = _as_list(_optional_attribute(hir_module, "imports", []))
    nodes: list[dict[str, object]] = []
    edges: list[dict[str, object]] = []
    by_kind: dict[str, list[str]] = {}
    by_name: dict[str, list[str]] = {}

    for index, decl in enumerate(declarations):
        node = _hir_decl_node(hir_module, decl, index)
        nodes.append(node)
        kind = cast(str, node["kind"])
        node_id = cast(str, node["id"])
        by_kind.setdefault(kind, []).append(node_id)
        node_name = node.get("name")
        if isinstance(node_name, str) and node_name:
            by_name.setdefault(node_name, []).append(node_id)
        parent_id = node.get("parent_id")
        if isinstance(parent_id, str) and parent_id:
            edges.append(
                {"from": parent_id, "to": node_id, "kind": "contains"}
            )

    scope = _optional_attribute(hir_module, "scope", None)
    if scope is not None:
        scope_node, scope_edges = _hir_scope_summary(hir_module, scope)
        nodes.append(scope_node)
        edges.extend(scope_edges)

    data["summary"] = {
        "declaration_count": len(declarations),
        "body_count": len(body),
        "import_count": len(imports),
        "scope_symbol_count": len(
            _as_mapping(_optional_attribute(scope, "symbols", {}))
        ),
        "scope_overload_count": len(
            _as_mapping(_optional_attribute(scope, "overloads", {}))
        ),
    }
    data["nodes"] = nodes
    data["edges"] = edges
    data["indexes"] = {"by_kind": by_kind, "by_name": by_name}
    if level == "full":
        data["full"] = _json_safe(hir_module, max_depth=5)
    return data


def _hir_decl_node(hir_module: object, decl: object, index: int) -> dict[str, object]:
    module_name = _optional_text(hir_module, "name", "module") or "module"
    provenance = _optional_attribute(decl, "provenance", None)
    origin = (
        _optional_text(provenance, "origin_module_name", None)
        or module_name
    )
    module_order = (
        _optional_attribute(provenance, "module_order", None)
        if _optional_attribute(provenance, "module_order", None) is not None
        else index
    )
    name = (
        _optional_attribute(decl, "source_name", None)
        or _optional_attribute(decl, "name", None)
        or f"decl_{index}"
    )
    kind = _hir_decl_kind(decl)
    node = {
        "id": f"hir:{module_name}:decl:{origin}:{name}:{module_order}",
        "kind": kind,
        "name": name,
        "internal_name": _optional_attribute(decl, "name", None),
        "origin_module": origin,
        "module_order": module_order,
        "type": _type_text(
            _optional_attribute(decl, "resolved_type", None)
            or _optional_attribute(decl, "type_annotation", None)
        ),
        "decorators": _simple_names(
            _as_list(_optional_attribute(decl, "decorators", []))
        ),
        "generic_params": _json_safe(
            _optional_attribute(decl, "generic_params", []) or []
        ),
    }
    try:
        params = _optional_attribute(decl, "params", None)
    except AttributeError:
        params = None
    if params is not None:
        node["params"] = [
            {
                "name": _optional_attribute(param, "name", None),
                "type": _type_text(
                    _optional_attribute(param, "resolved_type", None)
                    or _optional_attribute(param, "type_annotation", None)
                ),
            }
            for param in _as_list(params)
        ]
        node["return_type"] = _type_text(_optional_attribute(decl, "return_type", None))
        node["is_overload"] = bool(_optional_attribute(decl, "is_overload", False))
    try:
        members = _optional_attribute(decl, "members", None)
    except AttributeError:
        members = None
    if members is not None:
        member_list = _as_list(members)
        node["member_count"] = len(member_list)
        node["fields"] = [
            _optional_attribute(member, "name", None)
            for member in member_list
            if _hir_decl_kind(member) == "var"
        ]
        node["methods"] = [
            _optional_attribute(member, "source_name", None)
            or _optional_attribute(member, "name", None)
            for member in member_list
            if _hir_decl_kind(member) == "function"
        ]
    import_metadata = _optional_attribute(decl, "import_metadata", None)
    if import_metadata is not None:
        node["resolved_imports"] = _simple_names(
            _as_list(_optional_attribute(import_metadata, "resolved_imports", []))
        )
    return node


def _hir_scope_summary(
    hir_module: object, scope: object
) -> tuple[dict[str, object], list[dict[str, object]]]:
    module_name = _optional_attribute(hir_module, "name", "module")
    scope_id = f"hir:{module_name}:scope:module"
    symbols = _as_mapping(_optional_attribute(scope, "symbols", {}))
    overloads = _as_mapping(_optional_attribute(scope, "overloads", {}))
    node: dict[str, object] = {
        "id": scope_id,
        "kind": "scope",
        "name": "module",
        "symbols": sorted(str(name) for name in symbols),
        "overloads": {
            str(name): _overload_count(candidates)
            for name, candidates in sorted(
                overloads.items(), key=lambda item: str(item[0])
            )
        },
        "overload_kinds": {
            str(name): _optional_attribute(candidates, "kind", None)
            for name, candidates in sorted(
                overloads.items(), key=lambda item: str(item[0])
            )
        },
    }
    edges: list[dict[str, object]] = []
    for name, target in symbols.items():
        target_name = _optional_attribute(
            target, "source_name", None
        ) or _optional_attribute(target, "name", None)
        if target_name:
            edges.append(
                {
                    "from": scope_id,
                    "to": str(target_name),
                    "kind": "binds",
                    "label": str(name),
                }
            )
    return node, edges


def _overload_count(value: object) -> int:
    funcs = _optional_attribute(value, "funcs", None)
    if funcs is not None:
        return _safe_len(funcs, fallback=1)
    return _safe_len(value, fallback=1)


def _snapshot_mir(name: str, mir_module: object, *, level: str) -> dict[str, object]:
    module = {"name": _optional_attribute(mir_module, "name", None)}
    data = _base_snapshot(kind="mir", stage=name, module=module)
    nodes: list[dict[str, object]] = []
    edges: list[dict[str, object]] = []
    functions = _as_list(_optional_attribute(mir_module, "functions", []))
    global_vars = _as_list(_optional_attribute(mir_module, "global_vars", []))
    instruction_count = 0
    block_count = 0
    eh_region_count = 0
    for func in functions:
        module_name = _optional_text(mir_module, "name", "module") or "module"
        function_name = _optional_text(func, "name", "function") or "function"
        func_id = f"mir:{module_name}:func:{function_name}"
        blocks = _as_mapping(_optional_attribute(func, "blocks", {}))
        exception_mode = _optional_attribute(func, "exception_lowering_mode", None)
        uses_legacy_exception_state = _optional_attribute(
            exception_mode, "name", None
        ) == "LEGACY_STATE" and any(
            _optional_attribute(param, "name", None) == "%__cy_legacy_exc_state"
            for param in _as_list(_optional_attribute(func, "params", []))
        )
        nodes.append(
            {
                "id": func_id,
                "kind": "function",
                "name": function_name,
                "param_count": len(_as_list(_optional_attribute(func, "params", []))),
                "return_type": _type_text(
                    _optional_attribute(func, "return_type", None)
                ),
                "uses_explicit_exception_state_abi": uses_legacy_exception_state,
                "exception_lowering_mode": _type_text(exception_mode),
                "personality": _optional_attribute(func, "personality", None),
                "block_count": len(blocks),
                "eh_region_count": len(
                    _as_list(_optional_attribute(func, "eh_regions", []))
                ),
            }
        )
        eh_region_count += len(
            _as_list(_optional_attribute(func, "eh_regions", []))
        )
        for block_label, block in blocks.items():
            block_count += 1
            block_id = f"{func_id}:block:{block_label}"
            instructions = _as_list(_optional_attribute(block, "instructions", []))
            terminator = _optional_attribute(block, "terminator", None)
            instruction_count += len(instructions) + (
                1 if terminator is not None else 0
            )
            nodes.append(
                {
                    "id": block_id,
                    "kind": "basic_block",
                    "name": block_label,
                        "function": function_name,
                    "instruction_count": len(instructions),
                    "terminator": _mir_instr_summary(terminator),
                    "predecessors": list(
                        _as_list(_optional_attribute(block, "predecessors", []))
                    ),
                }
            )
            edges.append({"from": func_id, "to": block_id, "kind": "contains"})
            for pred in _as_list(_optional_attribute(block, "predecessors", [])):
                edges.append(
                    {"from": f"{func_id}:block:{pred}", "to": block_id, "kind": "cfg"}
                )
            if level == "full":
                for idx, instr in enumerate(instructions):
                    instr_id = f"{block_id}:instr:{idx}"
                    instruction_summary = _mir_instr_summary(instr) or {}
                    nodes.append(
                        {
                            "id": instr_id,
                            "kind": "instruction",
                            **instruction_summary,
                        }
                    )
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
            "basic_block": [
                node["id"] for node in nodes if node["kind"] == "basic_block"
            ],
        }
    }
    return data


def _mir_instr_summary(instr: object) -> dict[str, object] | None:
    if instr is None:
        return None
    return {
        "opcode": _optional_attribute(
            _optional_attribute(instr, "opcode", None),
            "name",
            _type_text(_optional_attribute(instr, "opcode", None)),
        ),
        "dest": _mir_var_name(_optional_attribute(instr, "dest", None)),
        "lhs": _mir_operand_summary(_optional_attribute(instr, "lhs", None)),
        "rhs": _mir_operand_summary(_optional_attribute(instr, "rhs", None)),
    }


def _snapshot_llvm_ir(
    name: str, ir: str, *, profiler: _SnapshotArtifactWriter
) -> dict[str, object]:
    artifact = profiler.artifact(name, ir, suffix=".ll", meta={"kind": "llvm-ir"})
    data = _base_snapshot(kind="llvm-ir", stage=name)
    functions = cast(
        list[str],
        re.findall(
            r'^\s*define\b[^\n@]*@"?([^"(\s]+)"?\(', ir, flags=re.MULTILINE
        ),
    )
    declares = cast(
        list[str],
        re.findall(
            r'^\s*declare\b[^\n@]*@"?([^"(\s]+)"?\(', ir, flags=re.MULTILINE
        ),
    )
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
    data["nodes"] = [
        {"id": f"llvm:function:{name}", "kind": "function", "name": name}
        for name in functions
    ]
    data["indexes"] = {"functions": functions, "declarations": declares}
    data["artifacts"] = [artifact]
    return data


def _hir_decl_kind(obj: object) -> str:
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


def _simple_names(values: list[object]) -> list[str]:
    result: list[str] = []
    for value in values:
        name = _optional_attribute(value, "source_name", None) or _optional_attribute(
            value, "name", None
        )
        if name is None:
            name = _type_text(value) or ""
        result.append(str(name))
    return result


def _type_text(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return str(value)
    if isinstance(value, Enum):
        return str(value.name).lower()
    try:
        text = str(value)
    except (TypeError, ValueError, AttributeError):
        text = type(value).__name__
    if re.search(r"<.* object at 0x[0-9a-fA-F]+>", text):
        return type(value).__name__
    return text


def _mir_var_name(value: object) -> str | None:
    if value is None:
        return None
    name = _optional_attribute(value, "name", None)
    return name if isinstance(name, str) else _type_text(value)


def _mir_operand_summary(value: object) -> dict[str, object] | None:
    if value is None:
        return None
    return {
        "kind": _optional_attribute(value, "kind", None),
        "value": _json_safe(_optional_attribute(value, "value", None), max_depth=2),
        "type": _type_text(_optional_attribute(value, "type", None)),
    }


def _json_safe(
    value: object, *, max_depth: int = 4, _seen: set[int] | None = None
) -> object:
    if _seen is None:
        _seen = set()
    if max_depth < 0:
        return {"type": type(value).__name__}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        mapping = cast(Mapping[object, object], value)
        return {
            str(_json_safe(key, max_depth=max_depth - 1, _seen=_seen)): _json_safe(
                item,
                max_depth=max_depth - 1,
                _seen=_seen,
            )
            for key, item in mapping.items()
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        sequence = cast(Iterable[object], value)
        return [
            _json_safe(item, max_depth=max_depth - 1, _seen=_seen)
            for item in sequence
        ]
    if isinstance(value, Enum):
        return str(value.name).lower()
    object_id = id(value)
    if object_id in _seen:
        return {"type": type(value).__name__, "cycle": True}
    _seen.add(object_id)
    try:
        if dataclasses.is_dataclass(value):
            result: dict[str, object] = {"type": type(value).__name__}
            for field in dataclasses.fields(value):
                if field.name.startswith("_"):
                    continue
                item = _optional_attribute(value, field.name, None)
                if callable(item):
                    continue
                result[field.name] = _json_safe(
                    item, max_depth=max_depth - 1, _seen=_seen
                )
            return result
        text = _type_text(value)
        return {"type": type(value).__name__, "text": text}
    finally:
        _seen.discard(object_id)


def _write_json(path: Path, data: Mapping[str, object]) -> None:
    _ = path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _relpath(path: Path, root: Path) -> str:
    return os.path.relpath(path, root)


def _safe_name(value: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-")
    return clean or "snapshot"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


# Public snapshot serialization contract; keep legacy private helpers for compatibility shims.
file_sha256 = _file_sha256
json_safe = _json_safe
now_iso = _now_iso
relpath = _relpath
safe_name = _safe_name
snapshot_hir = _snapshot_hir
snapshot_mir = _snapshot_mir
write_json = _write_json
