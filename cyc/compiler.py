"""Orchestration of the compilation pipeline from Cy source to LLVM IR.

Start with ``cyc.main`` to understand CLI modes, then follow ``compile_file()`` in this module
as the main backbone across stages;
support linking, JIT, and artifact generation live in ``cyc.support``. See
``docs/compiler/code-reading-order.md`` for the full reading order.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from types import MappingProxyType
from typing import Final, Protocol, cast

from cyc.codegen.debug_manifest import CyDebugManifest
from cyc.codegen.declaration_context import CodegenDeclarationContext
from cyc.codegen.ir_backend_provider import (
    IRBackendCacheKeyProvider,
    IRBackendProvider,
)
from cyc.codegen.llvm_gen import LLVMCodeGen
from cyc.compilation_inputs import CompilationInputs
from cyc.hir.diagnostics import (
    CompilerDiagnostic,
    DiagnosticSink,
    exception_source_location,
)
from cyc.hir.module_dependencies import append_resolved_import_dependencies
from cyc.hir.modules import ModuleLoadError, load_semantic_hir
from cyc.hir.nodes import HirClass, HirModule, HirProtocol
from cyc.hir.semantic_analysis import (
    NameResolutionError,
    TypeInferError,
    new_name_resolver,
    new_type_inferrer,
)
from cyc.hir.semantic_analysis.monomorphize import Monomorphizer
from cyc.hir.source_location import SourceSpan
from cyc.mir.lower import MirLowerer
from cyc.optimization import (
    assert_no_inline_primitive_calls,
    optimize_ir,
    parse_optimization_level,
)
from cyc.profiler import NULL_COMPILER_PROFILER
from cyc.recursion_limit import ensure_recursion_headroom
from cyc.typeflow_return_gate import (
    CyTypeFlowBridgeError,
    normalize_cy_typeflow_return_gate_mode,
)

__all__: list[str] = [
    "CompileError",
    "compile_file",
    "compile_file_with_debug_manifest",
    "compile_prepared_dependency_ir",
    "run_post_inference_hir_passes",
]


class CompileError(Exception):
    """User-facing error raised by any stage of the compilation pipeline.

    Attributes:
        span: Source span of the failing construct when the failing stage located it.
        source_path: File that contains ``span`` when the failing stage knows it.
    """

    span: SourceSpan | None
    source_path: str | None

    def __init__(
        self,
        message: str,
        *,
        span: SourceSpan | None = None,
        source_path: str | None = None,
    ) -> None:
        super().__init__(message)
        self.span = span
        self.source_path = source_path


def _located_compile_error(
    error: Exception, message: str | None = None
) -> CompileError:
    """Normalize a failing stage exception as a CompileError without dropping its location."""

    location = exception_source_location(error)
    return CompileError(
        str(error) if message is None else message,
        span=location.span,
        source_path=location.source_path,
    )


# Fail-fast loaders name the failing stage in their message text; sink-collected diagnostics
# only carry the stage identifier, so the same wording is rebuilt here.
_DIAGNOSTIC_STAGE_LABELS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "lexer": "Parse error",
        "parser": "Parse error",
        "import": "Import error",
        "name_resolution": "Name resolution error",
        "type_inference": "Type error",
        "const_eval": "Const eval error",
    }
)


def _sink_compile_error(diagnostics: tuple[CompilerDiagnostic, ...]) -> CompileError:
    """Summarize sink-collected frontend errors as the CompileError that fails the pipeline."""

    first = diagnostics[0]
    label = _DIAGNOSTIC_STAGE_LABELS.get(first.stage, "Error")
    summary = f"{label} in {first.source_path or '<unknown>'}: {first.message}"
    if len(diagnostics) > 1:
        summary = f"{summary} (+{len(diagnostics) - 1} more error(s))"
    return CompileError(summary, span=first.span, source_path=first.source_path)


def _new_mir_lowerer(*, externalize_imported_dependencies: bool) -> MirLowerer:
    """Construct the MIR lowering host at the compiler composition root.

    The feature mixin contract of ``MirLowerer`` is fulfilled via runtime MRO; keep the class name
    as a patch seam in this module so tests and plugins can replace the lowering root.
    """

    return MirLowerer(
        externalize_imported_dependencies=externalize_imported_dependencies
    )


def _new_llvm_codegen(
    module_name: str,
    *,
    ir_backend_provider: IRBackendProvider | None,
    declaration_context: CodegenDeclarationContext,
    debug_info: bool = False,
    source_path: str | None = None,
    is_optimized: bool = False,
) -> LLVMCodeGen:
    """Construct the LLVM codegen host at the compiler composition root."""

    if debug_info:
        return LLVMCodeGen(
            module_name,
            ir_backend_provider=ir_backend_provider,
            declaration_context=declaration_context,
            debug_info=True,
            source_path=source_path,
            is_optimized=is_optimized,
        )
    return LLVMCodeGen(
        module_name,
        ir_backend_provider=ir_backend_provider,
        declaration_context=declaration_context,
    )


class _CompilerProfiler(Protocol):
    """Minimal profiler protocol used by the compilation pipeline."""

    def stage(self, name: str, **meta: object) -> AbstractContextManager[None]:
        """Return a compilation stage context."""

        ...

    def event(self, name: str, **meta: object) -> None:
        """Record a compilation event."""

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """Record a snapshot of an intermediate compilation artifact."""


def compile_file(
    filepath: str,
    *,
    search_paths: list[str] | None = None,
    compiled: dict[str, object] | None = None,
    include_entry_declarations: bool = True,
    externalize_imported_dependencies: bool = False,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler: _CompilerProfiler | None = None,
    ir_backend_provider: IRBackendProvider | None = None,
    debug_info: bool = False,
    load_std_prelude: bool = True,
    diagnostic_sink: DiagnosticSink | None = None,
    input_sink: CompilationInputs | None = None,
) -> str:
    """Compile a Cy source file and return LLVM IR text.

    This function is the compiler backbone: it first produces HIR with full semantic
    information, then lowers through MIR and LLVM codegen to emit IR. When tracing a
    language feature vertically, start from HIR nodes and their resolved metadata,
    verify how MIR consumes that information, and finally inspect the corresponding LLVM codegen mixin.

    Compiling also raises the recursion limit of the whole process when it is below what
    the recursive passes need, and nothing lowers it again (see ``cyc.recursion_limit``).

    Args:
        filepath: Path to the Cy source file to compile.
        search_paths: Import module search paths; defaults to the source file directory
            and the current directory.
        compiled: Shared cache for this compilation, currently storing both HIR and LLVM IR.
        include_entry_declarations: Whether to inject entry-related declarations for an entry module.
        externalize_imported_dependencies: Whether to only declare imported dependencies
            and provide definitions from external targets.
        opt_level: LLVM optimization level.
        typeflow_return_gate: TypeFlow return-type gate mode.
        profiler: Compilation profiler receiving stages, events, and snapshots.
        ir_backend_provider: Optional backend for constructing LLVM IR objects.
        diagnostic_sink: Collects frontend errors with source locations instead of aborting
            at the first one; any collected error still fails the compilation.
        input_sink: Collects every file and import resolution this compilation consumes,
            for callers that track build inputs. A cache hit in ``compiled`` returns
            without recording anything, so a recording compilation must not share
            ``compiled`` with compilations that have no sink.

    Returns:
        Compiled and optimized LLVM IR text.

    Raises:
        CompileError: If HIR loading, semantic analysis, MIR lowering, or the TypeFlow gate fails.
    """
    return _compile_file_impl(
        filepath,
        search_paths=search_paths,
        compiled=compiled,
        include_entry_declarations=include_entry_declarations,
        externalize_imported_dependencies=externalize_imported_dependencies,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        profiler=profiler,
        ir_backend_provider=ir_backend_provider,
        debug_info=debug_info,
        load_std_prelude=load_std_prelude,
        diagnostic_sink=diagnostic_sink,
        input_sink=input_sink,
    )


def compile_file_with_debug_manifest(
    filepath: str,
    *,
    search_paths: list[str] | None = None,
    compiled: dict[str, object] | None = None,
    include_entry_declarations: bool = True,
    externalize_imported_dependencies: bool = False,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler: _CompilerProfiler | None = None,
    ir_backend_provider: IRBackendProvider | None = None,
    load_std_prelude: bool = True,
    diagnostic_sink: DiagnosticSink | None = None,
    input_sink: CompilationInputs | None = None,
) -> tuple[str, CyDebugManifest]:
    """Compile a source file in ``-g`` debug mode, returning both LLVM IR and ``CyDebugManifest``.

    Compiling also raises the recursion limit of the whole process when it is below what
    the recursive passes need, and nothing lowers it again (see ``cyc.recursion_limit``).

    Args:
        filepath: Path to the Cy source file to compile.
        search_paths: Import module search paths; defaults to the source file directory
            and the current directory.
        compiled: Shared cache for this compilation, currently storing both HIR and LLVM IR.
        include_entry_declarations: Whether to inject entry-related declarations for an entry module.
        externalize_imported_dependencies: Whether to only declare imported dependencies
            and provide definitions from external targets.
        opt_level: LLVM optimization level.
        typeflow_return_gate: TypeFlow return-type gate mode.
        profiler: Compilation profiler receiving stages, events, and snapshots.
        ir_backend_provider: Optional backend for constructing LLVM IR objects.
        load_std_prelude: Whether to inject the `std` prelude.
        diagnostic_sink: Collects frontend errors with source locations instead of aborting
            at the first one; any collected error still fails the compilation.
        input_sink: Collects every file and import resolution this compilation consumes.

    Returns:
        The compiled LLVM IR text and the debug manifest describing it.

    Raises:
        CompileError: If HIR loading, semantic analysis, MIR lowering, or the TypeFlow gate fails.
    """

    manifest_holder: list[CyDebugManifest] = []
    ir_text = _compile_file_impl(
        filepath,
        search_paths=search_paths,
        compiled=compiled,
        include_entry_declarations=include_entry_declarations,
        externalize_imported_dependencies=externalize_imported_dependencies,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        profiler=profiler,
        ir_backend_provider=ir_backend_provider,
        debug_info=True,
        debug_manifest_out=manifest_holder,
        load_std_prelude=load_std_prelude,
        diagnostic_sink=diagnostic_sink,
        input_sink=input_sink,
    )
    if not manifest_holder:
        raise RuntimeError("debug manifest was not produced during debug compilation")
    return ir_text, manifest_holder[0]


def compile_prepared_dependency_ir(
    filepath: str,
    *,
    prepare_ir_for_optimization: Callable[[str], str],
    search_paths: list[str] | None = None,
    externalize_imported_dependencies: bool = False,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler: _CompilerProfiler | None = None,
    load_std_prelude: bool = True,
    input_sink: CompilationInputs | None = None,
) -> str:
    """Prepare dependency ABI in an isolated compilation graph before running target-level optimization.

    Compiling also raises the recursion limit of the whole process when it is below what
    the recursive passes need, and nothing lowers it again (see ``cyc.recursion_limit``).

    Args:
        filepath: Path to the dependency source file to compile.
        prepare_ir_for_optimization: IR preparation step that determines dependency ABI before optimization.
        search_paths: Import module search paths.
        externalize_imported_dependencies: Whether imported definitions are provided by external targets.
        opt_level: LLVM optimization level.
        typeflow_return_gate: TypeFlow return-type gate mode.
        profiler: Compilation profiler receiving stages, events, and snapshots.
        load_std_prelude: Whether to inject the `std` prelude.
        input_sink: Collects every file and import resolution this compilation consumes.

    Returns:
        Optimized LLVM IR with dependency ABI prepared.

    Raises:
        CompileError: If HIR loading, semantic analysis, MIR lowering, or the TypeFlow gate fails.
    """
    # Dependency IR preparation may fail, and HIR post-inference mutates the graph;
    # avoid sharing mutable HIR or unprepared LLVM IR caches with other compilations.
    return _compile_file_impl(
        filepath,
        search_paths=search_paths,
        compiled={},
        include_entry_declarations=False,
        externalize_imported_dependencies=externalize_imported_dependencies,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        profiler=profiler,
        prepare_ir_for_optimization=prepare_ir_for_optimization,
        load_std_prelude=load_std_prelude,
        input_sink=input_sink,
    )


def _compile_file_impl(
    filepath: str,
    *,
    search_paths: list[str] | None = None,
    compiled: dict[str, object] | None = None,
    include_entry_declarations: bool = True,
    externalize_imported_dependencies: bool = False,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler: _CompilerProfiler | None = None,
    ir_backend_provider: IRBackendProvider | None = None,
    prepare_ir_for_optimization: Callable[[str], str] | None = None,
    debug_info: bool = False,
    debug_manifest_out: list[CyDebugManifest] | None = None,
    load_std_prelude: bool = True,
    diagnostic_sink: DiagnosticSink | None = None,
    input_sink: CompilationInputs | None = None,
) -> str:
    """Compile a Cy source file and return LLVM IR text.

    This function is the compiler backbone: it first produces HIR with full semantic
    information, then lowers through MIR and LLVM codegen to emit IR. When tracing a
    language feature vertically, start from HIR nodes and their resolved metadata,
    verify how MIR consumes that information, and finally inspect the corresponding LLVM codegen mixin.

    Args:
        filepath: Path to the Cy source file to compile.
        search_paths: Import module search paths; defaults to the source file directory
            and the current directory.
        compiled: Shared cache for this compilation, currently storing both HIR and LLVM IR.
        include_entry_declarations: Whether to inject entry-related declarations for an entry module.
        externalize_imported_dependencies: Whether to only declare imported dependencies
            and provide definitions from external targets.
        opt_level: LLVM optimization level.
        typeflow_return_gate: TypeFlow return-type gate mode.
        profiler: Compilation profiler receiving stages, events, and snapshots.
        ir_backend_provider: Optional backend for constructing LLVM IR objects.
        prepare_ir_for_optimization: Optional pre-optimization IR preparation; skips IR cache when enabled.
        diagnostic_sink: Collects frontend errors with source locations instead of aborting
            at the first one; any collected error still fails the compilation.
        input_sink: Collects every file and import resolution this compilation consumes.

    Returns:
        Compiled and optimized LLVM IR text.

    Raises:
        CompileError: If HIR loading, semantic analysis, MIR lowering, or the TypeFlow gate fails.
    """
    # Every stage below recurses with the depth of the program, and CPython's default
    # limit of 1,000 frames overflows well inside the range of valid programs. The entry
    # asks for the headroom itself, so that no stage depends on an earlier one having
    # raised the limit.
    ensure_recursion_headroom()

    # Step 1: Fill in default collaborators required for a compilation,
    # and normalize compilation options that affect build artifacts.
    profiler = profiler or NULL_COMPILER_PROFILER
    if compiled is None:
        compiled = {}
    if search_paths is None:
        search_paths = [os.path.dirname(os.path.abspath(filepath)), "."]

    abs_path = os.path.abspath(filepath)
    source_hash = _source_hash(filepath)
    normalized_opt_level = parse_optimization_level(opt_level)
    normalized_typeflow_return_gate = _normalize_typeflow_return_gate(typeflow_return_gate)

    # Step 2: The LLVM cache key must cover all inputs that alter the IR.
    # Currently HIR and LLVM IR share the compiled dict, so prefix with ``llvm:``
    # to isolate from ``hir:`` keys used during module loading.
    std_suffix = ":no_std=1" if not load_std_prelude else ""
    cache_key = (
        f"llvm:{abs_path}:{source_hash}:entry={include_entry_declarations}:"
        f"external_imports={externalize_imported_dependencies}:O{normalized_opt_level}:"
        f"debug={debug_info}:"
        f"typeflow_return_gate={normalized_typeflow_return_gate}:"
        f"ir_backend_provider={_ir_backend_provider_cache_key(ir_backend_provider)}"
        f"{std_suffix}"
    )
    manifest_cache_key = f"{cache_key}:debug_manifest"
    with profiler.stage("compile.cache.lookup", cache_key=cache_key):
        # Callbacks carry caller state and cannot safely share cache identity with normal artifacts.
        if prepare_ir_for_optimization is not None:
            profiler.event("compile.cache_bypass", reason="ir_preparation")
        elif cache_key in compiled and (
            debug_manifest_out is None or manifest_cache_key in compiled
        ):
            profiler.event("compile.cache_hit", cache_key=cache_key)
            if debug_manifest_out is not None:
                debug_manifest_out.append(
                    cast(CyDebugManifest, compiled[manifest_cache_key])
                )
            return cast(str, compiled[cache_key])
        else:
            profiler.event("compile.cache_miss", cache_key=cache_key)

    # Step 3: Load modules, resolve imports,
    # and run first-pass name resolution, type inference, and constant evaluation.
    # ``load_semantic_hir()`` normalizes module loading errors into ModuleLoadError;
    # the orchestration layer then converts them into the stable public CompileError.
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
                load_std_prelude=load_std_prelude,
                diagnostic_sink=diagnostic_sink,
                input_sink=input_sink,
            )
        profiler.snapshot("hir.after_load_semantic", hir_module, kind="hir")
    except ModuleLoadError as e:
        raise _located_compile_error(e) from e

    # A sink switches the frontend into non-aborting recovery mode, so a module that returns
    # with recorded errors must still fail here, before lowering consumes incomplete HIR.
    if diagnostic_sink is not None and diagnostic_sink.has_errors:
        raise _sink_compile_error(diagnostic_sink.diagnostics)

    # Step 4: Tell TypeFlow which imported modules to include alongside the entry module.
    # Build the report universe before post-inference rewrites so newly materialized
    # semantic details can be audited within the same module graph.
    _attach_typeflow_report_modules(hir_module)

    # Step 5: Perform monomorphization using first-pass name resolution and type inference results.
    # Monomorphization materializes new functions and expressions, some lacking name bindings and types;
    # the helper re-resolves and re-infers this new HIR before the TypeFlow gate inspects final semantics.
    hir_module = _run_post_inference_hir_passes(hir_module, profiler=profiler)
    profiler.snapshot("hir.after_post_inference", hir_module, kind="hir")
    _run_typeflow_return_gate(
        hir_module,
        mode=normalized_typeflow_return_gate,
        profiler=profiler,
    )

    # Step 6: Lower resolved HIR to MIR. MIR only consumes resolved metadata and
    # must not re-guess names, types, or overloads; the split-object build strategy affects
    # whether imported definitions are emitted in this module.
    try:
        with profiler.stage("mir.lower", module=module_name):
            # Split-object builds externalize imported definitions so the main module links
            # against dependency objects instead of regenerating the same definitions.
            lowerer = _new_mir_lowerer(
                externalize_imported_dependencies=externalize_imported_dependencies
            )
            mir_module = lowerer.lower_module(hir_module)
        profiler.snapshot("mir.after_lowering", mir_module, kind="mir")
    except (TypeError, NotImplementedError, ValueError) as e:
        raise CompileError(str(e)) from e

    # Step 7: Lower MIR to LLVM IR. Some class/interface ABI details are not yet fully lowered
    # to MIR, so codegen still needs the HIR declaration surface for layouts, vref tables, and
    # reflection metadata。
    declaration_context = CodegenDeclarationContext.from_declarations(
        classes=_module_class_declarations(hir_module),
        protocols=(
            declaration
            for declaration in hir_module.declarations
            if isinstance(declaration, HirProtocol)
        ),
    )
    codegen = _new_llvm_codegen(
        module_name,
        ir_backend_provider=ir_backend_provider,
        declaration_context=declaration_context,
        debug_info=debug_info,
        source_path=abs_path,
        is_optimized=normalized_opt_level > 0,
    )
    with profiler.stage("llvm.codegen", module=module_name):
        raw_ir = codegen.generate_ir(mir_module)
    debug_manifest = (
        codegen.build_debug_manifest(mir_module, entry_source_path=abs_path)
        if debug_info or debug_manifest_out is not None
        else None
    )
    if debug_manifest_out is not None and debug_manifest is not None:
        debug_manifest_out.append(debug_manifest)
    if prepare_ir_for_optimization is not None:
        with profiler.stage("llvm.prepare", module=module_name):
            raw_ir = prepare_ir_for_optimization(raw_ir)
    profiler.snapshot("llvm.before_opt", raw_ir, kind="llvm-ir")

    # Step 8: Run the target optimization level uniformly and use residual checks to ensure
    # always-inline primitives no longer remain as calls, invokes, or declarations in optimized IR.
    with profiler.stage("llvm.optimize", opt_level=normalized_opt_level):
        result_ir = optimize_ir(raw_ir, normalized_opt_level)
    from cyc.interface_abi_fresh_constructors import bind_fresh_constructor_aliases

    # Bind provider-local addresses after optimization to avoid matching preemptible old symbols to new destructors.
    result_ir = bind_fresh_constructor_aliases(result_ir)
    profiler.snapshot("llvm.after_opt", result_ir, kind="llvm-ir")
    with profiler.stage("llvm.inline_primitive_check", opt_level=normalized_opt_level):
        assert_no_inline_primitive_calls(result_ir, normalized_opt_level)

    # Step 9: Cache the final IR only after all stages and post-conditions succeed,
    # preventing failed artifacts from polluting subsequent compilations.
    if prepare_ir_for_optimization is None:
        compiled[cache_key] = result_ir
        if debug_manifest is not None:
            compiled[manifest_cache_key] = debug_manifest
    return result_ir


def run_post_inference_hir_passes(
    hir_module: HirModule,
    *,
    profiler: _CompilerProfiler | None = None,
) -> HirModule:
    """Run monomorphization and restore name bindings and type info on generated HIR.

    Monomorphizer consumes call targets and argument types from first-pass
    inference to materialize needed generic or variadic function instances.
    Some nodes in new instances lack ``resolved_def`` or ``resolved_type``,
    so name resolution and type inference must run again before passing
    stabilized HIR to MIR lowering.
    """
    profiler = profiler or NULL_COMPILER_PROFILER

    # Core step: Monomorphization generates concrete function instances from resolved call sites.
    # Constant evaluation already ran in load_semantic_hir(); skip unchanged HIR. Variadic instances
    # rewrite function bodies and clear old resolved_def/resolved_type, so the new HIR must
    # rerun name resolution and type inference to restore semantics required by MIR lowering.
    with profiler.stage("hir.post_inference.monomorphize"):
        hir_module = Monomorphizer().process(hir_module)
    hir_module = _resolve_and_infer_hir(
        hir_module,
        profiler=profiler,
        stage_prefix="hir.post_inference",
    )

    # Step 3: Attach import metadata for MIR/codegen only to semantically stabilized HIR.
    with profiler.stage("hir.post_inference.import_dependencies.attach"):
        append_resolved_import_dependencies(hir_module)
    return hir_module


def _run_post_inference_hir_passes(
    hir_module: HirModule,
    *,
    profiler: _CompilerProfiler | None = None,
) -> HirModule:
    """Preserve legacy test and plugin patch seam by forwarding to the public post-HIR contract."""

    return run_post_inference_hir_passes(hir_module, profiler=profiler)


def _resolve_and_infer_hir(
    hir_module: HirModule,
    *,
    profiler: _CompilerProfiler,
    stage_prefix: str,
) -> HirModule:
    """Rebuild HIR name-binding and type invariants and normalize domain errors.

    Name resolution must precede type inference because TypeInferrer depends
    on definitions and resolved targets written by NameResolver. Used for
    passes such as monomorphization that generate new HIR.
    """

    try:
        with profiler.stage(f"{stage_prefix}.name_resolution"):
            hir_module = new_name_resolver().resolve(hir_module)
    except NameResolutionError as error:
        raise _located_compile_error(error) from error
    try:
        with profiler.stage(f"{stage_prefix}.type_inference"):
            return new_type_inferrer().infer(hir_module)
    except TypeInferError as error:
        raise _located_compile_error(error, f"Type error: {error}") from error


def _attach_typeflow_report_modules(hir_module: HirModule) -> None:
    """Attach the analysis scope for the entry module and its imports to TypeFlow.

    TypeFlow's cross-module return-type analysis takes a single entry
    ``HirModule``, so it locates other modules in the report via
    ``module_metadata.typeflow_report_modules``.

    The report universe only traverses the current entry's resolved import
    graph; the shared ``compiled`` cache may hold other entries and LLVM IR,
    so the cache itself is no longer treated as the dependency graph.
    """
    modules: list[HirModule] = []
    seen: set[int] = set()

    def visit(module: HirModule) -> None:
        marker = id(module)
        if marker in seen:
            return
        seen.add(marker)
        modules.append(module)
        for imported in module.module_metadata.resolved_import_modules:
            visit(imported)

    # Step 1: Place the entry module first, then recursively collect dependencies along resolved imports.
    visit(hir_module)

    # Step 2: Attach the same view to every module in the report universe so TypeFlow
    # sees the prepared cross-module function set regardless of which module it queries from.
    report_modules = tuple(modules)
    for item in report_modules:
        item.module_metadata.typeflow_report_modules = report_modules


def _normalize_typeflow_return_gate(mode: str | None) -> str:
    """Normalize the TypeFlow gate mode and translate bridge errors into compile errors."""

    try:
        return normalize_cy_typeflow_return_gate_mode(mode)
    except CyTypeFlowBridgeError as error:
        raise CompileError(str(error)) from error


def _run_typeflow_return_gate(
    hir_module: HirModule,
    *,
    mode: str,
    profiler: _CompilerProfiler | None = None,
) -> None:
    """Audit or apply TypeFlow return-type decisions according to the given mode.

    ``off`` skips loading TypeFlow; ``audit`` only records results; ``enforce``
    fails on violations; ``apply`` writes provable return types back to HIR.
    Bridge domain errors are translated into ``CompileError`` here.
    """
    if mode == "off":
        return
    profiler = profiler or NULL_COMPILER_PROFILER

    # Load the bridge only when the gate is enabled,
    # keeping the default compilation path free of TypeFlow initialization.
    from typeflow.cy_bridge import CyTypeFlowBridgeError, run_cy_typeflow_return_gate

    try:
        with profiler.stage("typeflow.return_gate", mode=mode):
            result = run_cy_typeflow_return_gate(hir_module, mode=mode)
            if result is None:
                return

            # Results propagate outward only via profiler events without writing unconsumed data to HIR.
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


def _module_class_declarations(hir_module: HirModule) -> list[HirClass]:
    """Collect top-level and namespace class declarations that LLVM codegen still reads directly.

    MIR does not yet carry the full class layout, reflection, and interface ABI surface,
    so codegen needs the corresponding HIR classes. Top-level names take precedence to
    prevent same-named classes in namespaces from overriding entry module declarations.
    """
    classes: list[HirClass] = []
    top_level_names: set[str] = set()
    for decl in hir_module.declarations:
        if isinstance(decl, HirClass):
            classes.append(decl)
            top_level_names.add(decl.name)
        if isinstance(decl, HirModule):
            # Classes inside a namespace, even if not top-level declarations, may be
            # referenced by generated ABI surfaces; keep top-level classes on name collisions.
            classes.extend(
                nested
                for nested in decl.declarations
                if isinstance(nested, HirClass)
                and nested.name not in top_level_names
            )
    return classes


def _source_hash(filepath: str) -> str:
    """Compute a digest of the source file contents so source changes invalidate the LLVM IR cache."""

    with open(filepath, "r") as f:
        return hashlib.sha256(f.read().encode()).hexdigest()


def _ir_backend_provider_cache_key(provider: object | None) -> str:
    """Return the compilation cache discriminator key for the IR backend provider.

    The provider may alter the generated LLVM IR, so its stable identity must be
    included in the ``compile_file()`` cache key.
    """
    if provider is None:
        # The default provider is chosen by the registry and environment; lazy lookup ensures
        # the cache key reflects the actual selection for this run.
        from cyc.codegen.ir_backend_registry import (
            default_ir_backend_provider_cache_key,
        )

        return f"default:{default_ir_backend_provider_cache_key()}"

    # Prefer the stable key declared by the provider; fall back to instance identity
    # for transitional objects without cache_key() to avoid sharing IR across instances.
    if isinstance(provider, IRBackendCacheKeyProvider):
        return str(provider.cache_key())
    provider_type = type(provider)
    return f"{provider_type.__module__}.{provider_type.__qualname__}:{id(provider)}"
