"""Maintain name proofs for clean callable storage along a linear HIR path."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirNameRef,
    HirStatement,
    HirTupleType,
    HirVarDecl,
)
from cyc.hir.type_identity import std_container_type_args
from cyc.mir.function_host import FunctionLoweringHost

__all__: list[str] = ["CallableTrackingMixin"]


@dataclass(frozen=True, slots=True)
class _CleanCallableContext:
    """Name sets proven to use clean callable storage along a linear HIR path.

    The dataclass only freezes the mapping between sets;
    lowering still updates set contents in statement order.
    """

    callable_names: set[str]
    list_names: set[str] | None
    dict_names: set[str] | None
    set_names: set[str] | None
    tuple_names: set[str] | None
    array_names: set[str] | None
    list_iterator_names: set[str] | None
    set_iterator_names: set[str] | None
    tuple_iterator_names: set[str] | None
    array_iterator_names: set[str] | None
    dict_view_iterator_names: set[str] | None


if TYPE_CHECKING:

    class _CallableTrackingHost(FunctionLoweringHost, Protocol):
        """Declare host and internal collaboration capabilities for the callable tracking fragment."""

        def _update_clean_callable_decl_context(
            self,
            stmt: HirVarDecl,
            context: _CleanCallableContext,
        ) -> None: ...

        def _update_clean_callable_assignment_context(
            self,
            stmt: HirAssign,
            context: _CleanCallableContext,
        ) -> None: ...


class CallableTrackingMixin:
    """Shared state-transition skeleton for clean callable storage across variable declarations and assignments."""

    def _update_clean_callable_context_from_stmt(
        self: _CallableTrackingHost,
        stmt: HirStatement,
        clean_callable_names: set[str],
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> None:
        """Update the current path's clean callable storage proof context in statement order."""

        context = _CleanCallableContext(
            callable_names=clean_callable_names,
            list_names=clean_callable_list_names,
            dict_names=clean_callable_dict_names,
            set_names=clean_callable_set_names,
            tuple_names=clean_callable_tuple_names,
            array_names=clean_callable_array_names,
            list_iterator_names=clean_callable_list_iterator_names,
            set_iterator_names=clean_callable_set_iterator_names,
            tuple_iterator_names=clean_callable_tuple_iterator_names,
            array_iterator_names=clean_callable_array_iterator_names,
            dict_view_iterator_names=clean_callable_dict_view_iterator_names,
        )

        # Step 1: declarations establish new bindings; assignments update the resolved target storage category.
        if isinstance(stmt, HirVarDecl):
            # Cross-responsibility host contract.
            self._update_clean_callable_decl_context(  # pyright: ignore[reportPrivateUsage]
                stmt, context
            )
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            # Cross-responsibility host contract.
            self._update_clean_callable_assignment_context(  # pyright: ignore[reportPrivateUsage]
                stmt, context
            )

        # Step 2: update top-level callable names once the container context is stabilized.
        self._update_clean_callable_names_from_stmt(
            stmt,
            context.callable_names,
            clean_callable_list_names=context.list_names,
            clean_callable_dict_names=context.dict_names,
            clean_callable_tuple_names=context.tuple_names,
            clean_callable_array_names=context.array_names,
            clean_callable_list_iterator_names=context.list_iterator_names,
            clean_callable_set_iterator_names=context.set_iterator_names,
            clean_callable_tuple_iterator_names=context.tuple_iterator_names,
            clean_callable_array_iterator_names=context.array_iterator_names,
            clean_callable_dict_view_iterator_names=context.dict_view_iterator_names,
        )

    def _update_clean_callable_decl_context(
        self: _CallableTrackingHost,
        stmt: HirVarDecl,
        context: _CleanCallableContext,
    ) -> None:
        """Update the storage proof sets produced by a variable declaration based on its initializer."""

        if context.list_names is not None:
            if self._list_decl_uses_clean_callable_storage(
                stmt,
                context.callable_names,
                clean_list_names=context.list_names,
                clean_tuple_names=context.tuple_names,
                clean_dict_names=context.dict_names,
            ):
                context.list_names.add(stmt.name)
            else:
                context.list_names.discard(stmt.name)
        if context.dict_names is not None:
            if self._dict_decl_uses_clean_callable_storage(
                stmt,
                context.callable_names,
                clean_list_names=context.list_names,
                clean_dict_names=context.dict_names,
                clean_tuple_names=context.tuple_names,
            ):
                context.dict_names.add(stmt.name)
            else:
                context.dict_names.discard(stmt.name)
        if context.set_names is not None:
            if self._set_decl_uses_clean_callable_storage(
                stmt,
                context.callable_names,
                context.set_names,
            ):
                context.set_names.add(stmt.name)
            else:
                context.set_names.discard(stmt.name)
        if context.tuple_names is not None:
            if self._tuple_decl_uses_clean_callable_storage(
                stmt,
                context.callable_names,
                context.tuple_names,
                clean_list_names=context.list_names,
                clean_dict_names=context.dict_names,
            ):
                context.tuple_names.add(stmt.name)
            else:
                context.tuple_names.discard(stmt.name)
        if context.array_names is not None:
            if self._array_decl_uses_clean_callable_storage(
                stmt,
                context.callable_names,
                context.array_names,
            ):
                context.array_names.add(stmt.name)
            else:
                context.array_names.discard(stmt.name)
        if context.list_iterator_names is not None:
            if self._list_iterator_decl_uses_clean_callable_storage(
                stmt,
                context.list_names,
                context.list_iterator_names,
                context.dict_names,
                context.tuple_names,
            ):
                context.list_iterator_names.add(stmt.name)
            else:
                context.list_iterator_names.discard(stmt.name)
        if context.set_iterator_names is not None:
            if self._set_iterator_decl_uses_clean_callable_storage(
                stmt,
                context.set_names,
                context.set_iterator_names,
            ):
                context.set_iterator_names.add(stmt.name)
            else:
                context.set_iterator_names.discard(stmt.name)
        if context.tuple_iterator_names is not None:
            if self._tuple_iterator_decl_uses_clean_callable_storage(
                stmt,
                context.tuple_names,
                context.tuple_iterator_names,
            ):
                context.tuple_iterator_names.add(stmt.name)
            else:
                context.tuple_iterator_names.discard(stmt.name)
        if context.array_iterator_names is not None:
            if self._array_iterator_decl_uses_clean_callable_storage(
                stmt,
                context.array_names,
                context.array_iterator_names,
            ):
                context.array_iterator_names.add(stmt.name)
            else:
                context.array_iterator_names.discard(stmt.name)
        if context.dict_view_iterator_names is not None:
            if self._dict_view_iterator_decl_uses_clean_callable_storage(
                stmt,
                context.dict_names,
                context.dict_view_iterator_names,
            ):
                context.dict_view_iterator_names.add(stmt.name)
            else:
                context.dict_view_iterator_names.discard(stmt.name)

    def _update_clean_callable_assignment_context(
        self: _CallableTrackingHost,
        stmt: HirAssign,
        context: _CleanCallableContext,
    ) -> None:
        """Update the storage proof sets for an assignment name target based on the RHS."""

        assert isinstance(stmt.target, HirNameRef)
        target_name = stmt.target.name
        target_type = self._canonical_type(
            self._runtime_callable_assignment_target_type(stmt.target, None)
        )
        if (
            context.list_names is not None
            and std_container_type_args(target_type, self._classes, "list") is not None
        ):
            if self._expr_is_clean_callable_list_value(
                stmt.value,
                context.callable_names,
                context.list_names,
                context.tuple_names,
                context.dict_names,
            ):
                context.list_names.add(target_name)
            else:
                context.list_names.discard(target_name)
        if (
            context.dict_names is not None
            and std_container_type_args(target_type, self._classes, "dict") is not None
        ):
            if self._expr_is_clean_callable_dict_value(
                stmt.value,
                context.callable_names,
                context.dict_names,
                context.tuple_names,
                context.list_names,
            ):
                context.dict_names.add(target_name)
            else:
                context.dict_names.discard(target_name)
        if (
            context.set_names is not None
            and std_container_type_args(target_type, self._classes, "set") is not None
        ):
            if self._expr_is_clean_callable_set_value(
                stmt.value,
                context.callable_names,
                context.set_names,
            ):
                context.set_names.add(target_name)
            else:
                context.set_names.discard(target_name)
        if context.tuple_names is not None and isinstance(target_type, HirTupleType):
            if self._expr_is_clean_callable_tuple_value(
                stmt.value,
                context.callable_names,
                context.tuple_names,
                clean_list_names=context.list_names,
                clean_dict_names=context.dict_names,
            ):
                context.tuple_names.add(target_name)
            else:
                context.tuple_names.discard(target_name)
        if context.array_names is not None and isinstance(target_type, HirArrayType):
            if self._expr_is_clean_callable_array_value(
                stmt.value,
                context.callable_names,
                context.array_names,
            ):
                context.array_names.add(target_name)
            else:
                context.array_names.discard(target_name)
        if context.list_iterator_names is not None and self._is_list_iterator_type(target_type):
            if self._expr_is_clean_callable_list_iterator_value(
                stmt.value,
                context.list_names,
                context.list_iterator_names,
                context.dict_names,
                context.tuple_names,
            ):
                context.list_iterator_names.add(target_name)
            else:
                context.list_iterator_names.discard(target_name)
        if context.set_iterator_names is not None and self._is_set_iterator_type(target_type):
            if self._expr_is_clean_callable_set_iterator_value(
                stmt.value,
                context.set_names,
                context.set_iterator_names,
            ):
                context.set_iterator_names.add(target_name)
            else:
                context.set_iterator_names.discard(target_name)
        if context.tuple_iterator_names is not None and self._is_tuple_iterator_type(target_type):
            if self._expr_is_clean_callable_tuple_iterator_value(
                stmt.value,
                context.tuple_names,
                context.tuple_iterator_names,
            ):
                context.tuple_iterator_names.add(target_name)
            else:
                context.tuple_iterator_names.discard(target_name)
        if context.array_iterator_names is not None and self._is_array_iterator_type(target_type):
            if self._expr_is_clean_callable_array_iterator_value(
                stmt.value,
                context.array_names,
                context.array_iterator_names,
            ):
                context.array_iterator_names.add(target_name)
            else:
                context.array_iterator_names.discard(target_name)
        if (
            context.dict_view_iterator_names is not None
            and self._is_dict_view_iterator_type(target_type)
        ):
            if self._expr_is_clean_callable_dict_view_iterator_value(
                stmt.value,
                context.dict_names,
                context.dict_view_iterator_names,
            ):
                context.dict_view_iterator_names.add(target_name)
            else:
                context.dict_view_iterator_names.discard(target_name)
