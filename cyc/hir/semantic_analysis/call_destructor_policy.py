"""析构函数调用的异常传播策略。"""

from __future__ import annotations

from typing import override

from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import HirFunction, HirStatement
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)

__all__: list[str] = ["CallDestructorPolicyMixin"]


class CallDestructorPolicyMixin(CallExpressionInferenceMixinBase):
    """验证析构函数调用是否跨越受限异常边界。"""

    @override
    def _check_destructor_call_boundary(
        self,
        target: HirFunction | None,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> None:
        if target is None or not self._current_function_is_destructor():
            return
        if self._destructor_call_crosses_restricted_boundary(
            target,
            allow_self_method=allow_self_method,
            allow_self_field_method=allow_self_field_method,
            allow_local_constructor_method=allow_local_constructor_method,
        ):
            public_name = target.source_name
            raise self._type_error_cls(
                f"__del__ cannot call exception-propagating function {public_name}"
            )

    @override
    def _destructor_call_crosses_restricted_boundary(
        self,
        target: HirFunction,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> bool:
        if self._destructor_allows_exception_propagating_call(
            target,
            allow_self_method=allow_self_method,
            allow_self_field_method=allow_self_field_method,
            allow_local_constructor_method=allow_local_constructor_method,
        ):
            return False
        public_name = target.source_name
        if public_name == "__del__" or target.name == "main":
            return False
        return not self._destructor_target_is_static_no_unwind(target, set())

    def _destructor_allows_exception_propagating_call(
        self,
        target: HirFunction,
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> bool:
        return self._destructor_exception_propagating_target_is_supported(
            target,
            set(),
            allow_self_method=allow_self_method,
            allow_self_field_method=allow_self_field_method,
            allow_local_constructor_method=allow_local_constructor_method,
        )

    @override
    def _destructor_exception_propagating_target_is_supported(
        self,
        target: HirFunction,
        visiting: set[int],
        *,
        allow_self_method: bool = False,
        allow_self_field_method: bool = False,
        allow_local_constructor_method: bool = False,
    ) -> bool:
        target_id = id(target)
        if target_id in visiting:
            return False
        public_name = target.source_name
        if public_name in {"__init__", "__del__"} or target.name == "main":
            return False
        if (
            target.symbol_identity.owner_name
            and not decorators_mark_staticmethod(target.decorator_calls)
            and not (
                allow_self_method
                or allow_self_field_method
                or allow_local_constructor_method
            )
        ):
            return False
        if (
            target.params
            and target.params[0].name == "self"
            and not (
                allow_self_method
                or allow_self_field_method
                or allow_local_constructor_method
            )
        ):
            return False
        if target.is_interface_abi or target.specialization.interface_slot is not None:
            return False
        body = target.body
        visiting.add(target_id)
        try:
            return not self._destructor_body_uses_restricted_exception_boundary(
                body, visiting
            )
        finally:
            visiting.remove(target_id)

    @override
    def _destructor_body_uses_restricted_exception_boundary(
        self,
        body: list[HirStatement],
        visiting: set[int],
        local_receivers: set[str] | None = None,
        self_ref_receivers: set[str] | None = None,
    ) -> bool:
        local_receivers = set(local_receivers or set())
        self_ref_receivers = set(self_ref_receivers or set())
        for stmt in body:
            if self._destructor_stmt_uses_restricted_exception_boundary(
                stmt,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
        return False
