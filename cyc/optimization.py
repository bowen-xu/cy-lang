"""LLVM optimization level handling."""

from __future__ import annotations

import re
from typing import Literal


OptimizationLevel = Literal[0, 1, 2, 3]


def parse_optimization_level(value: str | int | None) -> OptimizationLevel:
    """Normalize CLI/API optimization level values to 0..3."""
    if value is None:
        return 0
    if isinstance(value, int):
        level = value
    else:
        text = value.strip()
        if text.startswith("-O"):
            text = text[2:]
        elif text.startswith("O"):
            text = text[1:]
        try:
            level = int(text)
        except ValueError as exc:
            raise ValueError(f"Invalid optimization level: {value}") from exc
    if level not in (0, 1, 2, 3):
        raise ValueError(f"Invalid optimization level: {value}")
    return level  # type: ignore[return-value]


def optimize_ir(ir_str: str, opt_level: str | int | None = 0) -> str:
    """Run LLVM optimization passes for the requested level."""
    level = parse_optimization_level(opt_level)
    if level == 0:
        return ir_str

    import llvmlite.binding as llvm

    _init_llvm()
    mod = llvm.parse_assembly(ir_str)
    mod.verify()

    target = llvm.Target.from_triple(mod.triple or llvm.get_default_triple())
    target_machine = target.create_target_machine(opt=level)
    pto = llvm.PipelineTuningOptions(speed_level=level, size_level=0)
    pass_builder = llvm.create_pass_builder(target_machine, pto)
    module_pass_manager = pass_builder.getModulePassManager()
    module_pass_manager.run(mod, pass_builder)
    mod.verify()
    return str(mod)


def inline_primitive_symbols() -> frozenset[str]:
    """Return grounded primitive symbols that must not survive optimized IR as calls."""
    from cyc.codegen.inline_builtins import is_supported_inline_primitive
    from cyc.grounding.grounding_space import all_grounded_functions

    return frozenset(
        grounded.c_symbol or grounded.name
        for grounded in all_grounded_functions()
        if is_supported_inline_primitive(grounded)
    )


def assert_no_inline_primitive_calls(ir_str: str, opt_level: str | int | None = 0) -> None:
    """Fail if optimized IR still calls a grounded primitive marked always-inline."""
    level = parse_optimization_level(opt_level)
    if level == 0:
        return
    symbols = inline_primitive_symbols()
    if not symbols:
        return

    call_re = re.compile(r"\bcall\b[^@\n]*@\"?([A-Za-z_][A-Za-z0-9_]*)\"?")
    leaked: list[str] = []
    seen: set[str] = set()
    for match in call_re.finditer(ir_str):
        symbol = match.group(1)
        if symbol in symbols and symbol not in seen:
            seen.add(symbol)
            leaked.append(symbol)
    if leaked:
        preview = ", ".join(sorted(leaked)[:8])
        more = "" if len(leaked) <= 8 else f", ... ({len(leaked)} total)"
        raise RuntimeError(f"Inline primitive call survived O{level} optimization: {preview}{more}")


def _init_llvm() -> None:
    import llvmlite.binding as llvm

    if not getattr(_init_llvm, "_done", False):
        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        _init_llvm._done = True
