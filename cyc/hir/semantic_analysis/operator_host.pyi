"""Declare static host capabilities for operator overload inference."""

from typing import override

from cyc.hir.nodes import (
    HirClass,
    HirExpression,
    HirFunction,
    HirGenericParam,
    HirParam,
)
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase

__all__: list[str] = ["OperatorInferenceHost"]


class OperatorInferenceHost(TypeCheckMixinBase):
    """Summarize narrow capability requirements of operator inference on the full TypeInferrer."""

    @property
    @override
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None: ...

    @override
    def _callable_params(
        self, func: HirFunction, *, param_offset: int = 0
    ) -> list[HirParam]: ...
    def _coerce_argument_for_param(
        self,
        arg: HirExpression,
        param: HirParam,
        *,
        generic_params: list[HirGenericParam] | None = None,
    ) -> HirExpression: ...
    def _function_has_class_constraint_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool: ...
    @override
    def _infer_expr(self, expr: HirExpression) -> None: ...
    def _infer_function_with_owner_class(
        self, func: HirFunction, owner_class: HirClass | None = None
    ) -> None: ...
    def _monomorphize_class_constraint_params(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
        owner_class: HirClass | None = None,
    ) -> HirFunction | None: ...
