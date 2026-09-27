"""TypeFlow lambda and local-function responsibilities."""

from __future__ import annotations

__all__ = ["CallableLiterals"]

from collections.abc import Iterable
from dataclasses import replace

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


class CallableLiterals:
    """处理 lambda、局部函数和 callable capture metadata。"""

    def _dict_view_contained_object_ids(
        self,
        name: str,
        entries: Iterable[tuple[object, AbstractValue]],
        env: TypeEnv | None = None,
    ) -> frozenset[str]:
        if name == "keys":
            return frozenset()
        return self._values_contained_object_ids((value for _, value in entries), env)

    def _value_needs_static_tuple_fact(self, value: AbstractValue) -> bool:
        return bool(
            value.object_ids
            or value.contained_object_ids
            or value.ref_targets
            or value.local_ref_targets
            or value.callable_ids
        )

    def _tuple_const_from_values(self, values: Iterable[AbstractValue]) -> object:
        element_values = tuple(values)
        runtime_const = tuple(value.const_value for value in element_values)
        has_unknown_const = any(value is UNKNOWN_CONST for value in runtime_const)
        if has_unknown_const:
            runtime_const = UNKNOWN_CONST
        if has_unknown_const or any(
            self._value_needs_static_tuple_fact(value) for value in element_values
        ):
            return ("tuple_static", runtime_const, element_values)
        return runtime_const

    def _container_site_id(self, expr: Expr, prefix: str) -> str:
        site_key = id(expr)
        object_id = self._container_sites.get(site_key)
        if object_id is None:
            object_id = f"{prefix}{self._next_container_site}"
            self._next_container_site += 1
            self._container_sites[site_key] = object_id
        return object_id

    def _infer_lambda(
        self,
        expr: LambdaExpr,
        env: TypeEnv,
        expected_callable: TypeKey | None = None,
    ) -> AbstractValue:
        site_key = id(expr)
        callable_id = self._lambda_sites.get(site_key)
        if callable_id is None:
            callable_id = f"lambda{self._next_lambda_site}"
            self._next_lambda_site += 1
            self._lambda_sites[site_key] = callable_id
        params = self._callable_params_with_expected(expr.params, expected_callable)
        return_annotation = self._callable_return_annotation_with_expected(
            expr.return_annotation, expected_callable
        )
        function = FunctionDef(
            name=callable_id,
            params=params,
            body=tuple(expr.body),
            return_annotation=return_annotation,
            module=self.current_module,
        )
        self._lambda_defs[callable_id] = (function, env)
        captures = self._lambda_capture_names(expr)
        self._lambda_captures[callable_id] = captures
        param_types = [
            self._resolve_annotation(param.annotation) or "unknown" for param in params
        ]
        return_type = self._resolve_annotation(return_annotation) or "unknown"
        storage = f"callable[[{', '.join(param_types)}], {return_type}]"
        return AbstractValue.of_type(
            storage,
            callable_ids=(callable_id,),
            local_ref_targets=self._lambda_local_capture_targets(
                captures,
                env,
                body=expr.body,
                bound={param.name for param in params},
            ),
            contained_object_ids=self._lambda_contained_object_ids(captures, env),
            origin="lambda",
        )

    def _infer_local_function(
        self,
        expr: LocalFunctionExpr,
        env: TypeEnv,
        expected_callable: TypeKey | None = None,
    ) -> AbstractValue:
        site_key = expr.site_key if expr.site_key is not None else id(expr)
        callable_id = self._lambda_sites.get(site_key)
        if callable_id is None:
            callable_id = f"{expr.name}${self._next_lambda_site}"
            self._next_lambda_site += 1
            self._lambda_sites[site_key] = callable_id
        params = self._callable_params_with_expected(expr.params, expected_callable)
        return_annotation = self._callable_return_annotation_with_expected(
            expr.return_annotation, expected_callable
        )
        function = FunctionDef(
            name=callable_id,
            params=params,
            body=tuple(expr.body),
            return_annotation=return_annotation,
            module=self.current_module,
        )
        captures = self._local_function_capture_names(expr)
        param_types = [
            self._resolve_annotation(param.annotation) or "unknown" for param in params
        ]
        return_type = self._resolve_annotation(return_annotation) or "unknown"
        storage = f"callable[[{', '.join(param_types)}], {return_type}]"
        value = AbstractValue.of_type(
            storage,
            callable_ids=(callable_id,),
            local_ref_targets=self._lambda_local_capture_targets(
                captures,
                env,
                body=expr.body,
                bound={expr.name, *(param.name for param in params)},
            ),
            contained_object_ids=self._lambda_contained_object_ids(captures, env),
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
        self._lambda_defs[callable_id] = (function, captured_env)
        self._lambda_captures[callable_id] = captures
        return value

    def _callable_params_with_expected(
        self,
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
        self,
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

    def _lambda_capture_names(self, expr: LambdaExpr) -> frozenset[str]:
        bound = {param.name for param in expr.params}
        return free_names_in_statements(expr.body, bound=bound)

    def _local_function_capture_names(self, expr: LocalFunctionExpr) -> frozenset[str]:
        bound = {expr.name, *(param.name for param in expr.params)}
        return free_names_in_statements(expr.body, bound=bound)

    def _lambda_local_capture_targets(
        self,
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
