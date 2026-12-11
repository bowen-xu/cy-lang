"""TypeFlow lambda and local-function responsibilities."""

from __future__ import annotations

__all__ = ["CallableLiterals"]

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol

from typeflow.capture_ref_analysis import local_ref_targets_created_by_capture
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
)
from typeflow.free_name_analysis import (
    free_names_in_statements,
)
from typeflow.functions import (
    FunctionDef,
    FunctionParam,
)
from typeflow.model import (
    Expr,
    LambdaExpr,
    LocalFunctionExpr,
    Stmt,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
)


class _CallableLiteralsHost(Protocol):
    """Minimal host collaboration contract required for lambda/local function materialization."""

    current_module: str | None
    _container_sites: dict[int, str]
    _next_container_site: int
    _lambda_sites: dict[int, str]
    _next_lambda_site: int
    _lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]]
    _lambda_captures: dict[str, frozenset[str]]

    def _values_contained_object_ids(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...

    def _resolve_annotation(self, annotation: str | None) -> str | None: ...

    def _value_needs_static_tuple_fact(self, value: AbstractValue) -> bool: ...

    def _tuple_const_from_values(self, values: Iterable[AbstractValue]) -> object: ...

    def _callable_params_with_expected(
        self,
        params: tuple[FunctionParam, ...],
        expected_callable: TypeKey | None,
    ) -> tuple[FunctionParam, ...]: ...

    def _callable_return_annotation_with_expected(
        self,
        return_annotation: str | None,
        expected_callable: TypeKey | None,
    ) -> str | None: ...

    def _lambda_capture_names(self, expr: LambdaExpr) -> frozenset[str]: ...

    def _local_function_capture_names(
        self, expr: LocalFunctionExpr
    ) -> frozenset[str]: ...

    def _lambda_local_capture_targets(
        self,
        captures: frozenset[str],
        env: TypeEnv,
        *,
        body: tuple[Stmt, ...] = (),
        bound: set[str] | None = None,
    ) -> frozenset[str]: ...

    def _lambda_contained_object_ids(
        self, captures: frozenset[str], env: TypeEnv
    ) -> frozenset[str]: ...


class CallableLiterals:
    """Handle lambdas, local functions, and callable capture metadata."""

    _next_container_site: int = 0
    _next_lambda_site: int = 0

    def _dict_view_contained_object_ids(
        self: _CallableLiteralsHost,
        name: str,
        entries: Iterable[tuple[object, AbstractValue]],
        env: TypeEnv | None = None,
    ) -> frozenset[str]:
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        if name == "keys":
            return frozenset()
        return values_contained_object_ids((value for _, value in entries), env)

    def _value_needs_static_tuple_fact(
        self: _CallableLiteralsHost, value: AbstractValue
    ) -> bool:
        return bool(
            value.object_ids
            or value.contained_object_ids
            or value.ref_targets
            or value.local_ref_targets
            or value.callable_ids
        )

    def _tuple_const_from_values(
        self: _CallableLiteralsHost, values: Iterable[AbstractValue]
    ) -> object:
        value_needs_static_tuple_fact = (
            # Cross-responsibility host contract.
            self._value_needs_static_tuple_fact  # pyright: ignore[reportPrivateUsage]
        )
        element_values = tuple(values)
        runtime_const = tuple(value.const_value for value in element_values)
        has_unknown_const = any(value is UNKNOWN_CONST for value in runtime_const)
        if has_unknown_const:
            runtime_const = UNKNOWN_CONST
        if has_unknown_const or any(
            value_needs_static_tuple_fact(value) for value in element_values
        ):
            return ("tuple_static", runtime_const, element_values)
        return runtime_const

    def _container_site_id(self: _CallableLiteralsHost, expr: Expr, prefix: str) -> str:
        container_sites = (
            # Cross-responsibility host contract.
            self._container_sites  # pyright: ignore[reportPrivateUsage]
        )
        next_container_site = (
            # Cross-responsibility host contract.
            self._next_container_site  # pyright: ignore[reportPrivateUsage]
        )
        site_key = id(expr)
        object_id = container_sites.get(site_key)
        if object_id is None:
            object_id = f"{prefix}{next_container_site}"
            object.__setattr__(self, "_next_container_site", next_container_site + 1)
            container_sites[site_key] = object_id
        return object_id

    def _infer_lambda(
        self: _CallableLiteralsHost,
        expr: LambdaExpr,
        env: TypeEnv,
        expected_callable: TypeKey | None = None,
    ) -> AbstractValue:
        lambda_sites = (
            # Cross-responsibility host contract.
            self._lambda_sites  # pyright: ignore[reportPrivateUsage]
        )
        next_lambda_site = (
            # Cross-responsibility host contract.
            self._next_lambda_site  # pyright: ignore[reportPrivateUsage]
        )
        callable_params_with_expected = (
            # Cross-responsibility host contract.
            self._callable_params_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        callable_return_annotation_with_expected = (
            # Cross-responsibility host contract.
            self._callable_return_annotation_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        lambda_defs = (
            # Cross-responsibility host contract.
            self._lambda_defs  # pyright: ignore[reportPrivateUsage]
        )
        lambda_captures = (
            # Cross-responsibility host contract.
            self._lambda_captures  # pyright: ignore[reportPrivateUsage]
        )
        lambda_capture_names = (
            # Cross-responsibility host contract.
            self._lambda_capture_names  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        lambda_local_capture_targets = (
            # Cross-responsibility host contract.
            self._lambda_local_capture_targets  # pyright: ignore[reportPrivateUsage]
        )
        lambda_contained_object_ids = (
            # Cross-responsibility host contract.
            self._lambda_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        site_key = id(expr)
        callable_id = lambda_sites.get(site_key)
        if callable_id is None:
            callable_id = f"lambda{next_lambda_site}"
            object.__setattr__(self, "_next_lambda_site", next_lambda_site + 1)
            lambda_sites[site_key] = callable_id
        params = callable_params_with_expected(expr.params, expected_callable)
        return_annotation = callable_return_annotation_with_expected(
            expr.return_annotation, expected_callable
        )
        function = FunctionDef(
            name=callable_id,
            params=params,
            body=tuple(expr.body),
            return_annotation=return_annotation,
            module=self.current_module,
        )
        lambda_defs[callable_id] = (function, env)
        captures = lambda_capture_names(expr)
        lambda_captures[callable_id] = captures
        param_types = [
            resolve_annotation(param.annotation) or "unknown" for param in params
        ]
        return_type = resolve_annotation(return_annotation) or "unknown"
        storage = f"callable[[{', '.join(param_types)}], {return_type}]"
        return AbstractValue.of_type(
            storage,
            callable_ids=(callable_id,),
            local_ref_targets=lambda_local_capture_targets(
                captures,
                env,
                body=expr.body,
                bound={param.name for param in params},
            ),
            contained_object_ids=lambda_contained_object_ids(captures, env),
            origin="lambda",
        )

    def _infer_local_function(
        self: _CallableLiteralsHost,
        expr: LocalFunctionExpr,
        env: TypeEnv,
        expected_callable: TypeKey | None = None,
    ) -> AbstractValue:
        lambda_sites = (
            # Cross-responsibility host contract.
            self._lambda_sites  # pyright: ignore[reportPrivateUsage]
        )
        next_lambda_site = (
            # Cross-responsibility host contract.
            self._next_lambda_site  # pyright: ignore[reportPrivateUsage]
        )
        callable_params_with_expected = (
            # Cross-responsibility host contract.
            self._callable_params_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        callable_return_annotation_with_expected = (
            # Cross-responsibility host contract.
            self._callable_return_annotation_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        lambda_local_capture_targets = (
            # Cross-responsibility host contract.
            self._lambda_local_capture_targets  # pyright: ignore[reportPrivateUsage]
        )
        lambda_contained_object_ids = (
            # Cross-responsibility host contract.
            self._lambda_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        lambda_defs = (
            # Cross-responsibility host contract.
            self._lambda_defs  # pyright: ignore[reportPrivateUsage]
        )
        lambda_captures = (
            # Cross-responsibility host contract.
            self._lambda_captures  # pyright: ignore[reportPrivateUsage]
        )
        local_function_capture_names = (
            # Cross-responsibility host contract.
            self._local_function_capture_names  # pyright: ignore[reportPrivateUsage]
        )
        site_key = expr.site_key if isinstance(expr.site_key, int) else id(expr)
        callable_id = lambda_sites.get(site_key)
        if callable_id is None:
            callable_id = f"{expr.name}${next_lambda_site}"
            object.__setattr__(self, "_next_lambda_site", next_lambda_site + 1)
            lambda_sites[site_key] = callable_id
        params = callable_params_with_expected(expr.params, expected_callable)
        return_annotation = callable_return_annotation_with_expected(
            expr.return_annotation, expected_callable
        )
        function = FunctionDef(
            name=callable_id,
            params=params,
            body=tuple(expr.body),
            return_annotation=return_annotation,
            module=self.current_module,
        )
        captures = local_function_capture_names(expr)
        param_types = [
            resolve_annotation(param.annotation) or "unknown" for param in params
        ]
        return_type = resolve_annotation(return_annotation) or "unknown"
        storage = f"callable[[{', '.join(param_types)}], {return_type}]"
        value = AbstractValue.of_type(
            storage,
            callable_ids=(callable_id,),
            local_ref_targets=lambda_local_capture_targets(
                captures,
                env,
                body=expr.body,
                bound={expr.name, *(param.name for param in params)},
            ),
            contained_object_ids=lambda_contained_object_ids(captures, env),
            origin=f"local function {expr.name}",
        )
        captured_env = env.assign(
            expr.name,
            value,
            declared_type=storage,
            storage_type=storage,
            initialized=True,
            scope="local",
        )
        lambda_defs[callable_id] = (function, captured_env)
        lambda_captures[callable_id] = captures
        return value

    def _callable_params_with_expected(
        self: _CallableLiteralsHost,
        params: tuple[FunctionParam, ...],
        expected_callable: TypeKey | None,
    ) -> tuple[FunctionParam, ...]:
        if (
            expected_callable is None
            or expected_callable.kind != TypeKind.CALLABLE
            or not expected_callable.args
        ):
            return tuple(params)
        expected_params = expected_callable.args[:-1]
        if len(expected_params) != len(params):
            return tuple(params)
        return tuple(
            param
            if param.annotation is not None
            else replace(param, annotation=str(expected_param))
            for param, expected_param in zip(params, expected_params, strict=True)
        )

    def _callable_return_annotation_with_expected(
        self: _CallableLiteralsHost,
        return_annotation: str | None,
        expected_callable: TypeKey | None,
    ) -> str | None:
        if return_annotation is not None:
            return return_annotation
        if (
            expected_callable is None
            or expected_callable.kind != TypeKind.CALLABLE
            or not expected_callable.args
        ):
            return None
        expected_return = expected_callable.args[-1]
        if expected_return.kind == TypeKind.UNKNOWN:
            return None
        return str(expected_return)

    def _lambda_capture_names(
        self: _CallableLiteralsHost, expr: LambdaExpr
    ) -> frozenset[str]:
        bound = {param.name for param in expr.params}
        return free_names_in_statements(expr.body, bound=bound)

    def _local_function_capture_names(
        self: _CallableLiteralsHost, expr: LocalFunctionExpr
    ) -> frozenset[str]:
        bound = {expr.name, *(param.name for param in expr.params)}
        return free_names_in_statements(expr.body, bound=bound)

    def _lambda_local_capture_targets(
        self: _CallableLiteralsHost,
        captures: frozenset[str],
        env: TypeEnv,
        *,
        body: tuple[Stmt, ...] = (),
        bound: set[str] | None = None,
    ) -> frozenset[str]:
        targets: set[str] = set()
        for name in captures:
            binding = env.lookup(name)
            if (
                binding is None
                or not binding.initialized
                or binding.deleted
                or binding.moved
            ):
                continue
            targets.update(env.value_local_ref_targets(binding.value))
        if body:
            targets.update(
                local_ref_targets_created_by_capture(
                    body,
                    captures,
                    env.lookup,
                    bound=set(bound or ()),
                )
            )
        return frozenset(targets)
