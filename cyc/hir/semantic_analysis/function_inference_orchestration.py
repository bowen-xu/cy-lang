"""Function inference responsibility closure owned outside ``TypeInferrer``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, overload, override

from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFunction,
    HirModule,
    HirStatement,
    HirType,
)
from cyc.hir.semantic_analysis.function_context import FunctionInferenceMixin

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.type_inference_session import (
        TypeInferenceModuleSession,
        TypeInferenceState,
    )

__all__ = ["FunctionInferenceAnalyzer", "FunctionInferenceHost"]


class FunctionInferenceHost(Protocol):
    """声明 function inference 所需的最小外部语义能力。"""

    def function_inference_state(self) -> TypeInferenceState:
        """返回当前函数级推断状态。"""
        ...

    def function_inference_module_session(self) -> TypeInferenceModuleSession:
        """返回当前模块级推断状态。"""
        ...

    def function_inference_module(self) -> HirModule | None:
        """返回当前正在推断的根模块。"""
        ...

    def function_inference_module_assigned(self) -> set[str]:
        """返回模块级确定赋值名称。"""
        ...

    def function_inference_inferred_functions(self) -> set[int]:
        """返回已完成函数推断的身份集合。"""
        ...

    def function_inference_replace_inferred_functions(self, value: set[int]) -> None:
        """替换已完成函数推断的身份集合。"""
        ...

    def function_inference_inferring_functions(self) -> set[int]:
        """返回正在进行函数推断的身份集合。"""
        ...

    def function_inference_replace_inferring_functions(self, value: set[int]) -> None:
        """替换正在进行函数推断的身份集合。"""
        ...

    def function_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """解析函数签名中的类型。"""
        ...

    def function_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """检查默认参数的可赋值性。"""
        ...

    def function_inference_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """转换函数默认参数表达式。"""
        ...

    def function_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """转换 protocol 默认参数值。"""
        ...

    def function_inference_has_class_constraints(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 class constraint 参数。"""
        ...

    def function_inference_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 duck 参数。"""
        ...

    def function_inference_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 kwargs 参数。"""
        ...

    def function_inference_has_union_params(self, func: HirFunction) -> bool:
        """判断函数是否含 union 参数。"""
        ...

    def function_inference_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """判断函数是否含 varargs 参数。"""
        ...

    def function_inference_infer_expr(self, expr: HirExpression) -> None:
        """推断函数体中的表达式。"""
        ...

    def function_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """推断函数体中的语句。"""
        ...

    def function_inference_is_protocol_type(self, typ: HirType) -> bool:
        """判断函数签名类型是否为 protocol。"""
        ...

    def function_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """返回 protocol storage 类型。"""
        ...

    def function_inference_resolve_class_value_param_assign(
        self, func: HirFunction
    ) -> None:
        """解析 class-value 参数的赋值。"""
        ...

    def function_inference_stmt_stops_current_flow(
        self, stmt: HirStatement
    ) -> bool:
        """判断语句是否终止当前 flow。"""
        ...

    def function_inference_storage_type_context(self, typ: HirType) -> HirType:
        """返回 storage context 类型。"""
        ...

    def function_inference_type_error_cls(self) -> type[Exception]:
        """返回函数推断类型错误类。"""
        ...


class FunctionInferenceAnalyzer(FunctionInferenceMixin):
    """拥有函数体、参数与返回 ABI 上下文推断的职责闭包。"""

    _host: FunctionInferenceHost
    _type_error_cls: type[Exception]

    def __init__(self, host: FunctionInferenceHost) -> None:
        self._host = host
        self._type_error_cls = host.function_inference_type_error_cls()

    @property
    @override
    def _state(self) -> TypeInferenceState:
        return self._host.function_inference_state()

    @property
    @override
    def _module_session(self) -> TypeInferenceModuleSession:
        return self._host.function_inference_module_session()

    @property
    @override
    def _module(self) -> HirModule | None:
        return self._host.function_inference_module()

    @_module.setter
    def _module(self, value: HirModule | None) -> None:
        _ = value
        raise NotImplementedError

    @property
    @override
    def _module_assigned(self) -> set[str]:
        return self._host.function_inference_module_assigned()

    @_module_assigned.setter
    def _module_assigned(self, value: set[str]) -> None:
        _ = value
        raise NotImplementedError

    @property
    @override
    def _assigned(self) -> set[str]:
        return self._state.assigned

    @_assigned.setter
    def _assigned(self, value: set[str]) -> None:
        self._state.assigned = value

    @property
    @override
    def _current_class(self) -> HirClass | None:
        return self._state.current_class

    @property
    @override
    def _inferred_functions(self) -> set[int]:
        return self._host.function_inference_inferred_functions()

    @_inferred_functions.setter
    def _inferred_functions(self, value: set[int]) -> None:
        self._host.function_inference_replace_inferred_functions(value)

    @property
    @override
    def _inferring_functions(self) -> set[int]:
        return self._host.function_inference_inferring_functions()

    @_inferring_functions.setter
    def _inferring_functions(self, value: set[int]) -> None:
        self._host.function_inference_replace_inferring_functions(value)

    @overload
    def _resolve_type(self, typ: HirType) -> HirType: ...

    @overload
    def _resolve_type(self, typ: None) -> None: ...

    @override
    def _resolve_type(self, typ: HirType | None) -> HirType | None:
        return self._host.function_inference_resolve_type(typ)

    @override
    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        self._host.function_inference_check_assignable(declared, inferred)

    @override
    def _coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        return self._host.function_inference_coerce_argument_expr(expr, expected_type)

    @override
    def _coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        return self._host.function_inference_coerce_protocol_value(expected_type, expr)

    @override
    def _function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        return self._host.function_inference_has_class_constraints(
            func, skip_self=skip_self
        )

    @override
    def _function_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        return self._host.function_inference_has_duck_params(func, skip_self=skip_self)

    @override
    def _function_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        return self._host.function_inference_has_kwargs(func, skip_self=skip_self)

    @override
    def _function_has_union_params(self, func: HirFunction) -> bool:
        return self._host.function_inference_has_union_params(func)

    @override
    def _function_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        return self._host.function_inference_has_varargs(func, skip_self=skip_self)

    @override
    def _infer_expr(self, expr: HirExpression) -> None:
        self._host.function_inference_infer_expr(expr)

    @override
    def _infer_stmt(self, stmt: HirStatement) -> None:
        self._host.function_inference_infer_stmt(stmt)

    @override
    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._host.function_inference_is_protocol_type(typ)

    @override
    def _protocol_storage_type(self, typ: HirType) -> HirType:
        return self._host.function_inference_protocol_storage_type(typ)

    @override
    def _resolve_class_value_param_assign(self, func: HirFunction) -> None:
        self._host.function_inference_resolve_class_value_param_assign(func)

    @override
    def _stmt_stops_current_flow(self, stmt: HirStatement) -> bool:
        return self._host.function_inference_stmt_stops_current_flow(stmt)

    @override
    def _storage_type_context(self, typ: HirType) -> HirType:
        return self._host.function_inference_storage_type_context(typ)

    def infer_function(self, func: HirFunction) -> None:
        """推断一个函数。"""

        self._infer_function(func)

    def ensure_function_inferred(self, func: HirFunction) -> None:
        """确保函数已完成推断。"""

        self._ensure_function_inferred(func)

    def function_effective_return_type(self, func: HirFunction) -> HirType | None:
        """返回函数的有效返回类型。"""

        return self._function_effective_return_type(func)

    def function_uses_closed_return_abi(self, func: HirFunction) -> bool:
        """判断函数是否使用 closed return ABI。"""

        return self._function_uses_closed_return_abi(func)
