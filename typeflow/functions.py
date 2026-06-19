"""Function summaries for incremental TypeFlow analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from typeflow.domain import AbstractValue, BindingFact, TypeEnv
from typeflow.model import Expr, Stmt


@dataclass(frozen=True)
class EffectSet:
    mutates_params: frozenset[int] = frozenset()
    escapes_params: frozenset[int] = frozenset()
    consumes_params: frozenset[int] = frozenset()
    deletes_params: frozenset[int] = frozenset()
    raises_stop_iteration: bool = False

    @classmethod
    def empty(cls) -> "EffectSet":
        return cls()

    def join(self, other: "EffectSet") -> "EffectSet":
        return EffectSet(
            mutates_params=self.mutates_params | other.mutates_params,
            escapes_params=self.escapes_params | other.escapes_params,
            consumes_params=self.consumes_params | other.consumes_params,
            deletes_params=self.deletes_params | other.deletes_params,
            raises_stop_iteration=self.raises_stop_iteration or other.raises_stop_iteration,
        )


@dataclass(frozen=True)
class FunctionParam:
    name: str
    annotation: str | None = None
    default: Expr | None = None
    is_args: bool = False
    is_kwargs: bool = False


@dataclass(frozen=True)
class FunctionDef:
    name: str
    params: tuple[FunctionParam, ...]
    body: tuple[Stmt, ...]
    return_annotation: str | None = None
    module: str | None = None
    type_params: tuple[str, ...] = ()
    type_param_bounds: dict[str, str] = field(default_factory=dict)
    generic_bindings: dict[str, str] = field(default_factory=dict)
    declared_effects: EffectSet | None = None
    external: bool = False


@dataclass(frozen=True)
class ModuleDef:
    name: str
    functions: tuple[FunctionDef, ...] = ()
    imports: tuple[str, ...] = ()
    globals: tuple[Stmt, ...] = ()
    type_aliases: dict[str, str] = field(default_factory=dict)
    import_aliases: dict[str, str] = field(default_factory=dict)
    import_symbols: dict[str, str] = field(default_factory=dict)
    import_wildcards: tuple[str, ...] = ()


@dataclass(frozen=True)
class FunctionKey:
    name: str
    arg_storage_types: tuple[str, ...]
    module: str | None = None
    param_signature: tuple[str | None, ...] = ()
    arg_static_values: tuple[str, ...] = ()


class SummaryStatus(str, Enum):
    UNSEEN = "unseen"
    IN_PROGRESS = "in_progress"
    SOLVED = "solved"
    FAILED = "failed"


@dataclass
class FunctionSummary:
    key: FunctionKey
    return_value: AbstractValue = field(default_factory=AbstractValue.bottom)
    return_param_field: tuple[int, str] | None = None
    return_deref_param: int | None = None
    param_names: tuple[str, ...] = ()
    effects: EffectSet = field(default_factory=EffectSet.empty)
    global_writes: dict[str, BindingFact] = field(default_factory=dict)
    captured_writes: dict[str, BindingFact] = field(default_factory=dict)
    param_field_writes: dict[tuple[int, str], AbstractValue] = field(default_factory=dict)
    maybe_param_field_writes: dict[tuple[int, str], AbstractValue] = field(default_factory=dict)
    maybe_param_contained_field_writes: dict[tuple[int, str], AbstractValue] = field(default_factory=dict)
    return_field_writes: dict[tuple[str, str], AbstractValue] = field(default_factory=dict)
    maybe_return_field_writes: dict[tuple[str, str], AbstractValue] = field(default_factory=dict)
    param_deletes: frozenset[int] = frozenset()
    status: SummaryStatus = SummaryStatus.UNSEEN
    iterations: int = 0


@dataclass(frozen=True)
class ModuleSummary:
    name: str
    env: TypeEnv
    imports: tuple[str, ...] = ()
    globals: dict[str, BindingFact] = field(default_factory=dict)
    function_summaries: tuple[FunctionSummary, ...] = ()
