"""TypeFlow iterable builtin call responsibilities."""

from __future__ import annotations

__all__ = ["IterableBuiltins"]

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import (
    TypeEnv,
    TypeSet,
)
from typeflow.model import (
    Call,
    Expr,
    Literal,
)
from typeflow.types import (
    TypeKind,
    parse_type,
)


class _IterableBuiltinsHost(Protocol):
    """Minimal host collaboration contract for inferring iterable builtin expected annotations."""

    _projected_positional_arg_exprs: Callable[
        [tuple[Expr, ...]], tuple[Expr, ...] | None
    ]
    _projected_call_kwargs: Callable[
        [tuple[tuple[str, Expr], ...], tuple[Expr, ...]],
        tuple[tuple[str, Expr], ...] | None,
    ]
    _iterable_source_expected_annotation: Callable[..., str | None]
    _expected_container_element_annotation: Callable[..., str | None]
    _callable_param_expected_annotations_from_expr: Callable[
        ..., tuple[str, ...] | None
    ]
    _callable_expected_annotation: Callable[[tuple[str, ...], str], str]
    _builtin_call_keyword_aliases: Callable[[str], dict[str, str]]
    _type_set_assignable_to: Callable[[TypeSet, str], bool]
    _call_layout_expected_annotations_from_param_map: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None
    ]
    _expected_accepts_bool: Callable[[str], bool]

    _min_max_call_expected_annotations: Callable[..., object]
    _map_call_expected_annotations: Callable[..., object]
    _filter_call_expected_annotations: Callable[..., object]
    _zip_call_expected_annotations: Callable[..., object]
    _iter_call_expected_annotations: Callable[..., object]
    _enumerate_call_expected_annotations: Callable[..., object]
    _iterable_bool_reduction_call_expected_annotations: Callable[..., object]


class IterableBuiltins:
    """Infer arguments for iterable builtins such as min/max/map/filter/zip."""

    def _min_max_call_expected_annotations(
        self: _IterableBuiltinsHost,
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
        if any(name not in {"iterable", "key", "default"} for name in keyword_map):
            return None
        if "iterable" in keyword_map and projected_args:
            return None
        if "default" in keyword_map and len(projected_args) > 1:
            return None
        source_expr: Expr | None = (
            projected_args[0]
            if len(projected_args) == 1
            else keyword_map.get("iterable")
        )
        source_expected = (
            iterable_source_expected_annotation(source_expr, expected_return)
            if source_expr is not None
            else None
        )
        key_param_expected = f"callable[[{expected_return}], unknown]"
        positional_expected: list[str | None]
        if len(projected_args) == 1:
            if source_expected is None:
                return None
            positional_expected = [source_expected]
        elif len(projected_args) > 1:
            positional_expected = [expected_return for _ in projected_args]
        elif "iterable" in keyword_map:
            if source_expected is None:
                return None
            positional_expected = []
        else:
            return None
        keyword_expected = {
            name: (
                source_expected
                if name == "iterable"
                else expected_return
                if name == "default"
                else key_param_expected
                if name == "key"
                else None
            )
            for name in keyword_map
        }
        return tuple(positional_expected), keyword_expected

    def _map_call_expected_annotations(
        self: _IterableBuiltinsHost,
        expr: Call,
        env: TypeEnv,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_container_element_annotation = (
            # Cross-responsibility host contract.
            self._expected_container_element_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        callable_param_expected_annotations_from_expr = (
            # Cross-responsibility host contract.
            self._callable_param_expected_annotations_from_expr  # pyright: ignore[reportPrivateUsage]
        )
        callable_expected_annotation = (
            # Cross-responsibility host contract.
            self._callable_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        iterable_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._iterable_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        item_expected = expected_container_element_annotation(
            expected_return, {TypeKind.ITER}
        )
        if item_expected is None:
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if not projected_kwargs:
            if len(projected_args) < 2:
                return None
            callback_expr = projected_args[0]
            iterable_exprs = projected_args[1:]
            param_expected = callable_param_expected_annotations_from_expr(
                callback_expr,
                env,
                len(iterable_exprs),
            )
            if param_expected is None:
                return None
            callback_expected = callable_expected_annotation(
                param_expected, item_expected
            )
            positional_expected = [
                callback_expected,
                *(
                    iterable_source_expected_annotation(iterable_expr, expected)
                    for iterable_expr, expected in zip(
                        iterable_exprs, param_expected, strict=True
                    )
                ),
            ]
            return tuple(positional_expected), {}
        if len(projected_args) > 2:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(
            name not in {"function", "iterable"} for name in keyword_map
        ):
            return None
        callback_expr: Expr | None = (
            projected_args[0] if projected_args else keyword_map.get("function")
        )
        iterable_expr: Expr | None = None
        if len(projected_args) == 2:
            iterable_expr = projected_args[1]
        elif "iterable" in keyword_map:
            iterable_expr = keyword_map["iterable"]
        if callback_expr is None or iterable_expr is None:
            return None
        if "function" in keyword_map and projected_args:
            return None
        if "iterable" in keyword_map and len(projected_args) >= 2:
            return None
        param_expected = callable_param_expected_annotations_from_expr(
            callback_expr, env, 1
        )
        if param_expected is None:
            return None
        callback_expected = callable_expected_annotation(param_expected, item_expected)
        iterable_expected = iterable_source_expected_annotation(
            iterable_expr, param_expected[0]
        )
        positional_expected: list[str | None] = []
        for index, _ in enumerate(projected_args):
            positional_expected.append(
                callback_expected if index == 0 else iterable_expected
            )
        keyword_expected = {
            name: callback_expected if name == "function" else iterable_expected
            for name in keyword_map
        }
        return tuple(positional_expected), keyword_expected

    def _filter_call_expected_annotations(
        self: _IterableBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_container_element_annotation = (
            # Cross-responsibility host contract.
            self._expected_container_element_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        callable_expected_annotation = (
            # Cross-responsibility host contract.
            self._callable_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        iterable_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._iterable_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        item_expected = expected_container_element_annotation(
            expected_return, {TypeKind.ITER}
        )
        if item_expected is None:
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 2:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(
            name not in {"predicate", "iterable"} for name in keyword_map
        ):
            return None
        predicate_expr: Expr | None = (
            projected_args[0] if projected_args else keyword_map.get("predicate")
        )
        iterable_expr: Expr | None = None
        if len(projected_args) == 2:
            iterable_expr = projected_args[1]
        elif "iterable" in keyword_map:
            iterable_expr = keyword_map["iterable"]
        if predicate_expr is None or iterable_expr is None:
            return None
        if "predicate" in keyword_map and projected_args:
            return None
        if "iterable" in keyword_map and len(projected_args) >= 2:
            return None
        predicate_expected = (
            None
            if isinstance(predicate_expr, Literal) and predicate_expr.value is None
            else callable_expected_annotation((item_expected,), "bool")
        )
        iterable_expected = iterable_source_expected_annotation(
            iterable_expr, item_expected
        )
        positional_expected: list[str | None] = []
        for index, _ in enumerate(projected_args):
            positional_expected.append(
                predicate_expected if index == 0 else iterable_expected
            )
        keyword_expected = {
            name: predicate_expected if name == "predicate" else iterable_expected
            for name in keyword_map
        }
        return tuple(positional_expected), keyword_expected

    def _zip_call_expected_annotations(
        self: _IterableBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_container_element_annotation = (
            # Cross-responsibility host contract.
            self._expected_container_element_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        builtin_call_keyword_aliases = (
            # Cross-responsibility host contract.
            self._builtin_call_keyword_aliases  # pyright: ignore[reportPrivateUsage]
        )
        iterable_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._iterable_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        item_expected = expected_container_element_annotation(
            expected_return, {TypeKind.ITER}
        )
        if item_expected is None:
            return None
        try:
            item_type = parse_type(item_expected)
        except ValueError:
            return None
        if item_type.kind != TypeKind.TUPLE:
            return None
        element_expected = tuple(str(arg) for arg in item_type.args)
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        keyword_map: dict[str, Expr] = {}
        original_keyword_names: dict[str, str] = {}
        for name, value in projected_kwargs:
            normalized_name = builtin_call_keyword_aliases("zip").get(name, name)
            if (
                normalized_name not in {"obj", "strict"}
                or normalized_name in keyword_map
            ):
                return None
            keyword_map[normalized_name] = value
            original_keyword_names[normalized_name] = name
        if "obj" in keyword_map and projected_args:
            return None
        source_exprs = [*projected_args]
        if "obj" in keyword_map:
            source_exprs.append(keyword_map["obj"])
        if len(source_exprs) != len(element_expected):
            return None
        source_expected = [
            iterable_source_expected_annotation(source_expr, expected)
            for source_expr, expected in zip(
                source_exprs, element_expected, strict=True
            )
        ]
        positional_expected = tuple(source_expected[: len(projected_args)])
        keyword_expected: dict[str, str | None] = {
            name: None for name, _ in projected_kwargs
        }
        if "obj" in keyword_map:
            keyword_expected[original_keyword_names["obj"]] = source_expected[-1]
        if "strict" in keyword_map:
            keyword_expected[original_keyword_names["strict"]] = "bool"
        return positional_expected, keyword_expected

    def _iter_call_expected_annotations(
        self: _IterableBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_container_element_annotation = (
            # Cross-responsibility host contract.
            self._expected_container_element_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        builtin_call_keyword_aliases = (
            # Cross-responsibility host contract.
            self._builtin_call_keyword_aliases  # pyright: ignore[reportPrivateUsage]
        )
        iterable_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._iterable_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        item_expected = expected_container_element_annotation(
            expected_return, {TypeKind.ITER}
        )
        if item_expected is None:
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 1:
            return None
        keyword_map: dict[str, Expr] = {}
        original_keyword_names: dict[str, str] = {}
        for name, value in projected_kwargs:
            normalized_name = builtin_call_keyword_aliases("iter").get(name, name)
            if normalized_name != "obj" or normalized_name in keyword_map:
                return None
            keyword_map[normalized_name] = value
            original_keyword_names[normalized_name] = name
        if "obj" in keyword_map and projected_args:
            return None
        source_expr: Expr | None = (
            projected_args[0] if projected_args else keyword_map.get("obj")
        )
        if source_expr is None:
            return None
        source_expected = iterable_source_expected_annotation(
            source_expr, item_expected
        )
        positional_expected = (source_expected,) if projected_args else ()
        keyword_expected: dict[str, str | None] = {
            name: None for name, _ in projected_kwargs
        }
        if "obj" in keyword_map:
            keyword_expected[original_keyword_names["obj"]] = source_expected
        return positional_expected, keyword_expected

    def _enumerate_call_expected_annotations(
        self: _IterableBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_container_element_annotation = (
            # Cross-responsibility host contract.
            self._expected_container_element_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations_from_param_map = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        iterable_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._iterable_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        item_expected = expected_container_element_annotation(
            expected_return, {TypeKind.ITER}
        )
        if item_expected is None:
            return None
        try:
            item_type = parse_type(item_expected)
        except ValueError:
            return None
        if item_type.kind != TypeKind.TUPLE or len(item_type.args) != 2:
            return None
        index_expected, source_item_expected = (str(arg) for arg in item_type.args)
        if not type_set_assignable_to(TypeSet.of(index_expected), "int64"):
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 2:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(
            name not in {"iterable", "start"} for name in keyword_map
        ):
            return None
        if "iterable" in keyword_map and projected_args:
            return None
        if "start" in keyword_map and len(projected_args) >= 2:
            return None
        source_expr = (
            projected_args[0] if projected_args else keyword_map.get("iterable")
        )
        if source_expr is None:
            return None
        return call_layout_expected_annotations_from_param_map(
            ("iterable", "start"),
            projected_args,
            projected_kwargs,
            {
                "iterable": iterable_source_expected_annotation(
                    source_expr, source_item_expected
                ),
                "start": "int64",
            },
        )

    def _iterable_bool_reduction_call_expected_annotations(
        self: _IterableBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_accepts_bool = (
            # Cross-responsibility host contract.
            self._expected_accepts_bool  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        builtin_call_keyword_aliases = (
            # Cross-responsibility host contract.
            self._builtin_call_keyword_aliases  # pyright: ignore[reportPrivateUsage]
        )
        iterable_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._iterable_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_bool(expected_return):
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 1:
            return None
        keyword_map: dict[str, Expr] = {}
        original_keyword_names: dict[str, str] = {}
        for name, value in projected_kwargs:
            normalized_name = builtin_call_keyword_aliases(expr.name).get(name, name)
            if normalized_name != "obj" or normalized_name in keyword_map:
                return None
            keyword_map[normalized_name] = value
            original_keyword_names[normalized_name] = name
        if "obj" in keyword_map and projected_args:
            return None
        source_expr: Expr | None = (
            projected_args[0] if projected_args else keyword_map.get("obj")
        )
        if source_expr is None:
            return None
        source_expected = iterable_source_expected_annotation(source_expr, "bool")
        positional_expected = (source_expected,) if projected_args else ()
        keyword_expected: dict[str, str | None] = {
            name: None for name, _ in projected_kwargs
        }
        if "obj" in keyword_map:
            keyword_expected[original_keyword_names["obj"]] = source_expected
        return positional_expected, keyword_expected
