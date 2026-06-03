"""Import selection helpers for HIR modules."""

from __future__ import annotations

import copy

from cyc.hir.nodes import HirFunction, HirModule, HirResolvedImport


class ImportSelectionError(Exception):
    pass


def select_imports(imported: HirModule, imp) -> tuple[list[HirModule], list[HirResolvedImport]]:
    validate_import_decorators(imp)

    modules: list[HirModule] = []
    names: list[HirResolvedImport] = []
    overload_import = is_overload_import(imp)
    mode = import_mode(imp)

    if imp.is_wildcard:
        for public_name, _ in iter_exported_decls(imported, functions_only=overload_import):
            names.append(HirResolvedImport(public_name, imported, public_name, mode))
        return modules, names

    if not imp.names or imp.names[0][0] == imp.module:
        if overload_import:
            raise ImportSelectionError("@overload import module does not import any functions")
        modules.append(_namespace_import(imported, imp))
        return modules, names

    for name, alias in imp.names:
        local_name = alias or name
        decl = find_exported_decl(imported, name)
        if decl is None:
            continue
        if overload_import and not isinstance(decl, HirFunction):
            continue
        names.append(HirResolvedImport(local_name, imported, name, mode))
    return modules, names


def is_overload_import(imp) -> bool:
    return any(decorator.name == "overload" for decorator in import_decorator_calls(imp))


def validate_import_decorators(imp) -> None:
    for decorator in import_decorator_calls(imp):
        if decorator.name != "overload":
            raise ImportSelectionError(f"Unsupported import decorator @{decorator.name}")
        if decorator.has_arguments():
            raise ImportSelectionError("@overload import decorator does not accept arguments")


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
    return "overload" if is_overload_import(imp) else "replace"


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
    return getattr(decl, "_builtin_module", None) is not None


def decl_public_name(decl) -> str | None:
    if hasattr(decl, "source_name"):
        return decl.source_name or decl.name
    return getattr(decl, "name", None)


def clone_imported_decl(decl, local_name: str | None = None):
    cloned = copy.deepcopy(decl)
    cloned._imported = True
    if local_name and hasattr(cloned, "name"):
        cloned.source_name = local_name
    return cloned


def _namespace_import(imported: HirModule, imp) -> HirModule:
    module_alias = imp.names[0][1] if imp.names and imp.names[0][1] else imp.module
    namespace = copy.deepcopy(imported)
    namespace.name = module_alias
    namespace.declarations = [
        clone_imported_decl(decl)
        for decl in imported.declarations
        if is_exportable_decl(decl)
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
