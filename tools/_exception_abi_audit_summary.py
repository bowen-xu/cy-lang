"""Summaries and IR/MIR inspection for exception ABI audits."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from cyc.mir.exception_abi import ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS
from tools._compiler_gate_sources import read_gate_source
from tools._exception_abi_audit_models import (
    IrLegacyMarkerFunction,
    LegacyApiUsageHit,
    LegacyCallableAdapterInventoryHit,
    MirExceptionAbiFunction,
    ResidualHit,
)
from tools._exception_abi_audit_policy import (
    CATEGORIES,
    CATEGORY_BY_NAME,
    CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS,
    DEFAULT_SOURCE_RESIDUAL_BUDGET,
    IR_LEGACY_MARKERS,
    LEGACY_EXCEPTION_STATE_PARAM_NAME,
    REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS,
    REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS,
    REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS,
    REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS,
)
from tools._exception_abi_audit_scanning import category_counts, uncategorized_residuals
from tools._exception_payload_guard_policy import (
    REQUIRED_USER_EXCEPTION_PAYLOAD_ESCAPE_GUARD_PATTERNS,
)

__all__: list[str] = []


def parse_source_residual_budget(overrides: list[str] | None) -> dict[str, int]:
    """解析命令行传入的 exception ABI residual 预算覆盖项。"""
    budget = dict(DEFAULT_SOURCE_RESIDUAL_BUDGET)
    for item in overrides or []:
        if "=" not in item:
            raise ValueError(f"Invalid source residual budget override: {item}")
        category_name, raw_count = item.split("=", 1)
        category_name = category_name.strip()
        if not category_name:
            raise ValueError(f"Invalid source residual budget category: {item}")
        if category_name not in CATEGORY_BY_NAME:
            raise ValueError(
                f"Unknown source residual budget category: {category_name}"
            )
        try:
            count = int(raw_count)
        except ValueError as exc:
            message = (
                f"Invalid source residual budget count for {category_name}: {raw_count}"
            )
            raise ValueError(message) from exc
        if count < 0:
            raise ValueError(
                f"Source residual budget for {category_name} must be non-negative"
            )
        budget[category_name] = count
    return budget


def format_residual_summary(hits: list[ResidualHit]) -> str:
    """将 residual 命中按类别格式化为稳定的文本摘要。"""
    counts = category_counts(hits)
    lines = ["Exception ABI residual summary:"]
    for category in CATEGORIES:
        if counts[category.name]:
            lines.append(f"- {category.name}: {counts[category.name]}")
    if counts["uncategorized"]:
        lines.append(f"- uncategorized: {counts['uncategorized']}")
    lines.append(f"Total: {len(hits)}")
    return "\n".join(lines)


def residual_summary_dict(hits: list[ResidualHit]) -> dict[str, object]:
    """将 residual 命中转换为机器可读摘要。"""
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


def legacy_api_usage_summary_dict(hits: list[LegacyApiUsageHit]) -> dict[str, object]:
    """构造旧 exception ABI API 使用摘要及违规明细。"""
    return {
        "total": len(hits),
        "by_api": dict(sorted(Counter(hit.api for hit in hits).items())),
        "removed_imports": sorted(REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS),
        "removed_function_defs": sorted(REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS),
        "removed_internal_symbols": sorted(
            REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS
        ),
        "centralized_eligibility_apis": sorted(
            CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS
        ),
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
) -> dict[str, object]:
    """构造剩余 callable adapter 迁移库存摘要。"""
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


def legacy_exception_abi_boundary_policy_summary_dict() -> dict[str, object]:
    """返回允许保留的旧 exception ABI 边界原因。"""
    return {
        "allowed_reasons": sorted(ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS),
    }


def user_exception_payload_escape_guard_summary(root: Path) -> dict[str, object]:
    """检查用户异常 payload ownership 的源码保护模式。"""
    rel_path = "cyc/mir/exceptions.py"
    # 门面只负责组合；payload ownership 证明分布在按职责拆分的实现模块中。
    source = read_gate_source(root.resolve(), rel_path)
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


def format_user_exception_payload_escape_guard(summary: dict[str, object]) -> str:
    """将 payload escape guard 摘要格式化为可读文本。"""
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
    """格式化 residual 命中的路径、位置和分类原因。"""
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
        reason = (
            category.reason
            if category is not None
            else "not categorized; migrate or classify before accepting"
        )
        lines.append(f"- {category_name}: {len(category_hits)} ({reason})")
        for hit in category_hits:
            lines.append(
                f"  {hit.path}:{hit.line}:{hit.column}: {hit.token}: {hit.text}"
            )
    return "\n".join(lines)


def format_legacy_api_usage_violations(hits: list[LegacyApiUsageHit]) -> str:
    """格式化旧 exception ABI API 违规明细。"""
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


def format_legacy_callable_adapter_inventory(
    hits: list[LegacyCallableAdapterInventoryHit],
) -> str:
    """格式化剩余 callable adapter 符号计数。"""
    lines = ["Remaining legacy callable adapter inventory:"]
    if not hits:
        lines.append("- none")
        return "\n".join(lines)
    counts = Counter(hit.symbol for hit in hits)
    for symbol, count in sorted(counts.items()):
        lines.append(f"- {symbol}: {count}")
    lines.append(f"Total: {len(hits)}")
    return "\n".join(lines)


def mir_exception_abi_functions(mir_module: object) -> list[MirExceptionAbiFunction]:
    """从 MIR module 提取函数级 exception ABI 状态。"""
    functions: list[MirExceptionAbiFunction] = []
    for func in getattr(mir_module, "functions", []):
        mode = getattr(getattr(func, "exception_lowering_mode", None), "value", None)
        if mode is None:
            mode = str(getattr(func, "exception_lowering_mode", "unknown"))
        has_hidden_state_param = any(
            getattr(param, "name", None) == LEGACY_EXCEPTION_STATE_PARAM_NAME
            for param in getattr(func, "params", []) or []
        )
        fallback_reason = getattr(func, "explicit_exception_abi_reason", None)
        functions.append(
            MirExceptionAbiFunction(
                name=getattr(func, "name", "<unknown>"),
                mode=mode,
                uses_explicit_state=mode == "explicit_state" and has_hidden_state_param,
                external=bool(getattr(func, "is_external_declaration", False)),
                fallback_reason=(
                    None if fallback_reason is None else str(fallback_reason)
                ),
            )
        )
    return sorted(functions, key=lambda item: item.name)


def format_mir_exception_abi_summary(mir_module: object) -> str:
    """将 MIR exception ABI 函数状态格式化为摘要。"""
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
    """统计 LLVM IR 中遗留 exception ABI marker 的出现次数。"""
    return Counter(
        {marker: ir.count(marker) for marker in IR_LEGACY_MARKERS if marker in ir}
    )


_LLVM_DEFINE_RE = re.compile(
    r"^\s*define\b.*?@(?:(?:\"([^\"]+)\")|([^\(\s]+))", re.MULTILINE
)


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
    """提取包含遗留 exception ABI marker 的函数。"""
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
    """格式化 LLVM IR 遗留 marker 摘要。"""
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
                f"{marker}={count}" for marker, count in sorted(function.counts.items())
            )
            lines.append(f"- {function.name}: {marker_text}")
    return "\n".join(lines)
