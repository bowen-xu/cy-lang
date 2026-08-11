from __future__ import annotations

import re
from typing import Any


def run(state: Any) -> Any:
    state.mir_list_dict_set_child_metadata_sources = (
        "cyc/mir/expression_constructors.py",
        "cyc/mir/dict_views.py",
        "cyc/mir/functions.py",
        "cyc/mir/hash_iterator_loops.py",
        "cyc/mir/hash_loops.py",
        "cyc/mir/list_index_loops.py",
        "cyc/mir/list_iterator_loops.py",
        "cyc/mir/lvalues.py",
    )
    state.mir_list_dict_set_child_metadata_raw_checks: dict[str, bool] = {}
    for state.source in state.mir_list_dict_set_child_metadata_sources:
        state.text = _read_gate_source(ROOT, state.source)
        state.mir_list_dict_set_child_metadata_raw_checks[state.source] = any(
            (
                "_callable_storage_child_abi(" in line
                and "_clean_callable_storage_child_abi(" not in line
                and ('"list"' in line or '"dict_value"' in line or '"set"' in line)
                for line in state.text.splitlines()
            )
        ) or any(
            (
                marker in state.text
                for marker in ('child("list")', 'child("dict_value")', 'child("set")')
            )
        )
    state.expression_constructors_text = _read_gate_source(
        ROOT, "cyc/mir/expression_constructors.py"
    )
    state.mir_cleanup_text = _read_gate_source(ROOT, "cyc/mir/cleanup.py")
    state.container_cleanup_text = _read_gate_source(
        ROOT, "cyc/codegen/container_cleanup.py"
    )
    state.variant_codegen_text = _read_gate_source(ROOT, "cyc/codegen/variant.py")
    state.mir_literal_set_child_metadata_raw_shape_check = (
        'set_callable_storage_abi.kind == "set"' in state.expression_constructors_text
        or "set_callable_storage_abi.children" in state.expression_constructors_text
    )
    state.ref_literal_storage_abi_source_guard = (
        "if isinstance(typ, (HirRefType, HirCrefType)):"
        in state.expression_constructors_text
        and "isinstance(expr, (HirRefExpr, HirCrefExpr))"
        in state.expression_constructors_text
        and (
            "return CallableStorageAbi.ref(child)" in state.expression_constructors_text
        )
    )
    state.iterator_cleanup_payload_source_guard = (
        "_iterator_container_free_callable_metadata" in state.mir_cleanup_text
        and "IteratorFreePayload(" in state.mir_cleanup_text
        and "callable_metadata=self._iterator_container_free_callable_metadata("
        in state.mir_cleanup_text
        and ("def _container_free_kwargs_from_meta" in state.container_cleanup_text)
        and (
            "_container_free_kwargs_from_meta(metadata)"
            in state.container_cleanup_text
        )
    )
    state.variant_selected_member_source_guard = (
        'selected_member_storage_abi = meta.get("callable_storage_abi")'
        in state.variant_codegen_text
        and 'if selected_member_storage_abi is None and meta.get("callable_abi") == "clean":'
        in state.variant_codegen_text
        and (
            "selected_member_storage_abi = clean_callable_storage_abi_for_type(value_type)"
            in state.variant_codegen_text
        )
    )
    state.expr_utils_text = _read_gate_source(ROOT, "cyc/mir/expr_utils.py")
    state.projected_child_ref_inner_metadata_is_applied = all(
        (
            pattern in state.expr_utils_text
            for pattern in (
                'metadata["elem_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(elem_storage_abi)',
                'metadata["value_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(value_storage_abi)',
                'metadata["callable_storage_abi"] = elem_storage_abi',
                'metadata["callable_storage_abi"] = value_storage_abi',
                'target.callable_storage_abi = metadata.get("callable_storage_abi")',
                'or metadata.get("elem_ref_inner_callable_abi")',
                'or metadata.get("value_ref_inner_callable_abi")',
                '"elem_ref_inner_callable_abi",',
                'elem_ref_inner_callable_abi=metadata.get("elem_ref_inner_callable_abi")',
                '"value_ref_inner_callable_abi",',
                'value_ref_inner_callable_abi=metadata.get("value_ref_inner_callable_abi")',
            )
        )
    )
    state.dict_items_ref_inner_metadata_sources = (
        "cyc/mir/dict_views.py",
        "cyc/mir/dict_view_iterator_loops.py",
    )
    state.dict_items_preserves_value_ref_inner_metadata = all(
        (
            "tuple_elem_ref_inner_callable_abis" in (ROOT / source).read_text()
            and 'value_metadata.get("value_ref_inner_callable_abi")'
            in (ROOT / source).read_text()
            for source in state.dict_items_ref_inner_metadata_sources
        )
    )
    state.codegen_array_element_metadata_sources = (
        "cyc/codegen/objects.py",
        "cyc/codegen/container_list.py",
    )
    state.codegen_array_element_metadata_raw_checks: dict[str, bool] = {}
    for state.source in state.codegen_array_element_metadata_sources:
        state.text = _read_gate_source(ROOT, state.source)
        state.codegen_array_element_metadata_raw_checks[state.source] = (
            any(
                (
                    "child_callable_storage_abi(" in line and '"array"' in line
                    for line in state.text.splitlines()
                )
            )
            or "_array_element_callable_storage_abi" in state.text
        )
    state.codegen_set_element_metadata_sources = (
        "cyc/codegen/calls.py",
        "cyc/codegen/container_cleanup.py",
        "cyc/codegen/container_set.py",
        "cyc/codegen/memory.py",
    )
    state.codegen_set_element_metadata_raw_checks: dict[str, bool] = {}
    for state.source in state.codegen_set_element_metadata_sources:
        state.text = _read_gate_source(ROOT, state.source)
        state.codegen_set_element_metadata_raw_checks[state.source] = any(
            (
                "child_callable_storage_abi(" in line and '"set"' in line
                for line in state.text.splitlines()
            )
        )
    state.codegen_list_dict_child_metadata_sources = (
        "cyc/codegen/calls.py",
        "cyc/codegen/container_cleanup.py",
        "cyc/codegen/container_dict.py",
        "cyc/codegen/container_list.py",
        "cyc/codegen/memory.py",
    )
    state.codegen_list_dict_child_metadata_raw_checks: dict[str, bool] = {}
    for state.source in state.codegen_list_dict_child_metadata_sources:
        state.text = _read_gate_source(ROOT, state.source)
        state.codegen_list_dict_child_metadata_raw_checks[state.source] = any(
            (
                "child_callable_storage_abi(" in line
                and ('"list"' in line or '"dict_value"' in line)
                for line in state.text.splitlines()
            )
        )
    state.codegen_callable_storage_meta_text = (
        ROOT / "cyc/codegen/callable_storage_meta.py"
    ).read_text()
    state.codegen_calls_text = state.codegen_calls_source
    state.codegen_container_dict_text = (
        ROOT / "cyc/codegen/container_dict.py"
    ).read_text()
    state.codegen_container_list_text = _read_gate_source(
        ROOT, "cyc/codegen/container_list.py"
    )
    state.codegen_container_set_text = (
        ROOT / "cyc/codegen/container_set.py"
    ).read_text()
    state.codegen_container_utils_text = _read_gate_source(
        ROOT, "cyc/codegen/container_utils.py"
    )
    state.codegen_memory_text = _read_gate_source(ROOT, "cyc/codegen/memory.py")
    state.codegen_variant_text = _read_gate_source(ROOT, "cyc/codegen/variant.py")
    state.callable_storage_abi_text = (
        ROOT / "cyc/mir/callable_storage_abi.py"
    ).read_text()
    state.mir_expr_utils_text = _read_gate_source(ROOT, "cyc/mir/expr_utils.py")
    state.recursive_child_accessor_is_centralized = (
        "def child(self, expected_kind: str)" in state.callable_storage_abi_text
        and "return abi.child(expected_kind)"
        in state.codegen_callable_storage_meta_text
        and ("return abi.child(expected_kind)" in state.mir_expr_utils_text)
    )
    state.recursive_child_accessor_external_violations: list[str] = []
    for state.source_root in ("cyc/codegen", "cyc/mir"):
        for state.source_path in sorted((ROOT / state.source_root).rglob("*.py")):
            state.rel_path = state.source_path.relative_to(ROOT).as_posix()
            if state.rel_path == "cyc/mir/callable_storage_abi.py":
                continue
            if re.search(
                "\\.children\\b|getattr\\([^)]*,\\s*[\\\"']children[\\\"']",
                state.source_path.read_text(encoding="utf-8"),
            ):
                state.recursive_child_accessor_external_violations.append(
                    state.rel_path
                )
    state.recursive_child_accessor_external_indexing_removed = (
        not state.recursive_child_accessor_external_violations
    )
    state.mir_tuple_child_direct_access_violations: list[str] = []
    for state.source_path in sorted((ROOT / "cyc/mir").rglob("*.py")):
        state.rel_path = state.source_path.relative_to(ROOT).as_posix()
        if state.rel_path in {
            "cyc/mir/callable_storage_abi.py",
            "cyc/mir/expr_utils.py",
        } or state.rel_path.startswith("cyc/mir/_expression_helper_"):
            continue
        state.source_text = state.source_path.read_text(encoding="utf-8")
        if (
            'child_at("tuple"' in state.source_text
            or 'children_for("tuple")' in state.source_text
        ):
            state.mir_tuple_child_direct_access_violations.append(state.rel_path)
    state.mir_tuple_child_metadata_uses_shared_helper = (
        "def _tuple_child_callable_storage_abi(" in state.mir_expr_utils_text
        and "def _tuple_child_callable_storage_abis(" in state.mir_expr_utils_text
        and ("def _callable_storage_has_child_coverage(" in state.mir_expr_utils_text)
        and (
            'return tuple_callable_storage_abi.child_at("tuple", index)'
            in state.mir_expr_utils_text
        )
        and (not state.mir_tuple_child_direct_access_violations)
        and (
            "def _tuple_child_callable_storage_abi("
            not in _read_gate_source(ROOT, "cyc/mir/expression_constructors.py")
        )
    )
    state.mir_variant_member_direct_access_violations: list[str] = []
    for state.source_path in sorted((ROOT / "cyc/mir").rglob("*.py")):
        state.rel_path = state.source_path.relative_to(ROOT).as_posix()
        if state.rel_path in {
            "cyc/mir/callable_storage_abi.py",
            "cyc/mir/expr_utils.py",
        } or state.rel_path.startswith("cyc/mir/_expression_helper_"):
            continue
        state.source_text = state.source_path.read_text(encoding="utf-8")
        if (
            'child_at("variant"' in state.source_text
            or 'children_for("variant")' in state.source_text
        ):
            state.mir_variant_member_direct_access_violations.append(state.rel_path)
    state.codegen_variant_member_direct_access_violations: list[str] = []
    for state.source_path in sorted((ROOT / "cyc/codegen").rglob("*.py")):
        state.rel_path = state.source_path.relative_to(ROOT).as_posix()
        if state.rel_path == "cyc/codegen/callable_storage_meta.py":
            continue
        if 'child_at("variant"' in state.source_path.read_text(encoding="utf-8"):
            state.codegen_variant_member_direct_access_violations.append(state.rel_path)
    state.mir_variant_member_metadata_uses_shared_helper = (
        "def _variant_member_callable_storage_abi(" in state.mir_expr_utils_text
        and "def _variant_member_callable_storage_abis(" in state.mir_expr_utils_text
        and ("def _callable_storage_has_child_coverage(" in state.mir_expr_utils_text)
        and (
            'return variant_callable_storage_abi.child_at("variant", index)'
            in state.mir_expr_utils_text
        )
        and (not state.mir_variant_member_direct_access_violations)
    )
    state.mir_ref_array_child_direct_access_violations: list[str] = []
    for state.source_path in sorted((ROOT / "cyc/mir").rglob("*.py")):
        state.rel_path = state.source_path.relative_to(ROOT).as_posix()
        if state.rel_path in {
            "cyc/mir/callable_storage_abi.py",
            "cyc/mir/expr_utils.py",
        } or state.rel_path.startswith("cyc/mir/_expression_helper_"):
            continue
        state.source_text = state.source_path.read_text(encoding="utf-8")
        if 'child("ref")' in state.source_text or 'child("array")' in state.source_text:
            state.mir_ref_array_child_direct_access_violations.append(state.rel_path)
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
        and (not state.mir_ref_array_child_direct_access_violations)
    )
    state.mir_ref_deref_storage_scanner_consumes_recursive_abi = (
        "def _expr_is_clean_ref_callable_storage_deref(" in state.mir_functions_source
        and "callee_inner_abi.describe() == result_abi.describe()"
        in state.mir_functions_source
        and (
            'self._expr_is_clean_ref_callable_storage_deref(expr, "list")'
            in state.method_source(
                state.mir_functions_source, "_expr_is_clean_callable_list_value"
            )
        )
        and (
            'self._expr_is_clean_ref_callable_storage_deref(expr, "dict_value")'
            in state.method_source(
                state.mir_functions_source, "_expr_is_clean_callable_dict_value"
            )
        )
        and (
            'self._expr_is_clean_ref_callable_storage_deref(expr, "tuple")'
            in state.method_source(
                state.mir_functions_source, "_expr_is_clean_callable_tuple_value"
            )
        )
        and (
            'self._expr_is_clean_ref_callable_storage_deref(expr, "set")'
            in state.method_source(
                state.mir_functions_source, "_expr_is_clean_callable_set_value"
            )
        )
    )
    state.codegen_tuple_child_metadata_uses_shared_helper = (
        "def tuple_child_callable_storage_metadata("
        in state.codegen_callable_storage_meta_text
        and "tuple_child_callable_storage_metadata(" in state.codegen_types_source
        and ("tuple_child_callable_storage_metadata(" in state.codegen_calls_text)
        and ("tuple_child_callable_storage_metadata(" in state.codegen_memory_text)
        and ("tuple_child_callable_storage_metadata(" in state.codegen_variant_text)
        and ('child_at("tuple", index)' not in state.codegen_types_source)
        and ('child_at("tuple", index)' not in state.codegen_calls_text)
        and ('child_at("tuple", index)' not in state.codegen_memory_text)
        and ('child_at("tuple", index)' not in state.codegen_variant_text)
        and ("elem_callable_abis[index]" not in state.codegen_types_source)
        and ("elem_callable_abis[index]" not in state.codegen_calls_text)
        and ("elem_tuple_elem_callable_abis[index]" not in state.codegen_types_source)
        and ("elem_ref_inner_callable_abis[index]" not in state.codegen_types_source)
        and ("tuple_elem_callable_abis[index]" not in state.codegen_memory_text)
        and ("tuple_elem_callable_abis[index]" not in state.codegen_variant_text)
    )
    state.codegen_variant_member_metadata_uses_shared_helper = (
        "def variant_member_callable_storage_abi("
        in state.codegen_callable_storage_meta_text
        and "def variant_member_callable_storage_abis("
        in state.codegen_callable_storage_meta_text
        and (
            "variant_member_callable_storage_abi(" in state.codegen_container_utils_text
        )
        and (
            "variant_member_callable_storage_abis("
            in state.codegen_container_utils_text
        )
        and ("variant_member_callable_storage_abi(" in state.codegen_variant_text)
        and ("variant_member_callable_storage_abis(" in state.codegen_variant_text)
        and (not state.codegen_variant_member_direct_access_violations)
        and ('children_for("variant")' not in state.codegen_container_utils_text)
        and ('children_for("variant")' not in state.codegen_variant_text)
        and (
            "member_callable_storage_abis[index]"
            not in state.codegen_container_utils_text
        )
        and ("member_callable_storage_abis[index]" not in state.codegen_variant_text)
        and (
            "member_callable_storage_abis[member_index]"
            not in state.codegen_variant_text
        )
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
            in state.method_source(
                state.codegen_container_utils_text, "_variant_member_abi_suffix"
            )
        )
        and (
            "abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)"
            in state.method_source(
                state.codegen_container_utils_text, "_hash_wrapper_for_variant"
            )
        )
        and (
            "abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)"
            in state.method_source(
                state.codegen_container_utils_text, "_eq_wrapper_for_variant"
            )
        )
        and (
            "abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)"
            in state.method_source(
                state.codegen_container_utils_text, "_dtor_wrapper_for_variant"
            )
        )
        and (
            'abi_suffix = "_clean" if member_callable_storage_abis is not None else ""'
            not in state.codegen_container_utils_text
        )
    )
