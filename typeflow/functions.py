"""Function summaries for incremental TypeFlow analysis."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum

from typeflow.domain import AbstractValue, BindingFact, TypeEnv
from typeflow.model import Expr, Stmt

__all__: list[str] = [
    "EffectSet",
    "FunctionDef",
    "FunctionKey",
    "FunctionParam",
    "FunctionSummary",
    "ModuleDef",
    "ModuleSummary",
    "SummaryStatus",
    "module_import_dependencies",
]


@dataclass(frozen=True)
class EffectSet:
    """Represent side effects inferred for a function call summary."""

    mutates_params: frozenset[int] = frozenset()
    escapes_params: frozenset[int] = frozenset()
    consumes_params: frozenset[int] = frozenset()
    deletes_params: frozenset[int] = frozenset()
    raises_stop_iteration: bool = False

    @classmethod
    def empty(cls) -> EffectSet:
        """Return an effect set with no recorded side effects."""

        return cls()

    def join(self, other: EffectSet) -> EffectSet:
        """Combine this effect set with another effect set."""

        return EffectSet(
            mutates_params=self.mutates_params | other.mutates_params,
            escapes_params=self.escapes_params | other.escapes_params,
            consumes_params=self.consumes_params | other.consumes_params,
            deletes_params=self.deletes_params | other.deletes_params,
            raises_stop_iteration=self.raises_stop_iteration
            or other.raises_stop_iteration,
        )


@dataclass(frozen=True)
class FunctionParam:
    """Describe one function parameter and its default or variadic role."""

    name: str
    annotation: str | None = None
    default: Expr | None = None
    is_args: bool = False
    is_kwargs: bool = False


@dataclass(frozen=True)
class FunctionDef:
    """Store the TypeFlow-relevant definition and declared effects of a function."""

    name: str
    params: tuple[FunctionParam, ...]
    body: tuple[Stmt, ...]
    return_annotation: str | None = None
    module: str | None = None
    type_params: tuple[str, ...] = ()
    type_param_bounds: dict[str, str] = field(default_factory=dict)
    type_param_defaults: dict[str, str] = field(default_factory=dict)
    generic_bindings: dict[str, str] = field(default_factory=dict)
    declared_effects: EffectSet | None = None
    external: bool = False
    declared_return_param: int | None = None
    declared_return_param_contained: int | None = None
    declared_return_param_field: tuple[int, str] | None = None
    declared_return_param_field_path: tuple[int, tuple[str, ...]] | None = None
    declared_return_param_field_index: tuple[int, tuple[str, ...], object] | None = None
    declared_return_param_field_index_param: tuple[int, tuple[str, ...], int] | None = (
        None
    )
    declared_return_param_field_index_param_field: (
        tuple[int, tuple[str, ...], int, tuple[str, ...]] | None
    ) = None
    declared_return_param_field_index_field: (
        tuple[int, tuple[str, ...], object, tuple[str, ...]] | None
    ) = None
    declared_return_param_contained_field: tuple[int, str] | None = None
    declared_return_param_index: tuple[int, object] | None = None
    declared_return_param_index_param: tuple[int, int] | None = None
    declared_return_param_index_param_field: tuple[int, int, tuple[str, ...]] | None = (
        None
    )
    declared_return_param_index_field: tuple[int, object, tuple[str, ...]] | None = None
    declared_return_deref_param: int | None = None
    declared_param_field_writes: dict[tuple[int, str], str] = field(
        default_factory=dict
    )
    declared_maybe_param_field_writes: dict[tuple[int, str], str] = field(
        default_factory=dict
    )
    declared_param_index_writes: dict[tuple[int, object], str] = field(
        default_factory=dict
    )
    declared_maybe_param_index_writes: dict[tuple[int, object], str] = field(
        default_factory=dict
    )
    declared_param_field_index_writes: dict[
        tuple[int, tuple[str, ...], object], str
    ] = field(default_factory=dict)
    declared_maybe_param_field_index_writes: dict[
        tuple[int, tuple[str, ...], object], str
    ] = field(default_factory=dict)
    declared_param_index_field_writes: dict[
        tuple[int, object, tuple[str, ...]], str
    ] = field(default_factory=dict)
    declared_maybe_param_index_field_writes: dict[
        tuple[int, object, tuple[str, ...]], str
    ] = field(default_factory=dict)
    declared_param_field_index_field_writes: dict[
        tuple[int, tuple[str, ...], object, tuple[str, ...]], str
    ] = field(default_factory=dict)
    declared_maybe_param_field_index_field_writes: dict[
        tuple[int, tuple[str, ...], object, tuple[str, ...]], str
    ] = field(default_factory=dict)
    declared_param_contained_field_writes: dict[tuple[int, str], str] = field(
        default_factory=dict
    )
    declared_maybe_param_contained_field_writes: dict[tuple[int, str], str] = field(
        default_factory=dict
    )
    declared_param_field_deletes: frozenset[tuple[int, tuple[str, ...]]] = frozenset()
    declared_param_index_deletes: frozenset[tuple[int, object]] = frozenset()
    declared_param_field_index_deletes: frozenset[
        tuple[int, tuple[str, ...], object]
    ] = frozenset()
    declared_param_index_field_deletes: frozenset[
        tuple[int, object, tuple[str, ...]]
    ] = frozenset()
    declared_param_field_index_field_deletes: frozenset[
        tuple[int, tuple[str, ...], object, tuple[str, ...]]
    ] = frozenset()
    declared_maybe_param_deletes: frozenset[int] = frozenset()
    declared_maybe_param_field_deletes: frozenset[tuple[int, tuple[str, ...]]] = (
        frozenset()
    )
    declared_maybe_param_index_deletes: frozenset[tuple[int, object]] = frozenset()
    declared_maybe_param_field_index_deletes: frozenset[
        tuple[int, tuple[str, ...], object]
    ] = frozenset()
    declared_maybe_param_index_field_deletes: frozenset[
        tuple[int, object, tuple[str, ...]]
    ] = frozenset()
    declared_maybe_param_field_index_field_deletes: frozenset[
        tuple[int, tuple[str, ...], object, tuple[str, ...]]
    ] = frozenset()
    declared_return_field_writes: dict[str, object] = field(default_factory=dict)
    declared_maybe_return_field_writes: dict[str, object] = field(default_factory=dict)
    declared_global_writes: dict[str, str] = field(default_factory=dict)
    declared_maybe_global_writes: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ModuleDef:
    """Store functions, globals, aliases, and import metadata for one module."""

    name: str
    functions: tuple[FunctionDef, ...] = ()
    imports: tuple[str, ...] = ()
    globals: tuple[Stmt, ...] = ()
    type_aliases: dict[str, str] = field(default_factory=dict)
    import_aliases: dict[str, str] = field(default_factory=dict)
    import_symbols: dict[str, str] = field(default_factory=dict)
    import_wildcards: tuple[str, ...] = ()


def module_import_dependencies(
    module: ModuleDef,
    known_modules: Iterable[str] | None = None,
    *,
    include_symbol_prefix_candidates: bool = False,
) -> tuple[str, ...]:
    """Return every module referenced by a module's import metadata."""

    known = frozenset(known_modules or ())
    dependencies: list[str] = []
    dependencies.extend(module.imports)
    dependencies.extend(module.import_aliases.values())
    dependencies.extend(module.import_wildcards)
    for target in module.import_symbols.values():
        dependencies.extend(
            _import_symbol_modules(
                target,
                known,
                include_prefix_candidates=include_symbol_prefix_candidates,
            )
        )
    return tuple(dict.fromkeys(dependencies))


def _import_symbol_modules(
    target: str,
    known_modules: frozenset[str],
    *,
    include_prefix_candidates: bool,
) -> tuple[str, ...]:
    if "." not in target:
        return ()
    parts = target.split(".")
    if known_modules:
        for index in range(len(parts) - 1, 0, -1):
            candidate = ".".join(parts[:index])
            if candidate in known_modules:
                return (candidate,)
    if include_prefix_candidates:
        return tuple(".".join(parts[:index]) for index in range(1, len(parts)))
    return (target.rsplit(".", 1)[0],)


@dataclass(frozen=True)
class FunctionKey:
    """Identify a specialized function summary by module and argument storage."""

    name: str
    arg_storage_types: tuple[str, ...]
    module: str | None = None
    param_signature: tuple[str | None, ...] = ()
    arg_static_values: tuple[str, ...] = ()


class SummaryStatus(str, Enum):
    """Describe the lifecycle state of a function summary computation."""

    UNSEEN = "unseen"
    IN_PROGRESS = "in_progress"
    SOLVED = "solved"
    FAILED = "failed"


@dataclass
class FunctionSummary:
    """Store inferred return, effect, write, and deletion facts for a function."""

    key: FunctionKey
    return_value: AbstractValue = field(default_factory=AbstractValue.bottom)
    return_param: int | None = None
    return_param_contained: int | None = None
    return_param_field: tuple[int, str] | None = None
    return_param_field_path: tuple[int, tuple[str, ...]] | None = None
    return_param_field_index: tuple[int, tuple[str, ...], object] | None = None
    return_param_field_index_param: tuple[int, tuple[str, ...], int] | None = None
    return_param_field_index_param_field: (
        tuple[int, tuple[str, ...], int, tuple[str, ...]] | None
    ) = None
    return_param_field_index_field: (
        tuple[int, tuple[str, ...], object, tuple[str, ...]] | None
    ) = None
    return_param_contained_field: tuple[int, str] | None = None
    return_param_index: tuple[int, object] | None = None
    return_param_index_param: tuple[int, int] | None = None
    return_param_index_param_field: tuple[int, int, tuple[str, ...]] | None = None
    return_param_index_field: tuple[int, object, tuple[str, ...]] | None = None
    return_deref_param: int | None = None
    param_names: tuple[str, ...] = ()
    effects: EffectSet = field(default_factory=EffectSet.empty)
    global_writes: dict[str, BindingFact] = field(default_factory=dict)
    maybe_global_writes: dict[str, BindingFact] = field(default_factory=dict)
    captured_writes: dict[str, BindingFact] = field(default_factory=dict)
    param_field_writes: dict[tuple[int, str], AbstractValue] = field(
        default_factory=dict
    )
    maybe_param_field_writes: dict[tuple[int, str], AbstractValue] = field(
        default_factory=dict
    )
    param_index_writes: dict[tuple[int, object], AbstractValue] = field(
        default_factory=dict
    )
    maybe_param_index_writes: dict[tuple[int, object], AbstractValue] = field(
        default_factory=dict
    )
    param_field_index_writes: dict[
        tuple[int, tuple[str, ...], object], AbstractValue
    ] = field(default_factory=dict)
    maybe_param_field_index_writes: dict[
        tuple[int, tuple[str, ...], object], AbstractValue
    ] = field(default_factory=dict)
    param_index_field_writes: dict[
        tuple[int, object, tuple[str, ...]], AbstractValue
    ] = field(default_factory=dict)
    maybe_param_index_field_writes: dict[
        tuple[int, object, tuple[str, ...]], AbstractValue
    ] = field(default_factory=dict)
    param_field_index_field_writes: dict[
        tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue
    ] = field(default_factory=dict)
    maybe_param_field_index_field_writes: dict[
        tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue
    ] = field(default_factory=dict)
    param_contained_field_writes: dict[tuple[int, str], AbstractValue] = field(
        default_factory=dict
    )
    maybe_param_contained_field_writes: dict[tuple[int, str], AbstractValue] = field(
        default_factory=dict
    )
    return_field_writes: dict[tuple[str, str], AbstractValue] = field(
        default_factory=dict
    )
    maybe_return_field_writes: dict[tuple[str, str], AbstractValue] = field(
        default_factory=dict
    )
    param_deletes: frozenset[int] = frozenset()
    maybe_param_deletes: frozenset[int] = frozenset()
    param_field_deletes: frozenset[tuple[int, tuple[str, ...]]] = frozenset()
    param_index_deletes: frozenset[tuple[int, object]] = frozenset()
    param_field_index_deletes: frozenset[tuple[int, tuple[str, ...], object]] = (
        frozenset()
    )
    param_index_field_deletes: frozenset[tuple[int, object, tuple[str, ...]]] = (
        frozenset()
    )
    param_field_index_field_deletes: frozenset[
        tuple[int, tuple[str, ...], object, tuple[str, ...]]
    ] = frozenset()
    maybe_param_field_deletes: frozenset[tuple[int, tuple[str, ...]]] = frozenset()
    maybe_param_index_deletes: frozenset[tuple[int, object]] = frozenset()
    maybe_param_field_index_deletes: frozenset[tuple[int, tuple[str, ...], object]] = (
        frozenset()
    )
    maybe_param_index_field_deletes: frozenset[tuple[int, object, tuple[str, ...]]] = (
        frozenset()
    )
    maybe_param_field_index_field_deletes: frozenset[
        tuple[int, tuple[str, ...], object, tuple[str, ...]]
    ] = frozenset()
    status: SummaryStatus = SummaryStatus.UNSEEN
    iterations: int = 0


@dataclass(frozen=True)
class ModuleSummary:
    """Store the TypeFlow summary produced for one module."""

    name: str
    env: TypeEnv
    imports: tuple[str, ...] = ()
    globals: dict[str, BindingFact] = field(default_factory=dict)
    function_summaries: tuple[FunctionSummary, ...] = ()
