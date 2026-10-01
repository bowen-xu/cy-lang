"""Import selection helpers for HIR modules."""

from __future__ import annotations

import copy
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from cyc.hir.decorators import (
    DecoratorSemanticError,
    import_decorator_binding_mode,
    import_decorator_display_name,
    import_decorators_allow_namespace,
    import_decorators_require_functions,
)
from cyc.hir.decorators import (
    validate_import_decorators as validate_import_decorator_registry,
)
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirClass,
    HirDecorator,
    HirFunction,
    HirImport,
    HirModule,
    HirNode,
    HirProtocol,
    HirResolvedImport,
    HirTypeAlias,
    HirVarDecl,
)
from cyc.hir.overloader import BindingMode
from cyc.hir.symbol_identity import set_function_source_name

__all__: list[str] = [
    "ImportSelectionError",
    "ImportSemantics",
    "clone_imported_decl",
    "decl_public_name",
    "find_exported_decl",
    "import_decorator_calls",
    "import_decorator_semantics",
    "import_mode",
    "insert_imported_modules",
    "is_builtin_decl",
    "is_exportable_decl",
    "is_overload_import",
    "iter_exported_decls",
    "select_imports",
    "validate_import_decorators",
]


class ImportSelectionError(Exception):
    """表示 import 选择或 decorator 语义不合法。"""


@dataclass(frozen=True)
class ImportSemantics:
    """Semantics attached to an import decorator."""

    name: str
    binding_mode: BindingMode
    functions_only: bool = False
    allow_namespace_import: bool = True


def select_imports(
    imported: HirModule,
    imp: HirImport,
) -> tuple[list[HirModule], list[HirResolvedImport]]:
    """
    它不负责找文件，而是负责把一个已经加载好的 `HirModule`
    按 import 语义选成当前模块可见的绑定。

    它处理三类 import：
    - `import module`: 生成 namespace import。当前模块得到一个
      `HirModule` 形式的 namespace 符号。
    - `from module import name`: 查找被导入模块的导出声明，生成
      `HirResolvedImport`：
        ```
        HirResolvedImport(local_name, imported_module, source_name, mode)
        ```
    - `from module import *`: 遍历导入模块的所有 public export。

    这里还处理 import 装饰器，例如：
    ```cy
    @overload
    from other import choose
    ```
    `@overload` 会让 import 的 binding mode 变成 `"append"`，普通
    import 则是 `"replace"`。此外，当前 `@overload import` 要求导入目标是函数，
    并且不允许 namespace import。
    """
    semantics = import_decorator_semantics(imp)

    modules: list[HirModule] = []
    names: list[HirResolvedImport] = []

    if imp.is_wildcard:
        for public_name, _ in iter_exported_decls(
            imported, functions_only=semantics.functions_only
        ):
            names.append(
                HirResolvedImport(
                    public_name, imported, public_name, semantics.binding_mode
                )
            )
        return modules, names

    if not imp.names or imp.is_namespace_import:
        if not semantics.allow_namespace_import:
            raise ImportSelectionError(
                f"@{semantics.name} import module does not import any functions"
            )
        modules.append(_namespace_import(imported, imp))
        return modules, names

    for name, alias in imp.names:
        local_name = alias or name
        decl = find_exported_decl(imported, name)
        if decl is None:
            raise ImportSelectionError(
                f"Module {imported.name} has no exported symbol {name}"
            )
        if semantics.functions_only and not isinstance(decl, HirFunction):
            raise ImportSelectionError(
                f"@{semantics.name} from {imported.name} import {name} requires a function symbol"
            )
        names.append(
            HirResolvedImport(local_name, imported, name, semantics.binding_mode)
        )
    return modules, names


def is_overload_import(imp: HirImport) -> bool:
    """报告 import 是否使用追加重载的绑定模式。"""

    return import_decorator_semantics(imp).binding_mode == "append"


def validate_import_decorators(imp: HirImport) -> None:
    """校验 import decorator 组合是否合法。"""

    _ = import_decorator_semantics(imp)


def import_decorator_semantics(imp: HirImport) -> ImportSemantics:
    """将 import decorator 归一化为稳定的选择语义。"""

    decorators = import_decorator_calls(imp)
    try:
        validate_import_decorator_registry(decorators)
    except DecoratorSemanticError as err:
        raise ImportSelectionError(str(err)) from err
    return ImportSemantics(
        name=import_decorator_display_name(decorators),
        binding_mode=import_decorator_binding_mode(decorators),
        functions_only=import_decorators_require_functions(decorators),
        allow_namespace_import=import_decorators_allow_namespace(decorators),
    )


def import_decorator_calls(imp: HirImport) -> list[HirDecorator]:
    """返回 import 的结构化 decorator 调用。"""

    if imp.decorator_calls:
        return imp.decorator_calls
    return [HirDecorator(name=name) for name in imp.decorators]


def import_mode(imp: HirImport) -> BindingMode:
    """返回 import 在当前作用域中的绑定模式。"""

    return import_decorator_semantics(imp).binding_mode


def iter_exported_decls(
    imported: HirModule,
    *,
    functions_only: bool = False,
) -> Iterator[tuple[str, HirNode]]:
    """按源码顺序遍历模块可导出的声明。"""

    for decl in imported.declarations:
        public_name = decl_public_name(decl)
        if not public_name or public_name.startswith("_"):
            continue
        if not is_exportable_decl(decl):
            continue
        if functions_only and not isinstance(decl, HirFunction):
            continue
        yield public_name, decl


def find_exported_decl(imported: HirModule, name: str) -> HirNode | None:
    """按公开名称查找模块导出声明。"""

    for public_name, decl in iter_exported_decls(imported):
        if public_name == name:
            return decl
    return None


def insert_imported_modules(
    hir_module: HirModule, imported_modules: list[HirModule]
) -> None:
    """把 namespace import 插入模块声明与执行体的稳定位置。"""

    if not imported_modules:
        return

    insert_at = _first_non_builtin_index(hir_module.declarations)
    hir_module.declarations[insert_at:insert_at] = imported_modules

    body_insert_at = _first_non_builtin_index(hir_module.body)
    hir_module.body[body_insert_at:body_insert_at] = imported_modules


def is_exportable_decl(decl: HirNode) -> bool:
    """报告声明是否允许通过普通 import 导出。"""

    return not _is_imported_entry_point(decl) and not is_builtin_decl(decl)


def is_builtin_decl(decl: HirNode) -> bool:
    """报告声明是否来自内建模块。"""

    return decl.provenance.builtin_module is not None


def decl_public_name(decl: HirNode) -> str | None:
    """返回声明对 import 系统公开的稳定源码名称。"""

    if decl.provenance.imported_public_name is not None:
        return decl.provenance.imported_public_name
    if isinstance(decl, HirFunction):
        return decl.source_name
    if isinstance(
        decl,
        (
            HirAssociatedTypeDecl,
            HirClass,
            HirModule,
            HirProtocol,
            HirTypeAlias,
            HirVarDecl,
        ),
    ):
        return decl.name
    return None


def clone_imported_decl(
    decl: HirNode,
    local_name: str | None = None,
) -> HirNode:
    """深拷贝导入声明并记录其依赖来源与公开别名。"""

    cloned = copy.deepcopy(decl)
    cloned.provenance.imported_dependency = True
    if local_name and isinstance(cloned, HirFunction):
        set_function_source_name(cloned, local_name)
    elif local_name:
        cloned.provenance.imported_public_name = local_name
    return cloned


def _namespace_import(imported: HirModule, imp: HirImport) -> HirModule:
    module_alias = imp.names[0][1] if imp.names and imp.names[0][1] else imp.module
    namespace = copy.deepcopy(imported)
    namespace.name = module_alias
    namespace.declarations = [
        clone_imported_decl(decl)
        for _public_name, decl in iter_exported_decls(imported)
    ]
    namespace.provenance.imported_dependency = True
    return namespace


def _is_imported_entry_point(decl: HirNode) -> bool:
    return isinstance(decl, HirFunction) and decl.name == "main"


def _first_non_builtin_index(decls: Sequence[HirNode]) -> int:
    index = 0
    while index < len(decls) and is_builtin_decl(decls[index]):
        index += 1
    return index
