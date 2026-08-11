"""Exception lowering 的 try_fast_path 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAssign,
    HirFuncType,
    HirFunction,
    HirNameRef,
    HirVarDecl,
)
from cyc.mir.exception_contract import TryCallableContext

class _ExceptionLoweringTryFastPath02:
    """封装 try_fast_path 相关的 zero-cost EH 行为。"""

    def _update_try_callable_decl_context(
        self,
        stmt: HirVarDecl,
        context: TryCallableContext,
    ) -> None:
        """根据 initializer 建立或清除变量声明的 storage 证明。"""

        clean_callable_names = context.clean_callable_names
        clean_callable_list_names = context.clean_callable_list_names
        clean_callable_dict_names = context.clean_callable_dict_names
        clean_callable_set_names = context.clean_callable_set_names
        clean_callable_tuple_names = context.clean_callable_tuple_names
        clean_callable_array_names = context.clean_callable_array_names
        clean_callable_list_iterator_names = context.clean_callable_list_iterator_names
        clean_callable_set_iterator_names = context.clean_callable_set_iterator_names
        clean_callable_tuple_iterator_names = context.clean_callable_tuple_iterator_names
        clean_callable_array_iterator_names = context.clean_callable_array_iterator_names
        clean_callable_dict_view_iterator_names = context.clean_callable_dict_view_iterator_names
        legacy_callable_boundary_names = context.legacy_callable_boundary_names
        decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
        if self._list_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_names,
            clean_list_names=clean_callable_list_names,
            clean_tuple_names=clean_callable_tuple_names,
            clean_dict_names=clean_callable_dict_names,
        ):
            clean_callable_list_names.add(stmt.name)
        else:
            clean_callable_list_names.discard(stmt.name)
        if self._dict_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_names,
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
            clean_tuple_names=clean_callable_tuple_names,
        ):
            clean_callable_dict_names.add(stmt.name)
        else:
            clean_callable_dict_names.discard(stmt.name)
        if self._set_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_names,
            clean_callable_set_names,
        ):
            clean_callable_set_names.add(stmt.name)
        else:
            clean_callable_set_names.discard(stmt.name)
        if self._tuple_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_names,
            clean_callable_tuple_names,
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
        ):
            clean_callable_tuple_names.add(stmt.name)
        else:
            clean_callable_tuple_names.discard(stmt.name)
        if self._array_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_names,
            clean_callable_array_names,
        ):
            clean_callable_array_names.add(stmt.name)
        else:
            clean_callable_array_names.discard(stmt.name)
        if isinstance(self._canonical_type(decl_type), HirFuncType):
            if self._expr_is_clean_callable_value_or_storage_element(
                stmt.initializer,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
            ):
                clean_callable_names.add(stmt.name)
            else:
                clean_callable_names.discard(stmt.name)
            if self._expr_is_legacy_callable_boundary_source(stmt.initializer):
                legacy_callable_boundary_names.add(stmt.name)
            else:
                legacy_callable_boundary_names.discard(stmt.name)
        if self._tuple_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_tuple_names,
            clean_callable_tuple_iterator_names,
        ):
            clean_callable_tuple_iterator_names.add(stmt.name)
        else:
            clean_callable_tuple_iterator_names.discard(stmt.name)
        if self._array_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_array_names,
            clean_callable_array_iterator_names,
        ):
            clean_callable_array_iterator_names.add(stmt.name)
        else:
            clean_callable_array_iterator_names.discard(stmt.name)
        if self._list_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_list_names,
            clean_callable_list_iterator_names,
            clean_callable_dict_names,
            clean_callable_tuple_names,
        ):
            clean_callable_list_iterator_names.add(stmt.name)
        else:
            clean_callable_list_iterator_names.discard(stmt.name)
        if self._set_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_set_names,
            clean_callable_set_iterator_names,
        ):
            clean_callable_set_iterator_names.add(stmt.name)
        else:
            clean_callable_set_iterator_names.discard(stmt.name)
        if self._dict_view_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_dict_names,
            clean_callable_dict_view_iterator_names,
        ):
            clean_callable_dict_view_iterator_names.add(stmt.name)
        else:
            clean_callable_dict_view_iterator_names.discard(stmt.name)

    def _update_try_callable_assignment_context(
        self,
        stmt: HirAssign,
        context: TryCallableContext,
        current_func: HirFunction | None,
    ) -> None:
        """按赋值目标类型更新已有 storage 与 iterator 证明。"""

        clean_callable_names = context.clean_callable_names
        clean_callable_list_names = context.clean_callable_list_names
        clean_callable_dict_names = context.clean_callable_dict_names
        clean_callable_set_names = context.clean_callable_set_names
        clean_callable_tuple_names = context.clean_callable_tuple_names
        clean_callable_array_names = context.clean_callable_array_names
        clean_callable_list_iterator_names = context.clean_callable_list_iterator_names
        clean_callable_set_iterator_names = context.clean_callable_set_iterator_names
        clean_callable_tuple_iterator_names = context.clean_callable_tuple_iterator_names
        clean_callable_array_iterator_names = context.clean_callable_array_iterator_names
        clean_callable_dict_view_iterator_names = context.clean_callable_dict_view_iterator_names
        legacy_callable_boundary_names = context.legacy_callable_boundary_names
        target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
        target_type = (
            self._canonical_type(
                self._runtime_callable_assignment_target_type(stmt.target, current_func)
            )
            if target_name
            else None
        )
        if target_name and isinstance(target_type, HirFuncType):
            if self._expr_is_legacy_callable_boundary_source(stmt.value):
                legacy_callable_boundary_names.add(target_name)
            else:
                legacy_callable_boundary_names.discard(target_name)
        if (
            target_name in clean_callable_names
            and not self._expr_is_clean_callable_value_or_storage_element(
                stmt.value,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
            )
        ):
            clean_callable_names.discard(target_name)
        if target_name in clean_callable_list_names and not self._expr_is_clean_callable_list_value(
            stmt.value,
            clean_callable_names,
            clean_callable_list_names,
            clean_callable_tuple_names,
            clean_callable_dict_names,
        ):
            clean_callable_list_names.discard(target_name)
        if target_name in clean_callable_dict_names and not self._expr_is_clean_callable_dict_value(
            stmt.value,
            clean_callable_names,
            clean_callable_dict_names,
            clean_callable_tuple_names,
            clean_callable_list_names,
        ):
            clean_callable_dict_names.discard(target_name)
        if target_name in clean_callable_set_names and not self._expr_is_clean_callable_set_value(
            stmt.value,
            clean_callable_names,
            clean_callable_set_names,
        ):
            clean_callable_set_names.discard(target_name)
        if (
            target_name in clean_callable_tuple_names
            and not self._expr_is_clean_callable_tuple_value(
                stmt.value,
                clean_callable_names,
                clean_callable_tuple_names,
                clean_list_names=clean_callable_list_names,
                clean_dict_names=clean_callable_dict_names,
            )
        ):
            clean_callable_tuple_names.discard(target_name)
        if (
            target_name in clean_callable_array_names
            and not self._expr_is_clean_callable_array_value(
                stmt.value,
                clean_callable_names,
                clean_callable_array_names,
            )
        ):
            clean_callable_array_names.discard(target_name)
        target_type = (
            self._canonical_type(self._runtime_callable_assignment_target_type(stmt.target, None))
            if target_name
            else None
        )
        if target_name and self._is_list_iterator_type(target_type):
            if self._expr_is_clean_callable_list_iterator_value(
                stmt.value,
                clean_callable_list_names,
                clean_callable_list_iterator_names,
                clean_callable_dict_names,
                clean_callable_tuple_names,
            ):
                clean_callable_list_iterator_names.add(target_name)
            else:
                clean_callable_list_iterator_names.discard(target_name)
        if target_name and self._is_set_iterator_type(target_type):
            if self._expr_is_clean_callable_set_iterator_value(
                stmt.value,
                clean_callable_set_names,
                clean_callable_set_iterator_names,
            ):
                clean_callable_set_iterator_names.add(target_name)
            else:
                clean_callable_set_iterator_names.discard(target_name)
        if target_name and self._is_tuple_iterator_type(target_type):
            if self._expr_is_clean_callable_tuple_iterator_value(
                stmt.value,
                clean_callable_tuple_names,
                clean_callable_tuple_iterator_names,
            ):
                clean_callable_tuple_iterator_names.add(target_name)
            else:
                clean_callable_tuple_iterator_names.discard(target_name)
        if target_name and self._is_array_iterator_type(target_type):
            if self._expr_is_clean_callable_array_iterator_value(
                stmt.value,
                clean_callable_array_names,
                clean_callable_array_iterator_names,
            ):
                clean_callable_array_iterator_names.add(target_name)
            else:
                clean_callable_array_iterator_names.discard(target_name)
        if target_name and self._is_dict_view_iterator_type(target_type):
            if self._expr_is_clean_callable_dict_view_iterator_value(
                stmt.value,
                clean_callable_dict_names,
                clean_callable_dict_view_iterator_names,
            ):
                clean_callable_dict_view_iterator_names.add(target_name)
            else:
                clean_callable_dict_view_iterator_names.discard(target_name)
