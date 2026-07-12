"""Function lowering 的 iterator_storage_analysis 职责分片 3。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirAssign,
    HirAttr,
    HirCall,
    HirExpression,
    HirFor,
    HirFuncType,
    HirNameRef,
    HirTupleType,
    HirVarDecl,
    HirVrefType,
)

class _FunctionLoweringIteratorStorageAnalysis03:
    """封装 iterator_storage_analysis 相关的 MIR lowering 行为。"""

    def _set_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_set_names: set[str] | None = None,
        clean_set_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_set_iterator_type(typ):
            return False
        value_type = self._canonical_type(self._set_iterator_value_type(typ))
        if not self._type_has_clean_callable_storage(value_type):
            return False
        return self._expr_is_clean_callable_set_iterator_value(
            stmt.initializer,
            clean_set_names,
            clean_set_iterator_names,
        )

    def _expr_is_clean_callable_list_iterator_value(
        self,
        expr: HirExpression | None,
        clean_list_names: set[str] | None = None,
        clean_list_iterator_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_list_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        return self._expr_is_clean_callable_list_value(
            source,
            clean_list_names=clean_list_names,
            clean_tuple_names=clean_tuple_names,
            clean_dict_names=clean_dict_names,
        )

    def _expr_is_clean_callable_set_iterator_value(
        self,
        expr: HirExpression | None,
        clean_set_names: set[str] | None = None,
        clean_set_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_set_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        return self._expr_is_clean_callable_set_value(source, clean_set_names=clean_set_names)

    def _clean_callable_targets_from_list_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_list_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_list_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_list_iterator_names or set())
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

    def _clean_callable_list_targets_from_list_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_list_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_list_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_list_iterator_names or set())
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_list(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_dict_targets_from_list_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_list_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_list_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_list_iterator_names or set())
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_dict_value(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _update_clean_callable_names_from_stmt(
        self,
        stmt,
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
        target_name = None
        value = None
        if isinstance(stmt, HirVarDecl):
            target_name = stmt.name
            value = stmt.initializer
            target_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            target_name = stmt.target.name
            value = stmt.value
            target_type = getattr(stmt.target, "resolved_type", None)
        else:
            return
        if target_name is None:
            return
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            clean_callable_names.discard(target_name)
            return
        if self._expr_is_clean_callable_value_or_storage_element(
            value,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
        ):
            clean_callable_names.add(target_name)
        else:
            clean_callable_names.discard(target_name)

    def _dict_view_iterator_decl_uses_clean_vref_storage(
        self,
        stmt: HirVarDecl,
        clean_vref_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_dict_view_iterator_type(typ):
            return False
        value_type = self._canonical_type(self._dict_view_iterator_value_type(typ))
        if typ.name == "dict.values.iterator":
            if not isinstance(value_type, HirVrefType) and not self._type_is_vref_tuple(value_type):
                return False
        elif typ.name == "dict.items.iterator":
            if (
                not isinstance(value_type, HirTupleType)
                or len(value_type.elements) < 2
                or (
                    not isinstance(self._canonical_type(value_type.elements[1]), HirVrefType)
                    and not self._type_is_vref_tuple(value_type.elements[1])
                )
                or self._type_contains_explicit_dynamic_exception_abi(value_type.elements[0])
            ):
                return False
        else:
            return False
        return self._expr_is_clean_vref_dict_view_iterator_value(
            stmt.initializer,
            clean_vref_dict_view_iterator_names,
        )

    def _expr_is_clean_vref_dict_view_iterator_value(
        self,
        expr: HirExpression | None,
        clean_vref_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_vref_dict_view_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        if not (
            isinstance(source, HirCall)
            and isinstance(source.callee, HirAttr)
            and source.callee.name in {"values", "items"}
            and not source.args
            and not source.kwargs
            and isinstance(source.callee.obj, HirNameRef)
        ):
            return False
        source_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if source.callee.name == "values" and not (
            self._is_dict_view_iterator_type(source_type)
            and source_type.name == "dict.values.iterator"
        ):
            return False
        if source.callee.name == "items" and not (
            self._is_dict_view_iterator_type(source_type)
            and source_type.name == "dict.items.iterator"
        ):
            return False
        return self._type_is_top_level_vref_dict_value(getattr(source.callee.obj, "resolved_type", None))

    def _tuple_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_tuple_names: set[str] | None = None,
        clean_tuple_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_tuple_iterator_type(typ):
            return False
        if not self._type_has_clean_callable_storage(self._tuple_iterator_value_type(typ)):
            return False
        return self._expr_is_clean_callable_tuple_iterator_value(
            stmt.initializer,
            clean_tuple_names,
            clean_tuple_iterator_names,
        )
