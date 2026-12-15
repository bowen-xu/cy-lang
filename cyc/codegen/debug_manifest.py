"""Build and serialize the ``.cy-debug.json`` debug sidecar manifest consumed by Cy DAP."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from cyc.codegen.variant_codegen_contracts import normalize_variant_type
from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.source_location import SYNTHETIC_SOURCE_SPAN, SourceSpan
from cyc.hir.type_identity import format_cy_source_type_with_classes
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.function_contract import MODULE_INIT_FUNCTION_NAME
from cyc.mir.ir import MirFunction, MirGlobalVar, MirModule

__all__: list[str] = [
    "CyDebugManifest",
    "DebugClassManifest",
    "DebugFieldManifest",
    "DebugFunctionManifest",
    "DebugGlobalManifest",
    "build_cy_debug_manifest",
    "function_display_name",
    "function_has_user_debug_span",
    "function_is_internal_helper",
    "stable_exception_type_id",
]


def stable_exception_type_id(name: str) -> int:
    """Compute the stable 63-bit integer ID for a builtin exception per MIR exception type numbering rules."""

    result = 1469598103934665603
    for ch in name:
        result ^= ord(ch)
        result *= 1099511628211
        result &= 0x7FFFFFFFFFFFFFFF
    return result


def function_has_user_debug_span(function: MirFunction) -> bool:
    """Checks whether the MIR function contains any non-synthetic user source locations."""

    if (
        function.debug_span is not None
        and not function.debug_span.is_synthetic
    ):
        return True
    for block in function.blocks.values():
        for instr in block.instructions:
            span = function.debug_span_for(instr)
            if span is not None and not span.is_synthetic:
                return True
        term_span = function.debug_span_for(block.terminator)
        if term_span is not None and not term_span.is_synthetic:
            return True
    return False


def function_first_user_span(function: MirFunction) -> SourceSpan | None:
    """Returns the function's declaration source span or the first non-synthetic source span in its body."""

    if (
        function.debug_span is not None
        and not function.debug_span.is_synthetic
    ):
        return function.debug_span
    for block in function.blocks.values():
        for instr in block.instructions:
            span = function.debug_span_for(instr)
            if span is not None and span != SYNTHETIC_SOURCE_SPAN and not span.is_synthetic:
                return span
        term_span = function.debug_span_for(block.terminator)
        if (
            term_span is not None
            and term_span != SYNTHETIC_SOURCE_SPAN
            and not term_span.is_synthetic
        ):
            return term_span
    return None


def function_is_internal_helper(function: MirFunction) -> bool:
    """Checks whether the function is an internal compiler helper that should be hidden by default from debugger call stacks."""

    if function.is_external_declaration:
        return True
    if function.name == MODULE_INIT_FUNCTION_NAME:
        return not function_has_user_debug_span(function)
    if function.is_entrypoint:
        return False
    return function.is_synthetic_helper


def function_display_name(function: MirFunction) -> str:
    """Restores the MIR function to the human-readable Cy name expected in call stacks."""

    if function.name == MODULE_INIT_FUNCTION_NAME:
        return "<module>"
    base_name = function.source_name or function.name
    if function.is_entrypoint and (
        base_name in {"", "__cy_entry_main", MODULE_INIT_FUNCTION_NAME}
        or function.debug_span is None
        or function.debug_span.is_synthetic
    ):
        return "<module>"
    if function.owner_type_name:
        return f"{function.owner_type_name}.{base_name}"
    return base_name


@dataclass(frozen=True, slots=True)
class DebugFieldManifest:
    """Describes a single field's name and Cy type spelling in a class instance layout."""

    name: str
    cy_type: str

    def to_json_dict(self) -> dict[str, object]:
        """Converts to a JSON-serializable dictionary."""

        return {"name": self.name, "cy_type": self.cy_type}


@dataclass(frozen=True, slots=True)
class DebugClassManifest:
    """Describes the base class list and ordered field layout of a single Cy class."""

    name: str
    bases: tuple[str, ...]
    fields: tuple[DebugFieldManifest, ...]

    def to_json_dict(self) -> dict[str, object]:
        """Converts to a JSON-serializable dictionary."""

        return {
            "name": self.name,
            "bases": list(self.bases),
            "fields": [item.to_json_dict() for item in self.fields],
        }


@dataclass(frozen=True, slots=True)
class DebugGlobalManifest:
    """Describes the symbol and source-level Cy type spelling of a module-level global variable."""

    name: str
    symbol: str
    cy_type: str

    def to_json_dict(self) -> dict[str, object]:
        """Converts to a JSON-serializable dictionary."""

        return {
            "name": self.name,
            "symbol": self.symbol,
            "cy_type": self.cy_type,
        }


@dataclass(frozen=True, slots=True)
class DebugFunctionManifest:
    """Describes the symbol mapping, source locations, and local variable Cy type table of a compiled function."""

    abi_name: str
    display_name: str
    source_path: str | None
    line: int
    is_internal: bool
    is_entrypoint: bool
    owner_type_name: str | None
    return_type: str
    params: tuple[str, ...]
    locals: Mapping[str, str]

    def to_json_dict(self) -> dict[str, object]:
        """Converts to a JSON-serializable dictionary."""

        return {
            "abi_name": self.abi_name,
            "display_name": self.display_name,
            "source_path": self.source_path,
            "line": self.line,
            "is_internal": self.is_internal,
            "is_entrypoint": self.is_entrypoint,
            "owner_type_name": self.owner_type_name,
            "return_type": self.return_type,
            "params": list(self.params),
            "locals": dict(self.locals),
        }


@dataclass(frozen=True, slots=True)
class CyDebugManifest:
    """Aggregates the complete debug type and symbol sidecar manifest produced by a ``cy build -g`` invocation."""

    entry_source_path: str
    object_paths: tuple[str, ...]
    functions: Mapping[str, DebugFunctionManifest]
    globals: Mapping[str, DebugGlobalManifest]
    classes: Mapping[str, DebugClassManifest]
    variants: Mapping[str, tuple[str, ...]]
    exceptions: Mapping[str, str]
    schema_version: int = 1

    def with_object_paths(self, object_paths: Sequence[str]) -> CyDebugManifest:
        """Returns a new manifest copy with the persisted ``.o`` path list updated."""

        return CyDebugManifest(
            entry_source_path=self.entry_source_path,
            object_paths=tuple(os.path.abspath(p) for p in object_paths),
            functions=self.functions,
            globals=self.globals,
            classes=self.classes,
            variants=self.variants,
            exceptions=self.exceptions,
            schema_version=self.schema_version,
        )

    def to_json_dict(self) -> dict[str, object]:
        """Serializes to a JSON dictionary structure."""

        return {
            "schema_version": self.schema_version,
            "entry_source_path": self.entry_source_path,
            "object_paths": list(self.object_paths),
            "functions": {
                key: item.to_json_dict() for key, item in self.functions.items()
            },
            "globals": {
                key: item.to_json_dict() for key, item in self.globals.items()
            },
            "classes": {
                key: item.to_json_dict() for key, item in self.classes.items()
            },
            "variants": {key: list(members) for key, members in self.variants.items()},
            "exceptions": dict(self.exceptions),
        }

    def write_json(self, output_path: str) -> str:
        """Writes the sidecar manifest to disk in UTF-8 JSON format."""

        abs_output = os.path.abspath(output_path)
        parent = os.path.dirname(abs_output)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(abs_output, "w", encoding="utf-8") as handle:
            json.dump(self.to_json_dict(), handle, ensure_ascii=False, indent=2, sort_keys=True)
            _ = handle.write("\n")
        return abs_output


def _collect_variants(
    hir_type: HirType | None,
    variants_out: dict[str, tuple[str, ...]],
    class_map: Mapping[str, HirClass],
    seen_classes: set[str] | None = None,
) -> None:
    """Recursively walks the HIR type tree and registers the runtime tag member tables of all variant / union types into a dictionary."""

    if hir_type is None:
        return
    if seen_classes is None:
        seen_classes = set()
    if is_variant_family_type(hir_type):
        normalized = normalize_variant_type(hir_type)
        member_spellings = tuple(
            format_cy_source_type_with_classes(m, class_map)
            for m in normalized.members
        )
        variants_out[format_cy_source_type_with_classes(hir_type, class_map)] = (
            member_spellings
        )
        variants_out[" | ".join(member_spellings)] = member_spellings
        for member in normalized.members:
            _collect_variants(member, variants_out, class_map, seen_classes)
        return
    if isinstance(hir_type, HirUnresolvedType):
        cls = class_map.get(hir_type.name)
        if cls is not None and cls.generic_type_args and cls.name not in seen_classes:
            seen_classes.add(cls.name)
            for arg in cls.generic_type_args:
                _collect_variants(arg, variants_out, class_map, seen_classes)
        return
    if isinstance(
        hir_type,
        (HirRefType, HirCrefType, HirConstType, HirListType, HirSetType, HirArrayType),
    ):
        _collect_variants(hir_type.inner, variants_out, class_map, seen_classes)
        return
    if isinstance(hir_type, HirDictType):
        _collect_variants(hir_type.key, variants_out, class_map, seen_classes)
        _collect_variants(hir_type.value, variants_out, class_map, seen_classes)
        return
    if isinstance(hir_type, HirTupleType):
        for elem in hir_type.elements:
            _collect_variants(elem, variants_out, class_map, seen_classes)


def build_cy_debug_manifest(
    mir: MirModule,
    *,
    entry_source_path: str,
    classes: Sequence[HirClass],
    ordered_class_field_names: Callable[[HirClass], list[str]],
    ordered_class_field_types: Callable[[HirClass], list[HirType | None]],
    object_paths: Sequence[str] = (),
) -> CyDebugManifest:
    """Extracts the complete debug metadata manifest from lowered MIR and the class declaration context."""

    abs_entry = os.path.abspath(entry_source_path)
    variants: dict[str, tuple[str, ...]] = {}
    class_map: dict[str, HirClass] = {cls.name: cls for cls in classes}

    class_manifests: dict[str, DebugClassManifest] = {}
    for cls in classes:
        if cls.provenance.is_std_prelude:
            continue
        field_names = ordered_class_field_names(cls)
        field_types = ordered_class_field_types(cls)
        fields: list[DebugFieldManifest] = []
        for idx, field_name in enumerate(field_names):
            field_hir_type = field_types[idx] if idx < len(field_types) else None
            _collect_variants(field_hir_type, variants, class_map)
            fields.append(
                DebugFieldManifest(
                    name=field_name,
                    cy_type=format_cy_source_type_with_classes(
                        field_hir_type, class_map
                    ),
                )
            )
        bases = (
            tuple(
                format_cy_source_type_with_classes(base, class_map)
                for base in cls.base_types
            )
            if cls.base_types
            else (
                (format_cy_source_type_with_classes(cls.base_type, class_map),)
                if cls.base_type
                else ()
            )
        )
        class_manifests[cls.name] = DebugClassManifest(
            name=cls.name,
            bases=bases,
            fields=tuple(fields),
        )

    global_manifests: dict[str, DebugGlobalManifest] = {}
    for gvar in mir.global_vars:
        if _should_skip_global(gvar):
            continue
        g_type = gvar.type if isinstance(gvar.type, HirType) else None
        _collect_variants(g_type, variants, class_map)
        global_manifests[gvar.symbol] = DebugGlobalManifest(
            name=gvar.name,
            symbol=gvar.symbol,
            cy_type=format_cy_source_type_with_classes(g_type, class_map),
        )

    function_manifests: dict[str, DebugFunctionManifest] = {}
    for func in mir.functions:
        if func.is_external_declaration:
            continue
        _collect_variants(func.return_type, variants, class_map)
        first_span = function_first_user_span(func)
        line = first_span.start.line if first_span is not None else 0
        src_path = (
            os.path.abspath(func.debug_source_path)
            if func.debug_source_path
            else (abs_entry if not function_is_internal_helper(func) else None)
        )
        param_names = func.debug_user_param_names
        local_types: dict[str, str] = {}
        for local_name, slot in func.debug_local_slots.items():
            slot_hir_type = slot.type if isinstance(slot.type, HirType) else None
            _collect_variants(slot_hir_type, variants, class_map)
            if (
                local_name == "self"
                and func.binds_receiver
                and func.owner_type_name
            ):
                local_types[local_name] = func.owner_type_name
            elif slot_hir_type is not None:
                local_types[local_name] = format_cy_source_type_with_classes(
                    slot_hir_type, class_map
                )
            elif slot.type_hint:
                local_types[local_name] = slot.type_hint
            else:
                local_types[local_name] = "int64"

        function_manifests[func.name] = DebugFunctionManifest(
            abi_name=func.name,
            display_name=function_display_name(func),
            source_path=src_path,
            line=line,
            is_internal=function_is_internal_helper(func),
            is_entrypoint=func.is_entrypoint,
            owner_type_name=func.owner_type_name,
            return_type=format_cy_source_type_with_classes(
                func.return_type, class_map
            ),
            params=param_names,
            locals=local_types,
        )

    exceptions: dict[str, str] = {}
    for exc_name in sorted(BUILTIN_EXCEPTIONS):
        exc_id = stable_exception_type_id(exc_name)
        exceptions[f"{exc_id:d}"] = exc_name

    return CyDebugManifest(
        entry_source_path=abs_entry,
        object_paths=tuple(os.path.abspath(p) for p in object_paths),
        functions=function_manifests,
        globals=global_manifests,
        classes=class_manifests,
        variants=variants,
        exceptions=exceptions,
    )


def _should_skip_global(global_var: MirGlobalVar) -> bool:
    """Filters external module global references (internal reserved symbols are already excluded uniformly in ``cyc.mir.globals``)."""

    return global_var.is_external_declaration
