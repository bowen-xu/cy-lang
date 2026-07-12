"""Compiler pipeline orchestration from Cy source to LLVM IR.

Reading guide: use this file as the central index after ``cyc/main.py`` and
``cyc/support.py``. The full reading route is documented in
``docs/code-reading-order.md``.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
import hashlib
import os
from typing import Protocol

from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.llvm_gen import LLVMCodeGen
from cyc.hir.canonicalize import HirCanonicalizer
from cyc.hir.module_dependencies import append_resolved_import_dependencies
from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.hir.nodes import HirModule
from cyc.hir.semantic_analysis import NameResolutionError, NameResolver, TypeInferrer, TypeInferError
from cyc.hir.semantic_analysis.const_eval import ConstEvaluator
from cyc.hir.semantic_analysis.monomorphize import Monomorphizer
from cyc.mir.lower import MirLowerer
from cyc.optimization import assert_no_inline_primitive_calls, optimize_ir, parse_optimization_level
from cyc.profiler import NULL_COMPILER_PROFILER


class CompileError(Exception):
    pass


class _CompilerProfiler(Protocol):
    """编译流水线使用的最小 profiler 协议。"""

    def stage(self, name: str, **meta: object) -> AbstractContextManager[None]: ...

    def event(self, name: str, **meta: object) -> None: ...


def compile_file(
    filepath: str,
    *,
    search_paths: list[str] | None = None,
    compiled: dict | None = None,
    include_entry_declarations: bool = True,
    externalize_imported_dependencies: bool = False,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler=None,
    ir_backend_provider: IRBackendProvider | None = None,
) -> str:
    """Compile a .cy file and return LLVM IR as a string.

    The phase order here is the compiler's spine. When reading a feature end to
    end, start at its HIR form, follow the resolved metadata through MIR
    lowering, then inspect the LLVM codegen mixin that consumes the MIR opcode.
    """
    profiler = profiler or NULL_COMPILER_PROFILER
    if compiled is None:
        compiled = {}
    if search_paths is None:
        search_paths = [os.path.dirname(os.path.abspath(filepath)), "."]

    abs_path = os.path.abspath(filepath)
    source_hash = _source_hash(filepath)
    normalized_opt_level = parse_optimization_level(opt_level)
    normalized_typeflow_return_gate = _normalize_typeflow_return_gate(typeflow_return_gate)
    # The LLVM cache key must include every option that can affect emitted IR.
    # HIR objects share the same compiled dict, so keep this namespace distinct.
    cache_key = (
        f"llvm:{abs_path}:{source_hash}:entry={include_entry_declarations}:"
        f"external_imports={externalize_imported_dependencies}:O{normalized_opt_level}:"
        f"typeflow_return_gate={normalized_typeflow_return_gate}:"
        f"ir_backend_provider={_ir_backend_provider_cache_key(ir_backend_provider)}"
    )
    with profiler.stage("compile.cache.lookup", cache_key=cache_key):
        if cache_key in compiled:
            profiler.event("compile.cache_hit", cache_key=cache_key)
            return compiled[cache_key]
        profiler.event("compile.cache_miss", cache_key=cache_key)

    module_name = os.path.splitext(os.path.basename(filepath))[0]
    try:
        with profiler.stage("hir.load_semantic", module=module_name):
            hir_module = load_semantic_hir(
                filepath,
                search_paths=search_paths,
                compiled=compiled,
                include_entry_declarations=include_entry_declarations,
                typeflow_return_bootstrap=normalized_typeflow_return_gate == "apply",
                typeflow_return_bootstrap_strict=normalized_typeflow_return_gate == "apply",
                profiler=profiler,
            )
        profiler.snapshot("hir.after_load_semantic", hir_module, kind="hir")
    except ModuleLoadError as e:
        raise CompileError(str(e)) from e
    # Typeflow reports may need the entry module plus already-loaded imports.
    # Attach that report universe before post-inference rewrites can add details.
    _attach_typeflow_report_modules(hir_module, compiled)
    hir_module = _run_post_inference_hir_passes(hir_module, profiler=profiler)
    profiler.snapshot("hir.after_post_inference", hir_module, kind="hir")
    _run_typeflow_return_gate(
        hir_module,
        mode=normalized_typeflow_return_gate,
        profiler=profiler,
    )

    try:
        with profiler.stage("mir.lower", module=module_name):
            lowerer = MirLowerer()
            # Split-object builds externalize imported definitions so the main
            # module links against dependency objects instead of re-emitting them.
            lowerer._externalize_imported_dependencies = externalize_imported_dependencies
            mir_module = lowerer.lower_module(hir_module)
        profiler.snapshot("mir.after_lowering", mir_module, kind="mir")
    except (TypeError, NotImplementedError, ValueError) as e:
        raise CompileError(str(e)) from e
    codegen = LLVMCodeGen(module_name, ir_backend_provider=ir_backend_provider)
    # Codegen still needs HIR class/interface surfaces for layout, vref tables,
    # reflection metadata, and imported/nested class surfaces not explicit in MIR.
    codegen.set_hir_classes(_module_class_declarations(hir_module))
    codegen.set_hir_protocols([d for d in hir_module.declarations if hasattr(d, "methods")])
    with profiler.stage("llvm.codegen", module=module_name):
        raw_ir = codegen.generate_ir(mir_module)
    profiler.snapshot("llvm.before_opt", raw_ir, kind="llvm-ir")
    with profiler.stage("llvm.optimize", opt_level=normalized_opt_level):
        result_ir = optimize_ir(raw_ir, normalized_opt_level)
    profiler.snapshot("llvm.after_opt", result_ir, kind="llvm-ir")
    with profiler.stage("llvm.inline_primitive_check", opt_level=normalized_opt_level):
        assert_no_inline_primitive_calls(result_ir, normalized_opt_level)
    compiled[cache_key] = result_ir
    return result_ir


def _run_post_inference_hir_passes(
    hir_module: HirModule,
    *,
    profiler: _CompilerProfiler | None = None,
) -> HirModule:
    profiler = profiler or NULL_COMPILER_PROFILER

    # 第一步：在初次类型推导完成后计算常量；此时 import 与类型引用均已绑定。
    try:
        with profiler.stage("hir.post_inference.const_eval"):
            hir_module = ConstEvaluator().evaluate(hir_module)
    except Exception as e:
        raise CompileError(f"Const eval error: {e}") from e

    # 第二步：单态化会物化新的 HIR，因此必须统一重建名称与类型不变量。
    with profiler.stage("hir.post_inference.monomorphize"):
        hir_module = Monomorphizer().process(hir_module)
    hir_module = _resolve_and_infer_hir(
        hir_module,
        profiler=profiler,
        stage_prefix="hir.post_inference",
    )

    # 第三步：规范化仅在实际改写 HIR 时触发第二次语义修复，避免普通模块重复开销。
    with profiler.stage("hir.post_inference.canonicalize"):
        canonicalizer = HirCanonicalizer()
        hir_module = canonicalizer.process(hir_module)
    profiler.event("hir.post_inference.canonicalize.changed", changed=canonicalizer.changed)
    if canonicalizer.changed:
        hir_module = _resolve_and_infer_hir(
            hir_module,
            profiler=profiler,
            stage_prefix="hir.post_canonicalize",
        )

    # 第四步：只向语义稳定的 HIR 附加后续 MIR/codegen 消费的 import metadata。
    with profiler.stage("hir.post_inference.import_dependencies.attach"):
        append_resolved_import_dependencies(hir_module)
    return hir_module


def _resolve_and_infer_hir(
    hir_module: HirModule,
    *,
    profiler: _CompilerProfiler,
    stage_prefix: str,
) -> HirModule:
    """重建 HIR 的名称绑定与类型不变量，并统一转换领域错误。"""

    try:
        with profiler.stage(f"{stage_prefix}.name_resolution"):
            hir_module = NameResolver().resolve(hir_module)
    except NameResolutionError as error:
        raise CompileError(str(error)) from error
    try:
        with profiler.stage(f"{stage_prefix}.type_inference"):
            return TypeInferrer().infer(hir_module)
    except TypeInferError as error:
        raise CompileError(f"Type error: {error}") from error


def _attach_typeflow_report_modules(hir_module, compiled: dict) -> None:
    modules = []
    seen: set[str] = set()
    # compiled contains mixed cache entries: HIR modules, LLVM strings, and
    # possibly other artifacts. Typeflow reporting only wants unique HIR modules.
    for item in (hir_module, *compiled.values()):
        if not isinstance(item, HirModule):
            continue
        name = getattr(item, "name", None)
        key = name if name is not None else str(id(item))
        if key in seen:
            continue
        seen.add(key)
        modules.append(item)
    report_modules = tuple(modules)
    for item in report_modules:
        item.module_metadata.typeflow_report_modules = report_modules


def _normalize_typeflow_return_gate(mode: str | None) -> str:
    from typeflow.cy_bridge import normalize_cy_typeflow_return_gate_mode

    try:
        return normalize_cy_typeflow_return_gate_mode(mode)
    except Exception as e:
        raise CompileError(str(e)) from e


def _run_typeflow_return_gate(hir_module, *, mode: str, profiler=None) -> None:
    if mode == "off":
        return
    profiler = profiler or NULL_COMPILER_PROFILER
    # Import lazily so normal compilation does not load the typeflow bridge unless
    # the gate is enabled by CLI/API options.
    from typeflow.cy_bridge import CyTypeFlowBridgeError, run_cy_typeflow_return_gate

    try:
        with profiler.stage("typeflow.return_gate", mode=mode):
            result = run_cy_typeflow_return_gate(hir_module, mode=mode)
            if result is None:
                return
            hir_module._typeflow_return_gate_result = result
            profiler.event(
                "typeflow.return_gate.result",
                mode=mode,
                reports=result.report.ok_count,
                failures=result.failure_count,
                violations=result.violation_count,
                applied_writes=result.applied_write_count,
                counts=result.counts(),
            )
    except CyTypeFlowBridgeError as e:
        raise CompileError(str(e)) from e


def _module_class_declarations(hir_module):
    classes = []
    top_level_names = set()
    for decl in hir_module.declarations:
        if hasattr(decl, "members"):
            classes.append(decl)
            top_level_names.add(decl.name)
        if hasattr(decl, "declarations"):
            # Nested classes can be referenced by generated surfaces even when
            # they are not top-level declarations; avoid duplicating shadowed names.
            classes.extend(
                nested
                for nested in decl.declarations
                if hasattr(nested, "members")
                and nested.name not in top_level_names
            )
    return classes


def _source_hash(filepath: str) -> str:
    with open(filepath, "r") as f:
        return hashlib.sha256(f.read().encode()).hexdigest()


def _ir_backend_provider_cache_key(provider: IRBackendProvider | None) -> str:
    """Return the compile cache discriminator for the optional IR provider."""

    if provider is None:
        from cyc.codegen.ir_backend_registry import default_ir_backend_provider_cache_key

        return f"default:{default_ir_backend_provider_cache_key()}"
    cache_key = getattr(provider, "cache_key", None)
    if callable(cache_key):
        return str(cache_key())
    provider_type = type(provider)
    return f"{provider_type.__module__}.{provider_type.__qualname__}:{id(provider)}"
