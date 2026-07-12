"""Audit remaining explicit exception ABI references in compiler sources."""

from __future__ import annotations

import argparse
import ast
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import re
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cyc.mir.exception_abi import ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS


TOKENS: tuple[str, ...] = (
    "ExceptionState",
    "__cy_exc_state",
    "call_exc_flag",
    "EXPLICIT_STATE",
    "uses_exception_abi",
)


@dataclass(frozen=True)
class ResidualCategory:
    name: str
    paths: frozenset[str]
    reason: str


@dataclass(frozen=True)
class ResidualHit:
    path: str
    line: int
    column: int
    token: str
    text: str
    category: str | None


@dataclass(frozen=True)
class LegacyApiUsageHit:
    path: str
    line: int
    column: int
    api: str
    usage: str
    allowed_paths: tuple[str, ...]


@dataclass(frozen=True)
class LegacyCallableAdapterInventoryHit:
    path: str
    line: int
    column: int
    symbol: str
    text: str


@dataclass(frozen=True)
class MirExceptionAbiFunction:
    name: str
    mode: str
    uses_explicit_state: bool
    external: bool
    fallback_reason: str | None = None


@dataclass(frozen=True)
class IrLegacyMarkerFunction:
    name: str
    counts: Counter[str]


@dataclass(frozen=True)
class CyFileExceptionAbiAudit:
    path: Path
    total_functions: int
    explicit_functions: tuple[MirExceptionAbiFunction, ...]
    marker_functions: tuple[IrLegacyMarkerFunction, ...]
    legacy_callable_storage_targets: tuple[str, ...] = ()
    error: str | None = None


IR_LEGACY_MARKERS: tuple[str, ...] = (
    "__cy_exc_state",
    "__cy_legacy_exc_state",
    "call_exc_flag",
    "legacy_callable_exc_state",
    "legacy_call_exc_state",
    "cy_call_legacy_callable_bridge",
)


CATEGORIES: tuple[ResidualCategory, ...] = (
    ResidualCategory(
        name="central_abi_definition",
        paths=frozenset({"cyc/mir/exception_abi.py"}),
        reason="uncategorized central explicit exception ABI definitions; split before accepting growth",
    ),
    ResidualCategory(
        name="central_hidden_state_param",
        paths=frozenset(),
        reason="central hidden explicit-state parameter name and hidden parameter helper definitions",
    ),
    ResidualCategory(
        name="central_exception_state_layout",
        paths=frozenset(),
        reason="central migration-period ExceptionState layout and slot projection definitions",
    ),
    ResidualCategory(
        name="central_explicit_mode_policy",
        paths=frozenset(),
        reason="central lowering-mode policy references to the explicit-state ABI mode",
    ),
    ResidualCategory(
        name="central_exception_state_bridge_args",
        paths=frozenset(),
        reason="central explicit-state bridge argument append/type-check helper",
    ),
    ResidualCategory(
        name="mir_metadata",
        paths=frozenset({"cyc/mir/ir.py"}),
        reason="MIR metadata used to identify legacy explicit-state functions",
    ),
    ResidualCategory(
        name="lowering_policy",
        paths=frozenset({"cyc/mir/functions.py"}),
        reason="function and module-lifecycle lowering policy gates",
    ),
    ResidualCategory(
        name="legacy_bridge_call_sites",
        paths=frozenset(
            {
                "cyc/mir/call_attr.py",
                "cyc/mir/class_assign.py",
                "cyc/mir/constructors.py",
                "cyc/mir/expression_calls.py",
                "cyc/mir/expressions.py",
                "cyc/mir/sequence_loops.py",
                "cyc/mir/variants.py",
            }
        ),
        reason="clean-to-legacy bridge and explicit caller dispatch points",
    ),
    ResidualCategory(
        name="mixed_abi_bridge_helpers",
        paths=frozenset(),
        reason="removed migration-period mixed ABI bridge helpers; this category must remain empty",
    ),
    ResidualCategory(
        name="exception_lowering_helpers",
        paths=frozenset({"cyc/mir/exceptions.py"}),
        reason="shared exception lowering, bridge cleanup, and legacy fallback helpers",
    ),
    ResidualCategory(
        name="exception_state_ops",
        paths=frozenset({"cyc/mir/exception_state_ops.py"}),
        reason="centralized migration-period explicit exception state load/store operations",
    ),
    ResidualCategory(
        name="iterator_local_state",
        paths=frozenset(
            {
                "cyc/mir/iterator_loops.py",
            }
        ),
        reason="zero-cost iterator EH layout and legacy iterator-local state rejection boundary",
    ),
    ResidualCategory(
        name="codegen_legacy_layout_boundary",
        paths=frozenset(
            {
                "cyc/codegen/container_utils.py",
                "cyc/codegen/objects.py",
                "cyc/codegen/vref.py",
            }
        ),
        reason="LLVM lowering for legacy state/layout bridge boundaries",
    ),
    ResidualCategory(
        name="transitional_docstring",
        paths=frozenset({"cyc/mir/eh.py"}),
        reason="non-lowering module note about the legacy explicit ABI",
    ),
)


CATEGORY_BY_PATH: dict[str, ResidualCategory] = {
    path: category
    for category in CATEGORIES
    for path in category.paths
}
CATEGORY_BY_NAME: dict[str, ResidualCategory] = {category.name: category for category in CATEGORIES}

DEFAULT_SOURCE_RESIDUAL_BUDGET: dict[str, int] = {
    category.name: 0
    for category in CATEGORIES
}

REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS: frozenset[str] = frozenset(
    {
        "append_exception_state_args",
        "append_hidden_exception_params",
        "except_binding_state",
        "except_binding_state_slot",
        "exception_lowering_mode_for_zero_cost_support",
        "exception_state_object_slots",
        "exception_state_field",
        "exception_state_field_index",
        "exception_state_field_type",
        "exception_state_param_type",
        "exception_state_slots",
        "exception_state_slot",
        "exception_state_value_type",
        "exception_state_value_slot",
        "EXCEPTION_STATE_FIELDS",
        "EXCEPTION_STATE_TYPE_NAME",
        "function_requires_explicit_exception_state_fallback",
        "hir_function_allows_explicit_exception_state_abi",
        "hir_method_allows_explicit_exception_state_abi",
        "hir_function_uses_explicit_exception_abi_for_mode",
        "hidden_exception_param_vars",
        "legacy_exception_state_arg_slots",
        "set_except_binding_state",
        "set_explicit_exception_state_abi_marker",
        "uses_explicit_exception_state_abi",
    }
)

REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS: frozenset[str] = REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS | frozenset(
    {
        "_call_site_should_use_explicit_exception_abi",
        "_collect_legacy_callable_exception_abi_function_names",
        "_function_exception_lowering_mode",
        "_function_requires_explicit_exception_state_fallback",
        "_set_explicit_exception_state_abi_marker",
        "hir_function_allows_explicit_exception_state_abi",
        "hir_method_allows_explicit_exception_state_abi",
        "hir_function_uses_explicit_exception_abi_for_mode",
    }
)

REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS: frozenset[str] = frozenset(
    {
        "_legacy_callable_exception_abi_function_names",
        "_collect_legacy_callable_exception_abi_function_names",
        "_call_arg_needs_legacy_to_clean_callable_adapter",
        "_adapt_clean_callable_to_legacy_slot_if_needed",
        "_clean_callable_adapter_copy_fn",
        "_clean_callable_adapter_env_type",
        "_clean_callable_adapter_release_fn",
        "_clean_callable_legacy_adapter_fn",
        "_emit_legacy_callable_adapter_exception_check",
        "_emit_legacy_callable_to_clean_callable_value",
        "_emit_clean_callable_to_legacy_callable_intrinsic",
        "_emit_clean_callable_to_legacy_callable_value",
        "hir_function_allows_explicit_exception_state_abi",
        "hir_method_allows_explicit_exception_state_abi",
        "hir_function_uses_explicit_exception_abi_for_mode",
        "_function_exception_lowering_mode",
        "_lower_explicit_state_try",
        "_bind_exception_state_param_slots",
        "_bind_exception_state_field_slots",
        "_load_exception_state_type_id",
        "_load_exception_state_message",
        "_exception_state_payload_class_name",
        "_emit_except_dispatch",
        "_bind_except_as_name",
        "_bind_user_exception_as_name",
        "_bind_exception_record_as_name",
        "_emit_explicit_exception_state_check_after_call",
        "_alloc_exception_state",
        "_exception_state_object_value",
        "ExceptionBindingStateSlots",
        "LegacyExplicitStateSlots",
        "EXCEPTION_STATE_FIELDS",
        "_llvm_direct_function_type",
        "_llvm_function_type",
        "_llvm_callable_type",
        "_mir_function_uses_explicit_exception_state_abi",
        "_mir_function_uses_authorized_legacy_exception_state_shim",
        "_hidden_exception_param_vars",
        "HiddenLegacyExplicitStateParam",
        "EXC_STATE_PARAM",
        "EXCEPTION_STATE_TYPE_NAME",
        "allow_legacy_exception_state_shim",
        "_current_function_uses_explicit_exception_state_abi",
        "_legacy_exception_state_for_current_function",
        "_alloc_local_exception_state",
        "_trap_if_hash_callback_raised",
        "_emit_vref_clean_wrapper_legacy_actual_exception_check",
        "_emit_vref_clean_wrapper_bridge_exception_check",
        "_emit_vref_legacy_slot_clean_target_adapter",
        "_emit_vref_legacy_wrapper_clean_target_bridge",
        "_vref_legacy_slot_function_type",
        "_vref_legacy_slot_unsupported_stub",
        "_vref_legacy_wrapper_or_unsupported_stub",
        "_vref_wrapper_function_type",
        "_vref_legacy_slot_needs_retired_callable_adapter",
        "_vref_legacy_slot_type_needs_retired_callable_adapter",
        "_vref_wrapper",
        "_legacy_callable_adapter_copy_fn",
        "_legacy_callable_adapter_env_type",
        "_legacy_callable_adapter_release_fn",
        "_legacy_callable_clean_adapter_fn",
        "_set_explicit_exception_state_abi_marker",
        "__cy_legacy_callable_adapter_copy_",
        "__cy_legacy_callable_adapter_release_",
        "__cy_legacy_callable_clean_adapter_",
        "__cy_unimplemented_",
        "__cy_clean_callable_adapter_copy_",
        "__cy_clean_callable_adapter_release_",
        "__cy_clean_callable_legacy_adapter_",
        "__cy_vref_wrap_",
        "bridge_exception_slots",
        "clean_callable_legacy_adapter",
        "clean_callable_legacy_adapter_caught",
        "clean_callable_legacy_adapter_landing",
        "clean_callable_legacy_adapter_lp",
        "clean_callable_legacy_adapter_ok",
        "_clean_callable_to_legacy_callable",
        "legacy_callable_adapter_exc_flag",
        "legacy_callable_adapter_exception_object",
        "legacy_callable_adapter_has_exception",
        "legacy_callable_adapter_ok",
        "legacy_callable_adapter_throw",
        "legacy_callable_bridge",
        "legacy_callable_exception_abi_names",
        "legacy_state_for_clean_target",
        "hash_cb_exc_state",
        "hash_cb_exc_value",
        "hash_cb_has_exc",
        "eq_cb_exc_value",
        "eq_cb_has_exc",
        "legacy_actual_exception_slots",
        "legacy_slot_state_for_clean_target",
        "vref_bridge_exc_flag",
        "vref_bridge_exception_object",
        "vref_bridge_has_exception",
        "vref_bridge_ok",
        "vref_bridge_throw",
        "vref_legacy_bridge",
        "vref_legacy_bridge_caught",
        "vref_legacy_bridge_landing",
        "vref_legacy_bridge_lp",
        "vref_legacy_bridge_ok",
        "vref_legacy_bridge_result",
        "vref_legacy_actual_adapter_exc_flag",
        "vref_legacy_actual_adapter_exception_object",
        "vref_legacy_actual_adapter_has_exception",
        "vref_legacy_actual_adapter_ok",
        "vref_legacy_actual_adapter_throw",
        "vref_legacy_slot_adapter",
        "vref_legacy_slot_adapter_caught",
        "vref_legacy_slot_adapter_landing",
        "vref_legacy_slot_adapter_lp",
        "vref_legacy_slot_adapter_ok",
        "vref_legacy_slot_adapter_result",
    }
)

CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS: frozenset[str] = frozenset(
    {
        "_current_function_uses_zero_cost_call_cleanup",
        "_mir_function_uses_zero_cost_exception_abi",
        "_current_function_uses_zero_cost_exception_abi",
    }
)

CENTRALIZED_LEGACY_EXCEPTION_ABI_CONTEXT_METHOD_APIS: frozenset[str] = frozenset(
    {
        "_current_function_uses_zero_cost_call_cleanup",
        "_mir_function_uses_zero_cost_exception_abi",
        "_current_function_uses_zero_cost_exception_abi",
    }
)

REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS: frozenset[str] = frozenset()
LEGACY_EXCEPTION_STATE_PARAM_NAME = "%__cy_legacy_exc_state"

REQUIRED_USER_EXCEPTION_PAYLOAD_ESCAPE_GUARD_PATTERNS: dict[str, tuple[str, ...]] = {
    "persistent_storage": (
        "def _stmt_stores_user_exception_payload_ref_to_persistent_storage",
        "isinstance(stmt.target, HirAttr)",
        "def _global_payload_ref_mutation_value",
        "def _persistent_storage_alias_names",
        "until_stmt",
        "def _expr_targets_persistent_storage",
        "self._expr_targets_global_storage",
    ),
    "helper_call_arguments": (
        "def _stmt_passes_user_exception_payload_ref_to_call",
        "node.args",
        "node.kwargs",
        "kw_unpack_args",
    ),
    "read_only_helper_arguments": (
        "def _payload_ref_call_arg_is_safe_read_only",
        "def _payload_ref_call_arg_is_safe_builtin_container_len",
        "def _payload_ref_call_param_for_arg",
        "def _function_uses_user_exception_payload_ref_param_read_only",
        "def _expr_references_names",
        "node.target",
        "call.callee.name != \"len\"",
        "HirListType, HirIListType, HirDictType, HirTupleType, HirSetType, HirArrayType",
        "targets = self._call_target_functions(call)",
        "skip_self",
        "kwargs.values()",
        "param.name == name",
        "if getattr(call, \"kw_unpack_args\", None):",
        "return None",
        "getattr(node, \"_unpack_temps\", [])",
        "getattr(unpack_temp, \"initializer\", None)",
        "ref_alias_names, container_alias_names = self._payload_ref_escape_alias_info",
        "HirRefExpr, HirCrefExpr",
        "allow_direct_borrowed_return=True",
        "direct_borrowed_ref_return",
        "def _expr_is_direct_borrowed_payload_ref_return",
        "def _stmt_uses_user_exception_payload_ref_mutably",
        "isinstance(stmt, HirDel)",
        "not isinstance(stmt.target, HirNameRef)",
        "isinstance(callee, HirAttr)",
        "isinstance(nested, HirRaise)",
        "visiting=visiting",
        "_payload_ref_call_arg_is_safe_read_only",
    ),
    "read_only_helper_borrowed_return": (
        "allow_direct_borrowed_return=True",
        "direct_borrowed_ref_return",
        "def _expr_is_direct_borrowed_payload_ref_return",
        "if isinstance(expr, HirNameRef):",
        "return expr.name in ref_alias_names",
        "and not direct_borrowed_ref_return",
    ),
    "read_only_helper_borrowed_return_alias": (
        "ref_alias_names, container_alias_names = self._payload_ref_escape_alias_info",
        "known_ref_names.add(target_name)",
        "return expr.name in ref_alias_names",
        "direct_borrowed_ref_return",
    ),
    "read_only_helper_borrowed_return_alias_chain": (
        "ref_alias_names, container_alias_names = self._payload_ref_escape_alias_info",
        "candidate_args = [",
        "self._expr_yields_payload_ref_alias(",
        "arg,",
        "ref_alias_names,",
        "container_alias_names,",
        "target_param.name",
        "allow_direct_borrowed_return=True",
    ),
    "read_only_helper_borrowed_return_call_alias": (
        "value_is_payload_ref = self._expr_is_payload_ref_alias(",
        ") or self._expr_yields_payload_ref_alias(",
        "known_ref_names.add(target_name)",
        "return expr.name in ref_alias_names",
        "direct_borrowed_ref_return",
    ),
    "read_only_helper_borrowed_return_branch": (
        "for nested in self._walk_statements(body):",
        "if isinstance(nested, HirReturn):",
        "returns_payload_ref = self._return_escapes_user_exception_payload_ref(",
        "direct_borrowed_ref_return",
        "and not direct_borrowed_ref_return",
    ),
    "read_only_helper_borrowed_return_chain": (
        "def _expr_is_direct_borrowed_payload_ref_return",
        "if not isinstance(expr, HirCall):",
        "candidate_args = [",
        "for target in targets:",
        "target_param = None",
        "target_param.name",
        "allow_direct_borrowed_return=True",
    ),
    "read_only_helper_borrowed_return_keyword_chain": (
        "candidate_args = [",
        "*raw_args, *kwargs.values()",
        "if getattr(expr, \"kw_unpack_args\", None):",
        "return False",
        "self._payload_ref_call_param_for_arg(expr, target, arg)",
        "allow_direct_borrowed_return=True",
    ),
    "read_only_helper_borrowed_return_method_chain": (
        "def _expr_is_direct_borrowed_payload_ref_return",
        "self._payload_ref_call_param_for_arg(expr, target, arg)",
        "skip_self = bool(params)",
        "param_index = raw_index + (1 if skip_self else 0)",
        "if skip_self:",
        "index += 1",
        "allow_direct_borrowed_return=True",
    ),
    "read_only_helper_keyword_arguments": (
        "def _payload_ref_call_param_for_arg",
        "kwargs = getattr(call, \"kwargs\", None) or {}",
        "if getattr(call, \"kw_unpack_args\", None):",
        "if arg in kwargs.values():",
        "for name, value in kwargs.items():",
        "param.name == name",
    ),
    "read_only_helper_payload_ref_containers": (
        "def _payload_ref_call_arg_is_safe_read_only",
        "def _function_uses_user_exception_payload_ref_param_read_only",
        "def _expr_is_payload_ref_container_literal",
        "HirListType, HirIListType, HirSetType, HirArrayType",
        "HirDictType",
        "HirTupleType",
        "self._expr_yields_payload_ref_container_alias(",
    ),
    "read_only_helper_borrowed_container_return": (
        "allow_direct_borrowed_container_return",
        "def _expr_is_direct_borrowed_payload_ref_container_return",
        "self._expr_is_direct_borrowed_payload_ref_container_return(",
        "allow_direct_borrowed_container_return=True",
        "HirListType, HirIListType, HirDictType, HirTupleType, HirSetType, HirArrayType",
        "self._type_contains_ref_to_user_exception_class(typ, caught_name)",
    ),
    "read_only_method_borrowed_container_return": (
        "def _payload_ref_method_receiver_is_safe_read_only",
        "allow_direct_borrowed_container_return=True",
        "receiver_is_payload_ref",
        "decorators_mark_const_method",
        "getattr(target, \"return_type\", None)",
        "def _type_is_user_exception_payload_ref_container",
    ),
    "read_only_method_borrowed_return": (
        "def _expr_is_direct_borrowed_payload_ref_return",
        "HirRefExpr, HirCrefExpr",
        "receiver_is_payload_ref",
        "allow_direct_borrowed_return=True",
        "require_param_ref_type=False",
        "decorators_mark_const_method",
    ),
    "read_only_method_receivers": (
        "from cyc.hir.decorators import decorators_mark_const_method",
        "def _payload_ref_method_receiver",
        "def _payload_ref_method_receiver_is_safe_read_only",
        "def _return_syntactically_escapes_user_exception_payload_ref",
        "HirRefExpr, HirCrefExpr",
        "HirListLiteral, HirTupleLiteral, HirSetLiteral",
        "HirArrayConsExpr",
        "decorators_mark_const_method",
        "require_param_ref_type=False",
        "def _return_syntactically_escapes_user_exception_payload_ref",
        "expr.name in ref_alias_names or expr.name in container_alias_names",
        "_payload_ref_method_receiver_is_safe_read_only",
    ),
    "exception_record_container_read_only_helper": (
        "def _exception_record_container_param_is_safe",
        "def _type_contains_exception_record_view",
        "HirArrayConsExpr",
        "HirListLiteral, HirTupleLiteral, HirSetLiteral, HirDictLiteral",
        "HirListType, HirIListType, HirSetType, HirArrayType",
        "HirDictType",
        "HirTupleType",
        "isinstance(arg, HirNameRef) and arg.name == local_name",
        "direct_container_payload_field_allowed=True",
        "_expr_references_exception_record_container_only_as_safe_view",
        "_except_binding_container_literal_alias_name",
    ),
    "local_container_mutation": (
        "def _payload_ref_container_mutation",
        "def _expr_is_payload_ref_container_literal",
        "HirArrayConsExpr",
        "or self._expr_is_payload_ref_container_literal(element, payload_ref_names)",
        "or self._expr_is_payload_ref_container_literal(key, payload_ref_names)",
        "or self._expr_is_payload_ref_container_literal(value, payload_ref_names)",
        "HirSubscript",
        '"append", "add"',
    ),
    "local_object_field_alias": (
        "target_is_persistent_storage = self._expr_targets_persistent_storage(",
        "stmt.target.obj",
        "isinstance(stmt.target, HirAttr)",
        "target_name = self._payload_ref_mutated_container_name(stmt.target.obj)",
        "def _expr_yields_payload_ref_container_alias",
        "self._expr_yields_payload_ref_container_alias(",
        "isinstance(expr, HirSubscript)",
        "self._expr_references_names(expr.obj, container_alias_names)",
        "return self._expr_yields_payload_ref_alias(",
        "arg_is_payload_ref_or_container",
        "_return_syntactically_escapes_user_exception_payload_ref(",
    ),
    "local_alias_groups": (
        "local_alias_groups",
        "def link_local_alias",
        "local_alias_group(target_name)",
    ),
    "statement_scoped_alias_info": (
        "until_stmt=None",
        "if until_stmt is not None and stmt is until_stmt:",
        "until_stmt=stmt",
        "until_stmt=nested",
    ),
    "recursive_return_types": (
        "def _type_contains_ref_to_user_exception_class",
        "getattr(value, \"resolved_type\", None)",
        "HirListType, HirIListType, HirSetType, HirArrayType",
        "HirDictType",
        "HirTupleType",
        "is_variant_family_type",
        "HirFuncType",
    ),
    "function_level_gate": (
        "def _function_has_unsupported_user_exception_payload_ref_escape",
        "_stmt_mutates_user_exception_payload_ref",
        "_stmt_uses_user_exception_payload_ref_lifetime_unsafely",
        "_stmt_stores_user_exception_payload_ref_to_persistent_storage",
        "_stmt_passes_user_exception_payload_ref_to_call",
        "_return_escapes_user_exception_payload_ref",
    ),
}

LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS: frozenset[str] = frozenset(
    {
        "cyc/mir/exception_abi.py",
        "cyc/mir/exception_context.py",
    }
)


def _relative_source_path(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _central_exception_abi_category(token: str, line: str) -> str:
    if token == "__cy_exc_state":
        return "central_hidden_state_param"
    if token == "EXPLICIT_STATE":
        return "central_explicit_mode_policy"
    if "isinstance(state, LegacyExplicitStateSlots)" in line:
        return "central_exception_state_bridge_args"
    if "HiddenLegacyExplicitStateParam" in line:
        return "central_hidden_state_param"
    if "slots: LegacyExplicitStateSlots" in line:
        return "central_hidden_state_param"
    if "LegacyExplicitStateSlots" in line:
        return "central_exception_state_layout"
    if "hidden_exception_param_vars" in line:
        return "central_hidden_state_param"
    if token == "ExceptionState":
        return "central_exception_state_layout"
    return "central_abi_definition"


def _category_for_residual_hit(rel_path: str, token: str, line: str) -> str | None:
    if rel_path == "cyc/mir/exception_abi.py":
        return _central_exception_abi_category(token, line)
    if rel_path.startswith("cyc/mir/_function_lowering_"):
        return "lowering_policy"
    if rel_path.startswith("cyc/mir/_exception_lowering_"):
        return "exception_lowering_helpers"
    if rel_path.startswith("cyc/mir/_variant_lowering_"):
        return "legacy_bridge_call_sites"
    if rel_path.startswith("cyc/mir/_expression_lowering_"):
        return "legacy_bridge_call_sites"
    if rel_path.startswith("cyc/mir/_attribute_call_lowering_"):
        return "legacy_bridge_call_sites"
    if rel_path.startswith("cyc/codegen/_container_runtime_"):
        return "codegen_legacy_layout_boundary"
    category = CATEGORY_BY_PATH.get(rel_path)
    return category.name if category is not None else None


def scan_exception_abi_residuals(root: Path) -> list[ResidualHit]:
    root = root.resolve()
    hits: list[ResidualHit] = []
    for path in sorted((root / "cyc").rglob("*.py")):
        rel_path = _relative_source_path(path, root)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            lines = path.read_text().splitlines()
        for line_no, line in enumerate(lines, 1):
            for token in TOKENS:
                start = line.find(token)
                while start != -1:
                    hits.append(
                        ResidualHit(
                            path=rel_path,
                            line=line_no,
                            column=start + 1,
                            token=token,
                            text=line.strip(),
                            category=_category_for_residual_hit(rel_path, token, line),
                        )
                    )
                    start = line.find(token, start + len(token))
    return hits


def scan_legacy_exception_abi_api_usage(root: Path) -> list[LegacyApiUsageHit]:
    """Return legacy explicit-state ABI API uses outside their narrow owners."""

    root = root.resolve()
    hits: list[LegacyApiUsageHit] = []
    for path in sorted((root / "cyc").rglob("*.py")):
        rel_path = _relative_source_path(path, root)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except UnicodeDecodeError:
            tree = ast.parse(path.read_text())

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "cyc.mir.exception_abi":
                for alias in node.names:
                    if alias.name in REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS:
                        hits.append(
                            LegacyApiUsageHit(
                                path=rel_path,
                                line=node.lineno,
                                column=node.col_offset + 1,
                                api=alias.name,
                                usage="import",
                                allowed_paths=(),
                            )
                        )
                    if (
                        alias.name in CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS
                        and rel_path not in LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS
                    ):
                        hits.append(
                            LegacyApiUsageHit(
                                path=rel_path,
                                line=node.lineno,
                                column=node.col_offset + 1,
                                api=alias.name,
                                usage="centralized_import",
                                allowed_paths=tuple(sorted(LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS)),
                            )
                        )
            if isinstance(node, ast.FunctionDef):
                if (
                    node.name in REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS
                    or node.name in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS
                ):
                    hits.append(
                        LegacyApiUsageHit(
                            path=rel_path,
                            line=node.lineno,
                            column=node.col_offset + 1,
                            api=node.name,
                            usage="function_def",
                            allowed_paths=(),
                        )
                    )
                if (
                    node.name in CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS
                    and rel_path not in LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS
                ):
                    hits.append(
                        LegacyApiUsageHit(
                            path=rel_path,
                            line=node.lineno,
                            column=node.col_offset + 1,
                            api=node.name,
                            usage="centralized_function_def",
                            allowed_paths=tuple(sorted(LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS)),
                        )
                    )
            if isinstance(node, ast.ClassDef) and node.name in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS:
                hits.append(
                    LegacyApiUsageHit(
                        path=rel_path,
                        line=node.lineno,
                        column=node.col_offset + 1,
                        api=node.name,
                        usage="class_def",
                        allowed_paths=(),
                    )
                )
            if isinstance(node, ast.Attribute) and node.attr in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS:
                hits.append(
                    LegacyApiUsageHit(
                        path=rel_path,
                        line=node.lineno,
                        column=node.col_offset + 1,
                        api=node.attr,
                        usage="attribute",
                        allowed_paths=(),
                    )
                )
            if (
                isinstance(node, ast.Attribute)
                and node.attr in CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS
                and node.attr not in CENTRALIZED_LEGACY_EXCEPTION_ABI_CONTEXT_METHOD_APIS
                and rel_path not in LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS
            ):
                hits.append(
                    LegacyApiUsageHit(
                        path=rel_path,
                        line=node.lineno,
                        column=node.col_offset + 1,
                        api=node.attr,
                        usage="centralized_attribute",
                        allowed_paths=tuple(sorted(LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS)),
                    )
                )
            if isinstance(node, ast.Name) and node.id in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS:
                hits.append(
                    LegacyApiUsageHit(
                        path=rel_path,
                        line=node.lineno,
                        column=node.col_offset + 1,
                        api=node.id,
                        usage="name",
                        allowed_paths=(),
                    )
                )
            if (
                isinstance(node, ast.Name)
                and node.id in CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS
                and rel_path not in LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS
            ):
                hits.append(
                    LegacyApiUsageHit(
                        path=rel_path,
                        line=node.lineno,
                        column=node.col_offset + 1,
                        api=node.id,
                        usage="centralized_name",
                        allowed_paths=tuple(sorted(LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS)),
                    )
                )
            if isinstance(node, ast.arg) and node.arg in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS:
                hits.append(
                    LegacyApiUsageHit(
                        path=rel_path,
                        line=node.lineno,
                        column=node.col_offset + 1,
                        api=node.arg,
                        usage="argument",
                        allowed_paths=(),
                    )
                )
            if isinstance(node, ast.keyword) and node.arg in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS:
                hits.append(
                    LegacyApiUsageHit(
                        path=rel_path,
                        line=node.lineno,
                        column=node.col_offset + 1,
                        api=node.arg,
                        usage="keyword",
                        allowed_paths=(),
                    )
                )
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS:
                    hits.append(
                        LegacyApiUsageHit(
                            path=rel_path,
                            line=node.lineno,
                            column=node.col_offset + 1,
                            api=node.value,
                            usage="string",
                            allowed_paths=(),
                        )
                    )
    return hits


def scan_remaining_legacy_callable_adapter_inventory(root: Path) -> list[LegacyCallableAdapterInventoryHit]:
    """Return the explicitly tracked remaining legacy-callable-to-clean adapter boundary."""

    root = root.resolve()
    hits: list[LegacyCallableAdapterInventoryHit] = []
    for path in sorted((root / "cyc").rglob("*.py")):
        rel_path = _relative_source_path(path, root)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            lines = path.read_text().splitlines()
        for line_no, line in enumerate(lines, 1):
            for symbol in REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS:
                start = line.find(symbol)
                while start != -1:
                    hits.append(
                        LegacyCallableAdapterInventoryHit(
                            path=rel_path,
                            line=line_no,
                            column=start + 1,
                            symbol=symbol,
                            text=line.strip(),
                        )
                    )
                    start = line.find(symbol, start + len(symbol))
    return hits


def uncategorized_residuals(hits: list[ResidualHit]) -> list[ResidualHit]:
    return [hit for hit in hits if hit.category is None]


def category_counts(hits: list[ResidualHit]) -> Counter[str]:
    return Counter(hit.category or "uncategorized" for hit in hits)


def source_residual_budget_violations(
    hits: list[ResidualHit],
    budget: dict[str, int] | None = None,
) -> list[str]:
    budget = DEFAULT_SOURCE_RESIDUAL_BUDGET if budget is None else budget
    counts = category_counts(hits)
    violations: list[str] = []
    for category_name, count in sorted(counts.items()):
        allowed = budget.get(category_name, 0)
        if count > allowed:
            violations.append(f"{category_name}: {count} > {allowed}")
    for category_name, allowed in sorted(budget.items()):
        if allowed < 0:
            violations.append(f"{category_name}: budget must be non-negative")
    return violations


def parse_source_residual_budget(overrides: list[str] | None) -> dict[str, int]:
    budget = dict(DEFAULT_SOURCE_RESIDUAL_BUDGET)
    for item in overrides or []:
        if "=" not in item:
            raise ValueError(f"Invalid source residual budget override: {item}")
        category_name, raw_count = item.split("=", 1)
        category_name = category_name.strip()
        if not category_name:
            raise ValueError(f"Invalid source residual budget category: {item}")
        if category_name not in CATEGORY_BY_NAME:
            raise ValueError(f"Unknown source residual budget category: {category_name}")
        try:
            count = int(raw_count)
        except ValueError as exc:
            raise ValueError(f"Invalid source residual budget count for {category_name}: {raw_count}") from exc
        if count < 0:
            raise ValueError(f"Source residual budget for {category_name} must be non-negative")
        budget[category_name] = count
    return budget


def format_residual_summary(hits: list[ResidualHit]) -> str:
    counts = category_counts(hits)
    lines = ["Exception ABI residual summary:"]
    for category in CATEGORIES:
        if counts[category.name]:
            lines.append(f"- {category.name}: {counts[category.name]}")
    if counts["uncategorized"]:
        lines.append(f"- uncategorized: {counts['uncategorized']}")
    lines.append(f"Total: {len(hits)}")
    return "\n".join(lines)


def residual_summary_dict(hits: list[ResidualHit]) -> dict[str, Any]:
    counts = category_counts(hits)
    return {
        "total": len(hits),
        "by_category": dict(sorted(counts.items())),
        "uncategorized": [
            {
                "path": hit.path,
                "line": hit.line,
                "column": hit.column,
                "token": hit.token,
                "text": hit.text,
            }
            for hit in uncategorized_residuals(hits)
        ],
    }


def legacy_api_usage_summary_dict(hits: list[LegacyApiUsageHit]) -> dict[str, Any]:
    return {
        "total": len(hits),
        "by_api": dict(sorted(Counter(hit.api for hit in hits).items())),
        "removed_imports": sorted(REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS),
        "removed_function_defs": sorted(REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS),
        "removed_internal_symbols": sorted(REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS),
        "centralized_eligibility_apis": sorted(CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS),
        "violations": [
            {
                "path": hit.path,
                "line": hit.line,
                "column": hit.column,
                "api": hit.api,
                "usage": hit.usage,
                "allowed_paths": list(hit.allowed_paths),
            }
            for hit in hits
        ],
    }


def legacy_callable_adapter_inventory_summary_dict(
    hits: list[LegacyCallableAdapterInventoryHit],
) -> dict[str, Any]:
    counts = Counter(hit.symbol for hit in hits)
    return {
        "total": len(hits),
        "by_symbol": dict(sorted(counts.items())),
        "allowed_symbols": sorted(REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS),
        "paths": sorted({hit.path for hit in hits}),
        "hits": [
            {
                "path": hit.path,
                "line": hit.line,
                "column": hit.column,
                "symbol": hit.symbol,
                "text": hit.text,
            }
            for hit in hits
        ],
    }


def legacy_exception_abi_boundary_policy_summary_dict() -> dict[str, Any]:
    return {
        "allowed_reasons": sorted(ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS),
    }


def user_exception_payload_escape_guard_summary(root: Path) -> dict[str, Any]:
    rel_path = "cyc/mir/exceptions.py"
    mir_root = root.resolve() / "cyc/mir"
    source_paths = (mir_root / "exceptions.py", *sorted(mir_root.glob("_exception_lowering_*.py")))
    # 门面只负责组合；payload ownership 证明分布在按职责拆分的实现模块中。
    source = "\n".join(path.read_text(encoding="utf-8") for path in source_paths)
    checks: dict[str, bool] = {}
    missing: dict[str, list[str]] = {}
    for name, patterns in REQUIRED_USER_EXCEPTION_PAYLOAD_ESCAPE_GUARD_PATTERNS.items():
        missing_patterns = [pattern for pattern in patterns if pattern not in source]
        checks[name] = not missing_patterns
        if missing_patterns:
            missing[name] = missing_patterns
    return {
        "passed": all(checks.values()),
        "source_path": rel_path,
        "checks": checks,
        "missing_patterns": missing,
    }


def format_user_exception_payload_escape_guard(summary: dict[str, Any]) -> str:
    lines = ["User exception payload escape guard:"]
    checks = summary.get("checks")
    if not isinstance(checks, dict):
        lines.append("- invalid")
        return "\n".join(lines)
    for name, passed in sorted(checks.items()):
        lines.append(f"- {name}: {'ok' if passed else 'missing'}")
    missing = summary.get("missing_patterns") or {}
    for name, patterns in sorted(missing.items()):
        for pattern in patterns:
            lines.append(f"  {name}: missing {pattern}")
    return "\n".join(lines)


def format_residual_details(hits: list[ResidualHit]) -> str:
    lines = ["Exception ABI residual details:"]
    if not hits:
        lines.append("- none")
        return "\n".join(lines)

    categories_by_name = {category.name: category for category in CATEGORIES}
    grouped: dict[str, list[ResidualHit]] = {}
    for hit in hits:
        grouped.setdefault(hit.category or "uncategorized", []).append(hit)

    ordered_category_names = [category.name for category in CATEGORIES]
    if "uncategorized" in grouped:
        ordered_category_names.append("uncategorized")

    for category_name in ordered_category_names:
        category_hits = grouped.get(category_name)
        if not category_hits:
            continue
        category = categories_by_name.get(category_name)
        reason = category.reason if category is not None else "not categorized; migrate or classify before accepting"
        lines.append(f"- {category_name}: {len(category_hits)} ({reason})")
        for hit in category_hits:
            lines.append(f"  {hit.path}:{hit.line}:{hit.column}: {hit.token}: {hit.text}")
    return "\n".join(lines)


def format_legacy_api_usage_violations(hits: list[LegacyApiUsageHit]) -> str:
    lines = ["Legacy exception ABI API usage violations:"]
    if not hits:
        lines.append("- none")
        return "\n".join(lines)
    for hit in hits:
        allowed = ", ".join(hit.allowed_paths) if hit.allowed_paths else "<none>"
        lines.append(
            f"- {hit.path}:{hit.line}:{hit.column}: {hit.api} "
            f"({hit.usage}; allowed: {allowed})"
        )
    return "\n".join(lines)


def format_legacy_callable_adapter_inventory(hits: list[LegacyCallableAdapterInventoryHit]) -> str:
    lines = ["Remaining legacy callable adapter inventory:"]
    if not hits:
        lines.append("- none")
        return "\n".join(lines)
    counts = Counter(hit.symbol for hit in hits)
    for symbol, count in sorted(counts.items()):
        lines.append(f"- {symbol}: {count}")
    lines.append(f"Total: {len(hits)}")
    return "\n".join(lines)


def mir_exception_abi_functions(mir_module: Any) -> list[MirExceptionAbiFunction]:
    functions: list[MirExceptionAbiFunction] = []
    for func in getattr(mir_module, "functions", []):
        mode = getattr(getattr(func, "exception_lowering_mode", None), "value", None)
        if mode is None:
            mode = str(getattr(func, "exception_lowering_mode", "unknown"))
        has_hidden_state_param = any(
            getattr(param, "name", None) == LEGACY_EXCEPTION_STATE_PARAM_NAME
            for param in getattr(func, "params", []) or []
        )
        functions.append(
            MirExceptionAbiFunction(
                name=getattr(func, "name", "<unknown>"),
                mode=mode,
                uses_explicit_state=mode == "explicit_state" and has_hidden_state_param,
                external=bool(getattr(func, "is_external_declaration", False)),
                fallback_reason=getattr(func, "explicit_exception_abi_reason", None),
            )
        )
    return sorted(functions, key=lambda item: item.name)


def format_mir_exception_abi_summary(mir_module: Any) -> str:
    functions = mir_exception_abi_functions(mir_module)
    counts = Counter(item.mode for item in functions)
    explicit = [
        item
        for item in functions
        if item.mode == "explicit_state" or item.uses_explicit_state
    ]
    lines = ["MIR exception ABI summary:"]
    for mode, count in sorted(counts.items()):
        lines.append(f"- {mode}: {count}")
    lines.append(f"Total functions: {len(functions)}")
    if explicit:
        lines.append("Explicit-state functions:")
        for item in explicit:
            suffix = []
            if item.uses_explicit_state:
                suffix.append("hidden-state-param")
            elif item.mode == "explicit_state":
                suffix.append("legacy-shim-disabled")
            if item.external:
                suffix.append("external")
            if item.fallback_reason:
                suffix.append(f"reason={item.fallback_reason}")
            detail = f" ({', '.join(suffix)})" if suffix else ""
            lines.append(f"- {item.name}: {item.mode}{detail}")
    else:
        lines.append("Explicit-state functions: none")
    return "\n".join(lines)


def ir_legacy_exception_marker_counts(ir: str) -> Counter[str]:
    return Counter({marker: ir.count(marker) for marker in IR_LEGACY_MARKERS if marker in ir})


_LLVM_DEFINE_RE = re.compile(r"^\s*define\b.*?@(?:(?:\"([^\"]+)\")|([^\(\s]+))", re.MULTILINE)


def _llvm_function_segments(ir: str) -> list[tuple[str, str]]:
    matches = list(_LLVM_DEFINE_RE.finditer(ir))
    segments: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        name = match.group(1) or match.group(2) or "<unknown>"
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(ir)
        segments.append((name, ir[start:end]))
    return segments


def ir_legacy_exception_marker_functions(ir: str) -> list[IrLegacyMarkerFunction]:
    functions: list[IrLegacyMarkerFunction] = []
    for name, body in _llvm_function_segments(ir):
        counts = ir_legacy_exception_marker_counts(body)
        if counts:
            functions.append(IrLegacyMarkerFunction(name=name, counts=counts))
    module_text = ir
    for _, body in _llvm_function_segments(ir):
        module_text = module_text.replace(body, "", 1)
    module_counts = ir_legacy_exception_marker_counts(module_text)
    if module_counts:
        functions.append(IrLegacyMarkerFunction(name="<module>", counts=module_counts))
    return sorted(functions, key=lambda item: item.name)


def format_ir_legacy_exception_marker_summary(ir: str) -> str:
    counts = ir_legacy_exception_marker_counts(ir)
    lines = ["LLVM IR legacy exception ABI marker summary:"]
    if counts:
        for marker, count in sorted(counts.items()):
            lines.append(f"- {marker}: {count}")
    else:
        lines.append("- none")
    lines.append(f"Total marker hits: {sum(counts.values())}")
    functions = ir_legacy_exception_marker_functions(ir)
    if functions:
        lines.append("Marker functions:")
        for function in functions:
            marker_text = ", ".join(
                f"{marker}={count}"
                for marker, count in sorted(function.counts.items())
            )
            lines.append(f"- {function.name}: {marker_text}")
    return "\n".join(lines)


def lower_cy_file_to_mir(path: Path, *, root: Path, search_paths: list[str] | None = None):
    root_path = str(root.resolve())
    if root_path not in sys.path:
        sys.path.insert(0, root_path)

    from cyc.compiler import _run_post_inference_hir_passes
    from cyc.hir.modules import load_semantic_hir
    from cyc.mir.lower import MirLowerer

    resolved = path.resolve()
    paths = search_paths or [str(resolved.parent), str(root)]
    hir_module = load_semantic_hir(
        str(resolved),
        search_paths=paths,
        compiled={},
        include_entry_declarations=True,
    )
    hir_module = _run_post_inference_hir_passes(hir_module)
    return MirLowerer().lower_module(hir_module)


def compile_cy_file_to_ir(path: Path, *, root: Path, search_paths: list[str] | None = None) -> str:
    root_path = str(root.resolve())
    if root_path not in sys.path:
        sys.path.insert(0, root_path)

    from cyc.compiler import compile_file

    resolved = path.resolve()
    paths = search_paths or [str(resolved.parent), str(root)]
    return compile_file(str(resolved), search_paths=paths, compiled={}, opt_level=0)


def audit_cy_file_exception_abi(
    path: Path,
    *,
    root: Path,
    search_paths: list[str] | None = None,
) -> CyFileExceptionAbiAudit:
    mir_module = lower_cy_file_to_mir(path, root=root, search_paths=search_paths)
    functions = mir_exception_abi_functions(mir_module)
    legacy_callable_storage_targets = tuple(
        sorted(getattr(mir_module, "legacy_callable_storage_target_names", ()) or ())
    )
    explicit = tuple(
        item
        for item in functions
        if item.mode == "explicit_state" or item.uses_explicit_state
    )
    ir = compile_cy_file_to_ir(path, root=root, search_paths=search_paths)
    markers = tuple(ir_legacy_exception_marker_functions(ir))
    return CyFileExceptionAbiAudit(
        path=path,
        total_functions=len(functions),
        explicit_functions=explicit,
        marker_functions=markers,
        legacy_callable_storage_targets=legacy_callable_storage_targets,
    )


def audit_cy_file_exception_abi_catching_error(
    path: Path,
    *,
    root: Path,
    search_paths: list[str] | None = None,
) -> CyFileExceptionAbiAudit:
    try:
        return audit_cy_file_exception_abi(path, root=root, search_paths=search_paths)
    except Exception as exc:
        return CyFileExceptionAbiAudit(
            path=path,
            total_functions=0,
            explicit_functions=(),
            marker_functions=(),
            error=str(exc).splitlines()[0],
        )


def _format_cy_audit_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def format_cy_file_exception_abi_batch_summary(
    audits: list[CyFileExceptionAbiAudit],
    *,
    root: Path,
    include_files: bool = True,
) -> str:
    lines = ["Cy source exception ABI summary:"]
    explicit_files = 0
    marker_files = 0
    error_files = 0
    explicit_function_count = 0
    legacy_shim_disabled_function_count = 0
    marker_hit_count = 0
    legacy_callable_storage_target_count = 0
    explicit_reason_counts: Counter[str] = Counter()
    marker_counts: Counter[str] = Counter()
    legacy_callable_storage_target_counts: Counter[str] = Counter()

    for audit in audits:
        rel_path = _format_cy_audit_path(audit.path, root)
        if audit.error is not None:
            error_files += 1
            if include_files:
                lines.append(f"- {rel_path}: error: {audit.error}")
            continue

        explicit_count = len(audit.explicit_functions)
        legacy_shim_disabled_count = sum(
            1
            for function in audit.explicit_functions
            if function.mode == "explicit_state" and not function.uses_explicit_state
        )
        marker_count = sum(sum(function.counts.values()) for function in audit.marker_functions)
        legacy_target_count = len(audit.legacy_callable_storage_targets)
        explicit_function_count += explicit_count
        legacy_shim_disabled_function_count += legacy_shim_disabled_count
        marker_hit_count += marker_count
        legacy_callable_storage_target_count += legacy_target_count
        for function in audit.explicit_functions:
            explicit_reason_counts[function.fallback_reason or "<missing>"] += 1
        for function in audit.marker_functions:
            marker_counts.update(function.counts)
        legacy_callable_storage_target_counts.update(audit.legacy_callable_storage_targets)
        if explicit_count:
            explicit_files += 1
        if marker_count:
            marker_files += 1

        if include_files:
            status = "clean" if explicit_count == 0 and marker_count == 0 else "legacy"
            lines.append(
                f"- {rel_path}: {status} "
                f"(functions={audit.total_functions}, explicit={explicit_count}, "
                f"markers={marker_count}, legacy_callable_targets={legacy_target_count})"
            )
            for target in audit.legacy_callable_storage_targets:
                lines.append(f"  legacy-callable-target: {target}")
            for function in audit.explicit_functions:
                suffix_parts = []
                if function.uses_explicit_state:
                    suffix_parts.append("hidden-state-param")
                if function.fallback_reason:
                    suffix_parts.append(f"reason={function.fallback_reason}")
                suffix = f" {' '.join(suffix_parts)}" if suffix_parts else ""
                lines.append(f"  explicit: {function.name}: {function.mode}{suffix}")
            for function in audit.marker_functions:
                marker_text = ", ".join(
                    f"{marker}={count}"
                    for marker, count in sorted(function.counts.items())
                )
                lines.append(f"  marker: {function.name}: {marker_text}")

    lines.append(
        "Totals: "
        f"files={len(audits)}, "
        f"explicit_files={explicit_files}, "
        f"marker_files={marker_files}, "
        f"error_files={error_files}, "
        f"explicit_functions={explicit_function_count}, "
        f"legacy_shim_disabled_functions={legacy_shim_disabled_function_count}, "
        f"marker_hits={marker_hit_count}, "
        f"legacy_callable_storage_targets={legacy_callable_storage_target_count}"
    )
    if explicit_reason_counts:
        lines.append("Explicit-state fallback reasons:")
        for reason, count in sorted(explicit_reason_counts.items()):
            lines.append(f"- {reason}: {count}")
    if marker_counts:
        lines.append("Legacy marker counts:")
        for marker, count in sorted(marker_counts.items()):
            lines.append(f"- {marker}: {count}")
    if legacy_callable_storage_target_counts:
        lines.append("Legacy callable storage targets:")
        for target, count in sorted(legacy_callable_storage_target_counts.items()):
            lines.append(f"- {target}: {count}")
    return "\n".join(lines)


def cy_file_exception_abi_batch_summary_dict(
    audits: list[CyFileExceptionAbiAudit],
    *,
    root: Path,
) -> dict[str, Any]:
    explicit_files = 0
    marker_files = 0
    error_files = 0
    explicit_function_count = 0
    legacy_shim_disabled_function_count = 0
    marker_hit_count = 0
    legacy_callable_storage_target_count = 0
    explicit_reason_counts: Counter[str] = Counter()
    marker_counts: Counter[str] = Counter()
    legacy_callable_storage_target_counts: Counter[str] = Counter()
    files: list[dict[str, Any]] = []

    for audit in audits:
        explicit_count = len(audit.explicit_functions)
        legacy_shim_disabled_count = sum(
            1
            for function in audit.explicit_functions
            if function.mode == "explicit_state" and not function.uses_explicit_state
        )
        marker_count = sum(sum(function.counts.values()) for function in audit.marker_functions)
        legacy_target_count = len(audit.legacy_callable_storage_targets)
        explicit_function_count += explicit_count
        legacy_shim_disabled_function_count += legacy_shim_disabled_count
        marker_hit_count += marker_count
        legacy_callable_storage_target_count += legacy_target_count
        if audit.error is not None:
            error_files += 1
        if explicit_count:
            explicit_files += 1
        if marker_count:
            marker_files += 1
        for function in audit.explicit_functions:
            explicit_reason_counts[function.fallback_reason or "<missing>"] += 1
        for function in audit.marker_functions:
            marker_counts.update(function.counts)
        legacy_callable_storage_target_counts.update(audit.legacy_callable_storage_targets)

        files.append(
            {
                "path": _format_cy_audit_path(audit.path, root),
                "status": (
                    "error"
                    if audit.error is not None
                    else "legacy"
                    if explicit_count or marker_count
                    else "clean"
                ),
                "total_functions": audit.total_functions,
                "explicit_functions": [
                    {
                        "name": function.name,
                        "mode": function.mode,
                        "uses_explicit_state": function.uses_explicit_state,
                        "external": function.external,
                        "fallback_reason": function.fallback_reason,
                    }
                    for function in audit.explicit_functions
                ],
                "marker_functions": [
                    {
                        "name": function.name,
                        "counts": dict(sorted(function.counts.items())),
                    }
                    for function in audit.marker_functions
                ],
                "legacy_callable_storage_targets": list(audit.legacy_callable_storage_targets),
                "error": audit.error,
            }
        )

    return {
        "totals": {
            "files": len(audits),
            "explicit_files": explicit_files,
            "marker_files": marker_files,
            "error_files": error_files,
            "explicit_functions": explicit_function_count,
            "legacy_shim_disabled_functions": legacy_shim_disabled_function_count,
            "marker_hits": marker_hit_count,
            "legacy_callable_storage_targets": legacy_callable_storage_target_count,
        },
        "explicit_fallback_reasons": dict(sorted(explicit_reason_counts.items())),
        "legacy_marker_counts": dict(sorted(marker_counts.items())),
        "legacy_callable_storage_target_counts": dict(sorted(legacy_callable_storage_target_counts.items())),
        "files": files,
    }


def _expand_cy_globs(root: Path, patterns: list[str] | None) -> list[Path]:
    if not patterns:
        return []
    files: list[Path] = []
    for pattern in patterns:
        files.extend(sorted(path for path in root.glob(pattern) if path.is_file()))
    return files


def _dedupe_paths(paths: list[Path]) -> list[Path]:
    seen: set[Path] = set()
    deduped: list[Path] = []
    for path in paths:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        deduped.append(path)
    return deduped


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root. Defaults to the parent of tools/.",
    )
    parser.add_argument(
        "--cy-file",
        action="append",
        type=Path,
        help="Also lower a Cy source file and print its MIR exception ABI mode inventory. Can be passed more than once.",
    )
    parser.add_argument(
        "--cy-glob",
        action="append",
        default=None,
        help="Repository-root-relative glob of Cy source files to audit. Can be passed more than once.",
    )
    parser.add_argument(
        "--keep-going",
        action="store_true",
        help="When auditing multiple Cy files, record per-file errors and continue.",
    )
    parser.add_argument(
        "--search-path",
        action="append",
        default=None,
        help="Extra Cy import search path for --cy-file. Can be passed more than once.",
    )
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help="For Cy file audits, print only aggregate totals, fallback reasons, and marker counts.",
    )
    parser.add_argument(
        "--list-residuals",
        action="store_true",
        help="Print categorized compiler-source residual hits with file, line, token, and category reason.",
    )
    parser.add_argument(
        "--summary-json",
        type=Path,
        default=None,
        help="Write a machine-readable exception ABI residual audit summary to this JSON file.",
    )
    parser.add_argument(
        "--enforce-source-budget",
        action="store_true",
        help="Fail if compiler-source residual counts exceed the current migration budget.",
    )
    parser.add_argument(
        "--source-budget",
        action="append",
        default=None,
        metavar="CATEGORY=COUNT",
        help="Override one compiler-source residual budget category. Can be passed more than once.",
    )
    args = parser.parse_args()
    try:
        source_budget = parse_source_residual_budget(args.source_budget)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    hits = scan_exception_abi_residuals(args.root)
    legacy_api_violations = scan_legacy_exception_abi_api_usage(args.root)
    legacy_callable_adapter_inventory = scan_remaining_legacy_callable_adapter_inventory(args.root)
    payload_escape_guard = user_exception_payload_escape_guard_summary(args.root)
    print(format_residual_summary(hits))
    print()
    print(format_legacy_callable_adapter_inventory(legacy_callable_adapter_inventory))
    print()
    print(format_user_exception_payload_escape_guard(payload_escape_guard))
    if args.list_residuals:
        print()
        print(format_residual_details(hits))
    cy_files = _dedupe_paths((args.cy_file or []) + _expand_cy_globs(args.root, args.cy_glob))
    single_file_audit: CyFileExceptionAbiAudit | None = None
    cy_audits: list[CyFileExceptionAbiAudit] = []
    if len(cy_files) == 1 and not args.cy_glob:
        print()
        search_paths = args.search_path if args.search_path else None
        single_file_audit = audit_cy_file_exception_abi_catching_error(
            cy_files[0],
            root=args.root,
            search_paths=search_paths,
        )
        cy_audits = [single_file_audit]
        if single_file_audit.error is not None:
            print(
                format_cy_file_exception_abi_batch_summary(
                    [single_file_audit],
                    root=args.root,
                    include_files=not args.summary_only,
                )
            )
        if args.summary_only:
            if single_file_audit.error is None:
                print(
                    format_cy_file_exception_abi_batch_summary(
                        [single_file_audit],
                        root=args.root,
                        include_files=False,
                    )
                )
        else:
            if single_file_audit.error is None:
                mir_module = lower_cy_file_to_mir(cy_files[0], root=args.root, search_paths=search_paths)
                print(format_mir_exception_abi_summary(mir_module))
                print()
                ir = compile_cy_file_to_ir(cy_files[0], root=args.root, search_paths=search_paths)
                print(format_ir_legacy_exception_marker_summary(ir))
    elif cy_files:
        print()
        search_paths = args.search_path if args.search_path else None
        audits: list[CyFileExceptionAbiAudit] = []
        for path in cy_files:
            try:
                audits.append(audit_cy_file_exception_abi(path, root=args.root, search_paths=search_paths))
            except Exception as exc:
                if not args.keep_going:
                    raise
                audits.append(
                    CyFileExceptionAbiAudit(
                        path=path,
                        total_functions=0,
                        explicit_functions=(),
                        marker_functions=(),
                        error=str(exc).splitlines()[0],
                    )
                )
        cy_audits = audits
        print(
            format_cy_file_exception_abi_batch_summary(
                audits,
                root=args.root,
                include_files=not args.summary_only,
            )
        )
    unknown = uncategorized_residuals(hits)
    budget_violations = source_residual_budget_violations(hits, source_budget) if args.enforce_source_budget else []
    failed_cy_audit = False
    if cy_files and not (len(cy_files) == 1 and not args.cy_glob):
        failed_cy_audit = any(audit.error is not None or audit.explicit_functions or audit.marker_functions for audit in audits)
    if single_file_audit is not None:
        failed_cy_audit = (
            single_file_audit.error is not None
            or bool(single_file_audit.explicit_functions)
            or bool(single_file_audit.marker_functions)
        )
    if args.summary_json is not None:
        args.summary_json.parent.mkdir(parents=True, exist_ok=True)
        args.summary_json.write_text(
            json.dumps(
                {
                    "compiler_source": residual_summary_dict(hits),
                    "legacy_exception_abi_api_usage": legacy_api_usage_summary_dict(legacy_api_violations),
                    "legacy_callable_adapter_inventory": legacy_callable_adapter_inventory_summary_dict(
                        legacy_callable_adapter_inventory
                    ),
                    "legacy_exception_abi_boundary_policy": legacy_exception_abi_boundary_policy_summary_dict(),
                    "user_exception_payload_escape_guard": payload_escape_guard,
                    "cy_sources": cy_file_exception_abi_batch_summary_dict(cy_audits, root=args.root),
                    "source_residual_budget": source_budget if args.enforce_source_budget else None,
                    "source_residual_budget_violations": budget_violations,
                    "passed": (
                        not unknown
                        and not legacy_api_violations
                        and not budget_violations
                        and not failed_cy_audit
                        and payload_escape_guard["passed"]
                    ),
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
    if (
        not unknown
        and not legacy_api_violations
        and not budget_violations
        and not failed_cy_audit
        and payload_escape_guard["passed"]
    ):
        return 0
    if unknown:
        print()
        print("Uncategorized residuals:")
        for hit in unknown:
            print(f"{hit.path}:{hit.line}:{hit.column}: {hit.token}: {hit.text}")
    if legacy_api_violations:
        print()
        print(format_legacy_api_usage_violations(legacy_api_violations))
    if budget_violations:
        print()
        print("Source residual budget violations:")
        for violation in budget_violations:
            print(f"- {violation}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
