"""Built-in call responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import Protocol, overload, override

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirDictType,
    HirExpression,
    HirFunction,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.semantic_analysis.builtin_calls import BuiltinCallInferenceMixin

__all__ = ["BuiltinCallAnalyzer", "BuiltinCallHost"]


class BuiltinCallHost(Protocol):
    """Explicit external collaboration boundary for built-in call closure."""

    def builtin_grounding(self) -> GroundingSpace:
        """Return the grounding of the current module."""
        ...

    def builtin_error_cls(self) -> type[Exception]:
        """Return the exception class used when a builtin call fails."""
        ...

    def builtin_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve builtin call input types."""
        ...

    def builtin_check_assignable(self, declared: HirType, inferred: HirType) -> None:
        """Check whether the type produced by a builtin call is assignable."""
        ...

    def builtin_check_hashable_runtime_type(self, typ: HirType, role: str) -> None:
        """Check whether a builtin container key or element is hashable."""
        ...

    def builtin_check_tuple_membership_comparable(
        self, value_type: HirType, tuple_type: HirTupleType
    ) -> None:
        """Check the comparison relation for tuple membership."""
        ...

    def builtin_coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        """Convert a cref expression into an rvalue expected by a builtin."""
        ...

    def builtin_coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Convert a builtin result to the declared storage type."""
        ...

    def builtin_array_iterator_type(self, array_type: HirArrayType) -> HirUnresolvedType:
        """Return the array iterator type."""
        ...

    def builtin_dict_iterator_type(self, dict_type: HirDictType) -> HirUnresolvedType:
        """Return the dict iterator type."""
        ...

    def builtin_dict_view_iterator_type(
        self, view_type: HirUnresolvedType
    ) -> HirUnresolvedType:
        """Return the dict-view iterator type."""
        ...

    def builtin_dict_view_type(
        self, dict_type: HirDictType, view_name: str
    ) -> HirUnresolvedType:
        """Return the dict view type."""
        ...

    def builtin_list_iterator_type(self, list_type: HirListType) -> HirUnresolvedType:
        """Return the list iterator type."""
        ...

    def builtin_set_iterator_type(self, set_type: HirSetType) -> HirUnresolvedType:
        """Return the set iterator type."""
        ...

    def builtin_tuple_iterator_type(
        self, tuple_type: HirTupleType
    ) -> HirUnresolvedType:
        """Return the tuple iterator type."""
        ...

    def builtin_is_dict_view_type(self, typ: HirType | None) -> bool:
        """Check whether a type is a dict view."""
        ...

    def builtin_is_supported_for_iterable_type(self, typ: HirType) -> bool:
        """Check whether a type supports builtin iterables."""
        ...

    def builtin_iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Return the method pair for the iterator protocol."""
        ...

    def builtin_sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        """Return the method pair for the sequence protocol."""
        ...

    def builtin_len_protocol_method(
        self, expr: HirExpression, typ: HirType
    ) -> HirFunction | None:
        """Resolve a standalone ``__len__`` method on a class/ref/cref/vref receiver."""
        ...

class BuiltinCallAnalyzer(BuiltinCallInferenceMixin):
    """Own type inference for builtin functions, container methods, and primitive methods."""

    _host: BuiltinCallHost
    _type_error_cls: type[Exception]

    def __init__(self, host: BuiltinCallHost) -> None:
        self._host = host
        self._type_error_cls = host.builtin_error_cls()

    @property
    @override
    def _grounding(self) -> GroundingSpace:
        return self._host.builtin_grounding()

    @_grounding.setter
    def _grounding(self, value: GroundingSpace) -> None:
        _ = value
        raise NotImplementedError("builtin grounding is session-owned")

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.builtin_resolve_type(typ)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.builtin_check_assignable(declared, inferred)

    @override
    def _check_hashable_runtime_type(self, t: HirType, role: str) -> None:
        self._host.builtin_check_hashable_runtime_type(t, role)

    @override
    def _check_tuple_membership_comparable(
        self, value_type: HirType, tuple_type: HirTupleType
    ) -> None:
        self._host.builtin_check_tuple_membership_comparable(value_type, tuple_type)

    @override
    def _coerce_cref_rvalue(
        self, expr: HirExpression, expected_type: HirType | None = None
    ) -> HirExpression:
        return self._host.builtin_coerce_cref_rvalue(expr, expected_type)

    @override
    def _coerce_storage_value(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.builtin_coerce_storage_value(expr, expected_type)

    @override
    def _array_iterator_type(self, array_type: HirArrayType) -> HirUnresolvedType:
        return self._host.builtin_array_iterator_type(array_type)

    @override
    def _dict_iterator_type(self, dict_type: HirDictType) -> HirUnresolvedType:
        return self._host.builtin_dict_iterator_type(dict_type)

    @override
    def _dict_view_iterator_type(self, view_type: HirUnresolvedType) -> HirUnresolvedType:
        return self._host.builtin_dict_view_iterator_type(view_type)

    @override
    def _dict_view_type(
        self, dict_type: HirDictType, view_name: str
    ) -> HirUnresolvedType:
        return self._host.builtin_dict_view_type(dict_type, view_name)

    @override
    def _list_iterator_type(self, list_type: HirListType) -> HirUnresolvedType:
        return self._host.builtin_list_iterator_type(list_type)

    @override
    def _set_iterator_type(self, set_type: HirSetType) -> HirUnresolvedType:
        return self._host.builtin_set_iterator_type(set_type)

    @override
    def _tuple_iterator_type(self, tuple_type: HirTupleType) -> HirUnresolvedType:
        return self._host.builtin_tuple_iterator_type(tuple_type)

    @override
    def _is_dict_view_type(self, typ: HirType | None) -> bool:
        return self._host.builtin_is_dict_view_type(typ)

    @override
    def _is_supported_for_iterable_type(self, typ: HirType) -> bool:
        return self._host.builtin_is_supported_for_iterable_type(typ)

    @override
    def _iterator_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        return self._host.builtin_iterator_protocol_methods(typ)

    @override
    def _sequence_protocol_methods(
        self, typ: HirType
    ) -> tuple[HirFunction, HirFunction] | None:
        return self._host.builtin_sequence_protocol_methods(typ)

    @override
    def _len_protocol_method(
        self, expr: HirExpression, typ: HirType
    ) -> HirFunction | None:
        return self._host.builtin_len_protocol_method(expr, typ)

    def infer_builtin_name_call(self, expr: HirCall) -> bool:
        """Infer a builtin name call."""

        return self._infer_builtin_name_call(expr)

    def infer_builtin_attr_call(self, expr: HirCall) -> bool:
        """Infer a builtin attribute call."""

        return self._infer_builtin_attr_call(expr)
