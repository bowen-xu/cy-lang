"""TypeFlow function registration and specialization-key responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

__all__ = ["FunctionKeyAnalysis"]

from dataclasses import replace

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import NOT_CREF_PARAM
from typeflow.engine_model import TypeFlowError
from typeflow.functions import (
    EffectSet,
    FunctionDef,
    FunctionKey,
    FunctionParam,
)
from typeflow.lvalue_analysis import is_potential_lvalue_expression
from typeflow.model import (
    Expr,
    RefOf,
    SliceExpr,
)
from typeflow.type_key_analysis import type_key_contains_named_generic
from typeflow.types import (
    TypeAliasResolver,
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _FunctionKeyAnalysisHost(Protocol):
    """function registration/specialization key 分析所需的最小宿主契约。"""

    type_resolver: TypeAliasResolver
    current_module: str | None
    functions: dict[str, list[FunctionDef]]
    _static_callable_const_depth: int
    max_static_iter_entries: int
    _generic_specializations: dict[tuple[object, ...], set[tuple[object, ...]]]
    max_generic_specializations: int

    _resolve_import_alias_type: Callable[[TypeKey], TypeKey]
    _narrow_type_set_to_annotation: Callable[[TypeSet, str], TypeSet]
    _infer_ref_of: Callable[..., AbstractValue]
    _effective_param_annotation: Callable[..., str | None]
    _annotation_contains_generic: Callable[[str, set[str]], bool]
    _bind_generic_annotation: Callable[..., bool]
    _coerce_ref_param_upcast: Callable[..., AbstractValue | None]
    _coerce_numeric_value_to_declared_primitive: Callable[..., AbstractValue | None]
    _annotation_members: Callable[[str], tuple[TypeKey, ...]]
    _coerce_empty_unknown_dict_to_declared_storage: Callable[..., AbstractValue | None]
    _value_assignable_to_storage: Callable[..., bool]
    _coerce_value_for_declared_storage: Callable[..., AbstractValue]
    _coerce_type_object_to_declared_storage: Callable[..., AbstractValue | None]
    _type_set_assignable_to: Callable[[TypeSet, str], bool]

    def _is_heap_annotation(self, annotation: str) -> bool: ...

    def _effect_subset(self, actual: EffectSet, allowed: EffectSet) -> bool: ...

    def _signature_accepts_all_required_arities(
        self,
        implementation: tuple[FunctionParam, ...],
        requirement: tuple[FunctionParam, ...],
    ) -> bool: ...

    def _accepted_positional_arity_range(
        self, params: tuple[FunctionParam, ...]
    ) -> tuple[int, int]: ...

    def _register_function(self, name: str, function: FunctionDef) -> None: ...

    def _function_key(
        self, function: FunctionDef, args: list[AbstractValue]
    ) -> FunctionKey: ...

    def _arg_storage_signature(self, args: list[AbstractValue]) -> tuple[str, ...]: ...

    def _param_signature_item(self, param: FunctionParam) -> str | None: ...

    def _arg_static_signature(
        self, function: FunctionDef, args: list[AbstractValue]
    ) -> tuple[str, ...]: ...

    def _preserve_param_const(
        self, param: FunctionParam, arg: AbstractValue
    ) -> bool: ...

    def _is_static_scalar_param_const(self, value: object) -> bool: ...

    def _param_const_value(
        self, param: FunctionParam, param_annotation: str | None, arg: AbstractValue
    ) -> object: ...

    def _static_array_slot_const_for_param(self, pattern: TypeKey) -> object: ...

    def _is_param_ref_boundary(
        self, annotation: str | None, arg: AbstractValue
    ) -> bool: ...

    def _static_const_signature(self, value: object) -> str: ...

    def _record_generic_specialization(
        self, *args: object, **kwargs: object
    ) -> None: ...

    def _narrow_or_bind_args_for_params(
        self, *args: object, **kwargs: object
    ) -> list[AbstractValue] | None: ...

    def _autobind_cref_param_arg(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _cref_param_target_annotation(
        self, function: FunctionDef, annotation: str
    ) -> object: ...

    def _narrow_args_for_params(
        self, *args: object, **kwargs: object
    ) -> list[AbstractValue] | None: ...

    def _narrow_args_for_params_in_current_module(
        self, *args: object, **kwargs: object
    ) -> list[AbstractValue] | None: ...


class FunctionKeyAnalysis:
    """构造函数注册、参数签名和泛型 specialization key。"""

    current_module: str | None = None

    def _is_heap_annotation(self: _FunctionKeyAnalysisHost, annotation: str) -> bool:
        try:
            typ = self._resolve_import_alias_type(
                self.type_resolver.resolve(annotation, module=self.current_module)
            )
        except ValueError:
            return False
        if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            return any(self._is_heap_annotation(str(member)) for member in typ.args)
        return typ.kind in {
            TypeKind.CLASS,
            TypeKind.LIST,
            TypeKind.DICT,
            TypeKind.SET,
            TypeKind.ARRAY,
        }

    def _effect_subset(
        self: _FunctionKeyAnalysisHost, actual: EffectSet, allowed: EffectSet
    ) -> bool:
        if not actual.mutates_params <= allowed.mutates_params:
            return False
        if not actual.escapes_params <= allowed.escapes_params:
            return False
        if not actual.consumes_params <= allowed.consumes_params:
            return False
        if not actual.deletes_params <= allowed.deletes_params:
            return False
        return not actual.raises_stop_iteration or allowed.raises_stop_iteration

    def _signature_accepts_all_required_arities(
        self: _FunctionKeyAnalysisHost,
        implementation: tuple[FunctionParam, ...],
        requirement: tuple[FunctionParam, ...],
    ) -> bool:
        impl_min, impl_max = self._accepted_positional_arity_range(implementation)
        req_min, req_max = self._accepted_positional_arity_range(requirement)
        return impl_min <= req_min and impl_max >= req_max

    def _accepted_positional_arity_range(
        self: _FunctionKeyAnalysisHost, params: tuple[FunctionParam, ...]
    ) -> tuple[int, int]:
        required = sum(
            1
            for param in params
            if not param.is_args and not param.is_kwargs and param.default is None
        )
        if any(param.is_args for param in params):
            return required, 1_000_000
        positional = sum(1 for param in params if not param.is_kwargs)
        return required, positional

    def _register_function(
        self: _FunctionKeyAnalysisHost, name: str, function: FunctionDef
    ) -> None:
        self.functions.setdefault(name, []).append(function)

    def _function_key(
        self: _FunctionKeyAnalysisHost, function: FunctionDef, args: list[AbstractValue]
    ) -> FunctionKey:
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            return FunctionKey(
                name=function.name,
                arg_storage_types=self._arg_storage_signature(args),
                module=function.module,
                param_signature=tuple(
                    self._param_signature_item(param) for param in function.params
                ),
                arg_static_values=self._arg_static_signature(function, args),
            )
        finally:
            self.current_module = previous_module

    def _arg_storage_signature(
        self: _FunctionKeyAnalysisHost, args: list[AbstractValue]
    ) -> tuple[str, ...]:
        return tuple(arg.storage_type or arg.type_set.to_storage_type() for arg in args)

    def _param_signature_item(
        self: _FunctionKeyAnalysisHost, param: FunctionParam
    ) -> str | None:
        if not param.is_args and not param.is_kwargs:
            return param.annotation
        prefix = "*" if param.is_args else "**"
        return f"{prefix}{param.name}:{param.annotation or ''}"

    def _arg_static_signature(
        self: _FunctionKeyAnalysisHost, function: FunctionDef, args: list[AbstractValue]
    ) -> tuple[str, ...]:
        return tuple(
            self._static_const_signature(arg.const_value)
            if self._preserve_param_const(param, arg)
            else ""
            for param, arg in zip(function.params, args, strict=False)
        )

    def _preserve_param_const(
        self: _FunctionKeyAnalysisHost, param: FunctionParam, arg: AbstractValue
    ) -> bool:
        if arg.const_value is UNKNOWN_CONST or param.annotation is None:
            return False
        if param.is_args or param.is_kwargs:
            return isinstance(arg.const_value, tuple)
        try:
            pattern = self._resolve_import_alias_type(
                self.type_resolver.resolve(param.annotation, module=self.current_module)
            )
        except (TypeFlowError, ValueError):
            return False
        if pattern == parse_type("slice") and isinstance(arg.const_value, SliceExpr):
            return True
        if self._is_static_scalar_param_const(arg.const_value):
            narrowed = self._narrow_type_set_to_annotation(arg.type_set, str(pattern))
            if (
                self._static_callable_const_depth
                and pattern.kind == TypeKind.PRIMITIVE
                and not narrowed.is_bottom
                and narrowed == arg.type_set
            ):
                return True
            if (
                pattern.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
                and not narrowed.is_bottom
                and narrowed == arg.type_set
            ):
                return True
        return pattern.kind == TypeKind.CREF and bool(pattern.args)

    def _is_static_scalar_param_const(
        self: _FunctionKeyAnalysisHost, value: object
    ) -> bool:
        if isinstance(value, bool):
            return True
        if isinstance(value, int) and not isinstance(value, bool):
            return True
        return isinstance(value, (float, str)) or value is None

    def _param_const_value(
        self: _FunctionKeyAnalysisHost,
        param: FunctionParam,
        param_annotation: str | None,
        arg: AbstractValue,
    ) -> object:
        if self._preserve_param_const(param, arg):
            return arg.const_value
        if param_annotation is None:
            return UNKNOWN_CONST
        try:
            pattern = self._resolve_import_alias_type(
                self.type_resolver.resolve(param_annotation, module=self.current_module)
            )
        except (TypeFlowError, ValueError):
            return UNKNOWN_CONST
        return self._static_array_slot_const_for_param(pattern)

    def _static_array_slot_const_for_param(
        self: _FunctionKeyAnalysisHost, pattern: TypeKey
    ) -> object:
        target = pattern
        if pattern.kind == TypeKind.CREF and pattern.args:
            target = pattern.args[0]
        if target.kind != TypeKind.ARRAY or len(target.args) != 1:
            return UNKNOWN_CONST
        try:
            size = int(target.name) if target.name is not None else None
        except ValueError:
            return UNKNOWN_CONST
        if size is None or size < 0 or size > self.max_static_iter_entries:
            return UNKNOWN_CONST
        element_type = target.args[0]
        element_set = TypeSet.from_iterable(
            type_members_from_storage_type(element_type)
        )
        return tuple(
            AbstractValue.from_type_set(
                element_set,
                storage_type=str(element_type),
                origin="array parameter slot",
            )
            for _ in range(size)
        )

    def _is_param_ref_boundary(
        self: _FunctionKeyAnalysisHost, annotation: str | None, arg: AbstractValue
    ) -> bool:
        if annotation is not None:
            try:
                pattern = parse_type(annotation)
            except ValueError:
                pattern = None
            if pattern is not None and pattern.kind in {
                TypeKind.REF,
                TypeKind.CREF,
                TypeKind.VREF,
                TypeKind.UREF,
            }:
                return True
        if arg.type_set.is_top:
            return False
        return any(
            member.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF}
            for member in arg.type_set.members
        )

    def _static_const_signature(self: _FunctionKeyAnalysisHost, value: object) -> str:
        if value is UNKNOWN_CONST:
            return ""
        if isinstance(value, AbstractValue):
            storage_type = value.type_set.to_storage_type()
            const_signature = self._static_const_signature(value.const_value)
            return f"{storage_type}:{const_signature}"
        if isinstance(value, tuple):
            return (
                "("
                + ",".join(self._static_const_signature(item) for item in value)
                + ")"
            )
        return repr(value)

    def _record_generic_specialization(
        self: _FunctionKeyAnalysisHost,
        function: FunctionDef,
        specialized: FunctionDef,
        args: list[AbstractValue],
        *,
        owner_name: str | None = None,
    ) -> None:
        if not function.type_params:
            return
        display_name = owner_name or function.name
        owner_key = (
            function.module,
            display_name,
            function.type_params,
            tuple(self._param_signature_item(param) for param in function.params),
            function.return_annotation,
        )
        specialization_key = (
            tuple(arg.type_set.to_storage_type() for arg in args),
            tuple(param.annotation for param in specialized.params),
            specialized.return_annotation,
        )
        seen = self._generic_specializations.setdefault(owner_key, set())
        if specialization_key in seen:
            return
        if len(seen) >= self.max_generic_specializations:
            raise TypeFlowError(
                f"generic specialization limit exceeded for '{display_name}' "
                f"(limit {self.max_generic_specializations})"
            )
        seen.add(specialization_key)

    def _narrow_or_bind_args_for_params(
        self: _FunctionKeyAnalysisHost,
        function: FunctionDef,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr | None, ...] | None,
        env: TypeEnv | None,
    ) -> list[AbstractValue] | None:
        if arg_exprs is None or env is None:
            return self._narrow_args_for_params(function, args)
        if len(args) != len(arg_exprs):
            return None
        prepared: list[AbstractValue] = []
        for param, arg, arg_expr in zip(function.params, args, arg_exprs, strict=True):
            if arg_expr is not None:
                bound = self._autobind_cref_param_arg(
                    function, param, arg, arg_expr, env
                )
                if bound is not None:
                    prepared.append(bound)
                    continue
            prepared.append(arg)
        return self._narrow_args_for_params(function, prepared)

    def _autobind_cref_param_arg(
        self: _FunctionKeyAnalysisHost,
        function: FunctionDef,
        param: FunctionParam,
        arg: AbstractValue,
        arg_expr: Expr,
        env: TypeEnv,
    ) -> AbstractValue | None:
        if param.annotation is None or arg.type_set.is_top:
            return None
        if not self._narrow_type_set_to_annotation(
            arg.type_set, param.annotation
        ).is_bottom:
            return None
        target_type = self._cref_param_target_annotation(function, param.annotation)
        if target_type is NOT_CREF_PARAM:
            return None
        if not is_potential_lvalue_expression(arg_expr):
            return None
        try:
            bound = self._infer_ref_of(
                RefOf(
                    arg_expr,
                    kind="cref",
                    target_type=None if target_type is None else str(target_type),
                ),
                env,
            )
            return replace(bound, ref_targets=frozenset())
        except TypeFlowError as exc:
            message = str(exc)
            if (
                "cannot assign" in message
                or "reference target" in message
                or "indexed reference target is not addressable" in message
            ):
                return None
            raise

    def _cref_param_target_annotation(
        self: _FunctionKeyAnalysisHost, function: FunctionDef, annotation: str
    ) -> object:
        try:
            pattern = self._resolve_import_alias_type(
                self.type_resolver.resolve(annotation, module=self.current_module)
            )
        except (TypeFlowError, ValueError):
            return NOT_CREF_PARAM
        if pattern.kind != TypeKind.CREF or not pattern.args:
            return NOT_CREF_PARAM
        type_params = set(function.type_params)
        if type_params and type_key_contains_named_generic(
            pattern.args[0], type_params
        ):
            return None
        return pattern.args[0]

    def _narrow_args_for_params(
        self: _FunctionKeyAnalysisHost,
        function: FunctionDef,
        args: list[AbstractValue],
        *,
        allow_owned_to_ref: bool = False,
    ) -> list[AbstractValue] | None:
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            return self._narrow_args_for_params_in_current_module(
                function,
                args,
                allow_owned_to_ref=allow_owned_to_ref,
            )
        finally:
            self.current_module = previous_module

    def _narrow_args_for_params_in_current_module(
        self: _FunctionKeyAnalysisHost,
        function: FunctionDef,
        args: list[AbstractValue],
        *,
        allow_owned_to_ref: bool = False,
    ) -> list[AbstractValue] | None:
        if len(args) != len(function.params):
            return None
        type_params = set(function.type_params)
        generic_bindings: dict[str, TypeSet] = {}
        invariant_generic_bindings: set[str] = set()
        narrowed: list[AbstractValue] = []
        for param, arg in zip(function.params, args, strict=True):
            param_annotation = self._effective_param_annotation(param, arg)
            if param_annotation is None or arg.type_set.is_top:
                narrowed.append(arg)
                continue
            if type_params and self._annotation_contains_generic(
                param_annotation, type_params
            ):
                pattern = self._resolve_import_alias_type(
                    self.type_resolver.resolve(
                        param_annotation, module=self.current_module
                    )
                )
                if not self._bind_generic_annotation(
                    pattern,
                    arg.type_set,
                    type_params,
                    generic_bindings,
                    invariant_generic_bindings,
                ):
                    return None
                narrowed.append(arg)
                continue
            narrowed_set = self._narrow_type_set_to_annotation(
                arg.type_set, param_annotation
            )
            if narrowed_set.is_bottom:
                ref_upcast = self._coerce_ref_param_upcast(arg, param_annotation)
                if ref_upcast is not None:
                    narrowed.append(ref_upcast)
                    continue
                numeric = self._coerce_numeric_value_to_declared_primitive(
                    self._annotation_members(param_annotation),
                    arg,
                )
                if numeric is not None:
                    narrowed.append(numeric)
                    continue
                empty_dict = self._coerce_empty_unknown_dict_to_declared_storage(
                    param_annotation, arg
                )
                if empty_dict is not None:
                    narrowed.append(empty_dict)
                    continue
                if allow_owned_to_ref and self._value_assignable_to_storage(
                    arg, param_annotation
                ):
                    narrowed.append(
                        self._coerce_value_for_declared_storage(param_annotation, arg)
                    )
                    continue
                return None
            type_object_coercion = self._coerce_type_object_to_declared_storage(
                param_annotation, arg
            )
            if type_object_coercion is not None:
                narrowed.append(type_object_coercion)
                continue
            narrowed.append(
                arg.with_type_set(narrowed_set, origin=f"overload {function.name}")
            )
        for generic_name, bound in function.type_param_bounds.items():
            binding = generic_bindings.get(generic_name)
            if binding is not None and not self._type_set_assignable_to(binding, bound):
                return None
        return narrowed
