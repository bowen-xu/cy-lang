"""Function lowering 的 iterator_storage_analysis 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirAttr,
    HirCall,
    HirFor,
    HirFuncType,
    HirNameRef,
    HirTupleType,
)

class _FunctionLoweringIteratorStorageAnalysis01:
    """封装 iterator_storage_analysis 相关的 MIR lowering 行为。"""

    def _clean_callable_targets_from_dict_view_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
    ) -> set[str]:
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirCall)
            and isinstance(iterable.args[0].callee, HirAttr)
            and iterable.args[0].callee.name == "values"
            and self._expr_is_clean_callable_dict_value(
                iterable.args[0].callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 2
        ):
            return {stmt.targets[1]}
        if not (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirAttr)
            and iterable.callee.name in {"values", "items"}
            and self._expr_is_clean_callable_dict_value(
                iterable.callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
        ):
            return set()
        if iterable.callee.name == "values" and len(stmt.targets) == 1:
            return {stmt.targets[0]}
        if iterable.callee.name == "items" and len(stmt.targets) == 2:
            return {stmt.targets[1]}
        return set()

    def _clean_callable_list_targets_from_dict_view_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
    ) -> set[str]:
        iterable = getattr(stmt, "iterable", None)
        if not (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirAttr)
            and iterable.callee.name in {"values", "items"}
            and self._expr_is_clean_callable_dict_value(
                iterable.callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
        ):
            return set()
        target_index = None
        if iterable.callee.name == "values" and len(stmt.targets) == 1:
            target_index = 0
        elif iterable.callee.name == "items" and len(stmt.targets) == 2:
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

    def _clean_callable_dict_targets_from_dict_view_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
    ) -> set[str]:
        iterable = getattr(stmt, "iterable", None)
        if not (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirAttr)
            and iterable.callee.name in {"values", "items"}
            and self._expr_is_clean_callable_dict_value(
                iterable.callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
        ):
            return set()
        target_index = None
        if iterable.callee.name == "values" and len(stmt.targets) == 1:
            target_index = 0
        elif iterable.callee.name == "items" and len(stmt.targets) == 2:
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

    def _clean_callable_tuple_targets_from_dict_items_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirAttr)
            and iterable.callee.name == "items"
            and self._expr_is_clean_callable_dict_value(
                iterable.callee.obj,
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
            and isinstance(iterable.args[0], HirCall)
            and isinstance(iterable.args[0].callee, HirAttr)
            and iterable.args[0].callee.name == "items"
            and self._expr_is_clean_callable_dict_value(
                iterable.args[0].callee.obj,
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
        target_type = self._canonical_type(getattr(target_decls[target_index], "resolved_type", None))
        if not isinstance(target_type, HirTupleType):
            return set()
        if len(target_type.elements) < 2 or not isinstance(self._canonical_type(target_type.elements[1]), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_targets_from_list_loop(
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
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_list_targets_from_list_loop(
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
        if not self._type_is_top_level_callable_list(target_type):
            return set()
        return {stmt.targets[target_index]}
