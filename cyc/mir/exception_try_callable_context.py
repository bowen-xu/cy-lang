"""分析进入 try 前的 callable storage 路径状态。"""

from __future__ import annotations

from cyc.hir.nodes import (
    HirAssign,
    HirFor,
    HirFunction,
    HirFuncType,
    HirIf,
    HirMatch,
    HirNameRef,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)
from cyc.mir.exception_contract import CleanCallableAnalysisContext, TryCallableContext
from cyc.mir.exception_flow_host import ExceptionFlowHost
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirFunction

__all__: list[str] = ["ExceptionTryCallableContextMixin"]


class ExceptionTryCallableContextMixin:
    """维护进入目标 try 前已证明安全的 callable storage 集合。"""

    def _update_try_callable_context_for_stmt(
        self: ExceptionFlowHost,
        stmt: HirStatement,
        context: TryCallableContext,
        current_function: HirFunction | None,
    ) -> None:
        """按线性执行语义更新 try 前路径的 callable storage 证明。"""

        if isinstance(stmt, HirFor):
            self._update_try_callable_loop_context(stmt, context)
            return
        if isinstance(stmt, HirVarDecl):
            self._update_try_callable_decl_context(stmt, context)
            return
        if isinstance(stmt, HirAssign):
            self._update_try_callable_assignment_context(
                stmt, context, current_function
            )

    def _update_try_callable_loop_context(
        self: ExceptionFlowHost,
        stmt: HirFor,
        context: TryCallableContext,
    ) -> None:
        """将 for target 已证明的 storage 形态加入当前路径。"""

        callable_names = context.clean_callable_names
        list_names = context.clean_callable_list_names
        dict_names = context.clean_callable_dict_names
        set_names = context.clean_callable_set_names
        tuple_names = context.clean_callable_tuple_names
        array_names = context.clean_callable_array_names
        list_iterator_names = context.clean_callable_list_iterator_names
        set_iterator_names = context.clean_callable_set_iterator_names
        tuple_iterator_names = context.clean_callable_tuple_iterator_names
        array_iterator_names = context.clean_callable_array_iterator_names
        dict_view_iterator_names = context.clean_callable_dict_view_iterator_names
        callable_names.update(
            self._clean_callable_targets_from_list_loop(
                stmt,
                list_names,
                tuple_names,
                dict_names,
            )
        )
        dict_names.update(
            self._clean_callable_dict_targets_from_list_loop(
                stmt,
                list_names,
                tuple_names,
                dict_names,
            )
        )
        callable_names.update(
            self._clean_callable_targets_from_dict_view_loop(stmt, dict_names)
        )
        list_names.update(
            self._clean_callable_list_targets_from_dict_view_loop(stmt, dict_names)
        )
        dict_names.update(
            self._clean_callable_dict_targets_from_dict_view_loop(stmt, dict_names)
        )
        tuple_names.update(
            self._clean_callable_tuple_targets_from_dict_items_loop(stmt, dict_names)
        )
        callable_names.update(
            self._clean_callable_targets_from_set_loop(stmt, set_names)
        )
        callable_names.update(
            self._clean_callable_targets_from_set_iterator_loop(
                stmt, set_iterator_names
            )
        )
        callable_names.update(
            self._clean_callable_targets_from_tuple_loop(stmt, tuple_names)
        )
        callable_names.update(
            self._clean_callable_targets_from_array_loop(stmt, array_names)
        )
        callable_names.update(
            self._clean_callable_targets_from_list_iterator_loop(
                stmt, list_iterator_names
            )
        )
        list_names.update(
            self._clean_callable_list_targets_from_list_iterator_loop(
                stmt, list_iterator_names
            )
        )
        dict_names.update(
            self._clean_callable_dict_targets_from_list_iterator_loop(
                stmt, list_iterator_names
            )
        )
        callable_names.update(
            self._clean_callable_targets_from_tuple_iterator_loop(
                stmt,
                tuple_names,
                tuple_iterator_names,
            )
        )
        callable_names.update(
            self._clean_callable_targets_from_array_iterator_loop(
                stmt,
                array_names,
                array_iterator_names,
            )
        )
        callable_names.update(
            self._clean_callable_targets_from_dict_view_iterator_loop(
                stmt,
                dict_names,
                dict_view_iterator_names,
            )
        )
        list_names.update(
            self._clean_callable_list_targets_from_dict_view_iterator_loop(
                stmt,
                dict_names,
                dict_view_iterator_names,
            )
        )
        dict_names.update(
            self._clean_callable_dict_targets_from_dict_view_iterator_loop(
                stmt,
                dict_names,
                dict_view_iterator_names,
            )
        )
        tuple_names.update(
            self._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                stmt,
                dict_names,
                dict_view_iterator_names,
            )
        )

    def _update_try_callable_decl_context(
        self: ExceptionFlowHost,
        stmt: HirVarDecl,
        context: TryCallableContext,
    ) -> None:
        """根据 initializer 建立或清除变量声明的 storage 证明。"""

        callable_names = context.clean_callable_names
        list_names = context.clean_callable_list_names
        dict_names = context.clean_callable_dict_names
        set_names = context.clean_callable_set_names
        tuple_names = context.clean_callable_tuple_names
        array_names = context.clean_callable_array_names
        list_iterator_names = context.clean_callable_list_iterator_names
        set_iterator_names = context.clean_callable_set_iterator_names
        tuple_iterator_names = context.clean_callable_tuple_iterator_names
        array_iterator_names = context.clean_callable_array_iterator_names
        dict_view_iterator_names = context.clean_callable_dict_view_iterator_names
        legacy_names = context.legacy_callable_boundary_names
        declared_type = stmt.type_annotation or stmt.resolved_type
        if self._list_decl_uses_clean_callable_storage(
            stmt,
            callable_names,
            clean_list_names=list_names,
            clean_tuple_names=tuple_names,
            clean_dict_names=dict_names,
        ):
            list_names.add(stmt.name)
        else:
            list_names.discard(stmt.name)
        if self._dict_decl_uses_clean_callable_storage(
            stmt,
            callable_names,
            clean_list_names=list_names,
            clean_dict_names=dict_names,
            clean_tuple_names=tuple_names,
        ):
            dict_names.add(stmt.name)
        else:
            dict_names.discard(stmt.name)
        if self._set_decl_uses_clean_callable_storage(stmt, callable_names, set_names):
            set_names.add(stmt.name)
        else:
            set_names.discard(stmt.name)
        if self._tuple_decl_uses_clean_callable_storage(
            stmt,
            callable_names,
            tuple_names,
            clean_list_names=list_names,
            clean_dict_names=dict_names,
        ):
            tuple_names.add(stmt.name)
        else:
            tuple_names.discard(stmt.name)
        if self._array_decl_uses_clean_callable_storage(
            stmt, callable_names, array_names
        ):
            array_names.add(stmt.name)
        else:
            array_names.discard(stmt.name)
        if isinstance(self._canonical_type(declared_type), HirFuncType):
            if self._expr_is_clean_callable_value_or_storage_element(
                stmt.initializer,
                clean_callable_names=callable_names,
                clean_callable_list_names=list_names,
                clean_callable_dict_names=dict_names,
                clean_callable_tuple_names=tuple_names,
                clean_callable_array_names=array_names,
            ):
                callable_names.add(stmt.name)
            else:
                callable_names.discard(stmt.name)
            if self._expr_is_legacy_callable_boundary_source(stmt.initializer):
                legacy_names.add(stmt.name)
            else:
                legacy_names.discard(stmt.name)
        if self._tuple_iterator_decl_uses_clean_callable_storage(
            stmt,
            tuple_names,
            tuple_iterator_names,
        ):
            tuple_iterator_names.add(stmt.name)
        else:
            tuple_iterator_names.discard(stmt.name)
        if self._array_iterator_decl_uses_clean_callable_storage(
            stmt,
            array_names,
            array_iterator_names,
        ):
            array_iterator_names.add(stmt.name)
        else:
            array_iterator_names.discard(stmt.name)
        if self._list_iterator_decl_uses_clean_callable_storage(
            stmt,
            list_names,
            list_iterator_names,
            dict_names,
            tuple_names,
        ):
            list_iterator_names.add(stmt.name)
        else:
            list_iterator_names.discard(stmt.name)
        if self._set_iterator_decl_uses_clean_callable_storage(
            stmt,
            set_names,
            set_iterator_names,
        ):
            set_iterator_names.add(stmt.name)
        else:
            set_iterator_names.discard(stmt.name)
        if self._dict_view_iterator_decl_uses_clean_callable_storage(
            stmt,
            dict_names,
            dict_view_iterator_names,
        ):
            dict_view_iterator_names.add(stmt.name)
        else:
            dict_view_iterator_names.discard(stmt.name)

    def _update_try_callable_assignment_context(
        self: ExceptionFlowHost,
        stmt: HirAssign,
        context: TryCallableContext,
        current_function: HirFunction | None,
    ) -> None:
        """按赋值目标类型更新已有 storage 与 iterator 证明。"""

        callable_names = context.clean_callable_names
        list_names = context.clean_callable_list_names
        dict_names = context.clean_callable_dict_names
        set_names = context.clean_callable_set_names
        tuple_names = context.clean_callable_tuple_names
        array_names = context.clean_callable_array_names
        list_iterator_names = context.clean_callable_list_iterator_names
        set_iterator_names = context.clean_callable_set_iterator_names
        tuple_iterator_names = context.clean_callable_tuple_iterator_names
        array_iterator_names = context.clean_callable_array_iterator_names
        dict_view_iterator_names = context.clean_callable_dict_view_iterator_names
        legacy_names = context.legacy_callable_boundary_names
        target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
        target_type = (
            self._canonical_type(
                self._runtime_callable_assignment_target_type(
                    stmt.target, current_function
                )
            )
            if target_name is not None
            else None
        )
        if target_name is not None and isinstance(target_type, HirFuncType):
            if self._expr_is_legacy_callable_boundary_source(stmt.value):
                legacy_names.add(target_name)
            else:
                legacy_names.discard(target_name)
        if (
            target_name in callable_names
            and not self._expr_is_clean_callable_value_or_storage_element(
                stmt.value,
                clean_callable_names=callable_names,
                clean_callable_list_names=list_names,
                clean_callable_dict_names=dict_names,
                clean_callable_tuple_names=tuple_names,
                clean_callable_array_names=array_names,
            )
        ):
            callable_names.discard(target_name)
        if target_name in list_names and not self._expr_is_clean_callable_list_value(
            stmt.value,
            callable_names,
            list_names,
            tuple_names,
            dict_names,
        ):
            list_names.discard(target_name)
        if target_name in dict_names and not self._expr_is_clean_callable_dict_value(
            stmt.value,
            callable_names,
            dict_names,
            tuple_names,
            list_names,
        ):
            dict_names.discard(target_name)
        if target_name in set_names and not self._expr_is_clean_callable_set_value(
            stmt.value,
            callable_names,
            set_names,
        ):
            set_names.discard(target_name)
        if target_name in tuple_names and not self._expr_is_clean_callable_tuple_value(
            stmt.value,
            callable_names,
            tuple_names,
            clean_list_names=list_names,
            clean_dict_names=dict_names,
        ):
            tuple_names.discard(target_name)
        if target_name in array_names and not self._expr_is_clean_callable_array_value(
            stmt.value,
            callable_names,
            array_names,
        ):
            array_names.discard(target_name)
        iterator_type = (
            self._canonical_type(
                self._runtime_callable_assignment_target_type(stmt.target, None)
            )
            if target_name is not None
            else None
        )
        if target_name is not None and self._is_list_iterator_type(iterator_type):
            if self._expr_is_clean_callable_list_iterator_value(
                stmt.value,
                list_names,
                list_iterator_names,
                dict_names,
                tuple_names,
            ):
                list_iterator_names.add(target_name)
            else:
                list_iterator_names.discard(target_name)
        if target_name is not None and self._is_set_iterator_type(iterator_type):
            if self._expr_is_clean_callable_set_iterator_value(
                stmt.value,
                set_names,
                set_iterator_names,
            ):
                set_iterator_names.add(target_name)
            else:
                set_iterator_names.discard(target_name)
        if target_name is not None and self._is_tuple_iterator_type(iterator_type):
            if self._expr_is_clean_callable_tuple_iterator_value(
                stmt.value,
                tuple_names,
                tuple_iterator_names,
            ):
                tuple_iterator_names.add(target_name)
            else:
                tuple_iterator_names.discard(target_name)
        if target_name is not None and self._is_array_iterator_type(iterator_type):
            if self._expr_is_clean_callable_array_iterator_value(
                stmt.value,
                array_names,
                array_iterator_names,
            ):
                array_iterator_names.add(target_name)
            else:
                array_iterator_names.discard(target_name)
        if target_name is not None and self._is_dict_view_iterator_type(iterator_type):
            if self._expr_is_clean_callable_dict_view_iterator_value(
                stmt.value,
                dict_names,
                dict_view_iterator_names,
            ):
                dict_view_iterator_names.add(target_name)
            else:
                dict_view_iterator_names.discard(target_name)

    def _find_try_callable_context_in_body(
        self: ExceptionFlowHost,
        body: list[HirStatement],
        target: HirTry,
        context: TryCallableContext,
        current_function: HirFunction | None,
    ) -> TryCallableContext | None:
        """沿控制流结构查找目标 try，并返回进入目标前的路径状态。"""

        for statement in body:
            if statement is target:
                return context
            if isinstance(statement, HirIf):
                found = self._find_try_callable_context_in_body(
                    statement.then_body,
                    target,
                    context.copy(),
                    current_function,
                )
                if found is not None:
                    return found
                for _, elif_body in statement.elif_clauses:
                    found = self._find_try_callable_context_in_body(
                        elif_body,
                        target,
                        context.copy(),
                        current_function,
                    )
                    if found is not None:
                        return found
                if statement.else_body:
                    found = self._find_try_callable_context_in_body(
                        statement.else_body,
                        target,
                        context.copy(),
                        current_function,
                    )
                    if found is not None:
                        return found
                self._update_try_callable_context_for_stmt(
                    statement,
                    context,
                    current_function,
                )
                continue
            if isinstance(statement, HirMatch):
                for case in statement.cases:
                    found = self._find_try_callable_context_in_body(
                        case.body,
                        target,
                        context.copy(),
                        current_function,
                    )
                    if found is not None:
                        return found
                self._update_try_callable_context_for_stmt(
                    statement,
                    context,
                    current_function,
                )
                continue
            if isinstance(statement, HirFor):
                loop_context = context.copy()
                self._update_try_callable_context_for_stmt(
                    statement,
                    loop_context,
                    current_function,
                )
                found = self._find_try_callable_context_in_body(
                    statement.body,
                    target,
                    loop_context,
                    current_function,
                )
                if found is not None:
                    return found
                self._update_try_callable_context_for_stmt(
                    statement,
                    context,
                    current_function,
                )
                continue
            if isinstance(statement, HirWhile):
                found = self._find_try_callable_context_in_body(
                    statement.body,
                    target,
                    context.copy(),
                    current_function,
                )
                if found is not None:
                    return found
                self._update_try_callable_context_for_stmt(
                    statement,
                    context,
                    current_function,
                )
                continue
            if isinstance(statement, HirTry):
                found = self._find_try_callable_context_in_body(
                    statement.body,
                    target,
                    context.copy(),
                    current_function,
                )
                if found is not None:
                    return found
                for _, _, except_body in statement.except_clauses:
                    found = self._find_try_callable_context_in_body(
                        except_body,
                        target,
                        context.copy(),
                        current_function,
                    )
                    if found is not None:
                        return found
                found = self._find_try_callable_context_in_body(
                    statement.finally_body,
                    target,
                    context.copy(),
                    current_function,
                )
                if found is not None:
                    return found
                self._update_try_callable_context_for_stmt(
                    statement,
                    context,
                    current_function,
                )
                continue
            self._update_try_callable_context_for_stmt(
                statement,
                context,
                current_function,
            )
        return None

    def _clean_callable_context_before_try(
        self: FunctionLoweringHost,
        target: HirTry,
        current_function: HirFunction | MirFunction | None,
    ) -> CleanCallableAnalysisContext:
        """返回进入目标 try 前的 callable storage 证明。"""

        hir_function = (
            current_function if isinstance(current_function, HirFunction) else None
        )
        context = TryCallableContext(
            clean_callable_names=self._clean_callable_param_names(hir_function),
            clean_callable_list_names=self._clean_callable_list_param_names(
                hir_function
            ),
            clean_callable_dict_names=self._clean_callable_dict_param_names(
                hir_function
            ),
            clean_callable_set_names=self._clean_callable_set_param_names(hir_function),
            clean_callable_tuple_names=self._clean_callable_tuple_param_names(
                hir_function
            ),
            clean_callable_array_names=self._clean_callable_array_param_names(
                hir_function
            ),
            clean_callable_list_iterator_names=set(),
            clean_callable_set_iterator_names=set(),
            clean_callable_tuple_iterator_names=set(),
            clean_callable_array_iterator_names=set(),
            clean_callable_dict_view_iterator_names=set(),
            legacy_callable_boundary_names=(
                self._legacy_callable_boundary_param_names(hir_function)
            ),
        )
        if hir_function is None:
            return context.as_support_kwargs()
        found = self._find_try_callable_context_in_body(
            hir_function.body,
            target,
            context,
            hir_function,
        )
        return (found or context).as_support_kwargs()
