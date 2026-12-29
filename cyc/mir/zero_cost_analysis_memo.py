"""Remember the results of the zero-cost exception analyses while one query runs."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import wraps
from inspect import signature
from typing import TYPE_CHECKING, ParamSpec, TypeVar, cast

from cyc.hir.nodes import HirFunction, HirNode
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState

if TYPE_CHECKING:
    from cyc.mir.function_host import FunctionLoweringHost

__all__: list[str] = ["remembered_analysis"]

_P = ParamSpec("_P")
_R = TypeVar("_R")

_CURRENT_FUNCTION = "current_func"
_NOT_FOUND = object()


class _Undescribed(Exception):
    """Report an argument that carries more than its description shows."""


def _description(value: object, nodes: list[HirNode]) -> object:
    """Describe an argument of an analysis by the content the analysis reads from it.

    Args:
        value: An argument of the analysis.
        nodes: Collects every HIR node of the argument; the cache keeps them as long as it
            keeps a result, so that no other node takes the identity of one of them.

    Returns:
        A hashable value that is equal for two arguments the analysis cannot tell apart.

    Raises:
        _Undescribed: The argument carries state its description would not show.
    """

    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, HirNode):
        nodes.append(value)
        return id(value)
    # A plain set or frozenset is its content. ExceptionUnwindAnalysisState also carries
    # scoped static callable-target bindings; any other subclass may carry more.
    kind = type(value)
    if kind is set or kind is frozenset:
        items = cast("Iterable[object]", value)
        return frozenset(_description(item, nodes) for item in items)
    if kind is ExceptionUnwindAnalysisState:
        state = cast("ExceptionUnwindAnalysisState", value)
        return (
            ExceptionUnwindAnalysisState,
            frozenset(_description(item, nodes) for item in state),
            tuple(
                tuple(
                    (name, _description(frame[name], nodes)) for name in sorted(frame)
                )
                for frame in state.clean_static_target_stack
            ),
        )
    if isinstance(value, (list, tuple)):
        items = cast("Iterable[object]", value)
        return tuple(_description(item, nodes) for item in items)
    raise _Undescribed


def _queried_function(
    host: FunctionLoweringHost, value: object, nodes: list[HirNode]
) -> object:
    """Return the identity of the function an analysis reads for its function argument.

    An analysis that is not given a function reads the one being lowered instead.
    """

    if isinstance(value, HirFunction):
        nodes.append(value)
        return id(value)
    current = host._current_hir_func
    if current is None:
        return None
    nodes.append(current)
    return id(current)


def _key(
    host: FunctionLoweringHost,
    name: str,
    position: int,
    values: list[object],
    nodes: list[HirNode],
) -> tuple[object, ...]:
    """Return the identity of an analysis call, by what the analysis reads.

    Args:
        host: Lowering host that runs the analysis.
        name: Name of the analysis.
        position: Position of the function parameter in ``values``.
        values: The arguments of the call with the defaults filled in.
        nodes: Collects every HIR node of the arguments.

    Returns:
        A hashable value that is equal for two calls the analysis cannot tell apart.
    """

    described: list[object] = [name]
    for index, value in enumerate(values[1:], start=1):
        if index != position:
            described.append(_description(value, nodes))
    described.append(_queried_function(host, values[position], nodes))
    return tuple(described)


def remembered_analysis(function: Callable[_P, _R]) -> Callable[_P, _R]:
    """Let an analysis of a ``try`` statement answer from its result of the same query.

    The analyses are queries. While the outermost one runs, nothing changes that they read
    apart from the functions assumed to support zero-cost exception lowering, so an
    analysis asked twice for the same statement, function, visited nodes and callable
    proofs gives the same answer. It is asked often: a function is analyzed for every call
    site that may reach it, and every ``try`` statement is analyzed by each analysis of the
    statements that enclose it.

    A result is not kept when such an assumption was made while it was computed, because
    it then depends on the functions that were being checked. Nothing is asked of the
    cache when an argument carries state that the key does not show.

    The key names HIR nodes by identity, and a node does not live as long as the query: a
    ``try`` statement with both ``except`` and ``finally`` clauses is analyzed through a
    copy made for the analysis. The cache therefore keeps every node of a key alive until
    the query ends, so that a later node cannot answer for an earlier one.

    Args:
        function: Analysis of a lowering host whose parameter ``current_func`` names the
            function the statement belongs to.

    Returns:
        The analysis, answering from the cache of its host while a query runs.
    """

    parameters = tuple(signature(function).parameters.values())
    name = function.__qualname__
    position = tuple(parameter.name for parameter in parameters).index(
        _CURRENT_FUNCTION
    )
    defaults = tuple(cast("object", parameter.default) for parameter in parameters)
    positions = {parameter.name: index for index, parameter in enumerate(parameters)}

    @wraps(function)
    def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        host = cast("FunctionLoweringHost", args[0])
        cache = host._zero_cost_analysis_cache
        # An argument left out is the default of the analysis, so both describe the same call.
        values = [*args, *defaults[len(args) :]]
        for keyword, value in kwargs.items():
            if keyword in positions:
                values[positions[keyword]] = value
        nodes: list[HirNode] = []
        try:
            key = _key(host, name, position, values, nodes)
        except _Undescribed:
            return function(*args, **kwargs)
        cache.depth += 1
        try:
            cached = cache.analyses.get(key, _NOT_FOUND)
            if cached is not _NOT_FOUND:
                return cast("_R", cached)
            assumptions = cache.assumptions
            result = function(*args, **kwargs)
            if cache.assumptions == assumptions:
                cache.analyses[key] = result
                cache.nodes.extend(nodes)
            return result
        finally:
            cache.depth -= 1
            if cache.depth == 0:
                cache.clear()

    return wrapper
