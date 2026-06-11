"""HIR module loading, builtin injection, and import resolution."""

from __future__ import annotations

import copy
import os

from cyc.grammar.lexer import parse
from cyc.hir.builder import HirBuilder
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirLiteral,
    HirModule,
    HirScope,
    HirTypeAlias,
    HirVarDecl,
    HirPrimitiveType,
    PrimitiveKind,
)
from cyc.hir.module_dependencies import append_resolved_import_dependencies, loading_module_refs
from cyc.hir.module_imports import ImportSelectionError, insert_imported_modules, select_imports
from cyc.hir.semantic_analysis import NameResolutionError, NameResolver, TypeInferrer, TypeInferError
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, ConstEvaluator


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BUILTINS_DIR = os.path.join(PROJECT_ROOT, "builtins")
BUILTINS_HIR: dict[str, list] = {}


class ModuleLoadError(Exception):
    pass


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

        with open(filepath, "r") as f:
            source = f.read()
        try:
            cst = parse(source)
        except Exception:
            continue

        builder = HirBuilder(name)
        hir_module = builder.visit(cst)
        try:
            hir_module = NameResolver().resolve(hir_module)
        except NameResolutionError:
            continue

        try:
            hir_module = TypeInferrer().infer(hir_module)
        except TypeInferError:
            continue

        for decl in hir_module.declarations:
            decl._builtin_module = name
        BUILTINS_HIR[name] = hir_module.declarations


def inject_builtins(hir_module: HirModule) -> None:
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
    compiled: dict | None = None,
    include_entry_declarations: bool = True,
    module_name_override: str | None = None,
) -> HirModule:
    """Build HIR, inject builtins/imports, then run resolver and type inference.
    Args:
        filepath: 要加载的 .cy 文件路径。函数内部会转成绝对路径参与缓存 key。
        search_paths: import 搜索路径。默认是当前文件所在目录和当前工作目录。后续 find_module() 会在这些路径以及 builtins/ 目录里查找模块。
        compiled: 编译过程共享缓存。这个 dict 同时缓存 HIR 和 LLVM IR 等结果。load_semantic_hir 使用的 key 形如：hir:{abs_path}:{include_entry_declarations}:{module_name}。这里把 include_entry_declarations 和 module_name 放进 key 是必要的，因为同一个文件作为入口模块和作为 import 模块时，语义上不完全一样。
        include_entry_declarations: 表示当前模块是否按“程序入口模块”处理。
            - True：入口模块，注入 __name__ = "__main__"。
            - False：被 import 的模块，注入 __name__ = module_name。
        import 递归加载时会传 False，避免被 import 模块表现得像主程序。
        module_name_override: 覆盖模块名。普通入口文件默认用文件名去掉 .cy；import 模块则使用 import 语句里的模块名，例如 pkg.math。
    """
    if compiled is None:
        compiled = {}
    if search_paths is None:
        search_paths = [os.path.dirname(os.path.abspath(filepath)), "."]

    abs_path = os.path.abspath(filepath)
    module_name = module_name_override or os.path.splitext(os.path.basename(filepath))[0]
    cache_key = f"hir:{abs_path}:{include_entry_declarations}:{module_name}"
    if cache_key in compiled:
        return compiled[cache_key]

    hir_module, builder = _build_hir(filepath, module_name)
    _tag_module_origin(hir_module)
    if os.path.abspath(filepath).startswith(os.path.abspath(BUILTINS_DIR) + os.sep):
        compile_builtins()
    else:
        inject_builtins(hir_module)

    runtime_name = "__main__" if include_entry_declarations else module_name
    _inject_entry_declarations(hir_module, module_name, runtime_name, builder)

    _predeclare_signature_scope(hir_module)
    compiled[cache_key] = hir_module
    hir_module._loading = True

    _resolve_imports(hir_module, search_paths, compiled)
    try:
        hir_module = NameResolver().resolve(hir_module)
    except NameResolutionError as e:
        compiled.pop(cache_key, None)
        raise ModuleLoadError(f"Name resolution error in {filepath}: {e}") from e

    try:
        hir_module = TypeInferrer().infer(hir_module)
    except TypeInferError as e:
        compiled.pop(cache_key, None)
        raise ModuleLoadError(f"Type error in {filepath}: {e}") from e

    try:
        hir_module = ConstEvaluator().evaluate(hir_module)
    except ConstEvalError as e:
        compiled.pop(cache_key, None)
        raise ModuleLoadError(f"Const eval error in {filepath}: {e}") from e
    _check_global_initialization_cycles(hir_module)
    append_resolved_import_dependencies(hir_module)

    hir_module._loading = False
    compiled[cache_key] = hir_module
    return hir_module


def find_module(name: str, search_paths: list[str]) -> str | None:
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


def _build_hir(filepath: str, module_name: str | None = None):
    with open(filepath, "r") as f:
        source = f.read()
    module_name = module_name or os.path.splitext(os.path.basename(filepath))[0]
    try:
        cst = parse(source)
        builder = HirBuilder(module_name)
        return builder.visit(cst), builder
    except Exception as e:
        raise ModuleLoadError(f"Parse error in {filepath}: {e}") from e


def _inject_entry_declarations(
    hir_module: HirModule,
    module_name: str,
    runtime_name: str,
    builder: HirBuilder,
) -> None:
    name_decl = HirVarDecl(
        name="__name__",
        initializer=HirLiteral(value=runtime_name, kind="str"),
        type_annotation=HirPrimitiveType(kind=PrimitiveKind.STR),
    )
    name_decl.resolved_type = HirPrimitiveType(kind=PrimitiveKind.STR)
    name_decl._origin_module_name = module_name
    name_decl._module_order = len(hir_module.body)
    hir_module.declarations.append(name_decl)
    hir_module.body.append(name_decl)
    if hasattr(builder, "_lambdas"):
        for lam in builder._lambdas:
            lam._origin_module_name = module_name
            lam._module_order = len(hir_module.body)
            hir_module.declarations.append(lam)
            hir_module.body.append(lam)


def _tag_module_origin(hir_module: HirModule) -> None:
    for index, decl in enumerate(hir_module.body):
        decl._origin_module_name = hir_module.name
        decl._module_order = index
        if isinstance(decl, HirClass):
            for member_index, member in enumerate(decl.members):
                member._origin_module_name = hir_module.name
                member._module_order = index
                member._class_member_order = member_index


def _predeclare_signature_scope(hir_module: HirModule) -> None:
    resolver = NameResolver()
    resolver._skip_decorator_validation = True
    resolver._prepare_overload_metadata(hir_module)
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
        elif isinstance(decl, HirTypeAlias):
            scope.define(decl.name, decl)
        elif isinstance(decl, HirVarDecl):
            scope.define(decl.name, decl)


def _resolve_imports(hir_module: HirModule, search_paths: list[str], compiled: dict) -> None:
    imported_modules = []
    for imp in list(hir_module.imports):
        module_file = find_module(imp.module, search_paths)
        if not module_file:
            raise ModuleLoadError(f"Import module not found: {imp.module}")

        imported = load_semantic_hir(
            module_file,
            search_paths=search_paths,
            compiled=compiled,
            include_entry_declarations=False,
            module_name_override=imp.module,
        )
        try:
            modules, names = select_imports(imported, imp)
        except ImportSelectionError as e:
            raise ModuleLoadError(str(e)) from e
        imp._resolved_modules = modules
        imp._resolved_imports = names
        imported_modules.extend(modules)
        hir_module.imports.remove(imp)
    insert_imported_modules(hir_module, imported_modules)


def _check_global_initialization_cycles(hir_module: HirModule) -> None:
    for decl in hir_module.declarations:
        if getattr(decl, "_builtin_module", None) is not None:
            continue
        if getattr(decl, "_imported", False) or getattr(decl, "_imported_dependency", False):
            continue
        if not isinstance(decl, HirVarDecl) or decl.initializer is None:
            continue
        for module_name in loading_module_refs(decl.initializer):
            raise ModuleLoadError(
                f"Initialization cycle: global variable {decl.name} depends on module {module_name} while it is still loading"
            )
