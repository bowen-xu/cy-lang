"""Expected-type inference responsibility for TypeFlow method calls."""

from __future__ import annotations

__all__ = ["ExpectedMethodCallAnalysis"]

from collections.abc import Callable
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.model import (
    Expr,
    MethodCall,
)
from typeflow.types import (
    TypeAliasResolver,
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _ExpectedMethodCallHost(Protocol):
    """Minimal host collaboration contract required for method-call expected-type analysis."""

    max_variant_members: int
    current_module: str | None = None
    type_resolver: TypeAliasResolver
    _infer_expr_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _method_call_surface_receiver: Callable[..., AbstractValue]
    _method_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _has_any_call_expected_annotation: Callable[..., bool]
    _infer_call_parts_for_statement: Callable[
        ...,
        tuple[
            list[AbstractValue],
            tuple[Expr, ...],
            tuple[tuple[str, AbstractValue], ...],
            tuple[tuple[str, Expr], ...],
            TypeEnv,
        ],
    ]
    _infer_method_call_named: Callable[..., AbstractValue]
    _has_cref_receiver: Callable[..., bool]
    _infer_method_call_with_values: Callable[..., AbstractValue]
    _apply_method_call_effects_named: Callable[..., TypeEnv]
    _constructor_receiver_candidate_class_name: Callable[..., str | None]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _class_type_name_has_explicit_args: Callable[..., bool]
    _lookup_method_layers: Callable[
        [ClassDef, str], tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]
    ]
    _method_expects_receiver: Callable[..., bool]
    _annotation_contains_generic: Callable[..., bool]
    _annotation_members: Callable[..., tuple[TypeKey, ...]]
    _resolve_import_alias_type: Callable[..., TypeKey]
    _bind_generic_annotation: Callable[..., bool]
    _check_class_type_arg_bounds: Callable[..., None]
    _closed_class_value_name: Callable[..., str]
    _canonical_class_value_name: Callable[..., str]
    _projected_positional_arg_exprs: Callable[..., tuple[Expr, ...] | None]
    _projected_call_kwargs: Callable[..., tuple[tuple[str, Expr], ...] | None]
    _pop_receiver_expected_annotation: Callable[..., str | None]
    _dict_value_method_receiver_expected_annotation: Callable[..., str | None]
    _str_method_receiver_expected_annotation: Callable[..., str | None]
    _class_defs: Callable[..., tuple[ClassDef, ...]]
    _lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]]
    _method_return_annotation_accepts_expected: Callable[..., bool]
    _expected_dict_entry_annotations: Callable[..., tuple[str, str] | None]
    _expected_tuple_element_annotations: Callable[..., tuple[str, ...] | None]
    _expected_container_element_annotation: Callable[..., str | None]
    _expected_accepts_bool: Callable[..., bool]
    _static_expected_binding_value_for_expr: Callable[..., AbstractValue | None]
    _iter_element_storage_type: Callable[..., str]
    _expected_accepts_type: Callable[..., bool]

    _method_call_receiver_expected_annotation: Callable[..., str | None]
    _builtin_method_receiver_expected_annotation: Callable[..., str | None]
    _class_method_return_may_match_expected: Callable[..., bool]
    _dict_fromkeys_receiver_expected_annotation: Callable[..., str | None]
    _dict_view_receiver_expected_annotation: Callable[..., str | None]
    _dict_popitem_receiver_expected_annotation: Callable[..., str | None]
    _container_copy_receiver_expected_annotation: Callable[..., str | None]
    _set_relation_receiver_expected_annotation: Callable[..., str | None]
    _set_inplace_receiver_expected_annotation: Callable[..., str | None]
    _set_result_receiver_expected_annotation: Callable[..., str | None]


class ExpectedMethodCallAnalysis:
    """Infer expected types for a method receiver and arguments."""

    def _infer_method_call_for_statement_with_expected(
        self: _ExpectedMethodCallHost,
        expr: MethodCall,
        env: TypeEnv,
        expected_return: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        receiver_expected_annotation = (
            # Cross-responsibility host contract.
            self._method_call_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        surface_receiver = (
            # Cross-responsibility host contract.
            self._method_call_surface_receiver  # pyright: ignore[reportPrivateUsage]
        )
        method_expected_annotations = (
            # Cross-responsibility host contract.
            self._method_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        has_any_expected_annotation = (
            # Cross-responsibility host contract.
            self._has_any_call_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_parts = (
            # Cross-responsibility host contract.
            self._infer_call_parts_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_method_named = (
            # Cross-responsibility host contract.
            self._infer_method_call_named  # pyright: ignore[reportPrivateUsage]
        )
        has_cref_receiver = (
            # Cross-responsibility host contract.
            self._has_cref_receiver  # pyright: ignore[reportPrivateUsage]
        )
        infer_method_with_values = (
            # Cross-responsibility host contract.
            self._infer_method_call_with_values  # pyright: ignore[reportPrivateUsage]
        )
        apply_method_effects_named = (
            # Cross-responsibility host contract.
            self._apply_method_call_effects_named  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        receiver_expected = receiver_expected_annotation(expr, current, expected_return)
        if receiver_expected is not None:
            receiver, current = infer_expr_with_expected(
                expr.receiver, current, receiver_expected
            )
        else:
            receiver, current = infer_expr(expr.receiver, current)
        call_receiver = surface_receiver(receiver, current, expr.method_name)
        positional_expected, keyword_expected = method_expected_annotations(
            expr,
            call_receiver,
            current,
            expected_return=expected_return,
        )
        if not has_any_expected_annotation(positional_expected, keyword_expected):
            positional_expected, keyword_expected = None, None
        args, arg_exprs, kwargs, kwarg_exprs, current = infer_call_parts(
            expr.args,
            expr.kwargs,
            expr.kwarg_unpacks,
            current,
            positional_expected=positional_expected,
            keyword_expected=keyword_expected,
        )
        if receiver.type_set.is_top:
            value = AbstractValue.unknown(origin=f"method {expr.method_name}")
        elif kwargs:
            value = infer_method_named(
                expr,
                call_receiver,
                args,
                kwargs,
                current,
                arg_exprs,
                kwarg_exprs,
                readonly_receiver=has_cref_receiver(receiver),
                call_site=f"method:{id(expr)}",
            )
        else:
            value = infer_method_with_values(
                expr,
                call_receiver,
                args,
                current,
                arg_exprs,
                readonly_receiver=has_cref_receiver(receiver),
                call_site=f"method:{id(expr)}",
            )
        return value, apply_method_effects_named(
            expr,
            arg_exprs,
            kwarg_exprs,
            [call_receiver, *args],
            kwargs,
            current,
            call_site=f"method:{id(expr)}",
        )

    def _method_call_receiver_expected_annotation(
        self: _ExpectedMethodCallHost, expr: MethodCall, env: TypeEnv, expected: str
    ) -> str | None:
        builtin_receiver_expected = (
            # Cross-responsibility host contract.
            self._builtin_method_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        constructor_receiver_candidate = (
            # Cross-responsibility host contract.
            self._constructor_receiver_candidate_class_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_name_has_explicit_args = (
            # Cross-responsibility host contract.
            self._class_type_name_has_explicit_args  # pyright: ignore[reportPrivateUsage]
        )
        lookup_method_layers = (
            # Cross-responsibility host contract.
            self._lookup_method_layers  # pyright: ignore[reportPrivateUsage]
        )
        method_expects_receiver = (
            # Cross-responsibility host contract.
            self._method_expects_receiver  # pyright: ignore[reportPrivateUsage]
        )
        annotation_contains_generic = (
            # Cross-responsibility host contract.
            self._annotation_contains_generic  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        resolve_import_alias_type = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_type  # pyright: ignore[reportPrivateUsage]
        )
        bind_generic_annotation = (
            # Cross-responsibility host contract.
            self._bind_generic_annotation  # pyright: ignore[reportPrivateUsage]
        )
        check_class_type_arg_bounds = (
            # Cross-responsibility host contract.
            self._check_class_type_arg_bounds  # pyright: ignore[reportPrivateUsage]
        )
        closed_class_value_name = (
            # Cross-responsibility host contract.
            self._closed_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        canonical_class_value_name = (
            # Cross-responsibility host contract.
            self._canonical_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        builtin_expected = builtin_receiver_expected(expr, env, expected)
        if builtin_expected is not None:
            return builtin_expected
        class_name = constructor_receiver_candidate(expr.receiver, env)
        if class_name is None:
            return None
        class_def = lookup_class_by_name(class_name)
        if (
            class_def is None
            or not class_def.type_params
            or class_type_name_has_explicit_args(class_name, class_def)
        ):
            return None
        layers = lookup_method_layers(class_def, expr.method_name)
        if not layers:
            return None
        method_owner, methods = layers[0]
        if method_owner is not class_def or len(methods) != 1:
            return None
        method = methods[0]
        if not method_expects_receiver(method) or method.return_annotation is None:
            return None
        type_params = set(class_def.type_params)
        previous_module = self.current_module
        if method.module is not None:
            object.__setattr__(self, "current_module", method.module)
        elif class_def.module is not None:
            object.__setattr__(self, "current_module", class_def.module)
        try:
            if not annotation_contains_generic(method.return_annotation, type_params):
                return None
            expected_members = TypeSet.from_iterable(annotation_members(expected))
            pattern = resolve_import_alias_type(
                self.type_resolver.resolve(
                    method.return_annotation, module=self.current_module
                )
            )
            bindings: dict[str, TypeSet] = {}
            if not bind_generic_annotation(
                pattern, expected_members, type_params, bindings
            ):
                return None
        except (TypeFlowError, ValueError):
            return None
        finally:
            object.__setattr__(self, "current_module", previous_module)
        storage_bindings = {
            name: bindings[name].to_storage_type()
            for name in class_def.type_params
            if name in bindings
        }
        if len(storage_bindings) != len(class_def.type_params):
            return None
        try:
            check_class_type_arg_bounds(
                class_def, storage_bindings, len(class_def.type_params)
            )
        except TypeFlowError:
            return None
        return closed_class_value_name(
            canonical_class_value_name(class_name, class_def),
            class_def,
            storage_bindings,
        )

    def _builtin_method_receiver_expected_annotation(
        self: _ExpectedMethodCallHost, expr: MethodCall, env: TypeEnv, expected: str
    ) -> str | None:
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        class_method_return_may_match_expected = (
            # Cross-responsibility host contract.
            self._class_method_return_may_match_expected  # pyright: ignore[reportPrivateUsage]
        )
        dict_fromkeys_expected = (
            # Cross-responsibility host contract.
            self._dict_fromkeys_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        dict_view_expected = (
            # Cross-responsibility host contract.
            self._dict_view_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        dict_popitem_expected = (
            # Cross-responsibility host contract.
            self._dict_popitem_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        container_copy_expected = (
            # Cross-responsibility host contract.
            self._container_copy_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        pop_expected = (
            # Cross-responsibility host contract.
            self._pop_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        dict_value_method_expected = (
            # Cross-responsibility host contract.
            self._dict_value_method_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        str_method_expected = (
            # Cross-responsibility host contract.
            self._str_method_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        set_relation_expected = (
            # Cross-responsibility host contract.
            self._set_relation_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        set_inplace_expected = (
            # Cross-responsibility host contract.
            self._set_inplace_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        set_result_expected = (
            # Cross-responsibility host contract.
            self._set_result_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if class_method_return_may_match_expected(expr.method_name, expected):
            return None
        if expr.method_name == "fromkeys":
            return dict_fromkeys_expected(expected)
        if expr.method_name in {"keys", "values", "items"}:
            if projected_args or projected_kwargs:
                return None
            return dict_view_expected(expr.method_name, expected)
        if expr.method_name == "popitem":
            if projected_args or projected_kwargs:
                return None
            return dict_popitem_expected(expected)
        if expr.method_name == "copy":
            if projected_args or projected_kwargs:
                return None
            return container_copy_expected(expected)
        if expr.method_name == "pop":
            return pop_expected(expected, projected_args, projected_kwargs, env)
        if expr.method_name in {"get", "setdefault"}:
            return dict_value_method_expected(
                expected, projected_args, projected_kwargs, env
            )
        str_expected = str_method_expected(expr.method_name, expected)
        if str_expected is not None:
            return str_expected
        if expr.method_name in {"issubset", "issuperset", "isdisjoint"}:
            return set_relation_expected(
                expected, projected_args, projected_kwargs, env
            )
        if expr.method_name in {
            "intersection_update",
            "difference_update",
            "symmetric_difference_update",
        }:
            return set_inplace_expected(expected, projected_args, projected_kwargs, env)
        if expr.method_name in {
            "union",
            "intersection",
            "difference",
            "symmetric_difference",
        }:
            return set_result_expected(expected)
        return None

    def _class_method_return_may_match_expected(
        self: _ExpectedMethodCallHost, method_name: str, expected: str
    ) -> bool:
        class_defs = (
            # Cross-responsibility host contract.
            self._class_defs  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        annotation_contains_generic = (
            # Cross-responsibility host contract.
            self._annotation_contains_generic  # pyright: ignore[reportPrivateUsage]
        )
        method_return_annotation_accepts_expected = (
            # Cross-responsibility host contract.
            self._method_return_annotation_accepts_expected  # pyright: ignore[reportPrivateUsage]
        )
        for class_def in class_defs():
            type_params = set(class_def.type_params)
            for method in lookup_methods(class_def, method_name):
                if method.return_annotation is None:
                    return True
                if method.type_params or annotation_contains_generic(
                    method.return_annotation, type_params
                ):
                    return True
                previous_module = self.current_module
                if method.module is not None:
                    object.__setattr__(self, "current_module", method.module)
                elif class_def.module is not None:
                    object.__setattr__(self, "current_module", class_def.module)
                try:
                    if method_return_annotation_accepts_expected(method, expected):
                        return True
                finally:
                    object.__setattr__(self, "current_module", previous_module)
        return False

    def _dict_view_receiver_expected_annotation(
        self: _ExpectedMethodCallHost, method_name: str, expected: str
    ) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        candidates = (
            expected_type.args
            if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
            else (expected_type,)
        )
        if not candidates:
            return None
        key_types: list[TypeKey] = []
        value_types: list[TypeKey] = []
        for candidate in candidates:
            if method_name == "keys":
                if candidate.kind != TypeKind.DICT_KEYS or len(candidate.args) != 1:
                    return None
                key_types.append(candidate.args[0])
                value_types.append(parse_type("unknown"))
            elif method_name == "values":
                if candidate.kind != TypeKind.DICT_VALUES or len(candidate.args) != 1:
                    return None
                key_types.append(parse_type("unknown"))
                value_types.append(candidate.args[0])
            else:
                if candidate.kind != TypeKind.DICT_ITEMS or len(candidate.args) != 2:
                    return None
                key_types.append(candidate.args[0])
                value_types.append(candidate.args[1])
        key_expected = TypeSet.from_iterable(key_types).to_storage_type()
        value_expected = TypeSet.from_iterable(value_types).to_storage_type()
        return f"dict[{key_expected}, {value_expected}]"

    def _dict_fromkeys_receiver_expected_annotation(
        self: _ExpectedMethodCallHost, expected: str
    ) -> str | None:
        expected_dict_entry_annotations = (
            # Cross-responsibility host contract.
            self._expected_dict_entry_annotations  # pyright: ignore[reportPrivateUsage]
        )
        if expected_dict_entry_annotations(expected) is None:
            return None
        return "type[dict]"

    def _dict_popitem_receiver_expected_annotation(
        self: _ExpectedMethodCallHost, expected: str
    ) -> str | None:
        expected_tuple_element_annotations = (
            # Cross-responsibility host contract.
            self._expected_tuple_element_annotations  # pyright: ignore[reportPrivateUsage]
        )
        element_expected = expected_tuple_element_annotations(expected, 2)
        if element_expected is None:
            return None
        key_expected, value_expected = element_expected
        return f"dict[{key_expected}, {value_expected}]"

    def _set_result_receiver_expected_annotation(
        self: _ExpectedMethodCallHost, expected: str
    ) -> str | None:
        expected_container_element_annotation = (
            # Cross-responsibility host contract.
            self._expected_container_element_annotation  # pyright: ignore[reportPrivateUsage]
        )
        element_expected = expected_container_element_annotation(
            expected, {TypeKind.SET}
        )
        if element_expected is None:
            return None
        return f"set[{element_expected}]"

    def _set_relation_receiver_expected_annotation(
        self: _ExpectedMethodCallHost,
        expected: str,
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
    ) -> str | None:
        expected_accepts_bool = (
            # Cross-responsibility host contract.
            self._expected_accepts_bool  # pyright: ignore[reportPrivateUsage]
        )
        static_expected_binding_value = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-responsibility host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_bool(expected):
            return None
        if len(projected_args) + len(projected_kwargs) != 1:
            return None
        if projected_args and projected_kwargs:
            return None
        source_expr: Expr
        if projected_args:
            source_expr = projected_args[0]
        else:
            name, source_expr = projected_kwargs[0]
            if name != "iterable":
                return None
        source_value = static_expected_binding_value(source_expr, env)
        if source_value is None:
            return None
        try:
            element_storage = iter_element_storage_type(source_value)
        except TypeFlowError:
            return None
        return f"set[{element_storage}]"

    def _set_inplace_receiver_expected_annotation(
        self: _ExpectedMethodCallHost,
        expected: str,
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
    ) -> str | None:
        expected_accepts_type = (
            # Cross-responsibility host contract.
            self._expected_accepts_type  # pyright: ignore[reportPrivateUsage]
        )
        static_expected_binding_value = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-responsibility host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_type(expected, "NoneType"):
            return None
        if projected_args and projected_kwargs:
            return None
        source_exprs: tuple[Expr, ...]
        if projected_kwargs:
            if len(projected_kwargs) != 1 or projected_kwargs[0][0] != "iterable":
                return None
            source_exprs = (projected_kwargs[0][1],)
        else:
            source_exprs = projected_args
        if not source_exprs:
            return None
        element_types = TypeSet.bottom()
        for source_expr in source_exprs:
            source_value = static_expected_binding_value(source_expr, env)
            if source_value is None:
                return None
            try:
                element_types = element_types.join(
                    TypeSet.from_iterable(
                        type_members_from_storage_type(
                            iter_element_storage_type(source_value)
                        )
                    ),
                    max_members=self.max_variant_members,
                )
            except (TypeFlowError, ValueError):
                return None
        if element_types.is_top or element_types.is_bottom:
            return None
        return f"set[{element_types.to_storage_type()}]"

    def _container_copy_receiver_expected_annotation(
        self: _ExpectedMethodCallHost, expected: str
    ) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        candidates = (
            expected_type.args
            if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
            else (expected_type,)
        )
        if not candidates:
            return None
        receiver_types: list[TypeKey] = []
        for candidate in candidates:
            if candidate.kind == TypeKind.LIST and len(candidate.args) == 1:
                receiver_types.append(TypeKey(TypeKind.LIST, args=candidate.args))
                receiver_types.append(TypeKey(TypeKind.ILIST, args=candidate.args))
            elif candidate.kind in {TypeKind.DICT, TypeKind.SET} and candidate.args:
                receiver_types.append(candidate)
            else:
                return None
        return TypeSet.from_iterable(receiver_types).to_storage_type()
