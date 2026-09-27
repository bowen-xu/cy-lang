"""AST scanners for explicit-state and retired exception ABI surfaces."""

from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path

from tools._exception_abi_audit_models import (
    LegacyApiUsageHit,
    LegacyCallableAdapterInventoryHit,
    ResidualHit,
)
from tools._exception_abi_audit_policy import (
    CATEGORY_BY_PATH,
    CENTRALIZED_LEGACY_EXCEPTION_ABI_CONTEXT_METHOD_APIS,
    CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS,
    DEFAULT_SOURCE_RESIDUAL_BUDGET,
    REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS,
    REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS,
    REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS,
    REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS,
    TOKENS,
)
from tools._exception_payload_guard_policy import (
    LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS,
)

__all__: list[str] = []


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
    if rel_path.startswith("cyc/mir/function_") and rel_path not in {
        "cyc/mir/function_contract.py",
        "cyc/mir/function_host.py",
        "cyc/mir/function_params.py",
    }:
        return "lowering_policy"
    if rel_path.startswith("cyc/mir/_exception_lowering_"):
        return "exception_lowering_helpers"
    if rel_path.startswith("cyc/mir/exception_") and not rel_path.endswith(
        ("_contract.py", "_host.py")
    ):
        return "exception_lowering_helpers"
    if rel_path.startswith("cyc/mir/_variant_lowering_"):
        return "legacy_bridge_call_sites"
    if rel_path.startswith("cyc/mir/_expression_lowering_"):
        return "legacy_bridge_call_sites"
    if rel_path.startswith("cyc/mir/attribute_call_"):
        return "legacy_bridge_call_sites"
    if rel_path.startswith("cyc/codegen/_container_runtime_"):
        return "codegen_legacy_layout_boundary"
    category = CATEGORY_BY_PATH.get(rel_path)
    return category.name if category is not None else None


def scan_exception_abi_residuals(root: Path) -> list[ResidualHit]:
    """提供工具层的 scan_exception_abi_residuals 操作。"""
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
                # 标识符残留必须按完整名称匹配，避免 ExceptionState 误报
                # ExceptionStatementUnwindAnalysisMixin 等已公开职责名称。
                pattern = re.compile(rf"\b{re.escape(token)}\b")
                for match in pattern.finditer(line):
                    start = match.start()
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
            if (
                isinstance(node, ast.ImportFrom)
                and node.module == "cyc.mir.exception_abi"
            ):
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
                                allowed_paths=tuple(
                                    sorted(LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS)
                                ),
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
                            allowed_paths=tuple(
                                sorted(LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS)
                            ),
                        )
                    )
            if (
                isinstance(node, ast.ClassDef)
                and node.name in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS
            ):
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
            if (
                isinstance(node, ast.Attribute)
                and node.attr in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS
            ):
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
                and node.attr
                not in CENTRALIZED_LEGACY_EXCEPTION_ABI_CONTEXT_METHOD_APIS
                and rel_path not in LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS
            ):
                hits.append(
                    LegacyApiUsageHit(
                        path=rel_path,
                        line=node.lineno,
                        column=node.col_offset + 1,
                        api=node.attr,
                        usage="centralized_attribute",
                        allowed_paths=tuple(
                            sorted(LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS)
                        ),
                    )
                )
            if (
                isinstance(node, ast.Name)
                and node.id in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS
            ):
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
                        allowed_paths=tuple(
                            sorted(LEGACY_EXCEPTION_ABI_ELIGIBILITY_OWNER_PATHS)
                        ),
                    )
                )
            if (
                isinstance(node, ast.arg)
                and node.arg in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS
            ):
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
            if (
                isinstance(node, ast.keyword)
                and node.arg in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS
            ):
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
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and node.value in REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS
            ):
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


def scan_remaining_legacy_callable_adapter_inventory(
    root: Path,
) -> list[LegacyCallableAdapterInventoryHit]:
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
    """提供工具层的 uncategorized_residuals 操作。"""
    return [hit for hit in hits if hit.category is None]


def category_counts(hits: list[ResidualHit]) -> Counter[str]:
    """提供工具层的 category_counts 操作。"""
    return Counter(hit.category or "uncategorized" for hit in hits)


def source_residual_budget_violations(
    hits: list[ResidualHit],
    budget: dict[str, int] | None = None,
) -> list[str]:
    """提供工具层的 source_residual_budget_violations 操作。"""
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
