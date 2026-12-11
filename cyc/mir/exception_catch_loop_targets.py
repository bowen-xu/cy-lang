"""Callable-storage proof updates for zero-cost catch loops."""

from __future__ import annotations

from cyc.hir.nodes import HirFor
from cyc.mir.exception_contract import TryCallableContext
from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["register_catch_loop_targets"]


def _register_catch_collection_targets(
    host: ExceptionFinallyHost,
    statement: HirFor,
    context: TryCallableContext,
) -> None:
    """Advance callable proofs from list/dict-view/tuple/array loops."""

    context.clean_callable_names.update(
        host._clean_callable_targets_from_list_loop(
            statement,
            context.clean_callable_list_names,
            context.clean_callable_tuple_names,
            context.clean_callable_dict_names,
        )
    )
    context.clean_callable_list_names.update(
        host._clean_callable_list_targets_from_list_loop(
            statement,
            context.clean_callable_list_names,
            context.clean_callable_tuple_names,
            context.clean_callable_dict_names,
        )
    )
    context.clean_callable_dict_names.update(
        host._clean_callable_dict_targets_from_list_loop(
            statement,
            context.clean_callable_list_names,
            context.clean_callable_tuple_names,
            context.clean_callable_dict_names,
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_dict_view_loop(
            statement, context.clean_callable_dict_names
        )
    )
    context.clean_callable_list_names.update(
        host._clean_callable_list_targets_from_dict_view_loop(
            statement, context.clean_callable_dict_names
        )
    )
    context.clean_callable_dict_names.update(
        host._clean_callable_dict_targets_from_dict_view_loop(
            statement, context.clean_callable_dict_names
        )
    )
    context.clean_callable_tuple_names.update(
        host._clean_callable_tuple_targets_from_dict_items_loop(
            statement, context.clean_callable_dict_names
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_tuple_loop(
            statement, context.clean_callable_tuple_names
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_array_loop(
            statement, context.clean_callable_array_names
        )
    )


def _register_catch_iterator_targets(
    host: ExceptionFinallyHost,
    statement: HirFor,
    context: TryCallableContext,
) -> None:
    """Advance callable proofs from iterator loops."""

    context.clean_callable_names.update(
        host._clean_callable_targets_from_list_iterator_loop(
            statement, context.clean_callable_list_iterator_names
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_set_iterator_loop(
            statement, context.clean_callable_set_iterator_names
        )
    )
    context.clean_callable_list_names.update(
        host._clean_callable_list_targets_from_list_iterator_loop(
            statement, context.clean_callable_list_iterator_names
        )
    )
    context.clean_callable_dict_names.update(
        host._clean_callable_dict_targets_from_list_iterator_loop(
            statement, context.clean_callable_list_iterator_names
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_tuple_iterator_loop(
            statement,
            context.clean_callable_tuple_names,
            context.clean_callable_tuple_iterator_names,
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_array_iterator_loop(
            statement,
            context.clean_callable_array_names,
            context.clean_callable_array_iterator_names,
        )
    )
    context.clean_callable_names.update(
        host._clean_callable_targets_from_dict_view_iterator_loop(
            statement,
            context.clean_callable_dict_names,
            context.clean_callable_dict_view_iterator_names,
        )
    )
    context.clean_callable_list_names.update(
        host._clean_callable_list_targets_from_dict_view_iterator_loop(
            statement,
            context.clean_callable_dict_names,
            context.clean_callable_dict_view_iterator_names,
        )
    )
    context.clean_callable_dict_names.update(
        host._clean_callable_dict_targets_from_dict_view_iterator_loop(
            statement,
            context.clean_callable_dict_names,
            context.clean_callable_dict_view_iterator_names,
        )
    )
    context.clean_callable_tuple_names.update(
        host._clean_callable_tuple_targets_from_dict_items_iterator_loop(
            statement,
            context.clean_callable_dict_names,
            context.clean_callable_dict_view_iterator_names,
        )
    )


def register_catch_loop_targets(
    host: ExceptionFinallyHost,
    statement: HirFor,
    context: TryCallableContext,
) -> None:
    """Advance callable storage proofs from container and iterator loops."""

    _register_catch_collection_targets(host, statement, context)
    _register_catch_iterator_targets(host, statement, context)
