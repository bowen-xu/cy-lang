"""HIR 模块加载、builtin 注入与 import 解析。

本模块是 ``compile_file()`` 下方的前端编排层：把源文件构建为初始 HIR，
注入 builtin 和入口声明，递归解析 imports，再执行首轮名称绑定、类型推导
与
常量求值。
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from hashlib import sha256
from typing import Protocol

from cyc.grammar.lexer import LexerError, ParseError, parse, parse_collecting_errors
from cyc.hir.builder import HirBuilder
from cyc.hir.builder_errors import DuplicateKeywordArgumentError
from cyc.hir.const_eval import ConstEvalError, ConstEvaluator
from cyc.hir.diagnostics import DiagnosticSink
from cyc.hir.module_dependencies import (
    append_resolved_import_dependencies,
)
from cyc.hir.module_imports import (
    ImportSelectionError,
    insert_imported_modules,
    select_imports,
)
from cyc.hir.module_load_errors import ModuleLoadError
from cyc.hir.module_load_post_analysis import (
    apply_typeflow_return_bootstrap,
    check_global_initialization_cycles,
)
from cyc.hir.module_load_setup import (
    inject_builtin_declarations,
    inject_entry_declarations,
    predeclare_signature_scope,
    tag_module_origin,
)
from cyc.hir.nodes import (
    HirModule,
    HirNode,
)
from cyc.hir.semantic_analysis import (
    NameResolutionError,
    TypeInferError,
    TypeInferrer,
    new_name_resolver,
    new_type_inferrer,
)
from cyc.profiler import NULL_COMPILER_PROFILER

__all__: list[str] = [
    "BUILTINS_DIR",
    "ModuleLoadError",
    "TypeInferrer",
    "build_hir",
    "compile_builtins",
    "find_module",
    "inject_builtins",
    "load_semantic_hir",
]

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
BUILTINS_DIR = os.path.join(PROJECT_ROOT, "builtins")
BUILTINS_HIR: dict[str, list[HirNode]] = {}


class _CompilerProfiler(Protocol):
    """声明模块加载编排依赖的 profiler 能力。"""

    def stage(self, name: str, **meta: object) -> AbstractContextManager[None]:
        """建立带元数据的阶段计时上下文。"""

        ...

    def event(self, name: str, **meta: object) -> None:
        """记录一个编译事件。"""

        ...

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """记录一个阶段产物快照。"""

        ...


@dataclass(slots=True)
class _ModuleLoadContext:
    """保存一次 HIR 模块加载及其递归 import 的共享边界。"""

    filepath: str
    search_paths: list[str]
    compiled: dict[str, object]
    include_entry_declarations: bool
    module_name_override: str | None
    typeflow_return_bootstrap: bool
    typeflow_return_bootstrap_strict: bool
    profiler: _CompilerProfiler
    source_overrides: dict[str, str]
    diagnostic_sink: DiagnosticSink | None

    @property
    def absolute_path(self) -> str:
        """返回用于缓存和 provenance 的绝对源文件路径。"""

        return os.path.abspath(self.filepath)

    @property
    def module_name(self) -> str:
        """返回本次加载使用的稳定模块名。"""

        return self.module_name_override or os.path.splitext(
            os.path.basename(self.filepath)
        )[0]

    @property
    def cache_key(self) -> str:
        """返回包含语义 bootstrap 选项与可选内存覆盖摘要的 HIR cache key。"""

        override_text = self.source_overrides.get(self.absolute_path)
        override_suffix = (
            f":override={sha256(override_text.encode('utf-8')).hexdigest()}"
            if override_text is not None
            else ""
        )
        sink_suffix = ":ide_sink=1" if self.diagnostic_sink is not None else ""
        return (
            f"hir:{self.absolute_path}:{self.include_entry_declarations}:"
            f"{self.module_name}:typeflow_return_bootstrap="
            f"{self.typeflow_return_bootstrap}:"
            f"{self.typeflow_return_bootstrap_strict}"
            f"{override_suffix}{sink_suffix}"
        )

def compile_builtins() -> None:
    """Pre-compile all supported builtins to HIR once and cache them."""
    builtins_dir = BUILTINS_DIR
    if not os.path.isdir(builtins_dir):
        return

    for entry in sorted(os.listdir(builtins_dir)):
        if not entry.endswith(".cy"):
            continue
        filepath = os.path.join(builtins_dir, entry)
        name = os.path.splitext(entry)[0]
        if name == "range":
            continue
        if name in BUILTINS_HIR:
            continue

        with open(filepath, encoding="utf-8") as f:
            source = f.read()
        try:
            cst = parse(source)
        except (LexerError, ParseError):
            continue

        builder = HirBuilder(name)
        hir_module = builder.visit(cst)
        if not isinstance(hir_module, HirModule):
            continue
        try:
            hir_module = new_name_resolver().resolve(hir_module)
        except NameResolutionError:
            continue

        try:
            hir_module = new_type_inferrer().infer(hir_module)
        except TypeInferError:
            continue

        for decl in hir_module.declarations:
            decl.provenance.builtin_module = name
        BUILTINS_HIR[name] = hir_module.declarations


def inject_builtins(hir_module: HirModule) -> None:
    """把预编译 builtin 声明复制到目标模块。"""

    if not BUILTINS_HIR:
        compile_builtins()
    inject_builtin_declarations(hir_module, BUILTINS_HIR)


def load_semantic_hir(
    filepath: str,
    *,
    search_paths: list[str] | None = None,
    compiled: dict[str, object] | None = None,
    include_entry_declarations: bool = True,
    module_name_override: str | None = None,
    typeflow_return_bootstrap: bool = False,
    typeflow_return_bootstrap_strict: bool = False,
    profiler: _CompilerProfiler | None = None,
    source_overrides: Mapping[str, str] | None = None,
    diagnostic_sink: DiagnosticSink | None = None,
) -> HirModule:
    """把 Cy 源文件及其 import 依赖加载为完成基础语义分析的 HIR 模块。

    前端主线如下：

    ``源码 → ANTLR CST → 初始 HIR → builtin/import/入口声明 → 名称绑定
    → 类型推导 → 常量求值 → semantic HirModule``

    返回的模块已具备后续 post-inference pass 和 MIR lowering 所需的
    基础语义信息；本函数不执行常规单态化、MIR lowering 或 LLVM codegen。

    Args:
        filepath: 待加载的 Cy 源文件路径；绝对路径会参与 HIR cache key。
        search_paths: import 搜索路径；默认使用源文件目录与当前目录，并补充
            ``builtins/``。
        compiled: 编译过程共享缓存；当前同时保存 HIR、LLVM IR 等
            不同阶段产物。
        include_entry_declarations: 是否按入口模块处理。入口模块注入
            ``__name__ = "__main__"``；import 模块使用其模块名。
        module_name_override: 覆盖默认文件名模块名；递归 import 时用于保留
            ``pkg.math`` 等完整名称。
        typeflow_return_bootstrap: 是否在正式类型推导前用 TypeFlow 补全可证明的
            缺失返回类型。
        typeflow_return_bootstrap_strict: TypeFlow bootstrap 失败时是否立即终止加载。
        profiler: 接收模块加载阶段、事件与 HIR 快照的编译 profiler。

    Returns:
        完成 import 解析、名称绑定、类型推导与常量求值的 ``HirModule``。

    Raises:
        ModuleLoadError: import、名称绑定、类型推导、常量求值或
            初始化循环检查失败。
    """
    normalized_overrides = (
        {os.path.abspath(path): content for path, content in source_overrides.items()}
        if source_overrides
        else {}
    )
    if diagnostic_sink is not None and diagnostic_sink.default_source_path is None:
        diagnostic_sink.default_source_path = os.path.abspath(filepath)
    context = _ModuleLoadContext(
        filepath=filepath,
        search_paths=(
            search_paths
            if search_paths is not None
            else [os.path.dirname(os.path.abspath(filepath)), "."]
        ),
        compiled=compiled if compiled is not None else {},
        include_entry_declarations=include_entry_declarations,
        module_name_override=module_name_override,
        typeflow_return_bootstrap=typeflow_return_bootstrap,
        typeflow_return_bootstrap_strict=typeflow_return_bootstrap_strict,
        profiler=profiler or NULL_COMPILER_PROFILER,
        source_overrides=normalized_overrides,
        diagnostic_sink=diagnostic_sink,
    )
    profiler = context.profiler
    compiled = context.compiled
    search_paths = context.search_paths
    abs_path = context.absolute_path
    module_name = context.module_name
    cache_key = context.cache_key
    cached_module = compiled.get(cache_key)
    if isinstance(cached_module, HirModule):
        profiler.event("hir.cache_hit", module=module_name, cache_key=cache_key)
        return cached_module
    profiler.event("hir.cache_miss", module=module_name, cache_key=cache_key)

    # Reading checkpoint: from here to _build_hir() is raw CST -> HIR. Everything
    # after this point progressively adds semantic context used by later phases.
    # 生成初始 HirModule
    hir_module, builder = _build_hir(
        filepath,
        module_name,
        profiler=profiler,
        source_override=context.source_overrides.get(abs_path),
        diagnostic_sink=diagnostic_sink,
    )
    hir_module.source_path = abs_path
    hir_module.include_entry_declarations = include_entry_declarations
    profiler.snapshot(
        "hir.after_build", hir_module, kind="hir", meta={"module": module_name}
    )
    # 在 builtin 和 import 声明进入模块前，记录当前源文件声明的原始模块
    # 归属与顺序；后续复制或插入其他模块时仍可识别其来源。
    with profiler.stage("hir.tag_origin", module=module_name):
        tag_module_origin(hir_module)
    if os.path.abspath(filepath).startswith(os.path.abspath(BUILTINS_DIR) + os.sep):
        # builtin 模块直接互相注入，避免循环依赖导致找不到模块。
        with profiler.stage("builtins.compile", module=module_name):
            compile_builtins()
    else:
        # 非 builtin 模块注入 builtin 声明；builtin 模块之间不互相注入。
        with profiler.stage("builtins.inject", module=module_name):
            inject_builtins(hir_module)

    # 注入 __name__ 和 lambda 辅助函数；此时来源均为当前模块。
    runtime_name = "__main__" if include_entry_declarations else module_name
    with profiler.stage("entry.inject", module=module_name, runtime_name=runtime_name):
        inject_entry_declarations(hir_module, module_name, runtime_name, builder)

    # 预声明签名级别作用域，供 import 解析使用；此时只含当前模块声明。
    with profiler.stage("signature.predeclare", module=module_name):
        predeclare_signature_scope(hir_module)

    # 先缓存并标记加载状态，使 import 环能复用当前模块并检测初始化循环。
    compiled[cache_key] = hir_module
    hir_module.is_loading = True
    # 此处开始解析 import 依赖，并补齐来源、作用域和依赖关系。
    with profiler.stage(
        "imports.resolve", module=module_name, import_count=len(hir_module.imports)
    ):
        _resolve_imports(
            hir_module,
            context,
        )
    profiler.snapshot(
        "hir.after_imports", hir_module, kind="hir", meta={"module": module_name}
    )
    try:
        # 执行名称绑定、作用域链接和重载解析。
        with profiler.stage("name_resolution", module=module_name):
            hir_module = new_name_resolver(diagnostic_sink=diagnostic_sink).resolve(
                hir_module
            )
        profiler.snapshot(
            "hir.after_name_resolution",
            hir_module,
            kind="hir",
            meta={"module": module_name},
        )
    except NameResolutionError as e:
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(
                e, stage="name_resolution", source_path=abs_path
            )
        else:
            _ = compiled.pop(cache_key, None)
            raise ModuleLoadError(
                f"Name resolution error in {filepath}: {e}",
                span=e.span,
                source_path=abs_path,
            ) from e

    try:
        # TypeInferrer 依据已绑定的名字完成类型推断、调用与 overload
        # 决议和类型检查；泛型单态化不在这里执行，而是在 compile_file 的
        # post-inference 阶段消费本轮推导结果。
        if typeflow_return_bootstrap:
            with profiler.stage("typeflow.return_bootstrap", module=module_name):
                apply_typeflow_return_bootstrap(
                    hir_module,
                    strict=typeflow_return_bootstrap_strict,
                )
        with profiler.stage("type_inference", module=module_name):
            hir_module = new_type_inferrer(diagnostic_sink=diagnostic_sink).infer(
                hir_module
            )
        profiler.snapshot(
            "hir.after_type_inference",
            hir_module,
            kind="hir",
            meta={"module": module_name},
        )
    except TypeInferError as e:
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(
                e, stage="type_inference", source_path=abs_path
            )
        else:
            _ = compiled.pop(cache_key, None)
            raise ModuleLoadError(
                f"Type error in {filepath}: {e}",
                span=e.span,
                source_path=abs_path,
            ) from e

    try:
        # 执行编译期常量求值与传播。
        with profiler.stage("const_eval", module=module_name):
            hir_module = ConstEvaluator().evaluate(hir_module)
        profiler.snapshot(
            "hir.after_const_eval", hir_module, kind="hir", meta={"module": module_name}
        )
    except ConstEvalError as e:
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(e, stage="const_eval", source_path=abs_path)
        else:
            _ = compiled.pop(cache_key, None)
            raise ModuleLoadError(
                f"Const eval error in {filepath}: {e}",
                source_path=abs_path,
            ) from e
    # import、名称绑定、类型和常量均就绪后，检查全局初始化循环。
    try:
        with profiler.stage("global_init_cycle_check", module=module_name):
            check_global_initialization_cycles(hir_module)
    except ModuleLoadError as e:
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(
                e, stage="name_resolution", source_path=abs_path
            )
        else:
            raise
    # 把最终 import 依赖关系挂回模块，供后续代码生成使用。
    with profiler.stage("import_dependencies.attach", module=module_name):
        append_resolved_import_dependencies(hir_module)

    hir_module.is_loading = False
    compiled[cache_key] = hir_module
    return hir_module


def find_module(
    name: str,
    search_paths: list[str],
    *,
    source_overrides: Mapping[str, str] | None = None,
) -> str | None:
    """在 import 搜索路径、内存覆盖表与 builtin 目录中查找 Cy 模块。"""

    parts = name.split(".")
    overrides = source_overrides or {}
    for path in [*search_paths, BUILTINS_DIR]:
        candidate = os.path.join(path, f"{name}.cy")
        if os.path.abspath(candidate) in overrides or os.path.exists(candidate):
            return candidate
        if len(parts) > 1:
            candidate = os.path.join(path, *parts) + ".cy"
            if os.path.abspath(candidate) in overrides or os.path.exists(candidate):
                return candidate
        candidate = os.path.join(path, *parts, "__init__.cy")
        if os.path.abspath(candidate) in overrides or os.path.exists(candidate):
            return candidate
    return None


def _build_hir(
    filepath: str,
    module_name: str | None = None,
    *,
    profiler: _CompilerProfiler | None = None,
    source_override: str | None = None,
    diagnostic_sink: DiagnosticSink | None = None,
) -> tuple[HirModule, HirBuilder]:
    """
    调用 parse() 得到 ANTLR CST，然后用 HirBuilder 把 CST 转成 HIR。

    这一阶段主要是结构转换，还不是完整语义分析。
    例如：
    - 函数、类、变量、类型别名会变成 HIR declaration。
    - import 会变成 HirImport。
    - 顶层可执行语句会被 HirBuilder.visitModule() 合成为一个 synthetic main()。
    - 类型名、变量名、函数调用等很多东西还没有完成最终绑定。
    如果 parse 或 builder 阶段失败，会被包装成：
    ```
    ModuleLoadError("Parse error in ...")
    ```
    """
    profiler = profiler or NULL_COMPILER_PROFILER
    abs_path = os.path.abspath(filepath)
    if source_override is not None:
        source = source_override
    else:
        with (
            profiler.stage("source.read", path=abs_path),
            open(filepath, encoding="utf-8") as source_file,
        ):
            source = source_file.read()
    module_name = module_name or os.path.splitext(os.path.basename(filepath))[0]
    try:
        with profiler.stage(
            "parse.cst", module=module_name, source_bytes=len(source.encode("utf-8"))
        ):
            if diagnostic_sink is not None:
                cst = parse_collecting_errors(
                    source,
                    diagnostic_sink=diagnostic_sink,
                    source_path=abs_path,
                )
            else:
                cst = parse(source)
        builder = HirBuilder(module_name)
        with profiler.stage("hir.build", module=module_name):
            module = builder.visit(cst)
            if not isinstance(module, HirModule):
                if diagnostic_sink is not None:
                    empty_module = HirModule(name=module_name)
                    empty_module.source_digest = sha256(
                        source.encode("utf-8")
                    ).hexdigest()
                    return empty_module, builder
                raise ModuleLoadError(
                    f"Builder did not produce HirModule for {filepath}",
                    source_path=abs_path,
                )
            module.source_digest = sha256(source.encode("utf-8")).hexdigest()
            return module, builder
    except DuplicateKeywordArgumentError as e:
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(
                e, stage="type_inference", source_path=abs_path
            )
            fallback_module = HirModule(name=module_name)
            fallback_module.source_digest = sha256(source.encode("utf-8")).hexdigest()
            return fallback_module, HirBuilder(module_name)
        raise ModuleLoadError(
            f"Type error in {filepath}: {e}", source_path=abs_path
        ) from e
    except (
        LexerError,
        ParseError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
    ) as e:
        err_span = e.span if isinstance(e, (LexerError, ParseError)) else None
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(
                e,
                stage="parser",
                source_path=abs_path,
                fallback_span=err_span,
            )
            fallback_module = HirModule(name=module_name)
            fallback_module.source_digest = sha256(source.encode("utf-8")).hexdigest()
            return fallback_module, HirBuilder(module_name)
        raise ModuleLoadError(
            f"Parse error in {filepath}: {e}",
            span=err_span,
            source_path=abs_path,
        ) from e


def _resolve_imports(
    hir_module: HirModule,
    context: _ModuleLoadContext,
) -> None:
    """
    import 解析。

    遍历当前模块的 `hir_module.imports`。
    对每个 `HirImport`：
    1. 用 `find_module()` 找到实际文件。
    2. 递归调用 `load_semantic_hir()` 加载被 import 模块。
    3. 用 `select_imports()` 根据 import 形式和装饰器选择导入内容。
    4. 把解析结果挂回 import 节点：
    - `import_metadata.resolved_modules`
    - `import_metadata.resolved_imports`
    5. 从 `hir_module.imports` 移除这个 import。
    6. 对 namespace import，把模块对象插入当前模块的 declarations/body。

    递归加载时有两个重要参数：
    ```
    include_entry_declarations=False
    module_name_override=imp.module
    ```

    这意味着被 import 模块：
    - 不作为入口模块。
    - 模块名使用 import 路径，而不是简单文件名。
    """
    profiler = context.profiler
    imported_modules: list[HirModule] = []
    resolved_import_modules: list[HirModule] = []
    for imp in list(hir_module.imports):
        module_file = find_module(
            imp.module,
            context.search_paths,
            source_overrides=context.source_overrides,
        )
        if not module_file:
            if context.diagnostic_sink is not None:
                context.diagnostic_sink.add(
                    f"Import module not found: {imp.module}",
                    stage="import",
                    source_path=context.absolute_path,
                    span=imp.span,
                )
                hir_module.imports.remove(imp)
                continue
            raise ModuleLoadError(
                f"Import module not found: {imp.module}",
                span=imp.span,
                source_path=context.absolute_path,
            )

        try:
            with profiler.stage(
                "imports.load_module", module=imp.module, path=module_file
            ):
                imported = load_semantic_hir(
                    module_file,
                    search_paths=context.search_paths,
                    compiled=context.compiled,
                    include_entry_declarations=False,
                    module_name_override=imp.module,
                    typeflow_return_bootstrap=context.typeflow_return_bootstrap,
                    typeflow_return_bootstrap_strict=context.typeflow_return_bootstrap_strict,
                    profiler=profiler,
                    source_overrides=context.source_overrides,
                )
        except ModuleLoadError as err:
            if context.diagnostic_sink is not None:
                context.diagnostic_sink.record_exception(
                    err,
                    stage="import",
                    source_path=context.absolute_path,
                    fallback_span=imp.span,
                )
                hir_module.imports.remove(imp)
                continue
            raise
        resolved_import_modules.append(imported)
        try:
            with profiler.stage("imports.select", module=imp.module):
                modules, names = select_imports(imported, imp)
        except ImportSelectionError as e:
            if context.diagnostic_sink is not None:
                context.diagnostic_sink.add(
                    str(e),
                    stage="import",
                    source_path=context.absolute_path,
                    span=imp.span,
                )
                hir_module.imports.remove(imp)
                continue
            raise ModuleLoadError(
                str(e), span=imp.span, source_path=context.absolute_path
            ) from e
        imp.import_metadata.resolved_modules = tuple(modules)
        imp.import_metadata.resolved_imports = tuple(names)
        imported_modules.extend(modules)
        hir_module.imports.remove(imp)
    hir_module.module_metadata.resolved_import_modules = tuple(resolved_import_modules)
    with profiler.stage(
        "imports.insert_modules",
        module=hir_module.name,
        module_count=len(imported_modules),
    ):
        insert_imported_modules(hir_module, imported_modules)


# 公开 raw source-to-HIR builder contract；私有实现名保留给旧内部路径。
build_hir = _build_hir
