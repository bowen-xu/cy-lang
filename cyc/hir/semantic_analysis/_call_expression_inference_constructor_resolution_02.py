"""Call inference 的 constructor_resolution 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.call_expressions import (
    HirCall,
    HirClass,
    HirFunction,
    HirUnresolvedType,
    lookup_method_overloads,
)

class _CallExpressionInferenceConstructorResolution02:
    """封装 constructor_resolution 相关的 HIR 调用语义。"""

    def _infer_constructor_call_expr(self, expr: HirCall, target: HirClass) -> None:
        self._ensure_concrete_class(target, "constructor call")
        try:
            ctor = self._resolve_constructor(target, target.name, expr)
        except self._type_error_cls:
            ctor = None
            if not expr.kw_unpack_args:
                raise
            ctor = self._single_constructor_candidate(target)
        if ctor is not None:
            self._expand_runtime_kw_star_call_args_for_function(expr, ctor, skip_self=True)
            ctor = self._resolve_constructor(target, target.name, expr)
        elif expr.kw_unpack_args:
            raise self._type_error_cls("constructor keyword unpacking with ** requires a constructor signature")
        if ctor:
            expr.resolved_ctor = ctor
            if (
                not self._destructor_constructor_call_is_raise_exception_payload(target)
                and not self._destructor_constructor_call_is_static_no_unwind(target, ctor)
            ):
                self._check_destructor_call_boundary(ctor)
        elif expr.args or expr.kwargs:
            raise self._type_error_cls(f"{target.name} has no __init__ accepting arguments")
        elif self._current_function_is_destructor() and self._destructor_class_has_cleanup_risk(target, set()):
            raise self._type_error_cls("__del__ cannot construct cleanup-owning values in the current exception ABI")
        expr.resolved_type = HirUnresolvedType(name=target.name)
        expr.resolved_type._field_types = getattr(target, "_field_types", {})

    def _destructor_constructor_call_is_raise_exception_payload(self, target: HirClass) -> bool:
        return (
            self._current_function_is_destructor()
            and getattr(self, "_allow_destructor_exception_constructor_call", False)
            and self._is_exception_class(target)
        )

    def _destructor_constructor_call_is_static_no_unwind(
        self,
        target: HirClass,
        ctor: HirFunction | None,
        *,
        require_current_destructor: bool = True,
    ) -> bool:
        if ctor is None:
            return False
        if require_current_destructor and not self._current_function_is_destructor():
            return False
        if self._destructor_class_has_cleanup_risk(target, set()):
            return False
        return self._destructor_target_is_static_no_unwind(ctor, set(), allow_constructor=True)

    def _single_constructor_candidate(self, target: HirClass) -> HirFunction | None:
        overloads = lookup_method_overloads(target, "__init__", self._classes)
        candidates = list(getattr(overloads, "funcs", []) or []) if overloads is not None else []
        if not candidates:
            method = getattr(target, "_method_defs", {}).get("__init__")
            return method
        if len(candidates) == 1:
            return candidates[0]
        raise self._type_error_cls(f"constructor keyword unpacking with ** for {target.name} requires an unambiguous __init__ overload")
