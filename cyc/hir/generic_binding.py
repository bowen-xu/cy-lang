"""Mapping from generic type arguments to lexical parameter declarations in the current instance copy."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from types import MappingProxyType
from typing import override

from cyc.hir.declaration_nodes import HirGenericParam
from cyc.hir.type_nodes import HirNode, HirType

__all__: list[str] = [
    "ResolvedGenericBindingView",
    "ResolvedGenericBindings",
    "TypeSubstitutionSession",
    "resolved_generic_bindings",
]


def _contains_parameter(
    values: Mapping[str, HirType],
    parameters: Mapping[str, HirGenericParam],
    parameter: HirGenericParam,
) -> bool:
    original = parameters.get(parameter.name)
    if original is None or parameter.name not in values:
        return False
    if original is parameter:
        return True
    return (
        original.source_identity is not None
        and original.source_identity == parameter.source_identity
    )


class ResolvedGenericBindings(dict[str, HirType]):
    """Pair substitution types one-to-one with parameters in the owner copy."""

    def __init__(
        self, values: Mapping[str, HirType], parameters: Sequence[HirGenericParam]
    ) -> None:
        super().__init__(values)
        self._parameters: dict[str, HirGenericParam] = {
            param.name: param for param in parameters
        }

    def deepcopy_memo(self) -> dict[int, object]:
        """Preserve the identity of current lexical parameter declarations when copying associated types."""
        return {id(param): param for param in self._parameters.values()}

    def contains_parameter(self, parameter: HirGenericParam) -> bool:
        """Match only resolved lexical parameters within the same instance copy."""
        return _contains_parameter(self, self._parameters, parameter)

    def new_session(self) -> TypeSubstitutionSession:
        """Create a specialization session with visited state isolated from other passes."""
        return TypeSubstitutionSession(self)

    def snapshot(self, values: Mapping[str, HirType]) -> ResolvedGenericBindingView:
        """Create a read-only snapshot with the same lexical parameters and a new argument mapping."""
        return ResolvedGenericBindingView(values, list(self._parameters.values()))


class ResolvedGenericBindingView(Mapping[str, HirType]):
    """Immutable argument mapping with its lexical parameter identities."""

    def __init__(
        self, values: Mapping[str, HirType], parameters: Sequence[HirGenericParam]
    ) -> None:
        self._values: Mapping[str, HirType] = MappingProxyType(dict(values))
        self._parameters: Mapping[str, HirGenericParam] = MappingProxyType(
            {param.name: param for param in parameters}
        )

    @override
    def __getitem__(self, key: str) -> HirType:
        return self._values[key]

    @override
    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    @override
    def __len__(self) -> int:
        return len(self._values)

    def deepcopy_memo(self) -> dict[int, object]:
        """Preserve the identity of current lexical parameter declarations when copying associated types."""
        return {id(param): param for param in self._parameters.values()}

    def contains_parameter(self, parameter: HirGenericParam) -> bool:
        """Match only resolved lexical parameters within the same instance copy."""
        return _contains_parameter(self, self._parameters, parameter)

    def snapshot(self, values: Mapping[str, HirType]) -> ResolvedGenericBindingView:
        """Create a read-only snapshot with the same lexical parameters and a new argument mapping."""
        return ResolvedGenericBindingView(values, list(self._parameters.values()))


class TypeSubstitutionSession(Mapping[str, HirType]):
    """Read-only argument snapshot, lexical bindings, and syntax graph visited state for a type substitution."""

    def __init__(self, values: Mapping[str, HirType]) -> None:
        self._values: Mapping[str, HirType] = MappingProxyType(dict(values))
        scoped = resolved_generic_bindings(values)
        self._resolved_bindings: ResolvedGenericBindingView | None = (
            scoped.snapshot(self._values) if scoped is not None else None
        )
        self._visited_syntax: dict[int, HirNode] = {}
        self._visited_storage: dict[int, HirNode] = {}
        self._rewritten_nodes: dict[int, tuple[HirNode, HirNode]] = {}

    @override
    def __getitem__(self, key: str) -> HirType:
        return self._values[key]

    @override
    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    @override
    def __len__(self) -> int:
        return len(self._values)

    @property
    def resolved_bindings(self) -> ResolvedGenericBindingView | None:
        """Return a read-only mapping that preserves lexical parameter identities."""
        return self._resolved_bindings

    def claim_syntax(self, node: HirNode) -> bool:
        """Return True only on the first visit to the current syntax node."""
        marker = id(node)
        if marker in self._visited_syntax:
            return False
        self._visited_syntax[marker] = node
        return True

    def claim_storage(self, node: HirNode) -> bool:
        """Return True only on the first visit to the current semantic declaration."""
        marker = id(node)
        if marker in self._visited_storage:
            return False
        self._visited_storage[marker] = node
        return True

    def rewritten_node(self, node: HirNode) -> HirNode | None:
        """Return the substitution result already produced for the same source node in this pass."""
        pair = self._rewritten_nodes.get(id(node))
        return pair[1] if pair is not None else None

    def remember_rewrite(self, node: HirNode, result: HirNode) -> None:
        """Store the result keyed by source node identity while keeping the source object alive for this pass."""
        self._rewritten_nodes[id(node)] = (node, result)


def resolved_generic_bindings(
    values: Mapping[str, HirType],
) -> ResolvedGenericBindings | ResolvedGenericBindingView | None:
    """Read lexical parameter declarations from a single-pass session, read-only view, or original mapping."""
    if isinstance(values, TypeSubstitutionSession):
        return values.resolved_bindings
    if isinstance(values, (ResolvedGenericBindings, ResolvedGenericBindingView)):
        return values
    return None
