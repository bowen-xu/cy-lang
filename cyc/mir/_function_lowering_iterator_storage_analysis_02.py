"""Function lowering 的 iterator_storage_analysis 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirCall,
    HirExpression,
    HirFor,
    HirFuncType,
    HirNameRef,
    HirVarDecl,
    HirVrefType,
)

class _FunctionLoweringIteratorStorageAnalysis02:
    """封装 iterator_storage_analysis 相关的 MIR lowering 行为。"""

    def _clean_callable_dict_targets_from_list_loop(
        self,
        stmt: HirFor,
        clean_callable_list_names: set[str] | None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            self._expr_is_clean_callable_list_value(
                iterable,
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "iter"
            and len(iterable.args) == 1
            and not iterable.kwargs
            and self._expr_is_clean_callable_list_value(
                iterable.args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_list_value(
                iterable.args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirCall)
            and isinstance(iterable.args[0].callee, HirNameRef)
            and iterable.args[0].callee.name == "iter"
            and len(iterable.args[0].args) == 1
            and not iterable.args[0].kwargs
            and self._expr_is_clean_callable_list_value(
                iterable.args[0].args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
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
        if not self._type_is_top_level_callable_dict_value(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_targets_from_set_loop(
        self,
        stmt: HirFor,
        clean_callable_set_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_set_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_set_names or set())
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

    def _clean_callable_targets_from_array_loop(
        self,
        stmt: HirFor,
        clean_callable_array_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            self._expr_is_clean_callable_array_value(iterable, clean_array_names=clean_callable_array_names)
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "iter"
            and len(iterable.args) == 1
            and not iterable.kwargs
            and self._expr_is_clean_callable_array_value(
                iterable.args[0],
                clean_array_names=clean_callable_array_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_array_value(
                iterable.args[0],
                clean_array_names=clean_callable_array_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirCall)
            and isinstance(iterable.args[0].callee, HirNameRef)
            and iterable.args[0].callee.name == "iter"
            and len(iterable.args[0].args) == 1
            and not iterable.args[0].kwargs
            and self._expr_is_clean_callable_array_value(
                iterable.args[0].args[0],
                clean_array_names=clean_callable_array_names,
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

    def _clean_callable_targets_from_set_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_set_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_set_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_set_iterator_names or set())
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

    def _clean_callable_targets_from_tuple_loop(
        self,
        stmt: HirFor,
        clean_callable_tuple_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_tuple_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_tuple_names or set())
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

    def _list_iterator_decl_uses_clean_vref_storage(
        self,
        stmt: HirVarDecl,
        clean_vref_list_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_list_iterator_type(typ):
            return False
        value_type = self._canonical_type(self._list_iterator_value_type(typ))
        if not isinstance(value_type, HirVrefType) and not self._type_is_vref_tuple(value_type):
            return False
        return self._expr_is_clean_vref_list_iterator_value(
            stmt.initializer,
            clean_vref_list_iterator_names,
        )

    def _expr_is_clean_vref_list_iterator_value(
        self,
        expr: HirExpression | None,
        clean_vref_list_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_vref_list_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        return isinstance(source, HirNameRef) and self._type_is_top_level_vref_list(
            getattr(source, "resolved_type", None)
        )

    def _list_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_list_names: set[str] | None = None,
        clean_list_iterator_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_list_iterator_type(typ):
            return False
        value_type = self._canonical_type(self._list_iterator_value_type(typ))
        if not self._type_has_clean_callable_storage(value_type):
            return False
        return self._expr_is_clean_callable_list_iterator_value(
            stmt.initializer,
            clean_list_names,
            clean_list_iterator_names,
            clean_dict_names,
            clean_tuple_names,
        )
