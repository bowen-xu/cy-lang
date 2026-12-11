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
    """Declare the minimal external semantic capabilities required by function inference."""

    def function_inference_state(self) -> TypeInferenceState:
        """Return the current function-level inference state."""
        ...

    def function_inference_module_session(self) -> TypeInferenceModuleSession:
        """Return the current module-level inference state."""
        ...

    def function_inference_module(self) -> HirModule | None:
        """Return the root module currently being inferred."""
        ...

    def function_inference_module_assigned(self) -> set[str]:
        """Return module-level definitely assigned names."""
        ...

    def function_inference_inferred_functions(self) -> set[int]:
        """Return the identity set of completed function inferences."""
        ...

    def function_inference_replace_inferred_functions(self, value: set[int]) -> None:
        """Replace the identity set of completed function inferences."""
        ...

    def function_inference_inferring_functions(self) -> set[int]:
        """Return the identity set of in-progress function inferences."""
        ...

    def function_inference_replace_inferring_functions(self, value: set[int]) -> None:
        """Replace the identity set of in-progress function inferences."""
        ...

    def function_inference_resolve_type(self, typ: HirType | None) -> HirType | None:
        """Resolve types in a function signature."""
        ...

    def function_inference_check_assignable(
        self, declared: HirType, inferred: HirType
    ) -> None:
        """Check assignability of default arguments."""
        ...

    def function_inference_coerce_argument_expr(
        self, expr: HirExpression, expected_type: HirType
    ) -> HirExpression:
        """Transform function default argument expressions."""
        ...

    def function_inference_coerce_protocol_value(
        self, expected_type: HirType, expr: HirExpression
    ) -> HirExpression:
        """Transform protocol default argument values."""
        ...

    def function_inference_has_class_constraints(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Return whether the function has class constraint parameters."""
        ...

    def function_inference_has_duck_params(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Return whether the function has duck parameters."""
        ...

    def function_inference_has_kwargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Return whether the function has kwargs parameters."""
        ...

    def function_inference_has_union_params(self, func: HirFunction) -> bool:
        """Return whether the function has union parameters."""
        ...

    def function_inference_has_varargs(
        self, func: HirFunction, *, skip_self: bool = False
    ) -> bool:
        """Return whether the function has varargs parameters."""
        ...

    def function_inference_infer_expr(self, expr: HirExpression) -> None:
        """Infer expressions in a function body."""
        ...

    def function_inference_infer_stmt(self, stmt: HirStatement) -> None:
        """Infer statements in a function body."""
        ...

    def function_inference_is_protocol_type(self, typ: HirType) -> bool:
        """Check whether a function signature type is a protocol."""
        ...

    def function_inference_protocol_storage_type(self, typ: HirType) -> HirType:
        """Return the protocol storage type."""
        ...

    def function_inference_resolve_class_value_param_assign(
        self, func: HirFunction
    ) -> None:
        """Resolve assignment to a class-value parameter."""
        ...

    def function_inference_stmt_stops_current_flow(
        self, stmt: HirStatement
    ) -> bool:
        """Check whether a statement terminates the current flow."""
        ...

    def function_inference_storage_type_context(self, typ: HirType) -> HirType:
        """Return the storage context type."""
        ...

    def function_inference_type_error_cls(self) -> type[Exception]:
        """Return the type error class for function inference."""
        ...


class FunctionInferenceAnalyzer(FunctionInferenceMixin):
    """Responsibility closure owning inference for function bodies, parameters, and return ABI contexts."""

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
        """Infer a function."""

        self._infer_function(func)

    def ensure_function_inferred(self, func: HirFunction) -> None:
        """Ensure that a function has completed inference."""

        self._ensure_function_inferred(func)

    def function_effective_return_type(self, func: HirFunction) -> HirType | None:
        """Return the effective return type of a function."""

        return self._function_effective_return_type(func)

    def function_uses_closed_return_abi(self, func: HirFunction) -> bool:
        """Check whether a function uses the closed return ABI."""

        return self._function_uses_closed_return_abi(func)
