"""Static HIR overload management.

The overload model is intentionally independent from the rest of semantic
analysis:

- ``HirScope`` owns final overload sets.
- A set is local to one owner scope and one source-level name.
- Plain ``def`` overwrites the current set and becomes the first candidate of a
  fresh overload set.
- ``@overload`` appends to the current final overload set. If there is no local
  set, it first materializes an imported set so the import can be explicitly
  extended.
- Resolution scans the final candidate set in definition order. The last
  matching candidate wins.
- Imported sets can be materialized as local clones, so importer modules may
  extend them without mutating the source module or other importers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import copy
from typing import Callable, Iterable, Literal, TYPE_CHECKING

from .decorators import decorators_mark_overload, function_decorator_binding_mode
from .nodes import HirFunction, HirIListType, HirListLiteral, HirPrimitiveType, HirType, HirUnionType, HirUnresolvedType, HirVariantType, PrimitiveKind

if TYPE_CHECKING:  # pragma: no cover - imported only for typing
    from .nodes import HirModule, HirScope


TypeResolver = Callable[[HirType], HirType]
AssignableChecker = Callable[[HirType, HirType], None]
BindingMode = Literal["replace", "append"]


def _matches_function(
    func: HirFunction,
    arg_types: list[HirType],
    kwargs: dict[str, HirType],
    *,
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
    skip_self: bool = False,
    arg_exprs: list | None = None,
    kwarg_exprs: dict | None = None,
) -> bool:
    """Return whether one function can accept the given call shape/types."""
    params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
    generic_params = {param.name: param for param in func.generic_params}
    generic_bindings: dict[str, HirType] = {}

    args_index = next((i for i, p in enumerate(params) if p.is_args), None)
    if args_index is None:
        positional_params = [p for p in params if not p.is_args and not p.is_kwargs]
        keyword_params = positional_params
    else:
        positional_params = [p for p in params[:args_index] if not p.is_kwargs]
        keyword_params = [p for p in params if not p.is_args and not p.is_kwargs]
    has_args = any(p.is_args for p in params)
    has_kwargs = any(p.is_kwargs for p in params)

    if len(arg_types) > len(positional_params) and not has_args:
        return False

    assigned: dict[str, tuple[HirType, object | None]] = {}
    arg_exprs = arg_exprs or []
    kwarg_exprs = kwarg_exprs or {}
    for index, (param, arg_type) in enumerate(zip(positional_params, arg_types)):
        arg_expr = arg_exprs[index] if index < len(arg_exprs) else None
        assigned[param.name] = (arg_type, arg_expr)

    for name, kw_type in kwargs.items():
        if name in assigned:
            return False
        param = next((p for p in keyword_params if p.name == name), None)
        if param is None:
            if has_kwargs:
                continue
            return False
        assigned[name] = (kw_type, kwarg_exprs.get(name))

    for param in keyword_params:
        assigned_arg = assigned.get(param.name)
        if assigned_arg is None:
            if param.default is not None:
                continue
            return False
        arg_type, arg_expr = assigned_arg
        annotation = getattr(param, "_surface_type_annotation", None) or param.type_annotation
        if annotation is None:
            continue
        if not _matches_type_annotation(
            annotation,
            arg_type,
            arg_expr=arg_expr,
            generic_params=generic_params,
            generic_bindings=generic_bindings,
            resolve_type=resolve_type,
            check_assignable=check_assignable,
        ):
            return False

    return True


def _match_specificity(
    func: HirFunction,
    arg_exprs: list | None,
    kwarg_exprs: dict | None,
    *,
    resolve_type: TypeResolver,
    skip_self: bool = False,
) -> int:
    """Rank matches that are semantically more specific than ordinary assignability."""
    params = func.params[1:] if skip_self and func.params and func.params[0].name == "self" else func.params
    positional_params = [p for p in params if not p.is_args and not p.is_kwargs]
    score = 0
    for param, arg_expr in zip(positional_params, arg_exprs or []):
        annotation = getattr(param, "_surface_type_annotation", None) or param.type_annotation
        score += _type_annotation_specificity(annotation, getattr(arg_expr, "resolved_type", None), resolve_type=resolve_type)
        if isinstance(resolve_type(annotation), HirIListType) and isinstance(arg_expr, HirListLiteral):
            score += 1
    kwarg_exprs = kwarg_exprs or {}
    for param in positional_params[len(arg_exprs or []):]:
        arg_expr = kwarg_exprs.get(param.name)
        annotation = getattr(param, "_surface_type_annotation", None) or param.type_annotation
        score += _type_annotation_specificity(annotation, getattr(arg_expr, "resolved_type", None), resolve_type=resolve_type)
        if isinstance(resolve_type(annotation), HirIListType) and isinstance(arg_expr, HirListLiteral):
            score += 1
    return score


def _type_annotation_specificity(
    annotation: HirType | None,
    arg_type: HirType | None,
    *,
    resolve_type: TypeResolver,
) -> int:
    if annotation is None or arg_type is None:
        return 0
    try:
        resolved_annotation = resolve_type(annotation)
        resolved_arg = resolve_type(arg_type)
        if (
            isinstance(resolved_annotation, HirPrimitiveType)
            and isinstance(resolved_arg, HirPrimitiveType)
            and resolved_annotation.kind == resolved_arg.kind
        ):
            return 10
    except Exception:
        return 0
    return 0


def _matches_type_annotation(
    annotation: HirType,
    arg_type: HirType,
    *,
    arg_expr=None,
    generic_params: dict,
    generic_bindings: dict[str, HirType],
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
) -> bool:
    if isinstance(annotation, HirUnresolvedType) and annotation.name in generic_params:
        return _bind_generic_type(
            annotation.name,
            arg_type,
            generic_params=generic_params,
            generic_bindings=generic_bindings,
            resolve_type=resolve_type,
            check_assignable=check_assignable,
        )
    try:
        annotation = resolve_type(annotation)
        if isinstance(annotation, HirIListType) and not isinstance(arg_expr, HirListLiteral):
            return False
        if isinstance(annotation, HirUnionType):
            members = annotation.members
            return any(
                _matches_type_annotation(
                    member,
                    arg_type,
                    arg_expr=arg_expr,
                    generic_params=generic_params,
                    generic_bindings=generic_bindings,
                    resolve_type=resolve_type,
                    check_assignable=check_assignable,
                )
                for member in members
            )
        if isinstance(annotation, HirVariantType):
            try:
                check_assignable(annotation, arg_type)
                return True
            except Exception:
                pass
            if isinstance(arg_type, HirPrimitiveType) and arg_type.kind == PrimitiveKind.NONETYPE:
                return any(
                    isinstance(resolve_type(member), HirPrimitiveType)
                    and resolve_type(member).kind == PrimitiveKind.NONETYPE
                    for member in annotation.members
                )
            return any(
                _matches_type_annotation(
                    member,
                    arg_type,
                    arg_expr=arg_expr,
                    generic_params=generic_params,
                    generic_bindings=generic_bindings,
                    resolve_type=resolve_type,
                    check_assignable=check_assignable,
                )
                for member in annotation.members
            )
        check_assignable(annotation, arg_type)
    except Exception:
        return False
    return True


def _bind_generic_type(
    name: str,
    arg_type: HirType,
    *,
    generic_params: dict,
    generic_bindings: dict[str, HirType],
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
) -> bool:
    resolved_arg = resolve_type(arg_type)
    previous = generic_bindings.get(name)
    if previous is not None and repr(resolve_type(previous)) != repr(resolved_arg):
        return False

    generic = generic_params[name]
    constraint = getattr(generic, "constraint", None)
    if constraint is not None and not _matches_generic_constraint(
        constraint,
        resolved_arg,
        resolve_type=resolve_type,
        check_assignable=check_assignable,
    ):
        return False

    generic_bindings[name] = resolved_arg
    return True


def _matches_generic_constraint(
    constraint: HirType,
    arg_type: HirType,
    *,
    resolve_type: TypeResolver,
    check_assignable: AssignableChecker,
) -> bool:
    constraint = resolve_type(constraint)
    if isinstance(constraint, HirUnionType):
        return any(
            _matches_generic_constraint(
                member,
                arg_type,
                resolve_type=resolve_type,
                check_assignable=check_assignable,
            )
            for member in constraint.members
        )
    try:
        check_assignable(constraint, arg_type)
    except Exception:
        return False
    return True


@dataclass
class ImportedSymbol:
    """Where a materialized local overload set came from."""

    source_module: "HirModule | None"
    source_name: str


def _import_sources(imported_from: "ImportedSymbol | Iterable[ImportedSymbol] | None") -> list[ImportedSymbol]:
    if imported_from is None:
        return []
    if isinstance(imported_from, ImportedSymbol):
        return [imported_from]
    return list(imported_from)


@dataclass
class ImportBinding:
    """Lazy import binding stored on a scope."""

    local_name: str
    source_overloads: "Overloads"
    source_module: "HirModule | None" = None
    source_name: str | None = None

    def imported_symbol(self) -> ImportedSymbol:
        return ImportedSymbol(
            source_module=self.source_module,
            source_name=self.source_name or self.source_overloads.name,
        )

    def clone_for(self, owner_scope: "HirScope", local_name: str | None = None) -> "Overloads":
        return self.source_overloads.clone_exported(
            owner_scope,
            local_name or self.local_name,
            imported_from=[self.imported_symbol()],
        )

    def materialize(self, owner_scope: "HirScope") -> "Overloads":
        return self.clone_for(owner_scope)


@dataclass
class ImportBindingGroup:
    """Lazy import binding that merges multiple source overload sets."""

    local_name: str
    sources: list[ImportBinding] = field(default_factory=list)

    def append(self, source: ImportBinding) -> None:
        self.sources.append(source)

    def materialize(self, owner_scope: "HirScope") -> "Overloads":
        cloned = Overloads(self.local_name, owner_scope=owner_scope)
        cloned.kind = "overload"
        for source in self.sources:
            cloned.extend(source.clone_for(owner_scope, self.local_name))
        return cloned


@dataclass
class ScopeBinding:
    """One source-order binding operation against a scope-local name.

    Both local function declarations and function imports use this shape:
    ``mode == "replace"`` restarts the visible binding, while
    ``mode == "append"`` extends the current overload set.
    """

    target_name: str
    mode: BindingMode
    source: HirFunction | ImportBinding


class Overloads:
    """Scope-local final overload set for one source-level name."""

    def __init__(
        self,
        name: str,
        *,
        owner_scope: "HirScope | None" = None,
        imported_from: ImportedSymbol | Iterable[ImportedSymbol] | None = None,
    ):
        self.name = name
        self.owner_scope = owner_scope
        self.imported_from = _import_sources(imported_from)
        self.funcs: list[HirFunction] = []
        self.kind: str | None = None

    def add_definition(self, func: HirFunction) -> None:
        if decorators_mark_overload(getattr(func, "decorator_calls", [])):
            self.add_overload(func)
        else:
            self.overwrite(func)

    def add_overload(self, func: HirFunction) -> None:
        self.funcs.append(func)
        if self.kind is None:
            self.kind = "overload"

    def overwrite(self, func: HirFunction) -> None:
        self.funcs = [func]
        self.kind = "overwrite"

    def extend(self, other: "Overloads") -> None:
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
        arg_exprs: list | None = None,
        kwarg_exprs: dict | None = None,
    ) -> HirFunction | None:
        best_func = None
        best_specificity = None
        for func in reversed(self.funcs):
            if _matches_function(
                func,
                arg_types,
                kwargs or {},
                resolve_type=resolve_type,
                check_assignable=check_assignable,
                skip_self=skip_self,
                arg_exprs=arg_exprs,
                kwarg_exprs=kwarg_exprs,
            ):
                specificity = _match_specificity(
                    func,
                    arg_exprs,
                    kwarg_exprs,
                    resolve_type=resolve_type,
                    skip_self=skip_self,
                )
                if best_specificity is None or specificity > best_specificity:
                    best_func = func
                    best_specificity = specificity
                    continue
                if specificity == best_specificity:
                    return best_func
        return best_func

    def clone_exported(
        self,
        owner_scope: "HirScope | None",
        local_name: str | None = None,
        *,
        imported_from: ImportedSymbol | Iterable[ImportedSymbol] | None = None,
    ) -> "Overloads":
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
            func_clone._imported_dependency = True
            cloned.funcs.append(func_clone)
        cloned.kind = self.kind
        return cloned


def add_definition_to_scope(scope: "HirScope", func: HirFunction) -> Overloads:
    """Register a function definition into ``scope`` and return its overload set."""
    source_name = func.source_name or func.name
    func.source_name = source_name
    mode = function_decorator_binding_mode(getattr(func, "decorator_calls", []))
    return apply_binding_to_scope(scope, ScopeBinding(source_name, mode, func))


def apply_binding_to_scope(scope: "HirScope", binding: ScopeBinding) -> Overloads | None:
    """Apply one source-order binding declaration to a scope.

    This is the common path for:
    - ``def name``: replace with one local candidate.
    - ``@overload def name``: append one local candidate.
    - ``from mod import name``: replace with an imported candidate set.
    - ``@overload from mod import name``: append an imported candidate set.
    """
    if binding.mode not in {"replace", "append"}:
        raise ValueError(f"unknown binding mode {binding.mode!r}")
    if isinstance(binding.source, HirFunction):
        return _apply_function_binding(scope, binding)
    if isinstance(binding.source, ImportBinding):
        return _apply_import_binding(scope, binding)
    raise TypeError(f"unsupported binding source {type(binding.source)!r}")


def _apply_function_binding(scope: "HirScope", binding: ScopeBinding) -> Overloads:
    func = binding.source
    func.source_name = func.source_name or binding.target_name
    if binding.mode == "append":
        overloads = scope.get_or_materialize_for_definition(binding.target_name)
        overloads.add_overload(func)
        return overloads

    scope.imports.pop(binding.target_name, None)
    overloads = scope.get_or_create_local_overloads(binding.target_name)
    overloads.overwrite(func)
    return overloads


def _apply_import_binding(scope: "HirScope", binding: ScopeBinding) -> Overloads | None:
    imported = binding.source
    if binding.mode == "append":
        return _append_import_binding(scope, binding.target_name, imported)

    scope.overloads.pop(binding.target_name, None)
    scope.imports[binding.target_name] = imported
    return None


def _append_import_binding(scope: "HirScope", local_name: str, binding: ImportBinding) -> Overloads | None:
    overloads = scope.overloads.get(local_name)
    if overloads is not None:
        overloads.extend(binding.clone_for(scope, local_name))
        return overloads

    existing = scope.imports.get(local_name)
    if isinstance(existing, ImportBindingGroup):
        existing.append(binding)
    elif isinstance(existing, ImportBinding):
        scope.imports[local_name] = ImportBindingGroup(local_name=local_name, sources=[existing, binding])
    else:
        scope.imports[local_name] = ImportBindingGroup(local_name=local_name, sources=[binding])
    return None


def lookup_overloads(scope: "HirScope", name: str) -> Overloads | None:
    """Look up a final overload set through the scope chain."""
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
    """Compatibility facade for older module/class callers.

    New code should prefer ``HirScope`` methods. This wrapper owns an isolated
    scope so older tests or call sites can still use ``Overloader.resolve``.
    """

    def __init__(self):
        from .nodes import HirScope

        self.scope = HirScope(parent=None)

    @property
    def bindings(self) -> dict[str, Overloads]:
        return self.scope.overloads

    def add_definition(self, func: HirFunction) -> None:
        self.scope.add_definition(func)

    def get(self, name: str) -> Overloads | None:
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
