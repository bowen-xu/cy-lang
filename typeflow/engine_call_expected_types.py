"""TypeFlow constructor and method expected-type responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

__all__ = ["CallExpectedTypes"]

from collections.abc import Iterable

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.functions import FunctionDef
from typeflow.model import (
    Call,
    DictLiteral,
    Expr,
    ListLiteral,
    MethodCall,
    NewObject,
    SetLiteral,
    StarArg,
    TupleLiteral,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _CallExpectedTypesHost(Protocol):
    """Declare the minimal host interface required for constructor/method expected-type analysis."""

    _expected_container_element_annotation: Callable[..., str | None]
    _expected_tuple_element_annotations: Callable[..., tuple[str, ...] | None]
    _projected_positional_arg_exprs: Callable[..., tuple[Expr, ...] | None]
    _projected_call_kwargs: Callable[..., tuple[tuple[str, Expr], ...] | None]
    _projected_positional_arg_count: Callable[..., int | None]
    _resolve_function_lookup: Callable[..., str | None]
    functions: dict[str, tuple[FunctionDef, ...]]
    _call_layout_expected_annotations: Callable[
        ...,
        tuple[tuple[str | None, ...], dict[str, str | None]] | None,
    ]
    _type_object_call_target: Callable[..., AbstractValue | None]
    _type_object_constructible_class_names: Callable[..., tuple[str, ...]]
    _new_object_expr_with_expected_class: Callable[..., NewObject | None]
    _resolve_import_alias_name: Callable[..., str]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _canonical_class_value_name: Callable[..., str]
    _class_type_arg_bindings: Callable[..., dict[str, str]]
    _lookup_methods: Callable[..., tuple[FunctionDef, ...]]
    _substitute_function_annotations: Callable[..., FunctionDef]
    _method_receiver_dispatch_types: Callable[..., tuple[TypeKey, ...]]
    _dispatch_classes_for_type: Callable[..., tuple[ClassDef, ...]]
    _lookup_method_layers: Callable[
        ..., tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]
    ]
    _substitute_method_for_receiver_type: Callable[..., FunctionDef]
    _method_expects_receiver: Callable[..., bool]
    _receiver_has_only_dict_types: Callable[..., bool]
    _dict_update_method_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _is_dict_type_object_value: Callable[..., bool]
    _dict_fromkeys_method_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _receiver_has_only_str_types: Callable[..., bool]
    _single_iterable_source_method_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _receiver_has_only_list_types: Callable[..., bool]
    _iterable_source_method_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _receiver_has_only_set_types: Callable[..., bool]
    _builtin_method_keyword_signature: Callable[
        ..., tuple[tuple[str, ...], object] | None
    ]
    _builtin_method_param_expected_annotations: Callable[..., dict[str, str | None]]
    _call_layout_expected_annotations_from_param_map: Callable[
        ..., tuple[tuple[str | None, ...], dict[str, str | None]] | None
    ]

    _container_constructor_source_expected_annotation: Callable[..., str | None]
    _iterable_source_expected_annotation: Callable[..., str]
    _tuple_constructor_source_expected_annotation: Callable[..., str | None]
    _expected_tuple_storage_annotation: Callable[..., str | None]
    _join_expected_annotations: Callable[..., str | None]
    _iterable_to_list_call_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None
    ]
    _call_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _type_object_call_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _type_object_constructor_expected_annotations_for_value: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _constructor_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _method_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _builtin_method_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None
    ]


class CallExpectedTypes:
    """Merge expected types for constructor, method, and iterable source."""

    def _container_constructor_source_expected_annotation(
        self: _CallExpectedTypesHost,
        name: str,
        expected_return: str,
        source_expr: Expr,
    ) -> str | None:
        expected_container_element_annotation = (
            # Cross-responsibility host contract.
            self._expected_container_element_annotation  # pyright: ignore[reportPrivateUsage]
        )
        iterable_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._iterable_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        tuple_constructor_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._tuple_constructor_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if name == "list":
            element_expected = expected_container_element_annotation(
                expected_return, {TypeKind.LIST}
            )
            if element_expected is None:
                return None
            return iterable_source_expected_annotation(source_expr, element_expected)
        if name == "set":
            element_expected = expected_container_element_annotation(
                expected_return, {TypeKind.SET}
            )
            if element_expected is None:
                return None
            return iterable_source_expected_annotation(source_expr, element_expected)
        if name == "tuple":
            return tuple_constructor_source_expected_annotation(
                expected_return, source_expr
            )
        return None

    def _iterable_source_expected_annotation(
        self: _CallExpectedTypesHost, source_expr: Expr, element_expected: str
    ) -> str:
        if isinstance(source_expr, TupleLiteral):
            return f"tuple[{', '.join(element_expected for _ in source_expr.elements)}]"
        if isinstance(source_expr, ListLiteral):
            return f"list[{element_expected}]"
        if isinstance(source_expr, SetLiteral):
            return f"set[{element_expected}]"
        if isinstance(source_expr, DictLiteral):
            return f"dict[{element_expected}, unknown]"
        return f"iter[{element_expected}]"

    def _tuple_constructor_source_expected_annotation(
        self: _CallExpectedTypesHost, expected_return: str, source_expr: Expr
    ) -> str | None:
        expected_tuple_storage_annotation = (
            # Cross-responsibility host contract.
            self._expected_tuple_storage_annotation  # pyright: ignore[reportPrivateUsage]
        )
        expected_tuple_element_annotations = (
            # Cross-responsibility host contract.
            self._expected_tuple_element_annotations  # pyright: ignore[reportPrivateUsage]
        )
        join_expected_annotations = (
            # Cross-responsibility host contract.
            self._join_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        literal_elements: tuple[Expr, ...] | None = None
        if isinstance(source_expr, (TupleLiteral, ListLiteral, SetLiteral)):
            literal_elements = source_expr.elements
        if literal_elements is None:
            return expected_tuple_storage_annotation(expected_return)
        element_expected = expected_tuple_element_annotations(
            expected_return, len(literal_elements)
        )
        if element_expected is None:
            return None
        if isinstance(source_expr, TupleLiteral):
            return f"tuple[{', '.join(element_expected)}]"
        joined = join_expected_annotations(element_expected)
        if joined is None:
            return None
        if isinstance(source_expr, ListLiteral):
            return f"list[{joined}]"
        return f"set[{joined}]"

    def _expected_tuple_storage_annotation(
        self: _CallExpectedTypesHost, expected: str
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
        if not candidates or any(
            candidate.kind != TypeKind.TUPLE for candidate in candidates
        ):
            return None
        return expected

    def _join_expected_annotations(
        self: _CallExpectedTypesHost, annotations: Iterable[str]
    ) -> str | None:
        try:
            return TypeSet.from_iterable(
                parse_type(annotation) for annotation in annotations
            ).to_storage_type()
        except ValueError:
            return None

    def _iterable_to_list_call_expected_annotations(
        self: _CallExpectedTypesHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_container_element_annotation = (
            # Cross-responsibility host contract.
            self._expected_container_element_annotation  # pyright: ignore[reportPrivateUsage]
        )
        iterable_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._iterable_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        element_expected = expected_container_element_annotation(
            expected_return, {TypeKind.LIST}
        )
        if element_expected is None:
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        max_args = 3 if expr.name == "sorted" else 1
        allowed_keywords = (
            {"obj", "iterable", "key", "reverse"}
            if expr.name == "sorted"
            else {"obj", "iterable"}
        )
        if len(projected_args) > max_args:
            return None
        normalized_keywords: list[tuple[str, str, Expr]] = []
        seen: set[str] = set()
        for name, value in projected_kwargs:
            if name not in allowed_keywords:
                return None
            normalized = "obj" if name == "iterable" else name
            if normalized in seen:
                return None
            seen.add(normalized)
            normalized_keywords.append((name, normalized, value))
        source_expr: Expr | None = projected_args[0] if projected_args else None
        if any(normalized == "obj" for _, normalized, _ in normalized_keywords):
            if source_expr is not None:
                return None
            source_expr = next(
                value
                for _, normalized, value in normalized_keywords
                if normalized == "obj"
            )
        if source_expr is None:
            return None
        source_expected = iterable_source_expected_annotation(
            source_expr, element_expected
        )
        positional_expected: list[str | None] = [None for _ in projected_args]
        if projected_args:
            positional_expected[0] = source_expected
        key_expected = (
            f"callable[[{element_expected}], unknown]"
            if expr.name == "sorted"
            else None
        )
        if expr.name == "sorted":
            if len(positional_expected) >= 2:
                positional_expected[1] = key_expected
            if len(positional_expected) >= 3:
                positional_expected[2] = "bool"
        keyword_expected: dict[str, str | None] = {
            name: source_expected
            if normalized == "obj"
            else "bool"
            if normalized == "reverse"
            else key_expected
            if normalized == "key"
            else None
            for name, normalized, _ in normalized_keywords
        }
        return tuple(positional_expected), keyword_expected

    def _call_expected_annotations(
        self: _CallExpectedTypesHost,
        name: str,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        kwarg_unpacks: tuple[Expr, ...],
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        projected_positional_arg_count = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_count  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        resolve_function_lookup = (
            # Cross-responsibility host contract.
            self._resolve_function_lookup  # pyright: ignore[reportPrivateUsage]
        )
        type_object_call_expected_annotations = (
            # Cross-responsibility host contract.
            self._type_object_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        positional_count = projected_positional_arg_count(args)
        projected_kwargs = projected_call_kwargs(kwargs, kwarg_unpacks)
        if positional_count is None or projected_kwargs is None:
            return None, None
        lookup_name = resolve_function_lookup(name)
        if lookup_name is None:
            return type_object_call_expected_annotations(
                name,
                args,
                projected_kwargs,
                (),
                env,
                expected_return=expected_return,
            )
        candidates: list[tuple[tuple[str | None, ...], dict[str, str | None]]] = []
        for function in self.functions[lookup_name]:
            expected = call_layout_expected_annotations(
                function,
                function.params,
                positional_count,
                projected_kwargs,
                args=args,
                env=env,
                expected_return=expected_return,
            )
            if expected is not None:
                candidates.append(expected)
        if len(candidates) != 1:
            return None, None
        return candidates[0]

    def _type_object_call_expected_annotations(
        self: _CallExpectedTypesHost,
        name: str,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        kwarg_unpacks: tuple[Expr, ...],
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        if kwarg_unpacks or any(isinstance(arg, StarArg) for arg in args):
            return None, None
        type_object_call_target = (
            # Cross-responsibility host contract.
            self._type_object_call_target  # pyright: ignore[reportPrivateUsage]
        )
        type_object_constructor_expected_annotations = (
            # Cross-responsibility host contract.
            self._type_object_constructor_expected_annotations_for_value  # pyright: ignore[reportPrivateUsage]
        )
        type_object = type_object_call_target(name, env)
        if type_object is None:
            return None, None
        return type_object_constructor_expected_annotations(
            name,
            type_object,
            args,
            kwargs,
            env,
            expected_return=expected_return,
        )

    def _type_object_constructor_expected_annotations_for_value(
        self: _CallExpectedTypesHost,
        name: str,
        type_object: AbstractValue,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        type_object_constructible_class_names = (
            # Cross-responsibility host contract.
            self._type_object_constructible_class_names  # pyright: ignore[reportPrivateUsage]
        )
        new_object_expr_with_expected_class = (
            # Cross-responsibility host contract.
            self._new_object_expr_with_expected_class  # pyright: ignore[reportPrivateUsage]
        )
        constructor_expected_annotations = (
            # Cross-responsibility host contract.
            self._constructor_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        class_names = type_object_constructible_class_names(name, type_object)
        if len(class_names) != 1:
            return None, None
        new_expr = NewObject(class_names[0], args, kwargs)
        if expected_return is not None:
            expected_expr = new_object_expr_with_expected_class(
                new_expr, expected_return
            )
            if expected_expr is not None:
                new_expr = expected_expr
        return constructor_expected_annotations(new_expr, env)

    def _constructor_expected_annotations(
        self: _CallExpectedTypesHost,
        expr: NewObject,
        env: TypeEnv,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        projected_positional_arg_count = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_count  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        resolve_import_alias_name = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        canonical_class_value_name = (
            # Cross-responsibility host contract.
            self._canonical_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_arg_bindings = (
            # Cross-responsibility host contract.
            self._class_type_arg_bindings  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        substitute_function_annotations = (
            # Cross-responsibility host contract.
            self._substitute_function_annotations  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        positional_count = projected_positional_arg_count(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if positional_count is None or projected_kwargs is None:
            return None, None
        class_name = resolve_import_alias_name(expr.class_name)
        class_def = lookup_class_by_name(class_name)
        if class_def is None:
            return None, None
        class_name = canonical_class_value_name(class_name, class_def)
        class_type_bindings = class_type_arg_bindings(class_name, class_def)
        inits = lookup_methods(class_def, "__init__")
        candidates: list[tuple[tuple[str | None, ...], dict[str, str | None]]] = []
        for init in inits:
            candidate = (
                substitute_function_annotations(init, class_type_bindings)
                if class_type_bindings
                else init
            )
            expected = call_layout_expected_annotations(
                candidate,
                candidate.params[1:],
                positional_count,
                projected_kwargs,
                args=expr.args,
                env=env,
            )
            if expected is not None:
                candidates.append(expected)
        if len(candidates) != 1:
            return None, None
        return candidates[0]

    def _method_expected_annotations(
        self: _CallExpectedTypesHost,
        expr: MethodCall,
        receiver_value: AbstractValue,
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        builtin_method_expected_annotations = (
            # Cross-responsibility host contract.
            self._builtin_method_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_count = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_count  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        method_receiver_dispatch_types = (
            # Cross-responsibility host contract.
            self._method_receiver_dispatch_types  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_method_layers = (
            # Cross-responsibility host contract.
            self._lookup_method_layers  # pyright: ignore[reportPrivateUsage]
        )
        substitute_method_for_receiver_type = (
            # Cross-responsibility host contract.
            self._substitute_method_for_receiver_type  # pyright: ignore[reportPrivateUsage]
        )
        method_expects_receiver = (
            # Cross-responsibility host contract.
            self._method_expects_receiver  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        builtin_expected = builtin_method_expected_annotations(
            expr,
            receiver_value,
            env,
            expected_return=expected_return,
        )
        if builtin_expected is not None:
            return builtin_expected
        positional_count = projected_positional_arg_count(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if positional_count is None or projected_kwargs is None:
            return None, None
        if receiver_value.type_set.is_top or receiver_value.type_set.is_bottom:
            return None, None
        candidates: list[tuple[tuple[str | None, ...], dict[str, str | None]]] = []
        for typ in method_receiver_dispatch_types(receiver_value):
            dispatch_classes = dispatch_classes_for_type(typ)
            if len(dispatch_classes) != 1:
                return None, None
            class_def = dispatch_classes[0]
            layers = lookup_method_layers(class_def, expr.method_name)
            if not layers:
                return None, None
            method_owner, methods = layers[0]
            for method in methods:
                method = substitute_method_for_receiver_type(method, typ, method_owner)
                params = (
                    method.params[1:]
                    if method_expects_receiver(method)
                    else method.params
                )
                expected = call_layout_expected_annotations(
                    method,
                    params,
                    positional_count,
                    projected_kwargs,
                    args=expr.args,
                    env=env,
                    expected_return=expected_return,
                )
                if expected is not None:
                    candidates.append(expected)
        if len(candidates) != 1:
            return None, None
        return candidates[0]

    def _builtin_method_expected_annotations(
        self: _CallExpectedTypesHost,
        expr: MethodCall,
        receiver_value: AbstractValue,
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        receiver_has_only_dict_types = (
            # Cross-responsibility host contract.
            self._receiver_has_only_dict_types  # pyright: ignore[reportPrivateUsage]
        )
        dict_update_expected = (
            # Cross-responsibility host contract.
            self._dict_update_method_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        is_dict_type_object_value = (
            # Cross-responsibility host contract.
            self._is_dict_type_object_value  # pyright: ignore[reportPrivateUsage]
        )
        dict_fromkeys_expected = (
            # Cross-responsibility host contract.
            self._dict_fromkeys_method_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        receiver_has_only_str_types = (
            # Cross-responsibility host contract.
            self._receiver_has_only_str_types  # pyright: ignore[reportPrivateUsage]
        )
        single_iterable_source_expected = (
            # Cross-responsibility host contract.
            self._single_iterable_source_method_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        receiver_has_only_list_types = (
            # Cross-responsibility host contract.
            self._receiver_has_only_list_types  # pyright: ignore[reportPrivateUsage]
        )
        iterable_source_expected = (
            # Cross-responsibility host contract.
            self._iterable_source_method_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        receiver_has_only_set_types = (
            # Cross-responsibility host contract.
            self._receiver_has_only_set_types  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_keyword_signature = (
            # Cross-responsibility host contract.
            self._builtin_method_keyword_signature  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_param_expected_annotations = (
            # Cross-responsibility host contract.
            self._builtin_method_param_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        if expr.method_name == "update" and receiver_has_only_dict_types(
            receiver_value
        ):
            return dict_update_expected(expr, receiver_value, env)
        if expr.method_name == "fromkeys" and is_dict_type_object_value(receiver_value):
            return dict_fromkeys_expected(expr, expected_return)
        if expr.method_name == "join" and receiver_has_only_str_types(receiver_value):
            return single_iterable_source_expected(expr, "str")
        if expr.method_name == "extend" and receiver_has_only_list_types(
            receiver_value
        ):
            return iterable_source_expected(expr, receiver_value, TypeKind.LIST)
        if expr.method_name in {
            "update",
            "intersection_update",
            "difference_update",
            "symmetric_difference_update",
            "union",
            "intersection",
            "difference",
            "symmetric_difference",
            "issubset",
            "issuperset",
            "isdisjoint",
        } and receiver_has_only_set_types(receiver_value):
            return iterable_source_expected(expr, receiver_value, TypeKind.SET)
        if receiver_value.type_set.is_top or receiver_value.type_set.is_bottom:
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        signature = builtin_method_keyword_signature(receiver_value, expr.method_name)
        if signature is None:
            return None
        param_names, _ = signature
        param_expected = builtin_method_param_expected_annotations(
            receiver_value,
            expr.method_name,
            expected_return=expected_return,
        )
        if not param_expected:
            return None
        return call_layout_expected_annotations(
            param_names,
            projected_args,
            projected_kwargs,
            param_expected,
        )
