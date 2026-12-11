"""Define strongly typed state shared across exception control-flow analysis responsibilities."""

from __future__ import annotations

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from typing import NotRequired, TypedDict

from cyc.hir.nodes import HirFunction, HirStatement

__all__: list[str] = [
    "BodyUnwindAnalysisOptions",
    "CleanCallableAnalysisOptions",
    "ExceptionClause",
    "ExceptionUnwindAnalysisState",
]


type ExceptionClause = tuple[str, str | None, list[HirStatement]]


class CleanCallableAnalysisOptions(TypedDict):
    """Define the set of callable proofs optionally consumed by recursive unwind helpers."""

    clean_callable_names: NotRequired[set[str] | None]
    clean_callable_list_names: NotRequired[set[str] | None]
    clean_callable_dict_names: NotRequired[set[str] | None]
    clean_callable_set_names: NotRequired[set[str] | None]
    clean_callable_tuple_names: NotRequired[set[str] | None]
    clean_callable_array_names: NotRequired[set[str] | None]
    clean_callable_list_iterator_names: NotRequired[set[str] | None]
    clean_callable_set_iterator_names: NotRequired[set[str] | None]
    clean_callable_tuple_iterator_names: NotRequired[set[str] | None]
    clean_callable_array_iterator_names: NotRequired[set[str] | None]
    clean_callable_dict_view_iterator_names: NotRequired[set[str] | None]
    legacy_callable_boundary_names: NotRequired[set[str] | None]


class BodyUnwindAnalysisOptions(CleanCallableAnalysisOptions):
    """Provide additional reraise and record-view path proof inputs for body unwind analysis."""

    bare_raise_exception_names: NotRequired[set[str] | None]
    record_view_reraise_names: NotRequired[set[str] | None]
    record_view_container_names: NotRequired[set[str] | None]


class ExceptionUnwindAnalysisState(set[int]):
    """Maintain the recursive visiting set and static callable-target scopes for an unwind query."""

    __slots__: tuple[str, ...] = ("clean_static_target_stack",)

    clean_static_target_stack: list[Mapping[str, HirFunction]]

    def __init__(self, visiting_ids: set[int] | None = None) -> None:
        """Build an independent unwind query state from an existing recursive visiting set."""

        super().__init__(set() if visiting_ids is None else visiting_ids)
        self.clean_static_target_stack = []

    @property
    def visiting_ids(self) -> set[int]:
        """Return a recursive visiting set compatible with legacy set-based analysis entrypoints."""

        return self

    @classmethod
    def for_query(
        cls,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> ExceptionUnwindAnalysisState:
        """Reuse the current query state or wrap visiting IDs at legacy analysis entrypoints."""

        if isinstance(visiting, ExceptionUnwindAnalysisState):
            return visiting
        return cls(visiting)

    @contextmanager
    def bind_clean_static_targets(
        self,
        targets: Mapping[str, HirFunction],
    ) -> Generator[None]:
        """Push argument bindings when recursively analyzing a callable target."""

        self.clean_static_target_stack.append(targets)
        try:
            yield
        finally:
            _ = self.clean_static_target_stack.pop()

    def clean_static_target(self, name: str) -> HirFunction | None:
        """Look up the static function target for the innermost callable parameter."""

        if not self.clean_static_target_stack:
            return None
        return self.clean_static_target_stack[-1].get(name)
