"""泛型调用推断分片共享的宿主能力契约。"""

from __future__ import annotations

from typing import Protocol, TypeVar

from cyc.hir._nodes_declarations import HirClass, HirFunction, HirParam
from cyc.hir._nodes_expressions import HirCall, HirExpression, HirNameRef
from cyc.hir._nodes_statements import HirMatchCase, HirStatement, HirVarDecl
from cyc.hir._nodes_types import HirNode, HirType

__all__: list[str] = ["GenericCallInferenceContext"]

_TransformNodeT = TypeVar("_TransformNodeT", HirExpression, HirStatement)


class GenericCallInferenceContext(Protocol):
    """声明泛型调用分片从语义推断宿主消费的强类型能力。"""

    _classes: dict[str, HirClass]
    _current_class: HirClass | None
    _mono_instances: list[HirFunction]
    _type_error_cls: type[Exception]

    def _check_assignable(self, declared: HirType, inferred: HirType) -> None:
        """校验推断类型可以赋给声明类型。"""
        ...

    def _class_interface_target_has_surface(self, interface_type: HirType) -> bool:
        """判断类约束是否具有可用于结构匹配的接口表面。"""
        ...

    def _clear_inference_state(self, node: HirNode) -> None:
        """清除 HIR 节点树上可重新计算的推断状态。"""
        ...

    def _infer_expr(self, expr: HirExpression) -> None:
        """推断表达式类型并写入显式语义状态。"""
        ...

    def _infer_function(self, func: HirFunction) -> None:
        """执行函数体语义推断。"""
        ...

    def _resolve_type(self, typ: HirType) -> HirType:
        """解析类型别名和未决类型。"""
        ...

    def _bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None: ...

    def _clear_inferred_function(self, func: HirFunction) -> None: ...

    def _clone_vararg_replacement(self, expr: HirExpression) -> HirExpression: ...

    def _clone_vararg_template(
        self,
        node: _TransformNodeT,
    ) -> _TransformNodeT: ...

    def _expr_key(self, expr: HirExpression) -> str: ...

    def _kwargs_replacements(
        self,
        func: HirFunction,
        kwarg_template: HirParam,
        kwargs: dict[str, HirExpression],
    ) -> tuple[dict[str, HirExpression], list[HirParam]]: ...

    def _rebind_varargs_expr(
        self,
        expr: HirExpression,
        env: dict[str, HirVarDecl],
    ) -> None: ...

    def _rebind_varargs_instance_locals(self, func: HirFunction) -> None: ...

    def _rebind_varargs_stmt(
        self,
        stmt: HirStatement,
        env: dict[str, HirVarDecl],
    ) -> None: ...

    def _rebind_varargs_stmt_list(
        self,
        body: list[HirStatement],
        env: dict[str, HirVarDecl],
    ) -> None: ...

    def _rewrite_call_kwargs_for_generated_params(
        self,
        kwargs: dict[str, HirExpression],
        kwargs_name: str,
        generated_params: list[HirParam],
    ) -> None: ...

    def _rewrite_call_runtime_kwargs_for_generated_param(
        self,
        kwargs: dict[str, HirExpression],
        runtime_source: HirExpression,
        generated_param: HirParam,
    ) -> None: ...

    def _rewrite_varargs_body(
        self,
        body: list[HirStatement],
        vararg_name: str,
        generated_params: list[HirParam],
        defaults: dict[str, HirExpression],
        func_name: str,
    ) -> list[HirStatement]: ...

    def _runtime_kwargs_param(
        self,
        kwarg_template: HirParam,
        runtime_sources: list[HirExpression],
    ) -> HirParam | None: ...

    def _runtime_kwargs_replacement(self, param: HirParam | None) -> HirNameRef | None: ...

    def _substitute_kwargs_access(
        self,
        node: _TransformNodeT,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> _TransformNodeT: ...

    def _substitute_kwargs_access_children(
        self,
        node: _TransformNodeT,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> _TransformNodeT: ...

    def _substitute_kwargs_match_case(
        self,
        case: HirMatchCase,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> None: ...

    def _substitute_type_args(
        self,
        typ: HirType,
        type_args: dict[str, HirType],
    ) -> HirType: ...

    def _substitute_type_object_exprs(
        self,
        node: _TransformNodeT,
        type_args: dict[str, HirType],
    ) -> _TransformNodeT: ...

    def _substitute_type_object_match_case(
        self,
        case: HirMatchCase,
        type_args: dict[str, HirType],
    ) -> None: ...

    def _substitute_vararg_match_case(
        self,
        case: HirMatchCase,
        replacements: dict[str, HirExpression],
    ) -> None: ...

    def _substitute_vararg_names(
        self,
        node: _TransformNodeT,
        replacements: dict[str, HirExpression],
    ) -> _TransformNodeT: ...

    def _type_key(self, typ: HirType | None) -> str: ...

    def _without_print_sep(self, body: list[HirStatement]) -> list[HirStatement]: ...
