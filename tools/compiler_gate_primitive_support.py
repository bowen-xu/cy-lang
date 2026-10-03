"""Aggregate primitive registry, runtime, and opcode support checks."""

from __future__ import annotations

import os
import runpy
import tempfile
from pathlib import Path
from typing import Protocol, cast

from tools.compiler_gate_policy import ROOT
from tools.compiler_gate_primitives import (
    primitive_conversion_ir_summary,
    primitive_operator_mir_grounding_summary,
    primitive_operator_o0_inline_body_summary,
    primitive_operator_optimized_residual_summary,
)
from tools.compiler_gate_probe_contract import compiler_gate_probe_errors
from tools.compiler_gate_sources import read_gate_source
from tools.json_contracts import object_items

__all__: list[str] = []


class _LLJITRuntime(Protocol):
    """声明 primitive gate 需要的 LLJIT runtime capability。"""

    def cy_support_runtime_symbols(self) -> dict[str, int]:
        """返回 native support runtime 导出的符号表。"""
        ...


def native_runtime_inline_primitive_exports(
    runtime_symbols: dict[str, int], symbols: frozenset[str]
) -> list[str]:
    """提供工具层的 native_runtime_inline_primitive_exports 操作。"""
    return sorted(set(runtime_symbols) & set(symbols))


def generated_primitive_registry_summary(*, root: Path) -> dict[str, object]:
    """提供工具层的 generated_primitive_registry_summary 操作。"""
    generator_path = root / "generate_basictype_ops.py"
    checked_in_path = root / "cyc" / "grounding" / "primitive_types.py"
    with tempfile.TemporaryDirectory(prefix="cy-primitive-registry-") as tmp:
        tmp_path = Path(tmp)
        output_dir = tmp_path / "cyc" / "grounding"
        output_dir.mkdir(parents=True)
        old_cwd = Path.cwd()
        try:
            os.chdir(tmp_path)
            _ = runpy.run_path(str(generator_path), run_name="__main__")
        finally:
            os.chdir(old_cwd)
        generated = (output_dir / "primitive_types.py").read_text(encoding="utf-8")
    checked_in = checked_in_path.read_text(encoding="utf-8")
    return {
        "in_sync": generated == checked_in,
        "generator_path": str(generator_path),
        "checked_in_path": str(checked_in_path),
        "generated_bytes": len(generated.encode("utf-8")),
        "checked_in_bytes": len(checked_in.encode("utf-8")),
    }


def primitive_support_guard_summary() -> dict[str, object]:
    """提供工具层的 primitive_support_guard_summary 操作。"""
    from cyc.grounding.grounding_space import support_sources
    from cyc.lljit_loader import load_lljit
    from cyc.support_runtime_policy import (
        inline_primitive_functions,
        inline_primitive_symbols,
    )

    errors: list[str] = []
    inline_primitives = inline_primitive_functions()
    leaks = [
        {
            "symbol": grounded.c_symbol or grounded.name,
            "support_source": grounded.support_source,
        }
        for grounded in inline_primitives
        if grounded.support_source
    ]
    symbols = inline_primitive_symbols()
    native_runtime_exports: list[str] = []
    try:
        runtime = cast(_LLJITRuntime, cast(object, load_lljit()))
        runtime_symbols = runtime.cy_support_runtime_symbols()
        native_runtime_exports = native_runtime_inline_primitive_exports(
            runtime_symbols, symbols
        )
    except compiler_gate_probe_errors() as exc:  # pragma: no cover - 环境探针失败
        errors.append(
            f"native runtime symbol export check failed: {type(exc).__name__}: {exc}"
        )
    registry_sync: dict[str, object]
    try:
        registry_sync = generated_primitive_registry_summary(root=ROOT)
    except compiler_gate_probe_errors() as exc:  # pragma: no cover - 环境探针失败
        registry_sync = {
            "in_sync": False,
            "generator_path": str(ROOT / "generate_basictype_ops.py"),
            "checked_in_path": str(ROOT / "cyc" / "grounding" / "primitive_types.py"),
            "generated_bytes": 0,
            "checked_in_bytes": 0,
        }
        errors.append(
            f"primitive registry generation failed: {type(exc).__name__}: {exc}"
        )
    lookup_index: dict[str, object]
    try:
        lookup_index = primitive_grounding_lookup_index_summary(root=ROOT)
    except compiler_gate_probe_errors() as exc:  # pragma: no cover - 环境探针失败
        lookup_index = {
            "passed": False,
            "checks": {},
            "errors": [
                (
                    f"primitive grounding lookup index check failed: "
                    f"{type(exc).__name__}: {exc}"
                )
            ],
        }
        errors.extend(str(error) for error in object_items(lookup_index.get("errors")))
    mir_grounding: dict[str, object]
    try:
        mir_grounding = primitive_operator_mir_grounding_summary(root=ROOT)
    except compiler_gate_probe_errors() as exc:  # pragma: no cover - 环境探针失败
        mir_grounding = {
            "passed": False,
            "checked_functions": {},
            "numeric_opcode_leaks": {},
            "errors": [
                f"primitive MIR grounding check failed: {type(exc).__name__}: {exc}"
            ],
        }
        errors.extend(str(error) for error in object_items(mir_grounding.get("errors")))
    o0_inline_body: dict[str, object]
    try:
        o0_inline_body = primitive_operator_o0_inline_body_summary(root=ROOT)
    except compiler_gate_probe_errors() as exc:  # pragma: no cover - 环境探针失败
        o0_inline_body = {
            "passed": False,
            "expected_symbols": [],
            "used_inline_primitive_symbols": [],
            "missing_expected_symbols": [],
            "o0_body_checks": {},
            "errors": [
                f"primitive O0 inline body check failed: {type(exc).__name__}: {exc}"
            ],
        }
        errors.extend(str(error) for error in object_items(o0_inline_body.get("errors")))
    optimized_residual: dict[str, object]
    try:
        optimized_residual = primitive_operator_optimized_residual_summary(root=ROOT)
    except compiler_gate_probe_errors() as exc:  # pragma: no cover - 环境探针失败
        optimized_residual = {
            "passed": False,
            "inline_primitive_symbol_count": 0,
            "checks": [],
            "errors": [
                f"primitive optimized residual check failed: {type(exc).__name__}: {exc}"
            ],
        }
        errors.extend(str(error) for error in object_items(optimized_residual.get("errors")))
    conversion_ir: dict[str, object]
    try:
        conversion_ir = primitive_conversion_ir_summary(root=ROOT)
    except compiler_gate_probe_errors() as exc:  # pragma: no cover - 环境探针失败
        conversion_ir = {
            "passed": False,
            "checks": {},
            "errors": [
                f"primitive conversion IR check failed: {type(exc).__name__}: {exc}"
            ],
        }
        errors.extend(str(error) for error in object_items(conversion_ir.get("errors")))
    fallback_guard: dict[str, object]
    try:
        fallback_guard = primitive_numeric_opcode_fallback_guard_summary(root=ROOT)
    except compiler_gate_probe_errors() as exc:  # pragma: no cover - 环境探针失败
        fallback_guard = {
            "passed": False,
            "checks": {},
            "errors": [
                (
                    f"primitive numeric opcode fallback guard check failed: "
                    f"{type(exc).__name__}: {exc}"
                )
            ],
        }
        errors.extend(str(error) for error in object_items(fallback_guard.get("errors")))
    return {
        "passed": (
            bool(inline_primitives)
            and not leaks
            and not native_runtime_exports
            and registry_sync["in_sync"]
            and lookup_index.get("passed") is True
            and mir_grounding.get("passed") is True
            and o0_inline_body.get("passed") is True
            and optimized_residual.get("passed") is True
            and conversion_ir.get("passed") is True
            and fallback_guard.get("passed") is True
            and not errors
        ),
        "inline_primitive_symbol_count": len(inline_primitives),
        "runtime_support_sources": sorted(support_sources()),
        "inline_primitive_support_source_leaks": leaks,
        "native_runtime_inline_primitive_exports": native_runtime_exports,
        "generated_primitive_registry": registry_sync,
        "primitive_grounding_lookup_index": lookup_index,
        "primitive_operator_mir_grounding": mir_grounding,
        "primitive_operator_o0_inline_body": o0_inline_body,
        "primitive_operator_optimized_residual": optimized_residual,
        "primitive_conversion_ir": conversion_ir,
        "primitive_numeric_opcode_fallback_guard": fallback_guard,
        "primitive_registry_generation_errors": errors,
    }


def primitive_grounding_lookup_index_summary(*, root: Path = ROOT) -> dict[str, object]:
    """提供工具层的 primitive_grounding_lookup_index_summary 操作。"""
    source = (root / "cyc" / "grounding" / "grounding_space.py").read_text(
        encoding="utf-8"
    )
    checks = {
        "primitive_functions_are_cached": "_PRIMITIVE_FUNCTIONS = _collect_primitive_functions()"
        in source,
        "primitive_symbol_index_is_cached": (
            "_PRIMITIVE_FUNCTION_BY_NAME" in source
            and ".setdefault(_func.name, _func)" in source
            and ".setdefault(_func.c_symbol or _func.name, _func)" in source
        ),
        "primitive_method_signature_index_is_cached": (
            "_PRIMITIVE_METHOD_BY_SIGNATURE" in source
            and "_PRIMITIVE_METHOD_BY_SIGNATURE[(_type_name, _method_name, _func.params)] = _func"
            in source
        ),
        "primitive_single_method_fallback_is_cached": (
            "_PRIMITIVE_SINGLE_METHOD" in source
            and "_PRIMITIVE_SINGLE_METHOD[(_type_name, _method_name)] = _overloads[0]"
            in source
        ),
        "grounding_space_function_uses_index": "return _PRIMITIVE_FUNCTION_BY_NAME.get(name)"
        in source,
        "primitive_method_function_uses_signature_index": (
            "_PRIMITIVE_METHOD_BY_SIGNATURE.get((type_name, method_name, expected))"
            in source
            and "_PRIMITIVE_SINGLE_METHOD.get(method_key)" in source
        ),
        "all_grounded_functions_are_cached": (
            "_ALL_GROUNDED_FUNCTIONS = _collect_all_grounded_functions()" in source
            and "return _ALL_GROUNDED_FUNCTIONS" in source
        ),
        "all_primitive_functions_returns_cached_tuple": "return _PRIMITIVE_FUNCTIONS"
        in source,
        "support_sources_are_cached": (
            "_SUPPORT_SOURCES = _collect_support_sources()" in source
            and "return _SUPPORT_SOURCES" in source
        ),
        "primitive_methods_are_cached": (
            "_PRIMITIVE_METHODS:" in source
            and "MappingProxyType({" in source
            and "return _PRIMITIVE_METHODS" in source
        ),
        "primitive_methods_are_read_only": (
            "from types import MappingProxyType" in source
            and "_PRIMITIVE_METHODS:" in source
            and "name: MappingProxyType({" in source
        ),
        "grounding_space_function_has_no_linear_primitive_scan": (
            "for func in all_primitive_functions():"
        )
        not in source,
        "primitive_method_function_has_no_linear_overload_scan": "for target in overloads:"
        not in source,
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "errors": [name for name, ok in checks.items() if not ok],
    }


def primitive_numeric_opcode_fallback_guard_summary(
    *, root: Path = ROOT
) -> dict[str, object]:
    """提供工具层的 primitive_numeric_opcode_fallback_guard_summary 操作。"""
    expressions_source = read_gate_source(root, "cyc/mir/expressions.py")
    expr_utils_source = read_gate_source(root, "cyc/mir/expr_utils.py")
    expression_contract_source = (root / "cyc/mir/expression_contract.py").read_text(
        encoding="utf-8"
    )
    helper_source = ""
    marker = "def _requires_inline_primitive_binop"
    if marker in expressions_source:
        helper_source = expressions_source.split(marker, 1)[1].split("\n    def ", 1)[0]
    unary_helper_source = ""
    unary_marker = "def _requires_inline_primitive_unary"
    if unary_marker in expressions_source:
        unary_helper_source = expressions_source.split(unary_marker, 1)[1].split(
            "\n    def ", 1
        )[0]
    shared_helper_source = ""
    shared_marker = "def _type_requires_inline_primitive_operator"
    if shared_marker in expressions_source:
        shared_helper_source = expressions_source.split(shared_marker, 1)[1].split(
            "\n    def ", 1
        )[0]
    primitive_kind_constant_source = ""
    constant_marker = "INLINE_PRIMITIVE_OPERATOR_KINDS:"
    if constant_marker in expression_contract_source:
        primitive_kind_constant_source = expression_contract_source.split(
            constant_marker, 1
        )[1].split("\n\n", 1)[0]
    guard_call_index = expressions_source.find(
        "if self._requires_inline_primitive_binop(expr):"
    )
    map_call_index = expressions_source.find(
        "opcode=self._map_binop(expr.op)",
        max(guard_call_index, 0),
    )
    unary_guard_call_index = expressions_source.find(
        "if self._requires_inline_primitive_unary(expr):"
    )
    neg_opcode_index = expressions_source.find("opcode=Opcode.NEG")
    required_ops = (
        '"+"',
        '"-"',
        '"*"',
        '"/"',
        '"//"',
        '"%"',
        '"&"',
        '"|"',
        '"^"',
        '"<<"',
        '">>"',
        '"=="',
        '"!="',
        '"<"',
        '"<="',
        '">"',
        '">="',
    )
    checks = {
        "numeric_guard_helper_present": bool(helper_source),
        "numeric_guard_called_before_map_binop": guard_call_index >= 0
        and map_call_index >= 0
        and guard_call_index < map_call_index,
        "numeric_guard_reports_direct_fallback": "direct numeric MIR opcode fallback"
        in expressions_source,
        "numeric_guard_primitive_kind_set_is_module_constant": (
            bool(primitive_kind_constant_source)
            and "canonical.kind in INLINE_PRIMITIVE_OPERATOR_KINDS"
            in shared_helper_source
        ),
        "numeric_guard_shared_type_helper_present": bool(shared_helper_source),
        "numeric_guard_shared_type_helper_excludes_str": "PrimitiveKind.STR"
        not in primitive_kind_constant_source,
        "numeric_guard_shared_type_helper_has_no_inline_kind_set": "PrimitiveKind."
        not in shared_helper_source,
        "numeric_guard_binop_uses_shared_type_helper": "_type_requires_inline_primitive_operator"
        in helper_source,
        "numeric_guard_covers_arithmetic_bitwise_shift_comparison": all(
            op in helper_source for op in required_ops
        ),
        "numeric_guard_comparison_uses_operand_types": (
            "if expr.op in comparison_ops" in helper_source
            and "else (*operand_types, expr.resolved_type)" in helper_source
        ),
        "numeric_guard_binop_has_no_inline_primitive_kind_set": "PrimitiveKind."
        not in helper_source,
        "unary_numeric_guard_helper_present": bool(unary_helper_source),
        "unary_numeric_guard_called_before_neg_opcode": (
            unary_guard_call_index >= 0
            and neg_opcode_index >= 0
            and unary_guard_call_index < neg_opcode_index
        ),
        "unary_numeric_guard_covers_positive_negative_invert": all(
            op in unary_helper_source for op in ('"+"', '"-"', '"~"')
        ),
        "unary_numeric_guard_excludes_logical_not": '"not"' not in unary_helper_source,
        "unary_numeric_guard_uses_shared_type_helper": "_type_requires_inline_primitive_operator"
        in unary_helper_source,
        "unary_numeric_guard_has_no_inline_primitive_kind_set": "PrimitiveKind."
        not in unary_helper_source,
        "map_binop_unknown_operator_is_fail_fast": "Unsupported direct numeric opcode fallback"
        in expr_utils_source,
    }
    errors = [name for name, passed in checks.items() if not passed]
    return {
        "passed": not errors,
        "checks": checks,
        "errors": errors,
    }
