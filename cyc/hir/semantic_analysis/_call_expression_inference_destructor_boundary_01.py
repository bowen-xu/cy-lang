"""Call inference 的 destructor_boundary 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.call_expressions import (
    HirFunction,
    decorators_mark_staticmethod,
)

class _CallExpressionInferenceDestructorBoundary01:
    """封装 destructor_boundary 相关的 HIR 调用语义。"""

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
            public_name = getattr(target, "source_name", None) or getattr(target, "name", None)
            raise self._type_error_cls(f"__del__ cannot call exception-propagating function {public_name}")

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
        public_name = getattr(target, "source_name", None) or getattr(target, "name", None)
        if public_name == "__del__" or getattr(target, "name", None) == "main":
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
        public_name = getattr(target, "source_name", None) or getattr(target, "name", None)
        if public_name in {"__init__", "__del__"} or getattr(target, "name", None) == "main":
            return False
        if getattr(target, "_owner_class_name", None) and not decorators_mark_staticmethod(
            getattr(target, "decorator_calls", [])
        ):
            if not (allow_self_method or allow_self_field_method or allow_local_constructor_method):
                return False
        if target.params and target.params[0].name == "self" and not (
            allow_self_method or allow_self_field_method or allow_local_constructor_method
        ):
            return False
        if getattr(target, "is_interface_abi", False) or getattr(target, "_interface_slot_instance", False):
            return False
        if getattr(target, "is_external", False) or getattr(target, "is_runtime", False):
            return False
        body = getattr(target, "body", None)
        if body is None:
            return False
        visiting.add(target_id)
        try:
            return not self._destructor_body_uses_restricted_exception_boundary(body, visiting)
        finally:
            visiting.remove(target_id)

    def _destructor_body_uses_restricted_exception_boundary(
        self,
        body,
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
