"""从 Cy 源码到 LLVM IR 的编译流水线编排。

阅读时先通过 ``cyc.main`` 了解 CLI 模式，再以本模块的 ``compile_file()`` 为主线
理解各阶段；
support 链接、JIT 和产物生成位于 ``cyc.support``。完整路线见
``docs/compiler/code-reading-order.md``。
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Protocol, cast

from cyc.codegen.debug_manifest import CyDebugManifest
from cyc.codegen.declaration_context import CodegenDeclarationContext
from cyc.codegen.ir_backend_provider import (
    IRBackendCacheKeyProvider,
    IRBackendProvider,
)
from cyc.codegen.llvm_gen import LLVMCodeGen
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
from cyc.mir.lower import MirLowerer
from cyc.optimization import (
    assert_no_inline_primitive_calls,
    optimize_ir,
    parse_optimization_level,
)
from cyc.profiler import NULL_COMPILER_PROFILER

__all__: list[str] = [
    "CompileError",
    "compile_file",
    "compile_file_with_debug_manifest",
    "compile_prepared_dependency_ir",
    "run_post_inference_hir_passes",
]


class CompileError(Exception):
    """表示编译流水线任一阶段产生的用户可见错误。"""


def _new_mir_lowerer(*, externalize_imported_dependencies: bool) -> MirLowerer:
    """在编译 composition root 集中构造 MIR lowering host。

    ``MirLowerer`` 的 feature mixin contract 由运行时 MRO 完成；保留类名在
    本模块的 patch seam，使测试和插件可以替换 lowering root。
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
    """在编译 composition root 集中构造 LLVM codegen host。"""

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
    """编译流水线使用的最小 profiler 协议。"""

    def stage(self, name: str, **meta: object) -> AbstractContextManager[None]:
        """返回编译阶段上下文。"""

        ...

    def event(self, name: str, **meta: object) -> None:
        """记录编译事件。"""

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """记录编译中间产物 snapshot。"""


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
) -> str:
    """编译一个 Cy 源文件并返回 LLVM IR 文本。

    本函数是编译器主干：先生成具有完整语义信息的 HIR，再经 MIR lowering 和
    LLVM codegen 生成 IR。纵向追踪语言特性时，应从 HIR 节点及其 resolved metadata
    开始，确认 MIR 如何消费这些信息，最后查看对应 LLVM codegen mixin。

    Args:
        filepath: 待编译的 Cy 源文件路径。
        search_paths: import 模块搜索路径；未提供时使用源文件目录和
            当前目录。
        compiled: 本次编译共享的缓存，当前同时保存 HIR 与 LLVM IR。
        include_entry_declarations: 是否按入口模块注入入口相关声明。
        externalize_imported_dependencies: 是否只声明 imported dependency，
            由外部目标提供定义。
        opt_level: LLVM 优化等级。
        typeflow_return_gate: TypeFlow 返回类型 gate 模式。
        profiler: 接收阶段、事件和快照的编译 profiler。
        ir_backend_provider: 可选的 LLVM IR 对象构造后端。

    Returns:
        编译并优化后的 LLVM IR 文本。

    Raises:
        CompileError: HIR 加载、语义分析、MIR lowering 或 TypeFlow gate 失败。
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
) -> tuple[str, CyDebugManifest]:
    """以 ``-g`` 调试模式编译源文件，同时返回 LLVM IR 与 ``CyDebugManifest``。"""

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
) -> str:
    """在独立编译图中准备依赖 ABI，再执行目标等级优化。

    Args:
        filepath: 待编译的依赖源码路径。
        prepare_ir_for_optimization: 在优化前确定依赖 ABI 的 IR 准备步骤。
        search_paths: import 模块搜索路径。
        externalize_imported_dependencies: 是否由外部目标提供 imported 定义。
        opt_level: LLVM 优化等级。
        typeflow_return_gate: TypeFlow 返回类型 gate 模式。
        profiler: 接收阶段、事件和快照的编译 profiler。

    Returns:
        已准备依赖 ABI 并完成优化的 LLVM IR。

    Raises:
        CompileError: HIR 加载、语义分析、MIR lowering 或 TypeFlow gate 失败。
    """
    # 依赖 IR 准备可能失败，且 HIR 的 post-inference 会修改编译图；
    # 不能与其他编译共享可变 HIR 或无准备步骤的 LLVM IR 缓存。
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
) -> str:
    """编译一个 Cy 源文件并返回 LLVM IR 文本。

    本函数是编译器主干：先生成具有完整语义信息的 HIR，再经 MIR lowering 和
    LLVM codegen 生成 IR。纵向追踪语言特性时，应从 HIR 节点及其 resolved metadata
    开始，确认 MIR 如何消费这些信息，最后查看对应 LLVM codegen mixin。

    Args:
        filepath: 待编译的 Cy 源文件路径。
        search_paths: import 模块搜索路径；未提供时使用源文件目录和
            当前目录。
        compiled: 本次编译共享的缓存，当前同时保存 HIR 与 LLVM IR。
        include_entry_declarations: 是否按入口模块注入入口相关声明。
        externalize_imported_dependencies: 是否只声明 imported dependency，
            由外部目标提供定义。
        opt_level: LLVM 优化等级。
        typeflow_return_gate: TypeFlow 返回类型 gate 模式。
        profiler: 接收阶段、事件和快照的编译 profiler。
        ir_backend_provider: 可选的 LLVM IR 对象构造后端。
        prepare_ir_for_optimization: 可选的优化前 IR 准备；启用时跳过 IR 缓存。

    Returns:
        编译并优化后的 LLVM IR 文本。

    Raises:
        CompileError: HIR 加载、语义分析、MIR lowering 或 TypeFlow gate 失败。
    """
    # 第一步：补齐一次编译所需的默认协作者，
    # 并规范化会影响产物的编译选项。
    profiler = profiler or NULL_COMPILER_PROFILER
    if compiled is None:
        compiled = {}
    if search_paths is None:
        search_paths = [os.path.dirname(os.path.abspath(filepath)), "."]

    abs_path = os.path.abspath(filepath)
    source_hash = _source_hash(filepath)
    normalized_opt_level = parse_optimization_level(opt_level)
    normalized_typeflow_return_gate = _normalize_typeflow_return_gate(typeflow_return_gate)

    # 第二步：LLVM cache key 必须覆盖所有会改变 IR 的输入。
    # 当前 HIR 与 LLVM IR 共用 compiled 字典，因此用 ``llvm:`` 前缀
    # 与模块加载阶段的 ``hir:`` key 隔离。
    cache_key = (
        f"llvm:{abs_path}:{source_hash}:entry={include_entry_declarations}:"
        f"external_imports={externalize_imported_dependencies}:O{normalized_opt_level}:"
        f"debug={debug_info}:"
        f"typeflow_return_gate={normalized_typeflow_return_gate}:"
        f"ir_backend_provider={_ir_backend_provider_cache_key(ir_backend_provider)}"
    )
    manifest_cache_key = f"{cache_key}:debug_manifest"
    with profiler.stage("compile.cache.lookup", cache_key=cache_key):
        # 回调携带调用方状态，无法安全使用普通编译产物的缓存身份。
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

    # 第三步：加载模块、解析 imports，
    # 并完成首轮名称绑定、类型推导和常量求值。
    # ``load_semantic_hir()`` 把模块加载错误统一转换为 ModuleLoadError；
    # 编排层再转换为对外稳定的 CompileError。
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

    # 第四步：告诉 TypeFlow，本次分析除入口模块外还应包含哪些导入模块。
    # 必须在 post-inference rewrite 前建立 report universe，后续新物化的语义细节
    # 才能在同一模块图中被审计。
    _attach_typeflow_report_modules(hir_module)

    # 第五步：依据首轮名称绑定和类型推导的结果执行单态化。
    # 单态化会物化新的函数与表达式，其中部分节点缺少名称绑定和类型信息；
    # helper 会再次解析和推导这些新 HIR，然后 TypeFlow gate 才观察最终语义。
    hir_module = _run_post_inference_hir_passes(hir_module, profiler=profiler)
    profiler.snapshot("hir.after_post_inference", hir_module, kind="hir")
    _run_typeflow_return_gate(
        hir_module,
        mode=normalized_typeflow_return_gate,
        profiler=profiler,
    )

    # 第六步：把已解析的 HIR lowering 为 MIR。MIR 只消费 resolved metadata，
    # 不应重新猜测名称、类型或 overload；split-object 构建策略会影响
    # imported definition 是否在本模块发射。
    try:
        with profiler.stage("mir.lower", module=module_name):
            # split-object 构建把 imported definition 外部化，使主模块链接
            # dependency object，而不是再次生成相同定义。
            lowerer = _new_mir_lowerer(
                externalize_imported_dependencies=externalize_imported_dependencies
            )
            mir_module = lowerer.lower_module(hir_module)
        profiler.snapshot("mir.after_lowering", mir_module, kind="mir")
    except (TypeError, NotImplementedError, ValueError) as e:
        raise CompileError(str(e)) from e

    # 第七步：将 MIR 转换为 LLVM IR。部分 class/interface ABI 信息尚未完整下沉到
    # MIR，因此 codegen 仍需显式接收 HIR 声明面以生成 layout、vref table 和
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

    # 第八步：统一执行目标优化等级，并用 residual check 保证 always-inline
    # primitive 不再以 call、invoke 或 declaration 形式残留在优化后的 IR 中。
    with profiler.stage("llvm.optimize", opt_level=normalized_opt_level):
        result_ir = optimize_ir(raw_ir, normalized_opt_level)
    from cyc.interface_abi_fresh_constructors import bind_fresh_constructor_aliases

    # 优化后绑定 provider 局部地址，防止可抢占的旧符号被误配到新析构逻辑。
    result_ir = bind_fresh_constructor_aliases(result_ir)
    profiler.snapshot("llvm.after_opt", result_ir, kind="llvm-ir")
    with profiler.stage("llvm.inline_primitive_check", opt_level=normalized_opt_level):
        assert_no_inline_primitive_calls(result_ir, normalized_opt_level)

    # 第九步：只有所有阶段和后置约束均成功后才缓存最终 IR，
    # 避免失败产物污染后续编译。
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
    """执行单态化，并恢复其生成 HIR 的名称绑定与类型信息。

    Monomorphizer 消费首轮推导得到的调用目标和参数类型，物化实际需要的
    泛型或变参函数实例。新实例中的部分节点没有 ``resolved_def`` 或
    ``resolved_type``，因此单态化后必须再次运行名称绑定和类型推导，
    最后才能把稳定的 HIR 交给 MIR lowering。
    """
    profiler = profiler or NULL_COMPILER_PROFILER

    # 核心步骤：单态化根据已解析的调用点生成具体函数实例。常量求值已在
    # load_semantic_hir() 完成；这里不重复遍历未变化的 HIR。尤其是变参实例
    # 会改写函数体并清除旧的 resolved_def/resolved_type；新 HIR 因而必须
    # 再次完成名称绑定和类型推导，才能恢复 MIR lowering 依赖的语义信息。
    with profiler.stage("hir.post_inference.monomorphize"):
        hir_module = Monomorphizer().process(hir_module)
    hir_module = _resolve_and_infer_hir(
        hir_module,
        profiler=profiler,
        stage_prefix="hir.post_inference",
    )

    # 第三步：只向语义稳定的 HIR 附加后续 MIR/codegen 消费的 import metadata。
    with profiler.stage("hir.post_inference.import_dependencies.attach"):
        append_resolved_import_dependencies(hir_module)
    return hir_module


def _run_post_inference_hir_passes(
    hir_module: HirModule,
    *,
    profiler: _CompilerProfiler | None = None,
) -> HirModule:
    """保留旧测试与插件 patch seam，并转发到公开后置 HIR contract。"""

    return run_post_inference_hir_passes(hir_module, profiler=profiler)


def _resolve_and_infer_hir(
    hir_module: HirModule,
    *,
    profiler: _CompilerProfiler,
    stage_prefix: str,
) -> HirModule:
    """重建 HIR 的名称绑定与类型不变量，并统一转换领域错误。

    名称绑定必须先于类型推导，因为 TypeInferrer 依赖 NameResolver 写入的
    definition 与 resolved target。这里用于处理单态化等会生成新 HIR 的阶段。
    """

    try:
        with profiler.stage(f"{stage_prefix}.name_resolution"):
            hir_module = new_name_resolver().resolve(hir_module)
    except NameResolutionError as error:
        raise CompileError(str(error)) from error
    try:
        with profiler.stage(f"{stage_prefix}.type_inference"):
            return new_type_inferrer().infer(hir_module)
    except TypeInferError as error:
        raise CompileError(f"Type error: {error}") from error


def _attach_typeflow_report_modules(hir_module: HirModule) -> None:
    """为 TypeFlow 附加入口模块及其导入模块的分析范围。

    TypeFlow 的跨模块返回类型分析只接收一个入口 ``HirModule``，因此通过
    ``module_metadata.typeflow_report_modules`` 找到本次报告应覆盖的其他模块。

    report universe 只沿当前入口的已解析 import 图遍历；共享 ``compiled``
    缓存可能同时包含其他入口和 LLVM IR，因此不再把缓存本身当作依赖图。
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

    # 第一步：入口模块必须排在首位，随后沿已解析 import 图递归收集依赖。
    visit(hir_module)

    # 第二步：为 report universe 中的每个模块附加同一视图，使 TypeFlow
    # 从任一模块开始查询时都能看到本轮准备的跨模块函数集合。
    report_modules = tuple(modules)
    for item in report_modules:
        item.module_metadata.typeflow_report_modules = report_modules


def _normalize_typeflow_return_gate(mode: str | None) -> str:
    """规范化 TypeFlow gate 模式，并把 bridge 错误转换为编译错误。"""

    # 延迟导入避免普通编译仅为解析一个关闭状态而提前加载 TypeFlow bridge。
    from typeflow.cy_bridge import (
        CyTypeFlowBridgeError,
        normalize_cy_typeflow_return_gate_mode,
    )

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
    """按指定模式审计或应用 TypeFlow 返回类型决策。

    ``off`` 不加载 TypeFlow；``audit`` 只记录结果；``enforce`` 在发现违规时失败；
    ``apply`` 可以把可证明的返回类型写回 HIR。bridge 领域错误在此转换为
    ``CompileError``。
    """
    if mode == "off":
        return
    profiler = profiler or NULL_COMPILER_PROFILER

    # 只有启用 gate 时才加载 bridge，
    # 保持默认编译路径不依赖 TypeFlow 初始化。
    from typeflow.cy_bridge import CyTypeFlowBridgeError, run_cy_typeflow_return_gate

    try:
        with profiler.stage("typeflow.return_gate", mode=mode):
            result = run_cy_typeflow_return_gate(hir_module, mode=mode)
            if result is None:
                return

            # 结果只通过 profiler 事件向编排外部传播，不把无消费结果写回 HIR。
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
    """收集 LLVM codegen 仍需直接读取的顶层和 namespace class 声明。

    MIR 尚未承载全部 class layout、reflection 与 interface ABI 表面，因此
    codegen 需要对应 HIR class。顶层名称优先，避免 namespace 中的同名 class
    覆盖入口模块声明。
    """
    classes: list[HirClass] = []
    top_level_names: set[str] = set()
    for decl in hir_module.declarations:
        if isinstance(decl, HirClass):
            classes.append(decl)
            top_level_names.add(decl.name)
        if isinstance(decl, HirModule):
            # namespace 内的 class 即使不是顶层声明，也可能被生成的
            # ABI surface 引用；同名时保留顶层 class，避免重复或错误覆盖。
            classes.extend(
                nested
                for nested in decl.declarations
                if isinstance(nested, HirClass)
                and nested.name not in top_level_names
            )
    return classes


def _source_hash(filepath: str) -> str:
    """计算源文件内容摘要，确保源码变化会使 LLVM IR cache 失效。"""

    with open(filepath, "r") as f:
        return hashlib.sha256(f.read().encode()).hexdigest()


def _ir_backend_provider_cache_key(provider: object | None) -> str:
    """返回 IR backend provider 对应的编译缓存区分键。

    provider 可能改变生成的 LLVM IR，所以其稳定身份必须进入
    ``compile_file()`` 的 cache key。
    """
    if provider is None:
        # 默认 provider 由 registry 和环境选择，延迟查询可让 cache key
        # 反映本次真实选择。
        from cyc.codegen.ir_backend_registry import (
            default_ir_backend_provider_cache_key,
        )

        return f"default:{default_ir_backend_provider_cache_key()}"

    # 优先使用 provider 声明的稳定键；兼容未实现 cache_key() 的过渡对象时
    # 退回实例身份，避免不同 provider 实例错误共享 IR。
    if isinstance(provider, IRBackendCacheKeyProvider):
        return str(provider.cache_key())
    provider_type = type(provider)
    return f"{provider_type.__module__}.{provider_type.__qualname__}:{id(provider)}"
