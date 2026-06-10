"""Compiler pipeline orchestration from Cy source to LLVM IR."""

from __future__ import annotations

import hashlib
import os

from cyc.codegen.llvm_gen import LLVMCodeGen
from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.hir.semantic_analysis import NameResolutionError, NameResolver, TypeInferrer, TypeInferError
from cyc.hir.semantic_analysis.const_eval import ConstEvaluator
from cyc.hir.semantic_analysis.monomorphize import Monomorphizer
from cyc.mir.lower import MirLowerer
from cyc.optimization import assert_no_inline_primitive_calls, optimize_ir, parse_optimization_level


class CompileError(Exception):
    pass


def compile_file(
    filepath: str,
    *,
    search_paths: list[str] | None = None,
    compiled: dict | None = None,
    opt_level: str | int | None = 0,
) -> str:
    """Compile a .cy file and return LLVM IR as a string."""
    if compiled is None:
        compiled = {}
    if search_paths is None:
        search_paths = [os.path.dirname(os.path.abspath(filepath)), "."]

    abs_path = os.path.abspath(filepath)
    source_hash = _source_hash(filepath)
    normalized_opt_level = parse_optimization_level(opt_level)
    cache_key = f"llvm:{abs_path}:{source_hash}:O{normalized_opt_level}"
    if cache_key in compiled:
        return compiled[cache_key]

    module_name = os.path.splitext(os.path.basename(filepath))[0]
    try:
        hir_module = load_semantic_hir(
            filepath,
            search_paths=search_paths,
            compiled=compiled,
            include_entry_declarations=True,
        )
    except ModuleLoadError as e:
        raise CompileError(str(e)) from e

    hir_module = _run_post_inference_hir_passes(hir_module)

    try:
        mir_module = MirLowerer().lower_module(hir_module)
    except (TypeError, NotImplementedError, ValueError) as e:
        raise CompileError(str(e)) from e
    codegen = LLVMCodeGen(module_name)
    codegen.set_hir_classes([d for d in hir_module.declarations if hasattr(d, "members")])
    codegen.set_hir_protocols([d for d in hir_module.declarations if hasattr(d, "methods")])
    result_ir = optimize_ir(codegen.generate_ir(mir_module), normalized_opt_level)
    assert_no_inline_primitive_calls(result_ir, normalized_opt_level)
    compiled[cache_key] = result_ir
    return result_ir


def _run_post_inference_hir_passes(hir_module):
    try:
        hir_module = ConstEvaluator().evaluate(hir_module)
    except Exception as e:
        raise CompileError(f"Const eval error: {e}") from e

    hir_module = Monomorphizer().process(hir_module)
    try:
        hir_module = NameResolver().resolve(hir_module)
    except NameResolutionError as e:
        raise CompileError(str(e)) from e
    try:
        hir_module = TypeInferrer().infer(hir_module)
    except TypeInferError as e:
        raise CompileError(f"Type error: {e}") from e
    return hir_module


def _source_hash(filepath: str) -> str:
    with open(filepath, "r") as f:
        return hashlib.sha256(f.read().encode()).hexdigest()
