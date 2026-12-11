"""TypeFlow call argument projection responsibilities."""

from __future__ import annotations

__all__ = ["CallArgumentProjection"]

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.engine_helpers import (
    kwstar_value,
)
from typeflow.lvalue_analysis import (
    is_potential_lvalue_expression,
    lvalue_owner_expression_from_target,
)
from typeflow.model import (
    Call,
    DictLiteral,
    Expr,
    Literal,
    StarArg,
)

_ExpectedAnnotations = (
    tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None
)


class _CallArgumentProjectionHost(Protocol):
    """Minimal host collaboration contract required for call argument projection."""

    _expected_tuple_element_annotations: Callable[..., tuple[str | None, ...] | None]
    _infer_lvalue_expr_for_statement: Callable[
        ..., tuple[AbstractValue, TypeEnv, str | None, object]
    ]
    _infer_expr_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_call_arg_for_statement_with_expected: Callable[
        ..., tuple[list[AbstractValue], list[Expr], TypeEnv]
    ]
    _infer_call_kwarg_for_statement: Callable[
        ..., tuple[str, AbstractValue, Expr, TypeEnv]
    ]
    _infer_kwarg_unpack_for_statement: Callable[
        ..., tuple[list[tuple[str, AbstractValue]], list[tuple[str, Expr]], TypeEnv]
    ]
    _positional_expected_for_arg_expr: Callable[
        ..., str | tuple[str | None, ...] | None
    ]
    _projected_positional_arg_exprs: Callable[..., tuple[Expr, ...] | None]
    _projected_call_kwargs: Callable[..., tuple[tuple[str, Expr], ...] | None]
    _star_arg_literal_elements: Callable[..., tuple[Expr, ...] | None]
    _direct_primitive_constructor_type: Callable[..., str | None]
    _expected_accepts_type: Callable[..., bool]
    _expected_accepts_bool: Callable[..., bool]
    _fixed_builtin_param_expected_annotations: Callable[..., _ExpectedAnnotations]
    _direct_primitive_constructor_call_expected_annotations: Callable[
        ..., _ExpectedAnnotations
    ]
    _next_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _sum_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _min_max_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _map_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _filter_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _zip_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _iter_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _enumerate_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _iterable_bool_reduction_call_expected_annotations: Callable[
        ..., _ExpectedAnnotations
    ]
    _hasattr_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _print_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _str_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _round_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _pow_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _divmod_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _alloc_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _dealloc_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _abs_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _hash_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _len_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _type_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _fixed_builtin_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _container_constructor_call_expected_annotations: Callable[
        ..., _ExpectedAnnotations
    ]
    _iterable_to_list_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _dict_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _isinstance_subject_expected_annotation_from_expr: Callable[..., str | None]
    _issubclass_subject_expected_annotation_from_expr: Callable[..., str | None]
    _call_layout_expected_annotations_from_param_map: Callable[
        ..., _ExpectedAnnotations
    ]
    _iterable_source_expected_annotation: Callable[..., str | None]


def _builtin_type_predicate_expected_annotations(
    host: _CallArgumentProjectionHost,
    expr: Call,
    env: TypeEnv,
    expected_return: str,
) -> _ExpectedAnnotations:
    """Infer the expected subject type for isinstance/issubclass."""

    # Cross-responsibility host contract.
    expected_accepts_bool = host._expected_accepts_bool  # pyright: ignore[reportPrivateUsage]
    if expr.name not in {"isinstance", "issubclass"} or not expected_accepts_bool(
        expected_return
    ):
        return None
    # Cross-responsibility host contract.
    projected_positional_arg_exprs = host._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    projected_call_kwargs = host._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
    projected_args = projected_positional_arg_exprs(expr.args)
    projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
    if projected_args is None or projected_kwargs is None or len(projected_args) > 2:
        return None
    subject_name = "obj" if expr.name == "isinstance" else "cls"
    keyword_map = {name: value for name, value in projected_kwargs}
    if any(name not in {subject_name, "type"} for name in keyword_map):
        return None
    subject_expr: Expr | None = projected_args[0] if projected_args else None
    type_expr: Expr | None = projected_args[1] if len(projected_args) == 2 else None
    if subject_name in keyword_map:
        if subject_expr is not None:
            return None
        subject_expr = keyword_map[subject_name]
    if "type" in keyword_map:
        if type_expr is not None:
            return None
        type_expr = keyword_map["type"]
    if subject_expr is None or type_expr is None:
        return None
    subject_expected = (
        # Cross-responsibility host contract.
        host._isinstance_subject_expected_annotation_from_expr(type_expr, env)  # pyright: ignore[reportPrivateUsage]
        if expr.name == "isinstance"
        # Cross-responsibility host contract.
        else host._issubclass_subject_expected_annotation_from_expr(type_expr, env)  # pyright: ignore[reportPrivateUsage]
    )
    if subject_expected is None:
        return None
    positional_expected: list[str | None] = [None for _ in projected_args]
    keyword_expected: dict[str, str | None] = {name: None for name in keyword_map}
    if projected_args and subject_expr is projected_args[0]:
        positional_expected[0] = subject_expected
    else:
        keyword_expected[subject_name] = subject_expected
    return tuple(positional_expected), keyword_expected


def _builtin_repr_expected_annotations(
    host: _CallArgumentProjectionHost,
    expr: Call,
    expected_return: str,
) -> _ExpectedAnnotations:
    """Infer the expected single-argument object type for repr/ascii."""

    # Cross-responsibility host contract.
    expected_accepts_type = host._expected_accepts_type  # pyright: ignore[reportPrivateUsage]
    if not expected_accepts_type(expected_return, "str"):
        return None
    # Cross-responsibility host contract.
    fixed_builtin_param_expected = host._fixed_builtin_param_expected_annotations  # pyright: ignore[reportPrivateUsage]
    return fixed_builtin_param_expected(
        expr,
        ("obj",),
        {"obj": None},
        required_count=1,
    )


class CallArgumentProjection:
    """Project positional/keyword/star arguments and their expected types."""

    def _infer_static_star_arg_literal_for_statement(
        self: _CallArgumentProjectionHost,
        elements: tuple[Expr, ...],
        env: TypeEnv,
        expected: str | tuple[str | None, ...] | None = None,
    ) -> tuple[list[AbstractValue], list[Expr], TypeEnv]:
        expected_tuple_element_annotations = (
            # Cross-responsibility host contract.
            self._expected_tuple_element_annotations  # pyright: ignore[reportPrivateUsage]
        )
        infer_lvalue_expr = (
            # Cross-responsibility host contract.
            self._infer_lvalue_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        values: list[AbstractValue] = []
        exprs: list[Expr] = []
        if isinstance(expected, tuple):
            expected_elements = expected if len(expected) == len(elements) else None
        else:
            expected_elements = (
                expected_tuple_element_annotations(expected, len(elements))
                if expected is not None
                else None
            )
        for index, element in enumerate(elements):
            if is_potential_lvalue_expression(element):
                value, current, _, lvalue_target = infer_lvalue_expr(element, current)
                stable_expr = lvalue_owner_expression_from_target(lvalue_target)
                values.append(value)
                exprs.append(stable_expr or element)
                continue
            element_expected = (
                expected_elements[index] if expected_elements is not None else None
            )
            value, current = (
                infer_expr_with_expected(element, current, element_expected)
                if element_expected is not None
                else infer_expr(element, current)
            )
            values.append(value)
            exprs.append(element)
        return values, exprs, current

    def _infer_call_parts_for_statement(
        self: _CallArgumentProjectionHost,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        kwarg_unpacks: tuple[Expr, ...],
        env: TypeEnv,
        *,
        positional_expected: tuple[str | None, ...] | None = None,
        keyword_expected: dict[str, str | None] | None = None,
    ) -> tuple[
        list[AbstractValue],
        tuple[Expr, ...],
        tuple[tuple[str, AbstractValue], ...],
        tuple[tuple[str, Expr], ...],
        TypeEnv,
    ]:
        positional_expected_for_arg_expr = (
            # Cross-responsibility host contract.
            self._positional_expected_for_arg_expr  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_arg_with_expected = (
            # Cross-responsibility host contract.
            self._infer_call_arg_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_kwarg = (
            # Cross-responsibility host contract.
            self._infer_call_kwarg_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_kwarg_unpack = (
            # Cross-responsibility host contract.
            self._infer_kwarg_unpack_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        positional_values: list[AbstractValue] = []
        positional_exprs: list[Expr] = []
        expanded_position = 0
        for arg_expr in args:
            expected = positional_expected_for_arg_expr(
                arg_expr, positional_expected, expanded_position
            )
            expanded, expanded_exprs, current = infer_call_arg_with_expected(
                arg_expr,
                current,
                expected,
            )
            expanded_position += len(expanded)
            positional_values.extend(expanded)
            positional_exprs.extend(expanded_exprs)
        keyword_values: list[tuple[str, AbstractValue]] = []
        keyword_exprs: list[tuple[str, Expr]] = []
        for name, value_expr in kwargs:
            expected = (
                keyword_expected.get(name) if keyword_expected is not None else None
            )
            name, value, stable_expr, current = infer_call_kwarg(
                name,
                value_expr,
                current,
                expected,
            )
            keyword_values.append((name, value))
            keyword_exprs.append((name, stable_expr))
        for kwarg_unpack in kwarg_unpacks:
            expanded, expanded_exprs, current = infer_kwarg_unpack(
                kwarg_unpack,
                current,
                keyword_expected,
            )
            keyword_values.extend(expanded)
            keyword_exprs.extend(expanded_exprs)
        return (
            positional_values,
            tuple(positional_exprs),
            tuple(keyword_values),
            tuple(keyword_exprs),
            current,
        )

    def _positional_expected_for_arg_expr(
        self: _CallArgumentProjectionHost,
        arg_expr: Expr,
        positional_expected: tuple[str | None, ...] | None,
        expanded_position: int,
    ) -> str | tuple[str | None, ...] | None:
        if positional_expected is None or expanded_position >= len(positional_expected):
            return None
        if not isinstance(arg_expr, StarArg):
            return positional_expected[expanded_position]
        star_arg_literal_elements = (
            # Cross-responsibility host contract.
            self._star_arg_literal_elements  # pyright: ignore[reportPrivateUsage]
        )
        literal_elements = star_arg_literal_elements(arg_expr.value)
        if literal_elements is None:
            return None
        expected_slice = positional_expected[
            expanded_position : expanded_position + len(literal_elements)
        ]
        if len(expected_slice) != len(literal_elements) or all(
            expected is None for expected in expected_slice
        ):
            return None
        if any(expected is None for expected in expected_slice):
            return expected_slice
        return (
            "tuple["
            + ", ".join(expected for expected in expected_slice if expected is not None)
            + "]"
        )

    def _projected_positional_arg_count(
        self: _CallArgumentProjectionHost, args: tuple[Expr, ...]
    ) -> int | None:
        count = 0
        for arg in args:
            if not isinstance(arg, StarArg):
                count += 1
                continue
            star_arg_literal_elements = (
                # Cross-responsibility host contract.
                self._star_arg_literal_elements  # pyright: ignore[reportPrivateUsage]
            )
            literal_elements = star_arg_literal_elements(arg.value)
            if literal_elements is None:
                return None
            count += len(literal_elements)
        return count

    def _projected_call_kwargs(
        self: _CallArgumentProjectionHost,
        kwargs: tuple[tuple[str, Expr], ...],
        kwarg_unpacks: tuple[Expr, ...],
    ) -> tuple[tuple[str, Expr], ...] | None:
        projected = list(kwargs)
        seen = {name for name, _ in kwargs}
        for kwarg_unpack in kwarg_unpacks:
            source_expr = kwstar_value(kwarg_unpack)
            if not isinstance(source_expr, DictLiteral):
                return None
            for key_expr, value_expr in source_expr.entries:
                if not isinstance(key_expr, Literal) or not isinstance(
                    key_expr.value, str
                ):
                    return None
                if key_expr.value in seen:
                    return None
                seen.add(key_expr.value)
                projected.append((key_expr.value, value_expr))
        return tuple(projected)

    def _projected_positional_arg_exprs(
        self: _CallArgumentProjectionHost, args: tuple[Expr, ...]
    ) -> tuple[Expr, ...] | None:
        projected: list[Expr] = []
        for arg in args:
            if not isinstance(arg, StarArg):
                projected.append(arg)
                continue
            star_arg_literal_elements = (
                # Cross-responsibility host contract.
                self._star_arg_literal_elements  # pyright: ignore[reportPrivateUsage]
            )
            literal_elements = star_arg_literal_elements(arg.value)
            if literal_elements is None:
                return None
            projected.extend(literal_elements)
        return tuple(projected)

    def _builtin_call_expected_annotations(
        self: _CallArgumentProjectionHost,
        expr: Call,
        env: TypeEnv,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        direct_primitive_constructor_type = (
            # Cross-responsibility host contract.
            self._direct_primitive_constructor_type  # pyright: ignore[reportPrivateUsage]
        )
        direct_primitive_constructor_expected = (
            # Cross-responsibility host contract.
            self._direct_primitive_constructor_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        next_expected = (
            # Cross-responsibility host contract.
            self._next_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        sum_expected = (
            # Cross-responsibility host contract.
            self._sum_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        min_max_expected = (
            # Cross-responsibility host contract.
            self._min_max_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        map_expected = (
            # Cross-responsibility host contract.
            self._map_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        filter_expected = (
            # Cross-responsibility host contract.
            self._filter_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        zip_expected = (
            # Cross-responsibility host contract.
            self._zip_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        iter_expected = (
            # Cross-responsibility host contract.
            self._iter_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        enumerate_expected = (
            # Cross-responsibility host contract.
            self._enumerate_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        iterable_bool_expected = (
            # Cross-responsibility host contract.
            self._iterable_bool_reduction_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        hasattr_expected = (
            # Cross-responsibility host contract.
            self._hasattr_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        print_expected = (
            # Cross-responsibility host contract.
            self._print_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        str_expected = (
            # Cross-responsibility host contract.
            self._str_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        round_expected = (
            # Cross-responsibility host contract.
            self._round_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        pow_expected = (
            # Cross-responsibility host contract.
            self._pow_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        divmod_expected = (
            # Cross-responsibility host contract.
            self._divmod_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        alloc_expected = (
            # Cross-responsibility host contract.
            self._alloc_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        dealloc_expected = (
            # Cross-responsibility host contract.
            self._dealloc_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        abs_expected = (
            # Cross-responsibility host contract.
            self._abs_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        hash_expected = (
            # Cross-responsibility host contract.
            self._hash_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        len_expected = (
            # Cross-responsibility host contract.
            self._len_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        type_expected = (
            # Cross-responsibility host contract.
            self._type_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        fixed_builtin_expected = (
            # Cross-responsibility host contract.
            self._fixed_builtin_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        container_constructor_expected = (
            # Cross-responsibility host contract.
            self._container_constructor_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        iterable_to_list_expected = (
            # Cross-responsibility host contract.
            self._iterable_to_list_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        dict_expected = (
            # Cross-responsibility host contract.
            self._dict_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        if direct_primitive_constructor_type(expr.name) is not None:
            return direct_primitive_constructor_expected(expr, expected_return)
        if expr.name == "next":
            return next_expected(expr, expected_return)
        if expr.name == "sum":
            return sum_expected(expr, expected_return)
        if expr.name in {"min", "max"}:
            return min_max_expected(expr, expected_return)
        if expr.name == "map":
            return map_expected(expr, env, expected_return)
        if expr.name == "filter":
            return filter_expected(expr, expected_return)
        if expr.name == "zip":
            return zip_expected(expr, expected_return)
        if expr.name == "iter":
            return iter_expected(expr, expected_return)
        if expr.name == "enumerate":
            return enumerate_expected(expr, expected_return)
        if expr.name in {"all", "any"}:
            return iterable_bool_expected(expr, expected_return)
        if expr.name == "hasattr":
            return hasattr_expected(expr, expected_return)
        if expr.name == "print":
            return print_expected(expr, expected_return)
        if expr.name == "str":
            return str_expected(expr, expected_return)
        if expr.name in {"repr", "ascii"}:
            return _builtin_repr_expected_annotations(self, expr, expected_return)
        if expr.name == "round":
            return round_expected(expr, expected_return)
        if expr.name == "pow":
            return pow_expected(expr, expected_return)
        if expr.name == "divmod":
            return divmod_expected(expr, expected_return)
        if expr.name == "alloc":
            return alloc_expected(expr, expected_return)
        if expr.name == "dealloc":
            return dealloc_expected(expr, expected_return)
        if expr.name == "abs":
            return abs_expected(expr, expected_return)
        if expr.name == "hash":
            return hash_expected(expr, expected_return)
        if expr.name == "len":
            return len_expected(expr, expected_return)
        if expr.name == "type":
            return type_expected(expr, expected_return)
        if expr.name in {"range", "slice", "ord", "chr"}:
            return fixed_builtin_expected(expr, expected_return)
        if expr.name in {"list", "set", "tuple"}:
            return container_constructor_expected(expr, expected_return)
        if expr.name in {"sorted", "reversed"}:
            return iterable_to_list_expected(expr, expected_return)
        if expr.name == "dict":
            return dict_expected(expr, env, expected_return)
        return _builtin_type_predicate_expected_annotations(
            self,
            expr,
            env,
            expected_return,
        )

    def _next_call_expected_annotations(
        self: _CallArgumentProjectionHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return call_layout_expected_annotations(
            ("iterator", "default"),
            projected_args,
            projected_kwargs,
            {"default": expected_return},
        )

    def _sum_call_expected_annotations(
        self: _CallArgumentProjectionHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        iterable_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._iterable_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if any(name not in {"iterable", "start"} for name in keyword_map):
            return None
        if len(projected_args) > 2:
            return None
        if "iterable" in keyword_map and projected_args:
            return None
        if "start" in keyword_map and len(projected_args) >= 2:
            return None
        source_expr: Expr | None = (
            projected_args[0] if projected_args else keyword_map.get("iterable")
        )
        if source_expr is None:
            return None
        source_expected = iterable_source_expected_annotation(
            source_expr, expected_return
        )
        positional_expected: list[str | None] = []
        for index, _ in enumerate(projected_args):
            positional_expected.append(
                source_expected if index == 0 else expected_return
            )
        keyword_expected = {
            name: source_expected if name == "iterable" else expected_return
            for name in keyword_map
        }
        return tuple(positional_expected), keyword_expected
