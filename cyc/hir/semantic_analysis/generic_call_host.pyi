"""Declare minimal static host capabilities required by the generic call responsibility."""

from collections.abc import Mapping, Sequence
from typing import overload

from cyc.hir.declaration_nodes import HirClass, HirFunction, HirParam
from cyc.hir.expression_nodes import HirExpression, HirNameRef
from cyc.hir.semantic_analysis.generated_names import GeneratedNameAllocator
from cyc.hir.semantic_analysis.semantic_inference_host import (
    SemanticInferenceHostBase,
)
from cyc.hir.statement_nodes import HirMatchCase, HirStatement, HirVarDecl
from cyc.hir.type_nodes import HirNode, HirType

__all__: list[str] = ["GenericCallInferenceMixinBase"]

class GenericCallInferenceMixinBase(SemanticInferenceHostBase):
    """Declare host state and collaboration capabilities consumed by the generic call responsibility."""

    @property
    def _current_class(self) -> HirClass | None: ...
    @_current_class.setter
    def _current_class(self, value: HirClass | None) -> None: ...
    @property
    def _mono_instances(self) -> list[HirFunction]: ...
    @_mono_instances.setter
    def _mono_instances(self, value: list[HirFunction]) -> None: ...
    _type_error_cls: type[Exception]

    def _class_interface_target_has_surface(self, interface_type: HirType) -> bool: ...
    def _clear_inference_state(
        self, node: HirNode | Sequence[HirNode] | None
    ) -> None: ...
    def _infer_function(self, func: HirFunction) -> None: ...
    def _bind_generic_arg_types(
        self,
        annotation: HirType,
        actual: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> None: ...
    def _clear_inferred_function(self, func: HirFunction) -> None: ...
    def _clone_vararg_replacement(self, expr: HirExpression) -> HirExpression: ...
    def _clone_vararg_template[NodeT: (HirExpression, HirStatement)](
        self,
        node: NodeT,
    ) -> NodeT: ...
    def _expr_key(self, expr: HirExpression) -> str: ...
    def _kwargs_replacements(
        self,
        func: HirFunction,
        kwarg_template: HirParam,
        kwargs: dict[str, HirExpression],
        allocator: GeneratedNameAllocator,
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
        replacements: dict[str, HirExpression],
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
        allocator: GeneratedNameAllocator,
    ) -> HirParam | None: ...
    def _runtime_kwargs_replacement(
        self, param: HirParam | None
    ) -> HirNameRef | None: ...
    @overload
    def _substitute_kwargs_access(
        self,
        node: HirExpression,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> HirExpression: ...
    @overload
    def _substitute_kwargs_access(
        self,
        node: HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> HirStatement: ...
    @overload
    def _substitute_kwargs_access_children(
        self,
        node: HirExpression,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> HirExpression: ...
    @overload
    def _substitute_kwargs_access_children(
        self,
        node: HirStatement,
        kwargs_name: str,
        replacements: dict[str, HirExpression],
        runtime_replacement: HirExpression | None = None,
    ) -> HirStatement: ...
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
        type_args: Mapping[str, HirType],
    ) -> HirType: ...
    def _substitute_type_object_exprs[NodeT: (HirExpression, HirStatement)](
        self,
        node: NodeT,
        type_args: Mapping[str, HirType],
    ) -> NodeT: ...
    def _substitute_type_object_match_case(
        self,
        case: HirMatchCase,
        type_args: Mapping[str, HirType],
    ) -> None: ...
    def _substitute_vararg_match_case(
        self,
        case: HirMatchCase,
        replacements: dict[str, HirExpression],
    ) -> None: ...
    def _substitute_vararg_names[NodeT: (HirExpression, HirStatement)](
        self,
        node: NodeT,
        replacements: dict[str, HirExpression],
    ) -> NodeT: ...
    def _type_key(self, typ: HirType | None) -> str: ...
    def _without_print_sep(self, body: list[HirStatement]) -> list[HirStatement]: ...
