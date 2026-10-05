"""沿线性 HIR 路径维护 clean callable storage 的名称证明。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirDictType,
    HirListType,
    HirNameRef,
    HirSetType,
    HirStatement,
    HirTupleType,
    HirVarDecl,
)
from cyc.mir.function_host import FunctionLoweringHost

__all__: list[str] = ["CallableTrackingMixin"]


@dataclass(frozen=True, slots=True)
class _CleanCallableContext:
    """一条线性 HIR 路径上已证明采用 clean callable storage 的名称集合。

    dataclass 只冻结集合之间的对应关系；
    lowering 仍按语句顺序更新集合内容。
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
        """声明 callable tracking fragment 的宿主与内部协作能力。"""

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
    """共享变量声明与赋值的 clean callable storage 状态迁移骨架。"""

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
        """按语句顺序更新当前路径的 clean callable storage 证明上下文。"""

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

        # 第一步：声明建立新绑定；赋值更新已解析出的目标 storage 类别。
        if isinstance(stmt, HirVarDecl):
            # 跨职责 host contract。
            self._update_clean_callable_decl_context(  # pyright: ignore[reportPrivateUsage]
                stmt, context
            )
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            # 跨职责 host contract。
            self._update_clean_callable_assignment_context(  # pyright: ignore[reportPrivateUsage]
                stmt, context
            )

        # 第二步：容器上下文稳定后，再更新顶层 callable 名称。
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
        """根据 initializer 更新变量声明产生的各类 storage 证明集合。"""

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
        """根据赋值 RHS 更新名称目标对应的 storage 证明集合。"""

        assert isinstance(stmt.target, HirNameRef)
        target_name = stmt.target.name
        target_type = self._canonical_type(
            self._runtime_callable_assignment_target_type(stmt.target, None)
        )
        if context.list_names is not None and isinstance(target_type, HirListType):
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
        if context.dict_names is not None and isinstance(target_type, HirDictType):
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
        if context.set_names is not None and isinstance(target_type, HirSetType):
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
