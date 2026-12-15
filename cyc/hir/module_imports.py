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
    """Indicate invalid import selection or decorator semantics."""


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
    """Instead of locating files, this resolves an already-loaded `HirModule`
    into bindings visible in the current module according to import semantics.

    It handles three kinds of imports:
    - `import module`: Produces a namespace import. The current module gets a
      namespace symbol in the form of a `HirModule`.
    - `from module import name`: Looks up the exported declaration from the imported module and produces a
      `HirResolvedImport`:
        ```
        HirResolvedImport(local_name, imported_module, source_name, mode)
        ```
    - `from module import *`: Iterates over all public exports of the imported module.

    It also handles import decorators, for example:
    ```cy
    @overload
    from other import choose
    ```
    `@overload` sets the import's binding mode to `"append"`, whereas a regular
    import uses `"replace"`. In addition, `@overload import` currently requires the import target to be a function,
    and disallows namespace imports.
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
    """Report whether the import uses the append-overload binding mode."""

    return import_decorator_semantics(imp).binding_mode == "append"


def validate_import_decorators(imp: HirImport) -> None:
    """Validate whether the import decorator combination is valid."""

    _ = import_decorator_semantics(imp)


def import_decorator_semantics(imp: HirImport) -> ImportSemantics:
    """Normalize import decorators into stable selection semantics."""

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
    """Return the structured decorator invocations of the import."""

    if imp.decorator_calls:
        return imp.decorator_calls
    return [HirDecorator(name=name) for name in imp.decorators]


def import_mode(imp: HirImport) -> BindingMode:
    """Return the binding mode of the import in the current scope."""

    return import_decorator_semantics(imp).binding_mode


def iter_exported_decls(
    imported: HirModule,
    *,
    functions_only: bool = False,
) -> Iterator[tuple[str, HirNode]]:
    """Iterate over exportable declarations of the module in source order."""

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
    """Look up a module's exported declaration by public name."""

    for public_name, decl in iter_exported_decls(imported):
        if public_name == name:
            return decl
    return None


def insert_imported_modules(
    hir_module: HirModule, imported_modules: list[HirModule]
) -> None:
    """Insert the namespace import at a stable position in module declarations and execution body."""

    if not imported_modules:
        return

    insert_at = _first_non_builtin_index(hir_module.declarations)
    hir_module.declarations[insert_at:insert_at] = imported_modules

    body_insert_at = _first_non_builtin_index(hir_module.body)
    hir_module.body[body_insert_at:body_insert_at] = imported_modules


def is_exportable_decl(decl: HirNode) -> bool:
    """Report whether the declaration is allowed to be exported via a normal import."""

    return not _is_imported_entry_point(decl) and not is_builtin_decl(decl)


def is_builtin_decl(decl: HirNode) -> bool:
    """Report whether the declaration originates from a builtin or std prelude module."""

    return decl.provenance.builtin_module is not None or decl.provenance.is_std_prelude


def decl_public_name(decl: HirNode) -> str | None:
    """Return the stable source name of the declaration exposed to the import system."""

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
    """Deep-copy the imported declaration and record its dependency provenance and public alias."""

    cloned = copy.deepcopy(decl)
    cloned.provenance.imported_dependency = True
    if local_name and isinstance(cloned, HirFunction):
        set_function_source_name(cloned, local_name)
    elif local_name:
        cloned.provenance.imported_public_name = local_name
    return cloned


def _namespace_import(imported: HirModule, imp: HirImport) -> HirModule:
    module_alias = imp.names[0][1] if imp.names and imp.names[0][1] else imp.module
    exported_decls = [
        clone_imported_decl(decl)
        for _public_name, decl in iter_exported_decls(imported)
    ]
    namespace = HirModule(
        name=module_alias,
        declarations=exported_decls,
        body=list(exported_decls),
    )
    namespace.source_path = imported.source_path
    namespace.source_digest = imported.source_digest
    namespace.provenance = copy.copy(imported.provenance)
    namespace.provenance.imported_dependency = True
    return namespace


def _is_imported_entry_point(decl: HirNode) -> bool:
    return isinstance(decl, HirFunction) and decl.name == "main"


def _first_non_builtin_index(decls: Sequence[HirNode]) -> int:
    index = 0
    while index < len(decls) and is_builtin_decl(decls[index]):
        index += 1
    return index
