"""Function lowering 的 iterator_storage_analysis 职责分片 4。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirAttr,
    HirCall,
    HirExpression,
    HirFor,
    HirFuncType,
    HirNameRef,
    HirVarDecl,
)

class _FunctionLoweringIteratorStorageAnalysis04:
    """封装 iterator_storage_analysis 相关的 MIR lowering 行为。"""

    def _expr_is_clean_callable_tuple_iterator_value(
        self,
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
        return self._expr_is_clean_callable_tuple_value(source, clean_tuple_names=clean_tuple_names)

    def _array_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_array_names: set[str] | None = None,
        clean_array_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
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
        self,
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
        return self._expr_is_clean_callable_array_value(source, clean_array_names=clean_array_names)

    def _clean_callable_targets_from_tuple_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_tuple_names: set[str] | None,
        clean_callable_tuple_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_tuple_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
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
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_targets_from_array_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_array_names: set[str] | None,
        clean_callable_array_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_array_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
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
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _dict_view_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_dict_names: set[str] | None = None,
        clean_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_dict_view_iterator_type(typ):
            return False
        if typ.name == "dict.values.iterator":
            value_type = self._canonical_type(self._dict_view_iterator_value_type(typ))
            if not self._type_has_clean_callable_storage(value_type):
                return False
        elif typ.name == "dict.items.iterator":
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
        self,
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
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        iterable_type = self._canonical_type(getattr(iterable, "resolved_type", None))
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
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
            source_type = self._canonical_type(getattr(iterable.args[0], "resolved_type", None))
            if self._is_dict_view_iterator_type(source_type) and source_type.name == "dict.values.iterator":
                target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}
