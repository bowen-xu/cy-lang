"""Recursive callable storage ABI resolution for constructor expressions."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirCall,
    HirCrefExpr,
    HirCrefType,
    HirDictLiteral,
    HirExpression,
    HirFuncType,
    HirListLiteral,
    HirNameRef,
    HirPtrType,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.constructor_expression_host import ConstructorExpressionHost
from cyc.mir.std_container_literals import std_container_class_for_literal

if TYPE_CHECKING:
    _ConstructorExpressionHostBase = ConstructorExpressionHost
else:
    class _ConstructorExpressionHostBase:
        pass

__all__: list[str] = ["ConstructorCallableAbiTupleMixin"]


def _is_ptr_deref_call(
    host: ConstructorExpressionHost,
    expr: HirExpression,
) -> bool:
    """Return whether ``expr`` is a zero-arg raw pointer dereference ``p()``."""

    return (
        isinstance(expr, HirCall)
        and not expr.args
        and not expr.kwargs
        and isinstance(host._canonical_type(expr.callee.resolved_type), HirPtrType)
    )


class ConstructorCallableAbiTupleMixin(_ConstructorExpressionHostBase, ABC):
    """Infer recursive clean callable storage ABI for literal and constructor expressions."""

    @override
    def _literal_callable_storage_abi(
        self: ConstructorExpressionHost,
        expr: HirExpression,
        typ: HirType | None,
    ) -> CallableStorageAbi | None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirFuncType):
            return (
                CallableStorageAbi.callable()
                if self._expr_lowers_to_clean_callable(expr)
                else None
            )
        if _is_ptr_deref_call(self, expr):
            return self._callable_storage_abi_for_clean_signature(typ)
        if isinstance(expr, HirNameRef):
            source = self._var_map.get(expr.name)
            source_abi = source.callable_storage_abi if source is not None else None
            expected = self._callable_storage_abi_for_clean_signature(typ)
            if (
                source_abi is not None
                and expected is not None
                and source_abi.describe() == expected.describe()
            ):
                return source_abi
            return None
        if isinstance(typ, (HirRefType, HirCrefType)):
            expected_child = self._callable_storage_abi_for_clean_signature(typ.inner)
            if expected_child is None:
                return None
            if not isinstance(expr, (HirRefExpr, HirCrefExpr)):
                expected_ref = CallableStorageAbi.ref(expected_child)
                if self._expr_matches_clean_callable_storage(expr, typ, expected_ref):
                    return expected_ref
                return None
            child = self._literal_callable_storage_abi(expr.target, typ.inner)
            if child is None or child.describe() != expected_child.describe():
                return None
            return CallableStorageAbi.ref(child)
        if isinstance(typ, HirArrayType):
            expected_child = self._callable_storage_abi_for_clean_signature(typ.inner)
            if expected_child is None:
                return None
            if not isinstance(expr, HirArrayConsExpr):
                expected_array = CallableStorageAbi.array(expected_child)
                if self._expr_matches_clean_callable_storage(expr, typ, expected_array):
                    return expected_array
                return None
            for element in expr.elements:
                child = self._literal_callable_storage_abi(element, typ.inner)
                if child is None or child.describe() != expected_child.describe():
                    return None
            return CallableStorageAbi.array(expected_child)
        if isinstance(typ, HirTupleType):
            if not isinstance(expr, HirTupleLiteral):
                expected = self._callable_storage_abi_for_clean_signature(typ)
                if expected is not None and self._expr_matches_clean_callable_storage(
                    expr, typ, expected
                ):
                    return expected
                return None
            children: list[CallableStorageAbi | None] = []
            for index, elem_type in enumerate(typ.elements):
                expected_child = self._callable_storage_abi_for_clean_signature(
                    elem_type
                )
                if expected_child is None:
                    children.append(None)
                    continue
                if index >= len(expr.elements):
                    return None
                child = self._literal_callable_storage_abi(
                    expr.elements[index], elem_type
                )
                children.append(child)
            return (
                CallableStorageAbi.tuple(tuple(children))
                if any(child is not None for child in children)
                else None
            )
        if isinstance(typ, HirUnresolvedType):
            expected = self._callable_storage_abi_for_clean_signature(typ)
            if expected is None:
                return None
            if isinstance(expr, (HirListLiteral, HirDictLiteral, HirSetLiteral)):
                container_cls = std_container_class_for_literal(
                    self._classes, typ, expr
                )
                if container_cls is None:
                    return None
                if isinstance(expr, (HirListLiteral, HirSetLiteral)):
                    elem_type = container_cls.generic_type_args[0]
                    expected_elem = self._callable_storage_abi_for_clean_signature(
                        elem_type
                    )
                    if expected_elem is None:
                        return None
                    for element in expr.elements:
                        child = self._literal_callable_storage_abi(element, elem_type)
                        if child is None or child.describe() != expected_elem.describe():
                            return None
                    return expected
                key_type = container_cls.generic_type_args[0]
                val_type = container_cls.generic_type_args[1]
                expected_key = self._callable_storage_abi_for_clean_signature(key_type)
                expected_val = self._callable_storage_abi_for_clean_signature(val_type)
                for key_expr, val_expr in expr.entries:
                    if expected_key is not None:
                        key_abi = self._literal_callable_storage_abi(key_expr, key_type)
                        if key_abi is None or key_abi.describe() != expected_key.describe():
                            return None
                    if expected_val is not None:
                        val_abi = self._literal_callable_storage_abi(val_expr, val_type)
                        if val_abi is None or val_abi.describe() != expected_val.describe():
                            return None
                return expected
            if self._expr_matches_clean_callable_storage(expr, typ, expected):
                return expected
            return None
        if typ is None:
            return None
        expected = self._callable_storage_abi_for_clean_signature(typ)
        if expected is not None and self._expr_matches_clean_callable_storage(
            expr, typ, expected
        ):
            return expected
        return None
