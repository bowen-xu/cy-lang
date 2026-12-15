"""Static overload binding, import materialization, and candidate resolution for HIR scopes."""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Literal, Protocol

from .declaration_nodes import HirFunction
from .decorators import (
    decorators_mark_const_method,
    decorators_mark_overload,
    function_decorator_binding_mode,
)
from .expression_nodes import HirExpression
from .overload_resolution import match_specificity, matches_function
from .symbol_identity import set_function_source_name
from .type_nodes import HirNode, HirType

__all__: list[str] = [
    "AssignableChecker",
    "BindingMode",
    "HirScope",
    "ImportBinding",
    "ImportBindingGroup",
    "ImportedSymbol",
    "NamedModule",
    "Overloader",
    "Overloads",
    "ScopeBinding",
    "TypeResolver",
    "add_definition_to_scope",
    "apply_binding_to_scope",
    "lookup_overloads",
]


TypeResolver = Callable[[HirType], HirType]
AssignableChecker = Callable[[HirType, HirType], None]
BindingMode = Literal["replace", "append"]


class NamedModule(Protocol):
    """Minimal read-only contract required from an import source module for symbol prefixing."""

    name: str


@dataclass(slots=True)
class ImportedSymbol:
    """Record the origin of a materialized local overload set."""

    source_module: NamedModule | None
    source_name: str


def _import_sources(
    imported_from: ImportedSymbol | Iterable[ImportedSymbol] | None,
) -> list[ImportedSymbol]:
    if imported_from is None:
        return []
    if isinstance(imported_from, ImportedSymbol):
        return [imported_from]
    return list(imported_from)


@dataclass(slots=True)
class ImportBinding:
    """Lazy import binding stored in a scope."""

    local_name: str
    source_overloads: Overloads
    source_module: NamedModule | None = None
    source_name: str | None = None

    def imported_symbol(self) -> ImportedSymbol:
        """Build the origin descriptor for this binding."""

        return ImportedSymbol(
            source_module=self.source_module,
            source_name=self.source_name or self.source_overloads.name,
        )

    def clone_for(
        self,
        owner_scope: HirScope,
        local_name: str | None = None,
    ) -> Overloads:
        """Clone an independent extensible overload set for the target scope."""

        return self.source_overloads.clone_exported(
            owner_scope,
            local_name or self.local_name,
            imported_from=[self.imported_symbol()],
        )

    def materialize(self, owner_scope: HirScope) -> Overloads:
        """Materialize this import binding in the target scope."""

        return self.clone_for(owner_scope)


@dataclass(slots=True)
class ImportBindingGroup:
    """Lazy import binding that merges overload sets from multiple sources."""

    local_name: str
    sources: list[ImportBinding] = field(default_factory=list)

    def append(self, source: ImportBinding) -> None:
        """Append a same-named import source."""

        self.sources.append(source)

    def materialize(self, owner_scope: HirScope) -> Overloads:
        """Merge all sources into a local set in the target scope."""

        cloned = Overloads(self.local_name, owner_scope=owner_scope)
        cloned.kind = "overload"
        for source in self.sources:
            cloned.extend(source.clone_for(owner_scope, self.local_name))
        return cloned


@dataclass(slots=True)
class HirScope:
    """Maintain symbols, overloads, and lazy import bindings for a single lexical scope."""

    parent: HirScope | None
    symbols: dict[str, HirNode] = field(default_factory=dict)
    overloads: dict[str, Overloads] = field(default_factory=dict)
    imports: dict[str, ImportBinding | ImportBindingGroup] = field(
        default_factory=dict,
    )
    outer_reads_before_local_write: set[str] = field(default_factory=set, repr=False)
    is_lexical_subscope: bool = field(default=False, repr=False)

    def binding_scope(self) -> HirScope:
        """Return the owning scope for ordinary user variable declarations, bypassing except/match local-binding child scopes."""

        scope: HirScope = self
        while scope.is_lexical_subscope and scope.parent is not None:
            scope = scope.parent
        return scope

    def lookup_in_function_scope(self, name: str) -> HirNode | None:
        """Look up along the local-binding chain up to the enclosing function root scope, excluding outer functions or modules."""

        scope: HirScope | None = self
        while scope is not None:
            if name in scope.symbols:
                return scope.symbols[name]
            if not scope.is_lexical_subscope:
                return None
            scope = scope.parent
        return None

    def lookup(self, name: str) -> HirNode | None:
        """Look up a name binding along parent scopes."""

        if name in self.symbols:
            return self.symbols[name]
        if self.parent is not None:
            return self.parent.lookup(name)
        return None

    def lookup_local(self, name: str) -> HirNode | None:
        """Look up a name binding in the current scope only."""

        return self.symbols.get(name)

    def define(self, name: str, node: HirNode) -> None:
        """Bind a name in the current scope."""

        self.symbols[name] = node

    def add_definition(self, func: HirFunction) -> Overloads:
        """Register a function declaration in the current scope's final overload set."""

        return add_definition_to_scope(self, func)

    def get_or_create_local_overloads(self, name: str) -> Overloads:
        """Get the current scope's overload set, creating it if absent."""

        overloads = self.overloads.get(name)
        if overloads is None:
            overloads = Overloads(name, owner_scope=self)
            self.overloads[name] = overloads
        return overloads

    def get_or_materialize_for_definition(self, name: str) -> Overloads:
        """Get an appendable local overload set, materializing imports as needed."""

        overloads = self.overloads.get(name)
        if overloads is not None:
            return overloads
        overloads = self.materialize_import(name)
        if overloads is not None:
            return overloads
        return self.get_or_create_local_overloads(name)

    def materialize_import(self, name: str) -> Overloads | None:
        """Materialize a lazy import binding into an overload set in the current scope."""

        binding = self.imports.get(name)
        if binding is None:
            return None
        overloads = binding.materialize(self)
        self.overloads[name] = overloads
        return overloads

    def lookup_overloads(self, name: str) -> Overloads | None:
        """Look up the final overload set along parent scopes."""

        return lookup_overloads(self, name)


@dataclass(slots=True)
class ScopeBinding:
    """A binding operation applied in source order to a name in the current scope."""

    target_name: str
    mode: BindingMode
    source: HirFunction | ImportBinding


class Overloads:
    """Final overload set for a source name within the current scope."""

    def __init__(
        self,
        name: str,
        *,
        owner_scope: HirScope | None = None,
        imported_from: ImportedSymbol | Iterable[ImportedSymbol] | None = None,
    ) -> None:
        self.name: str = name
        self.owner_scope: HirScope | None = owner_scope
        self.imported_from: list[ImportedSymbol] = _import_sources(imported_from)
        self.funcs: list[HirFunction] = []
        self.kind: str | None = None

    def add_definition(self, func: HirFunction) -> None:
        """Append or override a declaration according to function decorator semantics."""

        if decorators_mark_overload(func.decorator_calls):
            self.add_overload(func)
        else:
            self.overwrite(func)

    def add_overload(self, func: HirFunction) -> None:
        """Append a function as an overload candidate."""

        self.funcs.append(func)
        if self.kind is None:
            self.kind = "overload"

    def overwrite(self, func: HirFunction) -> None:
        """Reset the current candidate set with a plain declaration."""

        self.funcs = [func]
        self.kind = "overwrite"

    def extend(self, other: Overloads) -> None:
        """Append candidates and source information from another set."""

        self.funcs.extend(other.funcs)
        self.imported_from.extend(other.imported_from)
        if self.kind is None:
            self.kind = other.kind or "overload"

    def resolve(
        self,
        arg_types: list[HirType],
        kwargs: dict[str, HirType] | None = None,
        *,
        resolve_type: TypeResolver,
        check_assignable: AssignableChecker,
        skip_self: bool = False,
        arg_exprs: list[HirExpression] | None = None,
        kwarg_exprs: dict[str, HirExpression] | None = None,
        prefer_mutable_method: bool = False,
    ) -> HirFunction | None:
        """Resolve final candidates by definition order and semantic specificity.

        When ``prefer_mutable_method`` is set, a non-``@const`` overload beats an
        equally specific ``@const`` overload so mutable receivers bind the
        writable accessor regardless of declaration order.
        """

        best_func: HirFunction | None = None
        best_rank: tuple[int, int] | None = None
        for func in reversed(self.funcs):
            if matches_function(
                func,
                arg_types,
                kwargs or {},
                resolve_type=resolve_type,
                check_assignable=check_assignable,
                skip_self=skip_self,
                arg_exprs=arg_exprs,
                kwarg_exprs=kwarg_exprs,
            ):
                specificity = match_specificity(
                    func,
                    arg_exprs,
                    kwarg_exprs,
                    resolve_type=resolve_type,
                    skip_self=skip_self,
                    arg_types=arg_types,
                    kwarg_types=kwargs,
                )
                mutable_rank = (
                    0
                    if not prefer_mutable_method
                    or decorators_mark_const_method(func.decorator_calls)
                    else 1
                )
                rank = (specificity, mutable_rank)
                if best_rank is None or rank > best_rank:
                    best_func = func
                    best_rank = rank
                    continue
                if rank == best_rank:
                    return best_func
        return best_func

    def clone_exported(
        self,
        owner_scope: HirScope | None,
        local_name: str | None = None,
        *,
        imported_from: ImportedSymbol | Iterable[ImportedSymbol] | None = None,
    ) -> Overloads:
        """Deep-copy candidates for importers to avoid mutating the source module."""

        import_sources = _import_sources(imported_from)
        cloned = Overloads(
            local_name or self.name,
            owner_scope=owner_scope,
            imported_from=import_sources,
        )
        name_prefix = None
        if len(import_sources) == 1 and import_sources[0].source_module is not None:
            name_prefix = import_sources[0].source_module.name
        for func in self.funcs:
            func_clone = copy.deepcopy(func)
            if name_prefix:
                func_clone.name = f"{name_prefix}__{func_clone.name}"
                func_clone.symbol_identity.abi_name_override = func_clone.name
            func_clone.provenance.imported_dependency = True
            cloned.funcs.append(func_clone)
        cloned.kind = self.kind
        return cloned


def add_definition_to_scope(scope: HirScope, func: HirFunction) -> Overloads:
    """Register a function in the scope and return its final overload set."""
    source_name = func.source_name or func.name
    set_function_source_name(func, source_name)
    mode = function_decorator_binding_mode(func.decorator_calls)
    overloads = apply_binding_to_scope(
        scope,
        ScopeBinding(source_name, mode, func),
    )
    if overloads is None:
        raise RuntimeError("函数声明绑定必须返回重载集合")
    return overloads


def apply_binding_to_scope(
    scope: HirScope,
    binding: ScopeBinding,
) -> Overloads | None:
    """Apply a declaration or import binding in replace/append mode."""
    if binding.mode not in {"replace", "append"}:
        raise ValueError(f"unknown binding mode {binding.mode!r}")
    if isinstance(binding.source, HirFunction):
        return _apply_function_binding(
            scope,
            binding.target_name,
            binding.mode,
            binding.source,
        )
    return _apply_import_binding(
        scope,
        binding.target_name,
        binding.mode,
        binding.source,
    )


def _apply_function_binding(
    scope: HirScope,
    target_name: str,
    mode: BindingMode,
    func: HirFunction,
) -> Overloads:
    set_function_source_name(func, func.source_name or target_name)
    if mode == "append":
        overloads = scope.get_or_materialize_for_definition(target_name)
        overloads.add_overload(func)
        return overloads

    _ = scope.imports.pop(target_name, None)
    overloads = scope.get_or_create_local_overloads(target_name)
    overloads.overwrite(func)
    return overloads


def _apply_import_binding(
    scope: HirScope,
    target_name: str,
    mode: BindingMode,
    imported: ImportBinding,
) -> Overloads | None:
    if mode == "append":
        return _append_import_binding(scope, target_name, imported)

    _ = scope.overloads.pop(target_name, None)
    scope.imports[target_name] = imported
    return None


def _append_import_binding(
    scope: HirScope,
    local_name: str,
    binding: ImportBinding,
) -> Overloads | None:
    overloads = scope.overloads.get(local_name)
    if overloads is not None:
        overloads.extend(binding.clone_for(scope, local_name))
        return overloads

    existing = scope.imports.get(local_name)
    if isinstance(existing, ImportBindingGroup):
        existing.append(binding)
    elif isinstance(existing, ImportBinding):
        scope.imports[local_name] = ImportBindingGroup(
            local_name=local_name,
            sources=[existing, binding],
        )
    else:
        scope.imports[local_name] = ImportBindingGroup(
            local_name=local_name,
            sources=[binding],
        )
    return None


def lookup_overloads(scope: HirScope, name: str) -> Overloads | None:
    """Look up the final overload set along the scope chain."""
    current = scope
    while current is not None:
        overloads = current.overloads.get(name)
        if overloads is not None:
            return overloads
        binding = current.imports.get(name)
        if binding is not None:
            return current.materialize_import(name)
        current = current.parent
    return None


class Overloader:
    """Isolated scope overload facade preserved for legacy callers."""

    def __init__(self) -> None:
        self.scope: HirScope = HirScope(parent=None)

    @property
    def bindings(self) -> dict[str, Overloads]:
        """Return the overload mapping of the facade's internal scope."""

        return self.scope.overloads

    def add_definition(self, func: HirFunction) -> None:
        """Register a function into the facade's isolated scope."""

        _ = self.scope.add_definition(func)

    def get(self, name: str) -> Overloads | None:
        """Query the local overload set in the facade's current scope."""

        return self.scope.overloads.get(name)

    def resolve(
        self,
        name: str,
        arg_types: list[HirType],
        kwargs: dict[str, HirType] | None = None,
        *,
        resolve_type: TypeResolver,
        check_assignable: AssignableChecker,
        skip_self: bool = False,
    ) -> HirFunction | None:
        """Resolve a function within the facade's isolated scope."""

        overloads = self.scope.lookup_overloads(name)
        if overloads is None:
            return None
        return overloads.resolve(
            arg_types,
            kwargs,
            resolve_type=resolve_type,
            check_assignable=check_assignable,
            skip_self=skip_self,
        )
