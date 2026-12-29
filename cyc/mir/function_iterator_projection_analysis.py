"""Iterator element projection analysis."""

from __future__ import annotations

__all__: list[str] = ["FunctionIteratorProjectionAnalysisMixin"]

from collections.abc import Mapping

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirClass,
    HirExpression,
    HirFor,
    HirFuncType,
    HirNameRef,
    HirType,
    HirVarDecl,
)
from cyc.hir.type_identity import std_container_type_args
from cyc.mir.function_host import FunctionLoweringHost


def _is_dict_values_iterator_type(
    typ: HirType | None,
    classes: Mapping[str, HirClass],
) -> bool:
    return std_container_type_args(typ, classes, "dict_value_iterator") is not None


def _is_dict_items_iterator_type(
    typ: HirType | None,
    classes: Mapping[str, HirClass],
) -> bool:
    return std_container_type_args(typ, classes, "dict_item_iterator") is not None


class FunctionIteratorProjectionAnalysisMixin:
    """Encapsulate MIR lowering behavior for iterator_storage_analysis."""

    def _expr_is_clean_callable_tuple_iterator_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_tuple_names: set[str] | None = None,
        clean_tuple_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_tuple_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        if isinstance(source, HirNameRef):
            return source.name in (clean_tuple_names or set())
        return self._expr_is_clean_callable_tuple_value(
            source, clean_tuple_names=clean_tuple_names
        )

    def _array_iterator_decl_uses_clean_callable_storage(
        self: FunctionLoweringHost,
        stmt: HirVarDecl,
        clean_array_names: set[str] | None = None,
        clean_array_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or (stmt).resolved_type)
        if not self._is_array_iterator_type(typ):
            return False
        value_type = self._canonical_type(self._array_iterator_value_type(typ))
        if not self._type_has_clean_callable_storage(value_type):
            return False
        return self._expr_is_clean_callable_array_iterator_value(
            stmt.initializer,
            clean_array_names,
            clean_array_iterator_names,
        )

    def _expr_is_clean_callable_array_iterator_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_array_names: set[str] | None = None,
        clean_array_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_array_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        if isinstance(source, HirNameRef):
            return source.name in (clean_array_names or set())
        return self._expr_is_clean_callable_array_value(
            source, clean_array_names=clean_array_names
        )

    def _clean_callable_targets_from_tuple_iterator_loop(
        self: FunctionLoweringHost,
        stmt: HirFor,
        clean_callable_tuple_names: set[str] | None,
        clean_callable_tuple_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = (stmt).iterable
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_tuple_iterator_names or set())
            and len(stmt.targets) == 1
        ) or (
            self._expr_is_clean_callable_tuple_iterator_value(
                iterable,
                clean_tuple_names=clean_callable_tuple_names,
                clean_tuple_iterator_names=clean_callable_tuple_iterator_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_tuple_iterator_value(
                iterable.args[0],
                clean_tuple_names=clean_callable_tuple_names,
                clean_tuple_iterator_names=clean_callable_tuple_iterator_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = stmt.target_declarations
        if target_index >= len(target_decls):
            return set()
        target_type = (target_decls[target_index]).resolved_type
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_targets_from_array_iterator_loop(
        self: FunctionLoweringHost,
        stmt: HirFor,
        clean_callable_array_names: set[str] | None,
        clean_callable_array_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = (stmt).iterable
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_array_iterator_names or set())
            and len(stmt.targets) == 1
        ) or (
            self._expr_is_clean_callable_array_iterator_value(
                iterable,
                clean_array_names=clean_callable_array_names,
                clean_array_iterator_names=clean_callable_array_iterator_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_array_iterator_value(
                iterable.args[0],
                clean_array_names=clean_callable_array_names,
                clean_array_iterator_names=clean_callable_array_iterator_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = stmt.target_declarations
        if target_index >= len(target_decls):
            return set()
        target_type = (target_decls[target_index]).resolved_type
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _dict_view_iterator_decl_uses_clean_callable_storage(
        self: FunctionLoweringHost,
        stmt: HirVarDecl,
        clean_dict_names: set[str] | None = None,
        clean_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or (stmt).resolved_type)
        if not self._is_dict_view_iterator_type(typ):
            return False
        if _is_dict_values_iterator_type(
            typ, self._classes
        ) or _is_dict_items_iterator_type(typ, self._classes):
            value_type = self._canonical_type(self._dict_view_iterator_value_type(typ))
            if not self._type_has_clean_callable_storage(value_type):
                return False
        else:
            return False
        return self._expr_is_clean_callable_dict_view_iterator_value(
            stmt.initializer,
            clean_dict_names,
            clean_dict_view_iterator_names,
        )

    def _expr_is_clean_callable_dict_view_iterator_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_dict_names: set[str] | None = None,
        clean_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_dict_view_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        return (
            isinstance(source, HirCall)
            and isinstance(source.callee, HirAttr)
            and source.callee.name in {"values", "items"}
            and not source.args
            and not source.kwargs
            and self._expr_is_clean_callable_dict_value(
                source.callee.obj,
                clean_dict_names=clean_dict_names,
            )
        )

    def _clean_callable_targets_from_dict_view_iterator_loop(
        self: FunctionLoweringHost,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = (stmt).iterable
        iterable_type = self._canonical_type((iterable).resolved_type)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and _is_dict_values_iterator_type(iterable_type, self._classes)
            and len(stmt.targets) == 1
        ) or (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and _is_dict_values_iterator_type(iterable_type, self._classes)
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and _is_dict_items_iterator_type(iterable_type, self._classes)
            and len(stmt.targets) == 2
        ) or (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and _is_dict_items_iterator_type(iterable_type, self._classes)
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_dict_view_iterator_value(
                iterable.args[0],
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and len(stmt.targets) == 2
        ):
            source_type = self._canonical_type((iterable.args[0]).resolved_type)
            if _is_dict_values_iterator_type(source_type, self._classes):
                target_index = 1
        if target_index is None:
            return set()
        target_decls = stmt.target_declarations
        if target_index >= len(target_decls):
            return set()
        target_type = (target_decls[target_index]).resolved_type
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}
