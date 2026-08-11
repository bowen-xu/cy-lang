"""分析 raise 表达式及其构造调用可能传播的异常。"""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirRaise,
)
from cyc.mir.exception_flow_contract import (
    ExceptionClause,
    ExceptionUnwindAnalysisState,
)
from cyc.mir.exception_unwind_host import ExceptionUnwindHost

__all__: list[str] = ["ExceptionRaiseUnwindAnalysisMixin"]


class ExceptionRaiseUnwindAnalysisMixin:
    """汇总 raise 构造参数、构造器和 catch 匹配所需的异常信息。"""

    def _raise_expr_unwind_exception_names(
        self: ExceptionUnwindHost,
        statement: HirRaise,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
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
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> set[str] | None:
        """返回 raise 表达式求值阶段可能先行传播的异常。"""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        expression = statement.expr
        if not isinstance(expression, HirCall):
            return set()
        names: set[str] = set()
        argument_expressions = [*expression.args, *expression.kwargs.values()]
        for argument in argument_expressions:
            argument_names = self._expr_call_unwind_exception_names(
                argument,
                state,
                current_func=current_func,
                allow_clean_callable_calls=True,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=(clean_callable_list_iterator_names),
                clean_callable_set_iterator_names=(clean_callable_set_iterator_names),
                clean_callable_tuple_iterator_names=(
                    clean_callable_tuple_iterator_names
                ),
                clean_callable_array_iterator_names=(
                    clean_callable_array_iterator_names
                ),
                clean_callable_dict_view_iterator_names=(
                    clean_callable_dict_view_iterator_names
                ),
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
            if argument_names is None:
                return None
            names.update(argument_names)
        constructor = expression.resolved_ctor
        if isinstance(constructor, HirFunction):
            constructor_names = (
                self._call_target_body_unwind_exception_names_in_zero_cost_context(
                    constructor,
                    state,
                    call=expression,
                    current_func=current_func,
                )
            )
            if constructor_names is None:
                return None
            names.update(constructor_names)
        return names

    def _expr_call_unwind_exception_names(
        self: ExceptionUnwindHost,
        expression: HirExpression,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
        allow_clean_callable_calls: bool = False,
        clean_callable_names: set[str] | None = None,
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
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> set[str] | None:
        """返回表达式树中调用可能传播的异常名称。"""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        names: set[str] = set()
        for node in self._walk_expressions(expression):
            metadata_names = self._metadata_expr_unwind_exception_names(
                node,
                state,
                current_func=current_func,
            )
            if metadata_names is None:
                return None
            names.update(metadata_names)
            if not isinstance(node, HirCall):
                continue
            if self._call_is_known_no_unwind_builtin_name(node):
                continue
            if self._call_is_known_no_unwind_runtime_method(node):
                continue
            if self._call_is_known_no_unwind_ref_deref(node):
                continue
            if self._call_is_known_no_unwind_clean_callable_iter(
                node,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=(
                    clean_callable_tuple_iterator_names
                ),
                clean_callable_dict_view_iterator_names=(
                    clean_callable_dict_view_iterator_names
                ),
            ):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                if not allow_clean_callable_calls:
                    return None
                thrown_names = self._call_unwind_exception_names_in_zero_cost_context(
                    node,
                    state,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=(
                        clean_callable_list_iterator_names
                    ),
                    clean_callable_set_iterator_names=(
                        clean_callable_set_iterator_names
                    ),
                    clean_callable_tuple_iterator_names=(
                        clean_callable_tuple_iterator_names
                    ),
                    clean_callable_array_iterator_names=(
                        clean_callable_array_iterator_names
                    ),
                    clean_callable_dict_view_iterator_names=(
                        clean_callable_dict_view_iterator_names
                    ),
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                )
                if thrown_names is None:
                    return None
                names.update(thrown_names)
                continue
            for target in targets:
                thrown_names = (
                    self._call_target_unwind_exception_names_in_zero_cost_context(
                        target,
                        state,
                        call=node,
                        current_func=current_func,
                    )
                )
                if thrown_names is None:
                    return None
                names.update(thrown_names)
        return names

    def _raise_is_caught_by_except_clauses(
        self: ExceptionUnwindHost,
        statement: HirRaise,
        except_clauses: list[ExceptionClause],
    ) -> bool:
        """判断 raise 的精确类型是否会被给定 except clauses 捕获。"""

        exact_name = self._zero_cost_raise_exact_exception_name(statement)
        if exact_name is None:
            return False
        return self._exception_type_name_matches_any_catch(
            exact_name,
            except_clauses,
        )

    def _exception_type_name_matches_any_catch(
        self: ExceptionUnwindHost,
        exact_name: str,
        except_clauses: list[ExceptionClause],
    ) -> bool:
        """判断精确异常名称是否匹配任一 catch。"""

        return any(
            self._exception_type_name_matches_catch(exact_name, caught_name)
            for caught_name, _, _ in except_clauses
        )

    def _zero_cost_raise_exact_exception_name(
        self: ExceptionUnwindHost,
        statement: HirRaise,
    ) -> str | None:
        """解析 zero-cost raise 的精确异常类名。"""

        expression = statement.expr
        if isinstance(expression, HirNameRef):
            return expression.name
        if isinstance(expression, HirCall) and isinstance(
            expression.callee,
            HirNameRef,
        ):
            return expression.callee.name
        return None

    def _exception_type_name_matches_catch(
        self: ExceptionUnwindHost,
        exact_name: str,
        caught_name: str | None,
    ) -> bool:
        """按 builtin 层级或用户 class 继承关系匹配 catch。"""

        if caught_name == "BaseException":
            return True
        if caught_name is None:
            return False
        if exact_name in BUILTIN_EXCEPTIONS:
            return exception_matches(exact_name, caught_name)
        if exact_name in self._class_fields:
            return self._exception_class_matches(exact_name, caught_name)
        return False

    def _expr_calls_only_zero_cost_functions(
        self: ExceptionUnwindHost,
        expression: HirExpression,
    ) -> bool:
        """判断表达式内所有 resolved 调用都支持 zero-cost ABI。"""

        for node in self._walk_expressions(expression):
            if not isinstance(node, HirCall):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                return False
            for target in targets:
                if self._function_is_unsupported_exception_abi_boundary(target):
                    return False
        return True

    def _zero_cost_user_exception_raise_parts(
        self: ExceptionUnwindHost,
        statement: HirRaise,
    ) -> tuple[str, HirFunction | None, HirCall]:
        """拆解用户异常 raise 的类名、构造器和调用表达式。"""

        expression = statement.expr
        if isinstance(expression, HirCall) and isinstance(
            expression.callee,
            HirNameRef,
        ):
            class_name = expression.callee.name
            constructor = expression.resolved_ctor
            if constructor is not None and not isinstance(constructor, HirFunction):
                raise TypeError("resolved exception constructor must be a function")
            return class_name, constructor, expression
        if isinstance(expression, HirNameRef):
            class_name = expression.name
            constructor = expression.resolved_exception_constructor
            if constructor is not None and not isinstance(constructor, HirFunction):
                raise TypeError("resolved exception constructor must be a function")
            return (
                class_name,
                constructor,
                HirCall(callee=HirNameRef(name=class_name), args=[], kwargs={}),
            )
        raise NotImplementedError(
            "zero-cost user exception raise requires class constructor call or class name"
        )
