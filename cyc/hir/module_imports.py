"""Import selection helpers for HIR modules."""

from __future__ import annotations

import copy
from dataclasses import dataclass

from cyc.hir.decorators import (
    DecoratorSemanticError,
    import_decorator_binding_mode,
    import_decorator_display_name,
    import_decorators_allow_namespace,
    import_decorators_require_functions,
    validate_import_decorators as validate_import_decorator_registry,
)
from cyc.hir.nodes import HirFunction, HirModule, HirResolvedImport
from cyc.hir.symbol_identity import set_function_source_name


class ImportSelectionError(Exception):
    pass


@dataclass(frozen=True)
class ImportSemantics:
    """Semantics attached to an import decorator."""

    name: str
    binding_mode: str
    functions_only: bool = False
    allow_namespace_import: bool = True


def select_imports(imported: HirModule, imp) -> tuple[list[HirModule], list[HirResolvedImport]]:
    """
    它不负责找文件，而是负责把一个已经加载好的 `HirModule` 按 import 语义选成当前模块可见的绑定。

    它处理三类 import：
    - `import module`: 生成 namespace import。当前模块得到一个 `HirModule` 形式的 namespace 符号。
    - `from module import name`: 查找被导入模块的导出声明，生成 `HirResolvedImport`：
        ```
        HirResolvedImport(local_name, imported_module, source_name, mode)
        ```
    - `from module import *`: 遍历导入模块的所有 public export。

    这里还处理 import 装饰器，例如：
    ```cy
    @overload
    from other import choose
    ```
    `@overload` 会让 import 的 binding mode 变成 `"append"`，普通 import 则是 `"replace"`。此外，当前 `@overload import` 要求导入目标是函数，并且不允许 namespace import。
    """
    semantics = import_decorator_semantics(imp)

    modules: list[HirModule] = []
    names: list[HirResolvedImport] = []

    if imp.is_wildcard:
        for public_name, _ in iter_exported_decls(imported, functions_only=semantics.functions_only):
            names.append(HirResolvedImport(public_name, imported, public_name, semantics.binding_mode))
        return modules, names

    if not imp.names or getattr(imp, "is_namespace_import", False):
        if not semantics.allow_namespace_import:
            raise ImportSelectionError(f"@{semantics.name} import module does not import any functions")
        modules.append(_namespace_import(imported, imp))
        return modules, names

    for name, alias in imp.names:
        local_name = alias or name
        decl = find_exported_decl(imported, name)
        if decl is None:
            raise ImportSelectionError(f"Module {imported.name} has no exported symbol {name}")
        if semantics.functions_only and not isinstance(decl, HirFunction):
            raise ImportSelectionError(f"@{semantics.name} from {imported.name} import {name} requires a function symbol")
        names.append(HirResolvedImport(local_name, imported, name, semantics.binding_mode))
    return modules, names


def is_overload_import(imp) -> bool:
    return import_decorator_semantics(imp).binding_mode == "append"


def validate_import_decorators(imp) -> None:
    import_decorator_semantics(imp)


def import_decorator_semantics(imp) -> ImportSemantics:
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


def import_decorator_calls(imp):
    calls = getattr(imp, "decorator_calls", None)
    if calls:
        return calls
    return [_LegacyDecorator(name) for name in getattr(imp, "decorators", [])]


class _LegacyDecorator:
    def __init__(self, name: str):
        self.name = name

    def has_arguments(self) -> bool:
        return False


def import_mode(imp) -> str:
    return import_decorator_semantics(imp).binding_mode


def iter_exported_decls(imported: HirModule, *, functions_only: bool = False):
    for decl in imported.declarations:
        public_name = decl_public_name(decl)
        if not public_name or public_name.startswith("_"):
            continue
        if not is_exportable_decl(decl):
            continue
        if functions_only and not isinstance(decl, HirFunction):
            continue
        yield public_name, decl


def find_exported_decl(imported: HirModule, name: str):
    for public_name, decl in iter_exported_decls(imported):
        if public_name == name:
            return decl
    return None


def insert_imported_modules(hir_module: HirModule, imported_modules: list[HirModule]) -> None:
    if not imported_modules:
        return

    insert_at = _first_non_builtin_index(hir_module.declarations)
    hir_module.declarations[insert_at:insert_at] = imported_modules

    body_insert_at = _first_non_builtin_index(hir_module.body)
    hir_module.body[body_insert_at:body_insert_at] = imported_modules


def is_exportable_decl(decl) -> bool:
    return not _is_imported_entry_point(decl) and not is_builtin_decl(decl)


def is_builtin_decl(decl) -> bool:
    return decl.provenance.builtin_module is not None


def decl_public_name(decl) -> str | None:
    if hasattr(decl, "source_name"):
        return decl.source_name or decl.name
    return getattr(decl, "name", None)


def clone_imported_decl(decl, local_name: str | None = None):
    cloned = copy.deepcopy(decl)
    cloned._imported = True
    if local_name and isinstance(cloned, HirFunction):
        set_function_source_name(cloned, local_name)
    elif local_name and hasattr(cloned, "name"):
        cloned.source_name = local_name
    return cloned


def _namespace_import(imported: HirModule, imp) -> HirModule:
    module_alias = imp.names[0][1] if imp.names and imp.names[0][1] else imp.module
    namespace = copy.deepcopy(imported)
    namespace.name = module_alias
    namespace.declarations = [
        clone_imported_decl(decl)
        for _public_name, decl in iter_exported_decls(imported)
    ]
    namespace._imported = True
    return namespace


def _is_imported_entry_point(decl) -> bool:
    return getattr(decl, "name", None) == "main"


def _first_non_builtin_index(decls: list) -> int:
    index = 0
    while index < len(decls) and is_builtin_decl(decls[index]):
        index += 1
    return index
