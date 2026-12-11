"""Executable and IR guards for primitive lowering."""

from __future__ import annotations

import tempfile
import textwrap
from pathlib import Path
from typing import Protocol, cast

from cyc.hir.nodes import HirModule
from cyc.mir.eh import MirInvokeTerminator
from cyc.mir.ir import MirInstr, MirModule
from tools.compiler_gate_policy import (
    REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS,
    ROOT,
)
from tools.compiler_gate_probe_contract import compiler_gate_probe_errors
from tools.json_contracts import object_items

__all__: list[str] = [
    "primitive_conversion_gate_source",
    "primitive_conversion_ir_summary",
    "primitive_operator_gate_expected_targets",
    "primitive_operator_gate_source",
    "primitive_operator_mir_grounding_summary",
    "primitive_operator_o0_inline_body_summary",
    "primitive_operator_optimized_residual_summary",
]


class _ModuleLowerer(Protocol):
    """Declare the module lowering capabilities required by the primitive gate."""

    def lower_module(self, hir_module: HirModule) -> MirModule:
        """Lower a semantically analyzed HIR module to MIR."""
        ...


def primitive_operator_gate_source() -> str:
    """Return Cy source code for verifying primitive operator grounding."""
    return textwrap.dedent("""
        def arithmetic(x: int64, y: int64) -> int64:
            return (x + y) - (x * y)

        def quotient(x: int64, y: int64) -> int64:
            return x // y

        def ratio(x: int64, y: int64) -> float64:
            return x / y

        def remainder(x: int64, y: int64) -> int64:
            return x % y

        def bit_ops(x: int64, y: int64) -> int64:
            return (x & y) | (x ^ y)

        def shifted(x: int64, y: int64) -> int64:
            return (x << y) + (x >> y)

        def int_cmp(x: int64, y: int64) -> bool:
            return (((x == y) | (x != y)) | ((x < y) | (x <= y))) | ((x > y) | (x >= y))

        def float_math(x: float64, y: float64) -> float64:
            return (x + y) / y

        def float_cmp(x: float64, y: float64) -> bool:
            return (((x == y) | (x != y)) | ((x < y) | (x <= y))) | ((x > y) | (x >= y))

        def bool_bits(x: bool, y: bool) -> bool:
            return (x & y) | (x ^ y)

        def bool_cmp(x: bool, y: bool) -> bool:
            return (((x == y) | (x != y)) | ((x < y) | (x <= y))) | ((x > y) | (x >= y))

        def mixed(x: int64, y: float64) -> float64:
            return x + y

        def plus_int(x: int64) -> int64:
            return +x

        def plus_float(x: float64) -> float64:
            return +x

        def plus_bool(x: bool) -> bool:
            return +x

        def neg_int(x: int64) -> int64:
            return -x

        def neg_float(x: float64) -> float64:
            return -x

        def invert_int(x: int64) -> int64:
            return ~x

        def invert_bool(x: bool) -> bool:
            return ~x

        def main() -> int64:
            return 0
    """).lstrip()


def primitive_operator_gate_expected_targets() -> dict[str, set[str]]:
    """Return the expected set of inline primitive symbols generated for each representative function."""
    return {
        "arithmetic": {"_add_int64_int64", "_sub_int64_int64", "_mul_int64_int64"},
        "quotient": {"_truncdiv_int64_int64"},
        "ratio": {"_div_int64_int64"},
        "remainder": {"_mod_int64_int64"},
        "bit_ops": {"_and_int64_int64", "_or_int64_int64", "_xor_int64_int64"},
        "shifted": {"_shl_int64_int64", "_shr_int64_int64"},
        "int_cmp": {
            "_eq_int64_int64",
            "_ne_int64_int64",
            "_lt_int64_int64",
            "_le_int64_int64",
            "_gt_int64_int64",
            "_ge_int64_int64",
        },
        "float_math": {"_add_float64_float64", "_div_float64_float64"},
        "float_cmp": {
            "_eq_float64_float64",
            "_ne_float64_float64",
            "_lt_float64_float64",
            "_le_float64_float64",
            "_gt_float64_float64",
            "_ge_float64_float64",
        },
        "bool_bits": {"_and_bool_bool", "_or_bool_bool", "_xor_bool_bool"},
        "bool_cmp": {
            "_eq_bool_bool",
            "_ne_bool_bool",
            "_lt_bool_bool",
            "_le_bool_bool",
            "_gt_bool_bool",
            "_ge_bool_bool",
        },
        "mixed": {"_add_int64_float64"},
        "plus_int": {"_pos_int64"},
        "plus_float": {"_pos_float64"},
        "plus_bool": {"_pos_bool"},
        "neg_int": {"_neg_int64"},
        "neg_float": {"_neg_float64"},
        "invert_int": {"_invert_int64"},
        "invert_bool": {"_invert_bool"},
    }


def _write_primitive_operator_gate_source(tmpdir: str) -> Path:
    path = Path(tmpdir) / "primitive_grounding_gate.cy"
    _ = path.write_text(primitive_operator_gate_source(), encoding="utf-8")
    return path


def primitive_operator_mir_grounding_summary(*, root: Path = ROOT) -> dict[str, object]:
    """Compile representative operator source code and check MIR grounding targets."""
    from cyc.compiler import run_post_inference_hir_passes
    from cyc.hir.modules import load_semantic_hir
    from cyc.mir.ir import Opcode
    from cyc.mir.lower import MirLowerer

    expected_targets = primitive_operator_gate_expected_targets()
    numeric_opcodes = {
        Opcode.ADD,
        Opcode.SUB,
        Opcode.MUL,
        Opcode.DIV,
        Opcode.IDIV,
        Opcode.MOD,
        Opcode.NEG,
        Opcode.AND,
        Opcode.OR,
        Opcode.XOR,
        Opcode.SHL,
        Opcode.SHR,
        Opcode.CMP_EQ,
        Opcode.CMP_NE,
        Opcode.CMP_LT,
        Opcode.CMP_LE,
        Opcode.CMP_GT,
        Opcode.CMP_GE,
    }
    with tempfile.TemporaryDirectory() as tmpdir:
        path = _write_primitive_operator_gate_source(tmpdir)
        hir_module = load_semantic_hir(
            str(path),
            search_paths=[tmpdir, str(root)],
            compiled={},
            include_entry_declarations=True,
        )
        hir_module = run_post_inference_hir_passes(hir_module)
        lowerer_type = cast(type[_ModuleLowerer], MirLowerer)
        mir_module = lowerer_type().lower_module(hir_module)

    functions = {func.name: func for func in mir_module.functions}
    checked_functions: dict[str, dict[str, list[str]]] = {}
    numeric_opcode_leaks: dict[str, list[str]] = {}
    errors: list[str] = []
    for name, expected in expected_targets.items():
        func = functions.get(name)
        if func is None:
            errors.append(f"missing MIR function: {name}")
            continue
        targets: set[str] = set()
        leaked: list[str] = []
        for block in func.blocks.values():
            for raw_instr in block.instructions:
                instr = cast(MirInstr, raw_instr)
                if (
                    instr.opcode == Opcode.CALL
                    and instr.lhs is not None
                    and instr.lhs.kind == "const"
                ):
                    targets.add(str(instr.lhs.value))
                if instr.opcode in numeric_opcodes:
                    leaked.append(instr.opcode.name)
            terminator = block.terminator
            if not isinstance(terminator, MirInvokeTerminator):
                continue
            if terminator.callee.kind == "const":
                targets.add(str(terminator.callee.value))
        missing = sorted(expected - targets)
        if missing:
            errors.append(f"{name} missing grounded inline primitive call(s): {', '.join(missing)}")
        if leaked:
            numeric_opcode_leaks[name] = sorted(leaked)
            errors.append(
                "{} lowered user primitive operator to MIR numeric opcode(s): {}".format(
                    name, ", ".join(sorted(leaked))
                )
            )
        checked_functions[name] = {
            "expected_targets": sorted(expected),
            "actual_targets": sorted(targets),
        }
    return {
        "passed": not errors,
        "checked_functions": checked_functions,
        "numeric_opcode_leaks": numeric_opcode_leaks,
        "errors": errors,
    }


def primitive_operator_o0_inline_body_summary(*, root: Path = ROOT) -> dict[str, object]:
    """Check whether O0 LLVM IR preserves the expected inline primitive body."""
    from cyc.compiler import compile_file
    from tools.compare_fibonacci_perf import inline_primitive_o0_body_summary

    expected_symbols = sorted(
        {
            symbol
            for targets in primitive_operator_gate_expected_targets().values()
            for symbol in targets
        }
    )
    with tempfile.TemporaryDirectory() as tmpdir:
        path = _write_primitive_operator_gate_source(tmpdir)
        ir = compile_file(str(path), search_paths=[tmpdir, str(root)], compiled={}, opt_level=0)
    body_checks = inline_primitive_o0_body_summary(ir)
    used_symbols = sorted(
        str(symbol) for symbol in object_items(body_checks.get("used_inline_primitive_symbols"))
    )
    missing = sorted(set(expected_symbols) - set(used_symbols))
    errors: list[str] = []
    if missing:
        errors.append(
            "representative primitive operator O0 IR did not use expected "
            + "inline primitive symbol(s): "
            + ", ".join(missing)
        )
    return {
        "passed": not errors,
        "expected_symbols": expected_symbols,
        "used_inline_primitive_symbols": used_symbols,
        "missing_expected_symbols": missing,
        "o0_body_checks": body_checks,
        "errors": errors,
    }


def primitive_operator_optimized_residual_summary(
    *,
    root: Path = ROOT,
    opt_levels: tuple[str, ...] = REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS,
) -> dict[str, object]:
    """Check whether inline primitive residuals are eliminated at optimization levels."""
    from cyc.compiler import compile_file
    from cyc.optimization import assert_no_inline_primitive_calls
    from cyc.support_runtime_policy import inline_primitive_symbols

    symbols = inline_primitive_symbols()
    checks: list[dict[str, object]] = []
    errors: list[str] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        path = _write_primitive_operator_gate_source(tmpdir)
        for opt in opt_levels:
            try:
                ir = compile_file(
                    str(path),
                    search_paths=[tmpdir, str(root)],
                    compiled={},
                    opt_level=opt,
                )
                assert_no_inline_primitive_calls(ir, opt)
            except compiler_gate_probe_errors() as exc:
                message = f"{opt}: {type(exc).__name__}: {exc}"
                errors.append(message)
                checks.append({"opt": opt, "passed": False, "error": message})
            else:
                checks.append({"opt": opt, "passed": True, "error": None})
    return {
        "passed": bool(symbols) and bool(checks) and not errors,
        "inline_primitive_symbol_count": len(symbols),
        "checks": checks,
        "errors": errors,
    }


def primitive_conversion_gate_source() -> str:
    """Return Cy source code for verifying primitive conversion lowering."""
    return textwrap.dedent("""
        def widen_signed(x: int8) -> int64:
            y: int64 = x
            return y

        def widen_unsigned(x: uint8) -> uint64:
            y: uint64 = x
            return y

        def narrow_integer(x: int64) -> int8:
            y: int8 = x
            return y

        def signed_to_float(x: int32) -> float64:
            y: float64 = x
            return y

        def unsigned_to_float(x: uint32) -> float64:
            y: float64 = x
            return y

        def float_to_signed(x: float64) -> int32:
            y: int32 = x
            return y

        def float_to_unsigned(x: float64) -> uint32:
            y: uint32 = x
            return y

        def widen_float(x: float32) -> float64:
            y: float64 = x
            return y

        def narrow_float(x: float64) -> float32:
            y: float32 = x
            return y

        def main() -> int64:
            return widen_signed(-1)
    """).lstrip()


def _write_primitive_conversion_gate_source(tmpdir: str) -> Path:
    path = Path(tmpdir) / "primitive_conversion_gate.cy"
    _ = path.write_text(primitive_conversion_gate_source(), encoding="utf-8")
    return path


def primitive_conversion_ir_summary(*, root: Path = ROOT) -> dict[str, object]:
    """Compile the conversion fixture and return the LLVM IR inspection summary."""
    from cyc.compiler import compile_file
    from cyc.optimization import assert_no_inline_primitive_calls
    from tools.compare_fibonacci_perf import extract_ir_function

    errors: list[str] = []
    checks: dict[str, bool] = {}
    expected_snippets = {
        "widen_signed_uses_sext": ("widen_signed", "sext i8"),
        "widen_unsigned_uses_zext": ("widen_unsigned", "zext i8"),
        "narrow_integer_uses_trunc": ("narrow_integer", "trunc i64"),
        "signed_to_float_uses_sitofp": ("signed_to_float", "sitofp i32"),
        "unsigned_to_float_uses_uitofp": ("unsigned_to_float", "uitofp i32"),
        "float_to_signed_uses_saturating_intrinsic": (
            "float_to_signed",
            "llvm.fptosi.sat.i32.f64",
        ),
        "float_to_unsigned_uses_saturating_intrinsic": (
            "float_to_unsigned",
            "llvm.fptoui.sat.i32.f64",
        ),
        "widen_float_uses_fpext": ("widen_float", "fpext float"),
        "narrow_float_uses_fptrunc": ("narrow_float", "fptrunc double"),
    }
    with tempfile.TemporaryDirectory() as tmpdir:
        path = _write_primitive_conversion_gate_source(tmpdir)
        ir_o0 = compile_file(str(path), search_paths=[tmpdir, str(root)], compiled={}, opt_level=0)
        ir_o3 = compile_file(str(path), search_paths=[tmpdir, str(root)], compiled={}, opt_level=3)
    for check_name, (function_name, snippet) in expected_snippets.items():
        function_ir = extract_ir_function(ir_o0, function_name)
        passed = snippet in function_ir
        checks[check_name] = passed
        if not passed:
            errors.append(f"{function_name} O0 IR is missing expected conversion op: {snippet}")
    try:
        assert_no_inline_primitive_calls(ir_o3, 3)
    except compiler_gate_probe_errors() as exc:
        checks["optimized_residual_clean"] = False
        errors.append(
            "O3 primitive conversion IR residual check failed: " + f"{type(exc).__name__}: {exc}"
        )
    else:
        checks["optimized_residual_clean"] = True
    return {
        "passed": all(checks.values()) and not errors,
        "checks": checks,
        "errors": errors,
    }
