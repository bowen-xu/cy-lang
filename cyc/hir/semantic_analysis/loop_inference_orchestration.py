"""For-loop inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, overload, override

from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirExpression,
    HirFor,
    HirFunction,
    HirListType,
    HirSetType,
    HirStatement,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.semantic_analysis.loops import LoopInferenceMixin

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.type_inference_session import TypeInferenceState

__all__ = ["LoopInferenceAnalyzer", "LoopInferenceHost"]


class LoopInferenceHost(Protocol):
    """Declare the minimal external semantic capabilities required by loop inference."""

    def loop_inference_state(self) -> TypeInferenceState:
        """Return the current function-level loop state."""
        ...

    def loop_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class for loop inference."""
        ...

    def loop_inference_assigned(self) -> set[str]:
        """Return the current definitely-assigned set."""
        ...

    def loop_inference_replace_assigned(self, value: set[str]) -> None:
        """Replace the current definitely-assigned set."""
        ...

    def loop_inference_deleted_refs(self) -> set[str]:
        """Return the current deleted-reference set."""
        ...

    def loop_inference_replace_deleted_refs(self, value: set[str]) -> None:
        """Replace the current deleted-reference set."""
        ...

    def loop_inference_destructor_local_receivers(self) -> set[str]:
        """Return the local-constructor destruction receiver set."""
        ...

    def loop_inference_replace_destructor_local_receivers(
        self, value: set[str]
    ) -> None:
        """Replace the local-constructor destruction receiver set."""
        ...

    def loop_inference_destructor_self_receivers(self) -> set[str]:
        """Return the self-ref destruction receiver set."""
        ...

    def loop_inference_replace_destructor_self_receivers(
        self, value: set[str]
    ) -> None:
        """Replace the self-ref destruction receiver set."""
        ...

    def loop_inference_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Convert the cref rvalue of the loop iterable."""
        ...

    def loop_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer the loop iterable expression."""
        ...

    def loop_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """Infer the loop body statement."""
        ...

    def loop_inference_mark_ref_reassigned(self, name: str) -> None:
        """Mark the loop target ref as reassigned."""
        ...

    def loop_inference_sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Return the sequence protocol method."""
        ...

    def loop_inference_iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Return the iterator protocol method."""
        ...

    def loop_inference_iterator_protocol_for_dispatch(
        self, typ: HirType, iter_method: HirFunction, next_method: HirFunction
    ) -> tuple[HirFunction, HirFunction | None]:
        """Return effective (iter_fn, next_opt_fn) for zero-EH for-loop lowering."""
        ...

    def loop_inference_sequence_item_type(self, return_type: HirType | None) -> HirType:
        """Return the sequence item type."""
        ...

    def loop_inference_tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        """Return the tuple iterator value type."""
        ...

    def loop_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve the loop iterable type."""
        ...

    def loop_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Validate type assignability when a loop target redefines an existing variable."""
        ...


class LoopInferenceAnalyzer(LoopInferenceMixin):
    """Responsibility closure owning for target, iterable family, and lowering metadata inference."""

    _host: LoopInferenceHost
    _type_error_cls: type[Exception]

    def __init__(self, host: LoopInferenceHost) -> None:
        self._host = host
        self._type_error_cls = host.loop_inference_type_error_cls()

    @property
    @override
    def _state(self) -> TypeInferenceState:
        return self._host.loop_inference_state()

    @property
    @override
    def _assigned(self) -> set[str]:
        return self._host.loop_inference_assigned()

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._host.loop_inference_replace_assigned(value)

    @property
    @override
    def _deleted_refs(self) -> set[str]:
        return self._host.loop_inference_deleted_refs()

    @_deleted_refs.setter
    def _deleted_refs(self, value: set[str]) -> None:
        self._host.loop_inference_replace_deleted_refs(value)

    @property
    @override
    def _destructor_local_constructor_receivers(self) -> set[str]:
        return self._host.loop_inference_destructor_local_receivers()

    @_destructor_local_constructor_receivers.setter
    def _destructor_local_constructor_receivers(self, value: set[str]) -> None:
        self._host.loop_inference_replace_destructor_local_receivers(value)

    @property
    @override
    def _destructor_self_ref_receivers(self) -> set[str]:
        return self._host.loop_inference_destructor_self_receivers()

    @_destructor_self_ref_receivers.setter
    def _destructor_self_ref_receivers(self, value: set[str]) -> None:
        self._host.loop_inference_replace_destructor_self_receivers(value)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.loop_inference_resolve_type(typ)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.loop_inference_check_assignable(declared, inferred)

    @override
    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        return self._host.loop_inference_coerce_cref_rvalue(expr, expected_type)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.loop_inference_infer_expr(expr)

    @override
    def _infer_stmt(self, stmt: HirStatement) -> None:
        self._host.loop_inference_infer_stmt(stmt)

    @override
    def _mark_ref_reassigned(self, name: str) -> None:
        self._host.loop_inference_mark_ref_reassigned(name)

    @override
    def _sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        return self._host.loop_inference_sequence_protocol_methods(typ)

    @override
    def _iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        return self._host.loop_inference_iterator_protocol_methods(typ)

    @override
    def _iterator_protocol_for_dispatch(
        self, typ: HirType, iter_method: HirFunction, next_method: HirFunction
    ) -> tuple[HirFunction, HirFunction | None]:
        return self._host.loop_inference_iterator_protocol_for_dispatch(
            typ, iter_method, next_method
        )

    @override
    def _sequence_item_type(self, return_type: HirType | None) -> HirType:
        return self._host.loop_inference_sequence_item_type(return_type)

    @override
    def _tuple_iter_value_type(self, typ: HirTupleType) -> HirType:
        return self._host.loop_inference_tuple_iter_value_type(typ)

    def infer_for_stmt(self, stmt: HirFor) -> None:
        """Infer a for statement."""

        self._infer_for_stmt(stmt)

    def array_iterator_type(self, typ: HirArrayType) -> HirUnresolvedType:
        """Return the array iterator type."""

        return self._array_iterator_type(typ)

    def dict_iterator_type(self, typ: HirDictType) -> HirUnresolvedType:
        """Return the dict iterator type."""

        return self._dict_iterator_type(typ)

    def dict_view_iterator_type(self, typ: HirUnresolvedType) -> HirUnresolvedType:
        """Return the dict-view iterator type."""

        return self._dict_view_iterator_type(typ)

    def dict_view_type(self, typ: HirDictType, view_name: str) -> HirUnresolvedType:
        """Return the dict view type."""

        return self._dict_view_type(typ, view_name)

    def list_iterator_type(self, typ: HirListType) -> HirUnresolvedType:
        """Return the list iterator type."""

        return self._list_iterator_type(typ)

    def set_iterator_type(self, typ: HirSetType) -> HirUnresolvedType:
        """Return the set iterator type."""

        return self._set_iterator_type(typ)

    def tuple_iterator_type(self, typ: HirTupleType) -> HirUnresolvedType:
        """Return the tuple iterator type."""

        return self._tuple_iterator_type(typ)

    def is_dict_view_type(self, typ: HirType | None) -> bool:
        """Check whether a type is a dict view."""

        return typ is not None and self._is_dict_view_type(typ)

    def is_supported_for_iterable_type(self, typ: HirType) -> bool:
        """Check whether a type is a supported for iterable."""

        return self._is_supported_for_iterable_type(typ)
