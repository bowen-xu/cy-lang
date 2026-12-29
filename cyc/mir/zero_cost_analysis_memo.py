"""Remember the results of the zero-cost exception analyses while their inputs stay fixed."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import wraps
from inspect import signature
from typing import TYPE_CHECKING, ParamSpec, TypeVar, cast

from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import HirFunction, HirNode
from cyc.mir.exception_flow_contract import (
    ExceptionUnwindAnalysisState,
    ZeroCostPersistentAnalysisMemo,
    ZeroCostPersistentMemoOwner,
)
from cyc.mir.lowering_session_facade import MirLoweringSessionFacade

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


def _resolved_function(
    host: FunctionLoweringHost,
    value: object,
) -> HirFunction | None:
    """Return the HIR function read by an analysis for its ``current_func`` parameter."""

    if isinstance(value, HirFunction):
        return value
    return host._current_hir_func


def _queried_function(
    host: FunctionLoweringHost,
    value: object,
    nodes: list[HirNode],
) -> object:
    """Return the identity of the function an analysis reads for its function argument.

    An analysis that is not given a function reads the one being lowered instead.
    """

    current = _resolved_function(host, value)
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


def _host_env_stamp(host: FunctionLoweringHost) -> tuple[object, ...]:
    """Capture module, class, and callable state read by zero-cost exception analyses."""

    classes = host._classes
    class_fields = host._class_fields
    class_methods = host._class_methods
    protocols = host._protocols
    lowered_class_ids = host._lowered_class_ids
    external_types = host._external_dependency_value_type_names
    external_origins = host._external_dependency_value_type_origins
    external_funcs = host._external_function_declaration_names
    nested_names = host._nested_function_names
    protocol_defaults = host._lowered_protocol_default_names
    module_globals = host._module_global_decls
    legacy_targets = host._legacy_callable_storage_target_names
    vref_methods = host.function_runtime_vref_method_names
    vref_reachable = host.function_runtime_vref_reachable_method_names
    vref_clean_params = host._vref_clean_callable_param_indices
    class_callable_storage = host.function_class_callable_storage
    return (
        host._module_name,
        host._current_function_origin_module,
        host._module_lifecycle_zero_cost_enabled,
        id(classes),
        len(classes),
        id(class_fields),
        len(class_fields),
        id(class_methods),
        len(class_methods),
        id(protocols),
        len(protocols),
        id(lowered_class_ids),
        len(lowered_class_ids),
        id(external_types),
        len(external_types),
        id(external_origins),
        len(external_origins),
        id(external_funcs),
        len(external_funcs),
        id(nested_names),
        len(nested_names),
        id(protocol_defaults),
        len(protocol_defaults),
        id(module_globals),
        len(module_globals),
        id(legacy_targets),
        len(legacy_targets),
        id(vref_methods),
        len(vref_methods),
        id(vref_reachable),
        len(vref_reachable),
        id(vref_clean_params),
        len(vref_clean_params),
        id(class_callable_storage),
        len(class_callable_storage),
        tuple(host._force_legacy_callable_value_stack),
        frozenset(host._by_ref_capture_names),
        host._capture_parameter_modes,
    )


def _persistent_key(
    key: tuple[object, ...],
    queried_func: HirFunction | None,
) -> tuple[object, ...]:
    """Augment ``key`` with mutable declaration counts of ``queried_func``."""

    if queried_func is None:
        return (key, None)
    return (
        key,
        len(queried_func.params),
        len(queried_func.captured_vars),
        len(queried_func.captured_by_ref),
        len(queried_func.body),
    )


def _is_immutable_result(result: object) -> bool:
    """Report whether an analysis result can be safely shared across queries."""

    return result is None or isinstance(
        result,
        (bool, int, str, frozenset, ExceptionEffectSummary),
    )


def _persistent_memo_for_host(
    host: FunctionLoweringHost,
) -> ZeroCostPersistentAnalysisMemo | None:
    """Return the stamp-guarded persistent memo when ``host`` is a full session lowerer."""

    owner: object = host
    if isinstance(owner, ZeroCostPersistentMemoOwner) and isinstance(
        owner, MirLoweringSessionFacade
    ):
        return owner.persistent_zero_cost_memo()
    return None


def remembered_analysis(function: Callable[_P, _R]) -> Callable[_P, _R]:
    """Let an analysis of a ``try`` statement answer from its result of the same query.

    The analyses are queries. While the outermost one runs, nothing changes that they read
    apart from the functions assumed to support zero-cost exception lowering, so an
    analysis asked twice for the same statement, function, visited nodes and callable
    proofs gives the same answer. Unconditional answers computed without co-inductive
    assumptions are also retained across queries while the lowerer's module and declaration
    tables remain unchanged.

    Args:
        function: Analysis of a lowering host whose parameter ``current_func`` names the
            function the statement belongs to.

    Returns:
        The analysis, answering from the cache of its host while inputs stay fixed.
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
            persistent_memo = _persistent_memo_for_host(host)
            persistent_lookup_key: tuple[object, ...] | None = None
            entry_stamp: tuple[object, ...] | None = None
            if persistent_memo is not None:
                entry_stamp = _host_env_stamp(host)
                persistent_memo.clear_for_stamp(entry_stamp)
                queried_func = _resolved_function(host, values[position])
                persistent_lookup_key = _persistent_key(key, queried_func)
                persistent_hit = persistent_memo.analyses.get(
                    persistent_lookup_key,
                    _NOT_FOUND,
                )
                if persistent_hit is not _NOT_FOUND:
                    cache.analyses[key] = persistent_hit
                    cache.nodes.extend(nodes)
                    return cast("_R", persistent_hit)
            assumptions = cache.assumptions
            result = function(*args, **kwargs)
            if cache.assumptions == assumptions:
                cache.analyses[key] = result
                cache.nodes.extend(nodes)
                if (
                    persistent_memo is not None
                    and persistent_lookup_key is not None
                    and entry_stamp is not None
                    and _is_immutable_result(result)
                    and _host_env_stamp(host) == entry_stamp
                ):
                    persistent_memo.analyses[persistent_lookup_key] = result
                    persistent_memo.nodes.extend(nodes)
            return result
        finally:
            cache.depth -= 1
            if cache.depth == 0:
                cache.clear()

    return wrapper
