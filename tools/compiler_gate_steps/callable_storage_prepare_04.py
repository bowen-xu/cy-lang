"""Stage implementation for a compiler gate."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Protocol

from tools.compiler_gate_probe_contract import COMPILER_GATE_ROOT
from tools.compiler_gate_sources import read_gate_source

__all__: list[str] = []


class _CallableStoragePrepareState(Protocol):
    """Declare the callable-storage gate state read and published by this stage."""

    method_source: Callable[[str, str], str]
    implementation_method_source: Callable[[str, str], str]
    codegen_calls_source: str
    codegen_calls_text: str
    codegen_callable_storage_meta_text: str
    codegen_types_source: str
    codegen_container_dict_text: str
    codegen_container_list_text: str
    codegen_container_set_text: str
    codegen_container_utils_text: str
    codegen_memory_text: str
    codegen_variant_text: str
    codegen_variant_member_direct_access_violations: list[str]
    codegen_tuple_child_metadata_uses_shared_helper: bool
    codegen_variant_member_metadata_uses_shared_helper: bool
    container_cleanup_text: str
    expression_constructors_text: str
    expr_utils_text: str
    iterator_cleanup_payload_source_guard: bool
    mir_cleanup_text: str
    mir_expr_utils_text: str
    mir_functions_source: str
    mir_list_dict_set_child_metadata_sources: tuple[str, ...]
    mir_list_dict_set_child_metadata_raw_checks: dict[str, bool]
    mir_literal_set_child_metadata_raw_shape_check: bool
    mir_ref_array_child_direct_access_violations: list[str]
    mir_ref_array_child_metadata_uses_shared_helpers: bool
    mir_ref_deref_storage_scanner_consumes_recursive_abi: bool
    mir_tuple_child_direct_access_violations: list[str]
    mir_tuple_child_metadata_uses_shared_helper: bool
    mir_variant_member_direct_access_violations: list[str]
    mir_variant_member_metadata_uses_shared_helper: bool
    projected_child_ref_inner_metadata_is_applied: bool
    recursive_child_accessor_external_indexing_removed: bool
    recursive_child_accessor_external_violations: list[str]
    recursive_child_accessor_is_centralized: bool
    ref_literal_storage_abi_source_guard: bool
    variant_codegen_text: str
    variant_runtime_lifecycle_wrapper_key_uses_member_abi: bool
    variant_selected_member_source_guard: bool
    dict_items_ref_inner_metadata_sources: tuple[str, ...]
    dict_items_preserves_value_ref_inner_metadata: bool
    codegen_array_element_metadata_sources: tuple[str, ...]
    codegen_array_element_metadata_raw_checks: dict[str, bool]
    codegen_set_element_metadata_sources: tuple[str, ...]
    codegen_set_element_metadata_raw_checks: dict[str, bool]
    codegen_list_dict_child_metadata_sources: tuple[str, ...]
    codegen_list_dict_child_metadata_raw_checks: dict[str, bool]
    callable_storage_abi_text: str


def run(state: _CallableStoragePrepareState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    state.mir_list_dict_set_child_metadata_sources = (
        "cyc/mir/expression_constructors.py",
        "cyc/mir/dict_views.py",
        "cyc/mir/hash_iterator_loops.py",
        "cyc/mir/hash_loops.py",
        "cyc/mir/list_index_loops.py",
        "cyc/mir/list_iterator_loops.py",
        "cyc/mir/lvalues.py",
    )
    mir_list_dict_set_child_metadata_raw_checks: dict[str, bool] = {}
    state.mir_list_dict_set_child_metadata_raw_checks = mir_list_dict_set_child_metadata_raw_checks
    for source_name in state.mir_list_dict_set_child_metadata_sources:
        source_text = read_gate_source(COMPILER_GATE_ROOT, source_name)
        mir_list_dict_set_child_metadata_raw_checks[source_name] = any(
            "_callable_storage_child_abi(" in line
            and "_clean_callable_storage_child_abi(" not in line
            and ('"list"' in line or '"dict_value"' in line or '"set"' in line)
            for line in source_text.splitlines()
        ) or any(
            marker in source_text
            for marker in ('child("list")', 'child("dict_value")', 'child("set")')
        )
    state.expression_constructors_text = read_gate_source(
        COMPILER_GATE_ROOT, "cyc/mir/expression_constructors.py"
    )
    state.mir_cleanup_text = read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/cleanup.py")
    state.container_cleanup_text = read_gate_source(
        COMPILER_GATE_ROOT, "cyc/codegen/container_cleanup.py"
    )
    state.variant_codegen_text = read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/variant.py")
    state.mir_literal_set_child_metadata_raw_shape_check = (
        'set_callable_storage_abi.kind == "set"' in state.expression_constructors_text
        or "set_callable_storage_abi.children" in state.expression_constructors_text
    )
    state.ref_literal_storage_abi_source_guard = (
        "if isinstance(typ, (HirRefType, HirCrefType)):" in state.expression_constructors_text
        and "HirRefExpr, HirCrefExpr" in state.expression_constructors_text
        and ("return CallableStorageAbi.ref(child)" in state.expression_constructors_text)
    )
    state.iterator_cleanup_payload_source_guard = (
        "_iterator_container_free_callable_metadata" in state.mir_cleanup_text
        and "IteratorFreePayload(" in state.mir_cleanup_text
        and "callable_metadata=self._iterator_container_free_callable_metadata("
        in state.mir_cleanup_text
        and ("def _container_free_kwargs_from_meta" in state.container_cleanup_text)
        and ("_container_free_kwargs_from_meta(metadata)" in state.container_cleanup_text)
    )
    state.variant_selected_member_source_guard = all(
        token in state.variant_codegen_text
        for token in (
            "selected_member_storage_abi",
            'metadata.get("callable_storage_abi")',
            'metadata.get("callable_abi")',
            "clean_callable_storage_abi_for_type(",
        )
    )
    state.expr_utils_text = read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/expr_utils.py")
    state.projected_child_ref_inner_metadata_is_applied = all(
        pattern in state.expr_utils_text
        for pattern in (
            "elem_ref_inner_callable_abi=self._ref_inner_callable_abi_for_storage_abi(",
            "value_ref_inner_callable_abi=self._ref_inner_callable_abi_for_storage_abi(",
            'metadata.get("elem_ref_inner_callable_abi")',
            'metadata.get("value_ref_inner_callable_abi")',
        )
    ) and (
        'target.callable_storage_abi = metadata.get("callable_storage_abi")'
        in state.expr_utils_text
        or 'target.callable_storage_abi = typed_metadata.get("callable_storage_abi")'
        in state.expr_utils_text
    )
    state.dict_items_ref_inner_metadata_sources = (
        "cyc/mir/dict_views.py",
        "cyc/mir/dict_view_iterator_loops.py",
    )
    state.dict_items_preserves_value_ref_inner_metadata = all(
        "tuple_elem_ref_inner_callable_abis" in (COMPILER_GATE_ROOT / source).read_text()
        and 'value_metadata.get("value_ref_inner_callable_abi")'
        in (COMPILER_GATE_ROOT / source).read_text()
        for source in state.dict_items_ref_inner_metadata_sources
    )
    state.codegen_array_element_metadata_sources = (
        "cyc/codegen/objects.py",
        "cyc/codegen/container_list.py",
    )
    codegen_array_element_metadata_raw_checks: dict[str, bool] = {}
    state.codegen_array_element_metadata_raw_checks = codegen_array_element_metadata_raw_checks
    for source_name in state.codegen_array_element_metadata_sources:
        source_text = read_gate_source(COMPILER_GATE_ROOT, source_name)
        codegen_array_element_metadata_raw_checks[source_name] = (
            any(
                "child_callable_storage_abi(" in line and '"array"' in line
                for line in source_text.splitlines()
            )
            or "_array_element_callable_storage_abi" in source_text
        )
    state.codegen_set_element_metadata_sources = (
        "cyc/codegen/calls.py",
        "cyc/codegen/container_cleanup.py",
        "cyc/codegen/container_set.py",
        "cyc/codegen/memory.py",
    )
    codegen_set_element_metadata_raw_checks: dict[str, bool] = {}
    state.codegen_set_element_metadata_raw_checks = codegen_set_element_metadata_raw_checks
    for source_name in state.codegen_set_element_metadata_sources:
        source_text = read_gate_source(COMPILER_GATE_ROOT, source_name)
        codegen_set_element_metadata_raw_checks[source_name] = any(
            "child_callable_storage_abi(" in line and '"set"' in line
            for line in source_text.splitlines()
        )
    state.codegen_list_dict_child_metadata_sources = (
        "cyc/codegen/calls.py",
        "cyc/codegen/container_cleanup.py",
        "cyc/codegen/container_dict.py",
        "cyc/codegen/container_list.py",
        "cyc/codegen/memory.py",
    )
    codegen_list_dict_child_metadata_raw_checks: dict[str, bool] = {}
    state.codegen_list_dict_child_metadata_raw_checks = codegen_list_dict_child_metadata_raw_checks
    for source_name in state.codegen_list_dict_child_metadata_sources:
        source_text = read_gate_source(COMPILER_GATE_ROOT, source_name)
        codegen_list_dict_child_metadata_raw_checks[source_name] = any(
            "child_callable_storage_abi(" in line and ('"list"' in line or '"dict_value"' in line)
            for line in source_text.splitlines()
        )
    state.codegen_callable_storage_meta_text = (
        COMPILER_GATE_ROOT / "cyc/codegen/callable_storage_meta.py"
    ).read_text()
    codegen_callable_storage_projection_text = (
        COMPILER_GATE_ROOT / "cyc/codegen/callable_storage_projection.py"
    ).read_text(encoding="utf-8")
    state.codegen_calls_text = state.codegen_calls_source
    state.codegen_container_dict_text = read_gate_source(
        COMPILER_GATE_ROOT, "cyc/codegen/container_dict.py"
    )
    state.codegen_container_list_text = read_gate_source(
        COMPILER_GATE_ROOT, "cyc/codegen/container_list.py"
    )
    state.codegen_container_set_text = read_gate_source(
        COMPILER_GATE_ROOT, "cyc/codegen/container_set.py"
    )
    state.codegen_container_utils_text = read_gate_source(
        COMPILER_GATE_ROOT, "cyc/codegen/container_utils.py"
    )
    state.codegen_memory_text = read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/memory.py")
    state.codegen_variant_text = read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/variant.py")
    state.callable_storage_abi_text = (
        COMPILER_GATE_ROOT / "cyc/mir/callable_storage_abi.py"
    ).read_text()
    state.mir_expr_utils_text = read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/expr_utils.py")
    state.recursive_child_accessor_is_centralized = (
        "def child(self, expected_kind: str)" in state.callable_storage_abi_text
        and "child_callable_storage_abi(" in state.codegen_callable_storage_meta_text
        and ("abi.child(expected_kind)" in state.mir_expr_utils_text)
    )
    recursive_child_accessor_external_violations: list[str] = []
    state.recursive_child_accessor_external_violations = (
        recursive_child_accessor_external_violations
    )
    for source_root in ("cyc/codegen", "cyc/mir"):
        for source_path in sorted((COMPILER_GATE_ROOT / source_root).rglob("*.py")):
            relative_path = source_path.relative_to(COMPILER_GATE_ROOT).as_posix()
            if relative_path == "cyc/mir/callable_storage_abi.py":
                continue
            if re.search(
                "\\.children\\b|getattr\\([^)]*,\\s*[\\\"']children[\\\"']",
                source_path.read_text(encoding="utf-8"),
            ):
                recursive_child_accessor_external_violations.append(relative_path)
    state.recursive_child_accessor_external_indexing_removed = (
        not recursive_child_accessor_external_violations
    )
    mir_tuple_child_direct_access_violations: list[str] = []
    state.mir_tuple_child_direct_access_violations = mir_tuple_child_direct_access_violations
    for source_path in sorted((COMPILER_GATE_ROOT / "cyc/mir").rglob("*.py")):
        relative_path = source_path.relative_to(COMPILER_GATE_ROOT).as_posix()
        if relative_path in {
            "cyc/mir/callable_storage_abi.py",
            "cyc/mir/expr_utils.py",
            "cyc/mir/function_field_callable_metadata.py",
            "cyc/mir/function_module_tables.py",
        } or relative_path.startswith("cyc/mir/expression_"):
            continue
        source_text = source_path.read_text(encoding="utf-8")
        if 'child_at("tuple"' in source_text or 'children_for("tuple")' in source_text:
            mir_tuple_child_direct_access_violations.append(relative_path)
    state.mir_tuple_child_metadata_uses_shared_helper = (
        "def _tuple_child_callable_storage_abi(" in state.mir_expr_utils_text
        and "def _tuple_child_callable_storage_abis(" in state.mir_expr_utils_text
        and ("def _callable_storage_has_child_coverage(" in state.mir_expr_utils_text)
        and (
            'return tuple_callable_storage_abi.child_at("tuple", index)'
            in state.mir_expr_utils_text
        )
        and (not mir_tuple_child_direct_access_violations)
        and (
            "def _tuple_child_callable_storage_abi("
            not in read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/expression_constructors.py")
        )
    )
    mir_variant_member_direct_access_violations: list[str] = []
    state.mir_variant_member_direct_access_violations = mir_variant_member_direct_access_violations
    for source_path in sorted((COMPILER_GATE_ROOT / "cyc/mir").rglob("*.py")):
        relative_path = source_path.relative_to(COMPILER_GATE_ROOT).as_posix()
        if relative_path in {
            "cyc/mir/callable_storage_abi.py",
            "cyc/mir/expr_utils.py",
        } or relative_path.startswith("cyc/mir/expression_"):
            continue
        source_text = source_path.read_text(encoding="utf-8")
        if 'child_at("variant"' in source_text or 'children_for("variant")' in source_text:
            mir_variant_member_direct_access_violations.append(relative_path)
    codegen_variant_member_direct_access_violations: list[str] = []
    state.codegen_variant_member_direct_access_violations = (
        codegen_variant_member_direct_access_violations
    )
    for source_path in sorted((COMPILER_GATE_ROOT / "cyc/codegen").rglob("*.py")):
        relative_path = source_path.relative_to(COMPILER_GATE_ROOT).as_posix()
        if relative_path == "cyc/codegen/callable_storage_meta.py":
            continue
        if 'child_at("variant"' in source_path.read_text(encoding="utf-8"):
            codegen_variant_member_direct_access_violations.append(relative_path)
    state.mir_variant_member_metadata_uses_shared_helper = (
        "def _variant_member_callable_storage_abi(" in state.mir_expr_utils_text
        and "def _variant_member_callable_storage_abis(" in state.mir_expr_utils_text
        and ("def _callable_storage_has_child_coverage(" in state.mir_expr_utils_text)
        and (
            'return variant_callable_storage_abi.child_at("variant", index)'
            in state.mir_expr_utils_text
        )
        and (not mir_variant_member_direct_access_violations)
    )
    mir_ref_array_child_direct_access_violations: list[str] = []
    state.mir_ref_array_child_direct_access_violations = (
        mir_ref_array_child_direct_access_violations
    )
    for source_path in sorted((COMPILER_GATE_ROOT / "cyc/mir").rglob("*.py")):
        relative_path = source_path.relative_to(COMPILER_GATE_ROOT).as_posix()
        if relative_path in {
            "cyc/mir/callable_storage_abi.py",
            "cyc/mir/expr_utils.py",
            "cyc/mir/function_module_tables.py",
        } or relative_path.startswith("cyc/mir/expression_"):
            continue
        source_text = source_path.read_text(encoding="utf-8")
        if 'child("ref")' in source_text or 'child("array")' in source_text:
            mir_ref_array_child_direct_access_violations.append(relative_path)
    state.mir_ref_array_child_metadata_uses_shared_helpers = (
        "def _ref_inner_callable_storage_abi(" in state.mir_expr_utils_text
        and "def _array_element_callable_storage_abi(" in state.mir_expr_utils_text
        and (
            'return self._callable_storage_child_abi(ref_callable_storage_abi, "ref")'
            in state.mir_expr_utils_text
        )
        and (
            'return self._callable_storage_child_abi(array_callable_storage_abi, "array")'
            in state.mir_expr_utils_text
        )
        and (not mir_ref_array_child_direct_access_violations)
    )
    state.mir_ref_deref_storage_scanner_consumes_recursive_abi = (
        "def _expr_is_clean_ref_callable_storage_deref(" in state.mir_functions_source
        and "callee_inner_abi.describe() == result_abi.describe()" in state.mir_functions_source
        and (
            'self._expr_is_clean_ref_callable_storage_deref(expr, "list")'
            in state.method_source(state.mir_functions_source, "_expr_is_clean_callable_list_value")
        )
        and (
            'self._expr_is_clean_ref_callable_storage_deref(expr, "dict_value")'
            in state.method_source(state.mir_functions_source, "_expr_is_clean_callable_dict_value")
        )
        and (
            'self._expr_is_clean_ref_callable_storage_deref(expr, "tuple")'
            in state.method_source(
                state.mir_functions_source, "_expr_is_clean_callable_tuple_value"
            )
        )
        and (
            'self._expr_is_clean_ref_callable_storage_deref(expr, "set")'
            in state.method_source(state.mir_functions_source, "_expr_is_clean_callable_set_value")
        )
    )
    state.codegen_tuple_child_metadata_uses_shared_helper = (
        "def tuple_child_callable_storage_metadata(" in state.codegen_callable_storage_meta_text
        and "tuple_child_callable_storage_metadata(" in state.codegen_types_source
        and ("tuple_child_callable_storage_metadata(" in state.codegen_memory_text)
        and ('child_at("tuple", index)' not in state.codegen_types_source)
        and ('child_at("tuple", index)' not in state.codegen_memory_text)
        and ("elem_callable_abis[index]" not in state.codegen_types_source)
        and ("elem_tuple_elem_callable_abis[index]" not in state.codegen_types_source)
        and ("elem_ref_inner_callable_abis[index]" not in state.codegen_types_source)
        and ("tuple_elem_callable_abis[index]" not in state.codegen_memory_text)
    )
    state.codegen_variant_member_metadata_uses_shared_helper = (
        "def variant_member_callable_storage_abi(" in codegen_callable_storage_projection_text
        and "def variant_member_callable_storage_abis(" in codegen_callable_storage_projection_text
        and (
            "variant_instruction_metadata(" in state.codegen_variant_text
            or "variant_member_callable_storage_abi(" in state.codegen_variant_text
        )
        and (
            "variant_member_callable_storage_abi" in state.codegen_callable_storage_meta_text
            and "variant_member_callable_storage_abis" in state.codegen_callable_storage_meta_text
        )
        and (not state.codegen_variant_member_direct_access_violations)
        and ('children_for("variant")' not in state.codegen_container_utils_text)
        and ('children_for("variant")' not in state.codegen_variant_text)
        and ("member_callable_storage_abis[index]" not in state.codegen_container_utils_text)
        and ("member_callable_storage_abis[index]" not in state.codegen_variant_text)
        and ("member_callable_storage_abis[member_index]" not in state.codegen_variant_text)
    )
    state.variant_runtime_lifecycle_wrapper_key_uses_member_abi = (
        "def _variant_member_abi_suffix(" in state.codegen_container_utils_text
        and "def _hash_type_key(" in state.codegen_container_utils_text
        and (
            "abi_identity_hash(raw_text)"
            in state.method_source(state.codegen_container_utils_text, "_hash_type_key")
        )
        and (
            "abi.describe() if abi is not None else None"
            in state.method_source(state.codegen_container_utils_text, "_variant_member_abi_suffix")
        )
        and (
            "abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)"
            in state.implementation_method_source(
                state.codegen_container_utils_text, "_hash_wrapper_for_variant"
            )
        )
        and (
            "abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)"
            in state.implementation_method_source(
                state.codegen_container_utils_text, "_eq_wrapper_for_variant"
            )
        )
        and (
            "abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)"
            in state.implementation_method_source(
                state.codegen_container_utils_text, "_dtor_wrapper_for_variant"
            )
        )
        and (
            'abi_suffix = "_clean" if member_callable_storage_abis is not None else ""'
            not in state.codegen_container_utils_text
        )
    )
