"""HIR 模块加载、builtin 注入与 import 解析。

本模块是 ``compile_file()`` 下方的前端编排层：把源文件构建为初始 HIR，
注入 builtin 和入口声明，递归解析 imports，再执行首轮名称绑定、类型推导
与
常量求值。
"""

from __future__ import annotations

import copy
import os
from contextlib import AbstractContextManager
from typing import Protocol

from cyc.grammar.lexer import LexerError, ParseError, parse
from cyc.hir.builder import HirBuilder
from cyc.hir.const_eval import ConstEvalError, ConstEvaluator
from cyc.hir.module_dependencies import (
    append_resolved_import_dependencies,
    loading_module_refs,
)
from cyc.hir.module_imports import (
    ImportSelectionError,
    insert_imported_modules,
    select_imports,
)
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirLiteral,
    HirModule,
    HirNode,
    HirPrimitiveType,
    HirScope,
    HirTypeAlias,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis import (
    NameResolutionError,
    NameResolver,
    TypeInferError,
    TypeInferrer,
)
from cyc.profiler import NULL_COMPILER_PROFILER

__all__: list[str] = [
    "BUILTINS_DIR",
    "ModuleLoadError",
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


class ModuleLoadError(Exception):
    """表示模块加载或前端语义编排失败。"""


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
            hir_module = NameResolver().resolve(hir_module)
        except NameResolutionError:
            continue

        try:
            hir_module = TypeInferrer().infer(hir_module)
        except TypeInferError:
            continue

        for decl in hir_module.declarations:
            decl.provenance.builtin_module = name
        BUILTINS_HIR[name] = hir_module.declarations


def inject_builtins(hir_module: HirModule) -> None:
    """把预编译 builtin 声明复制到目标模块。"""

    if not BUILTINS_HIR:
        compile_builtins()
    builtins = []
    for name, decls in BUILTINS_HIR.items():
        if name != "print":
            continue
        for decl in decls:
            builtins.append(copy.deepcopy(decl))
    hir_module.declarations = builtins + hir_module.declarations
    hir_module.body = builtins + hir_module.body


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
    profiler = profiler or NULL_COMPILER_PROFILER
    if compiled is None:
        compiled = {}
    if search_paths is None:
        search_paths = [os.path.dirname(os.path.abspath(filepath)), "."]

    abs_path = os.path.abspath(filepath)
    module_name = (
        module_name_override or os.path.splitext(os.path.basename(filepath))[0]
    )
    cache_key = (
        f"hir:{abs_path}:{include_entry_declarations}:{module_name}:"
        f"typeflow_return_bootstrap={typeflow_return_bootstrap}:"
        f"typeflow_return_bootstrap_strict={typeflow_return_bootstrap_strict}"
    )
    cached_module = compiled.get(cache_key)
    if isinstance(cached_module, HirModule):
        profiler.event("hir.cache_hit", module=module_name, cache_key=cache_key)
        return cached_module
    profiler.event("hir.cache_miss", module=module_name, cache_key=cache_key)

    # Reading checkpoint: from here to _build_hir() is raw CST -> HIR. Everything
    # after this point progressively adds semantic context used by later phases.
    # 生成初始 HirModule
    hir_module, builder = _build_hir(filepath, module_name, profiler=profiler)
    hir_module.source_path = abs_path
    hir_module.include_entry_declarations = include_entry_declarations
    profiler.snapshot(
        "hir.after_build", hir_module, kind="hir", meta={"module": module_name}
    )
    # 在 builtin 和 import 声明进入模块前，记录当前源文件声明的原始模块
    # 归属与顺序；后续复制或插入其他模块时仍可识别其来源。
    with profiler.stage("hir.tag_origin", module=module_name):
        _tag_module_origin(hir_module)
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
        _inject_entry_declarations(hir_module, module_name, runtime_name, builder)

    # 预声明签名级别作用域，供 import 解析使用；此时只含当前模块声明。
    with profiler.stage("signature.predeclare", module=module_name):
        _predeclare_signature_scope(hir_module)

    # 先缓存并标记加载状态，使 import 环能复用当前模块并检测初始化循环。
    compiled[cache_key] = hir_module
    hir_module.is_loading = True
    # 此处开始解析 import 依赖，并补齐来源、作用域和依赖关系。
    with profiler.stage(
        "imports.resolve", module=module_name, import_count=len(hir_module.imports)
    ):
        _resolve_imports(
            hir_module,
            search_paths,
            compiled,
            profiler=profiler,
            typeflow_return_bootstrap=typeflow_return_bootstrap,
            typeflow_return_bootstrap_strict=typeflow_return_bootstrap_strict,
        )
    profiler.snapshot(
        "hir.after_imports", hir_module, kind="hir", meta={"module": module_name}
    )
    try:
        # 执行名称绑定、作用域链接和重载解析。
        with profiler.stage("name_resolution", module=module_name):
            hir_module = NameResolver().resolve(hir_module)
        profiler.snapshot(
            "hir.after_name_resolution",
            hir_module,
            kind="hir",
            meta={"module": module_name},
        )
    except NameResolutionError as e:
        compiled.pop(cache_key, None)
        raise ModuleLoadError(f"Name resolution error in {filepath}: {e}") from e

    try:
        # TypeInferrer 依据已绑定的名字完成类型推断、调用与 overload
        # 决议和类型检查；泛型单态化不在这里执行，而是在 compile_file 的
        # post-inference 阶段消费本轮推导结果。
        if typeflow_return_bootstrap:
            with profiler.stage("typeflow.return_bootstrap", module=module_name):
                _apply_typeflow_return_bootstrap(
                    hir_module,
                    strict=typeflow_return_bootstrap_strict,
                )
        with profiler.stage("type_inference", module=module_name):
            hir_module = TypeInferrer().infer(hir_module)
        profiler.snapshot(
            "hir.after_type_inference",
            hir_module,
            kind="hir",
            meta={"module": module_name},
        )
    except TypeInferError as e:
        compiled.pop(cache_key, None)
        raise ModuleLoadError(f"Type error in {filepath}: {e}") from e

    try:
        # 执行编译期常量求值与传播。
        with profiler.stage("const_eval", module=module_name):
            hir_module = ConstEvaluator().evaluate(hir_module)
        profiler.snapshot(
            "hir.after_const_eval", hir_module, kind="hir", meta={"module": module_name}
        )
    except ConstEvalError as e:
        compiled.pop(cache_key, None)
        raise ModuleLoadError(f"Const eval error in {filepath}: {e}") from e
    # import、名称绑定、类型和常量均就绪后，检查全局初始化循环。
    with profiler.stage("global_init_cycle_check", module=module_name):
        _check_global_initialization_cycles(hir_module)
    # 把最终 import 依赖关系挂回模块，供后续代码生成使用。
    with profiler.stage("import_dependencies.attach", module=module_name):
        append_resolved_import_dependencies(hir_module)

    hir_module.is_loading = False
    compiled[cache_key] = hir_module
    return hir_module


def find_module(name: str, search_paths: list[str]) -> str | None:
    """在 import 搜索路径与 builtin 目录中查找 Cy 模块。"""

    parts = name.split(".")
    for path in [*search_paths, BUILTINS_DIR]:
        candidate = os.path.join(path, f"{name}.cy")
        if os.path.exists(candidate):
            return candidate
        if len(parts) > 1:
            candidate = os.path.join(path, *parts) + ".cy"
            if os.path.exists(candidate):
                return candidate
        candidate = os.path.join(path, *parts, "__init__.cy")
        if os.path.exists(candidate):
            return candidate
    return None


def _build_hir(
    filepath: str,
    module_name: str | None = None,
    *,
    profiler: _CompilerProfiler | None = None,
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
    with (
        profiler.stage("source.read", path=os.path.abspath(filepath)),
        open(filepath, encoding="utf-8") as source_file,
    ):
        source = source_file.read()
    module_name = module_name or os.path.splitext(os.path.basename(filepath))[0]
    try:
        with profiler.stage(
            "parse.cst", module=module_name, source_bytes=len(source.encode("utf-8"))
        ):
            cst = parse(source)
        builder = HirBuilder(module_name)
        with profiler.stage("hir.build", module=module_name):
            module = builder.visit(cst)
            if not isinstance(module, HirModule):
                raise ModuleLoadError(
                    f"Builder did not produce HirModule for {filepath}"
                )
            return module, builder
    except (
        LexerError,
        ParseError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
    ) as e:
        raise ModuleLoadError(f"Parse error in {filepath}: {e}") from e


def _inject_entry_declarations(
    hir_module: HirModule,
    module_name: str,
    runtime_name: str,
    builder: HirBuilder,
) -> None:
    """
    额外注入：
    - 全局变量 __name__
    - builder 收集到的 lambda 辅助函数
    __name__ 的值由 include_entry_declarations 决定：
    ```
    runtime_name = "__main__" if include_entry_declarations else module_name
    ```
    因此：
    - 入口文件里的 __name__ 是 "__main__"。
    - 被 import 的模块里的 __name__ 是它自己的模块名。

    这让 Cy 能表达“当前模块是不是入口模块”的语义，同时避免 import 模块
    被误当作主程序。
    """
    name_decl = HirVarDecl(
        name="__name__",
        initializer=HirLiteral(value=runtime_name, kind="str"),
        type_annotation=HirPrimitiveType(kind=PrimitiveKind.STR),
    )
    name_decl.resolved_type = HirPrimitiveType(kind=PrimitiveKind.STR)
    name_decl.provenance.origin_module_name = module_name
    name_decl.provenance.module_order = len(hir_module.body)
    hir_module.declarations.append(name_decl)
    hir_module.body.append(name_decl)
    for lam in builder.lambda_functions:
        lam.provenance.origin_module_name = module_name
        lam.provenance.module_order = len(hir_module.body)
        hir_module.declarations.append(lam)
        hir_module.body.append(lam)


def _tag_module_origin(hir_module: HirModule) -> None:
    """
    当前模块的顶层声明写入显式 provenance：
    - origin_module_name
    - module_order
    - 类成员还会有 class_member_order
    这些信息用于 import 依赖、全局初始化和代码生成命名。核心作用是保留
    “声明原本属于哪个模块、在模块里是什么顺序”。
    """
    for index, decl in enumerate(hir_module.body):
        decl.provenance.origin_module_name = hir_module.name
        decl.provenance.module_order = index
        if isinstance(decl, HirClass):
            for member_index, member in enumerate(decl.members):
                member.provenance.origin_module_name = hir_module.name
                member.provenance.module_order = index
                member.provenance.class_member_order = member_index


def _predeclare_signature_scope(hir_module: HirModule) -> None:
    """
    这是 `load_semantic_hir` 里最容易被忽略、但很关键的一步。

    它会在完整 `NameResolver` 运行前，先给模块创建一个初步作用域：

    ```
    scope = HirScope(parent=None)
    hir_module.scope = scope
    ```

    然后把当前模块的顶层声明预先放进去：

    - 函数进入 `scope.symbols`，并进入 overload 集合。
    - 类进入 `scope.symbols`，类方法也会在类作用域里预注册。
    - 类型别名进入 `scope.symbols`。
    - 全局变量进入 `scope.symbols`。

    它还会先调用：

    ```
    resolver._prepare_overload_metadata(hir_module)
    ```

    这一步处理重复函数名和 `@overload` 函数的内部命名，例如把同名候选改成
    `name__ov1`、`name__ov2`，同时保留源码层的 `source_name`。

    为什么要在 import 前预声明？

    import 可能形成递归关系。例如 `a.cy` import `b.cy`，`b.cy` 又 import
    `a.cy`。当 `b` 引用 `a` 的导出符号时，`a` 尚未完整解析，但至少应有
    “签名级别”的作用域供 import 选择和 overload 绑定使用。

    """
    resolver = NameResolver()
    resolver.prepare_signature_scope(hir_module)
    scope = HirScope(parent=None)
    hir_module.scope = scope
    for decl in hir_module.declarations:
        if isinstance(decl, HirFunction):
            source_name = decl.source_name or decl.name
            scope.add_definition(decl)
            scope.define(source_name, decl)
        elif isinstance(decl, HirClass):
            scope.define(decl.name, decl)
            cls_scope = HirScope(parent=scope)
            decl.scope = cls_scope
            for member in decl.members:
                if isinstance(member, HirFunction):
                    source_name = member.source_name or member.name
                    cls_scope.add_definition(member)
                    cls_scope.define(source_name, member)
        elif isinstance(decl, (HirTypeAlias, HirVarDecl)):
            scope.define(decl.name, decl)


def _resolve_imports(
    hir_module: HirModule,
    search_paths: list[str],
    compiled: dict[str, object],
    *,
    profiler: _CompilerProfiler | None = None,
    typeflow_return_bootstrap: bool = False,
    typeflow_return_bootstrap_strict: bool = False,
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
    profiler = profiler or NULL_COMPILER_PROFILER
    imported_modules = []
    resolved_import_modules = []
    for imp in list(hir_module.imports):
        module_file = find_module(imp.module, search_paths)
        if not module_file:
            raise ModuleLoadError(f"Import module not found: {imp.module}")

        with profiler.stage("imports.load_module", module=imp.module, path=module_file):
            imported = load_semantic_hir(
                module_file,
                search_paths=search_paths,
                compiled=compiled,
                include_entry_declarations=False,
                module_name_override=imp.module,
                typeflow_return_bootstrap=typeflow_return_bootstrap,
                typeflow_return_bootstrap_strict=typeflow_return_bootstrap_strict,
                profiler=profiler,
            )
        resolved_import_modules.append(imported)
        try:
            with profiler.stage("imports.select", module=imp.module):
                modules, names = select_imports(imported, imp)
        except ImportSelectionError as e:
            raise ModuleLoadError(str(e)) from e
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


def _apply_typeflow_return_bootstrap(
    hir_module: HirModule, *, strict: bool = False
) -> None:
    from typeflow.cy_bridge import apply_cy_typeflow_missing_return_type_bootstrap

    _attach_typeflow_bootstrap_report_modules(hir_module)
    result = apply_cy_typeflow_missing_return_type_bootstrap(hir_module)
    hir_module.module_metadata.typeflow_return_bootstrap_result = result
    if strict and result.failed_count:
        details = "; ".join(
            f"{decision.label}: {decision.reason}"
            for decision in result.decisions
            if decision.status == "failed"
        )
        raise ModuleLoadError(
            f"TypeFlow return bootstrap failed for module {hir_module.name}: {details}"
        )


def _attach_typeflow_bootstrap_report_modules(hir_module: HirModule) -> None:
    modules: list[HirModule] = []
    seen: set[int] = set()

    def visit(module: HirModule) -> None:
        marker = id(module)
        if marker in seen:
            return
        seen.add(marker)
        modules.append(module)
        for imported in module.module_metadata.resolved_import_modules:
            if isinstance(imported, HirModule):
                visit(imported)

    visit(hir_module)
    report_modules = tuple(modules)
    for module in report_modules:
        module.module_metadata.typeflow_report_modules = report_modules


def _check_global_initialization_cycles(hir_module: HirModule) -> None:
    """
    这一步检查全局变量初始化表达式是否引用了仍在加载的模块。

    它会跳过：
    - builtin 声明。
    - imported 声明。
    - imported dependency 声明。
    - 没有 initializer 的全局变量。

    如果发现类似“全局变量初始化依赖一个还在加载中的模块”，会报：
    ```
    Initialization cycle: global variable x depends on module m while it is still loading
    ```
    import 循环本身不一定错误，但加载阶段需要求值的全局初始化循环会导致
    语义不清或运行顺序不可定义，因此必须拒绝。
    """
    for decl in hir_module.declarations:
        if decl.provenance.builtin_module is not None:
            continue
        if decl.provenance.imported_dependency:
            continue
        if not isinstance(decl, HirVarDecl) or decl.initializer is None:
            continue
        for module_name in loading_module_refs(decl.initializer):
            raise ModuleLoadError(
                f"Initialization cycle: global variable {decl.name} depends on "
                f"module {module_name} while it is still loading"
            )


# 公开 raw source-to-HIR builder contract；私有实现名保留给旧内部路径。
build_hir = _build_hir
