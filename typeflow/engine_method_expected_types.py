"""TypeFlow builtin method expected-type responsibilities."""

from __future__ import annotations

__all__ = ["MethodExpectedTypes"]

from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import STR_PREDICATE_METHODS
from typeflow.model import (
    Expr,
    MethodCall,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _MethodExpectedTypesHost(Protocol):
    """Minimal host contract required for builtin method expected-type analysis."""

    def _expected_dict_entry_annotations(
        self, expected: str
    ) -> tuple[str, str] | None: ...

    def _projected_positional_arg_exprs(
        self, args: tuple[Expr, ...]
    ) -> tuple[Expr, ...] | None: ...

    def _projected_call_kwargs(
        self,
        kwargs: tuple[tuple[str, Expr], ...],
        kwarg_unpacks: tuple[Expr, ...],
    ) -> tuple[tuple[str, Expr], ...] | None: ...

    def _iterable_source_expected_annotation(
        self, source_expr: Expr, element_expected: str
    ) -> str: ...

    def _dict_constructor_source_expected_annotation(
        self,
        source_expr: Expr,
        env: TypeEnv,
        key_expected: str,
        value_expected: str,
    ) -> str: ...

    def _single_container_element_storage(
        self, receiver: AbstractValue, kind: TypeKind
    ) -> str | None: ...

    def _dict_receiver_key_value_types(
        self, receiver: AbstractValue, typ: TypeKey
    ) -> tuple[TypeKey, TypeKey]: ...

    def _method_receiver_dispatch_types(
        self, receiver_value: AbstractValue
    ) -> tuple[TypeKey, ...]: ...

    def _static_expected_binding_value_for_expr(
        self, expr: Expr, env: TypeEnv
    ) -> AbstractValue | None: ...

    def _receiver_single_container_element_annotation(
        self, receiver_value: AbstractValue, container_kind: TypeKind
    ) -> str | None: ...

    def _dict_receiver_expected_entry_annotations(
        self, receiver_value: AbstractValue
    ) -> tuple[str, str] | None: ...

    def _dict_receiver_expected_value_annotation(
        self, receiver_value: AbstractValue
    ) -> str | None: ...

    def _call_layout_expected_annotations_from_param_map(
        self,
        param_names: tuple[str, ...],
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        param_expected: dict[str, str | None],
    ) -> tuple[tuple[str | None, ...], dict[str, str | None]] | None: ...

    def _builtin_method_param_expected_annotations(
        self,
        receiver_value: AbstractValue,
        method_name: str,
        *,
        expected_return: str | None = None,
    ) -> dict[str, str | None] | None: ...

    def _builtin_method_param_expected_annotations_for_type(
        self,
        receiver_value: AbstractValue,
        typ: TypeKey,
        method_name: str,
        *,
        expected_return: str | None = None,
    ) -> dict[str, str | None] | None: ...

    def _builtin_contains_value_expected_annotation(
        self, receiver_value: AbstractValue, typ: TypeKey
    ) -> str | None: ...


def _string_expected_annotations(method_name: str) -> dict[str, str | None]:
    """Return expected argument types for string builtins."""

    if method_name in {
        "__str__",
        "codepoint_len",
        "grapheme_len",
        "lower",
        "upper",
        "casefold",
        "capitalize",
        "title",
        "swapcase",
        *STR_PREDICATE_METHODS,
    }:
        return {}
    if method_name == "startswith":
        return {"prefix": "str", "start": "int64", "end": "int64"}
    if method_name == "endswith":
        return {"suffix": "str", "start": "int64", "end": "int64"}
    if method_name in {"find", "rfind", "index", "rindex", "count"}:
        return {"sub": "str", "start": "int64", "end": "int64"}
    if method_name == "replace":
        return {"old": "str", "new": "str", "count": "int64"}
    if method_name in {"center", "ljust", "rjust"}:
        return {"width": "int64", "fillchar": "str"}
    if method_name == "zfill":
        return {"width": "int64"}
    if method_name == "expandtabs":
        return {"tabsize": "int64"}
    if method_name in {"strip", "lstrip", "rstrip"}:
        return {"chars": "str"}
    if method_name == "removeprefix":
        return {"prefix": "str"}
    if method_name == "removesuffix":
        return {"suffix": "str"}
    if method_name in {"split", "rsplit"}:
        return {"sep": "str", "maxsplit": "int64"}
    if method_name == "splitlines":
        return {"keepends": "bool"}
    if method_name in {"partition", "rpartition"}:
        return {"sep": "str"}
    if method_name in {"byte_at", "codepoint_at"}:
        return {"index": "int64"}
    if method_name == "byte_slice":
        return {"start": "int64", "stop": "int64"}
    return {}


def _sequence_expected_annotations(
    host: _MethodExpectedTypesHost,
    receiver_value: AbstractValue,
    typ: TypeKey,
    method_name: str,
) -> dict[str, str | None] | None:
    """Return expected argument types for list/tuple/array/range builtins."""

    single_container_element_storage = (
        # Cross-responsibility host contract.
        host._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
    )
    if typ.kind in {TypeKind.LIST, TypeKind.ILIST} and typ.args:
        element = single_container_element_storage(receiver_value, typ.kind) or str(
            typ.args[0]
        )
        if method_name in {"append", "remove", "index", "count"}:
            return {"value": element}
        if method_name == "insert":
            return {"index": "int64", "value": element}
        if method_name == "pop":
            return {"index": "int64"}
        if method_name == "sort":
            return {"key": f"callable[[{element}], unknown]", "reverse": "bool"}
        return {}
    if typ.kind == TypeKind.TUPLE:
        element = (
            TypeSet.from_iterable(typ.args).to_storage_type() if typ.args else "never"
        )
        if method_name == "index":
            return {"value": element, "start": "int64", "end": "int64"}
        if method_name == "count":
            return {"value": element}
        return {}
    if typ.kind == TypeKind.ARRAY and typ.args:
        element = str(typ.args[0])
        if method_name == "index":
            return {"value": element, "start": "int64", "end": "int64"}
        if method_name == "count":
            return {"value": element}
        return {}
    if typ == parse_type("range") and method_name in {"index", "count"}:
        return {"value": "int64"}
    return None


def _dict_expected_annotations(
    host: _MethodExpectedTypesHost,
    receiver_value: AbstractValue,
    typ: TypeKey,
    method_name: str,
    expected_return: str | None,
) -> dict[str, str | None] | None:
    """Return expected argument types for dict builtins."""

    dict_receiver_key_value_types = (
        # Cross-responsibility host contract.
        host._dict_receiver_key_value_types  # pyright: ignore[reportPrivateUsage]
    )
    if typ.kind != TypeKind.DICT or len(typ.args) != 2:
        return None
    key_type, value_type = dict_receiver_key_value_types(receiver_value, typ)
    key = str(key_type)
    value = str(value_type)
    if method_name in {"get", "pop"}:
        return {"key": key, "default": expected_return}
    if method_name == "setdefault":
        return {"key": key, "default": value}
    if method_name == "remove":
        return {"key": key}
    return {}


def _set_expected_annotations(
    host: _MethodExpectedTypesHost,
    receiver_value: AbstractValue,
    typ: TypeKey,
    method_name: str,
) -> dict[str, str | None] | None:
    """Return expected argument types for set builtins."""

    single_container_element_storage = (
        # Cross-responsibility host contract.
        host._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
    )
    if typ.kind != TypeKind.SET or not typ.args:
        return None
    element = single_container_element_storage(receiver_value, TypeKind.SET) or str(
        typ.args[0]
    )
    if method_name in {"add", "remove", "discard"}:
        return {"value": element}
    return {}


class MethodExpectedTypes:
    """Infer argument and receiver types for dict/container builtin methods."""

    def _dict_fromkeys_method_expected_annotations(
        self: _MethodExpectedTypesHost,
        expr: MethodCall,
        expected_return: str | None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_dict_entry_annotations = (
            # Cross-responsibility host contract.
            self._expected_dict_entry_annotations  # pyright: ignore[reportPrivateUsage]
        )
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
        call_layout_expected_annotations_from_param_map = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        dict_expected = (
            expected_dict_entry_annotations(expected_return)
            if expected_return is not None
            else None
        )
        if dict_expected is None:
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if (
            projected_args is None
            or projected_kwargs is None
            or len(projected_args) > 2
        ):
            return None
        param_names = ("iterable", "value")
        supplied: dict[str, Expr] = {}
        for index, arg in enumerate(projected_args):
            supplied[param_names[index]] = arg
        for name, value in projected_kwargs:
            if name not in param_names or name in supplied:
                return None
            supplied[name] = value
        iterable_expr = supplied.get("iterable")
        if iterable_expr is None:
            return None
        key_expected, value_expected = dict_expected
        source_expected = iterable_source_expected_annotation(
            iterable_expr, key_expected
        )
        return call_layout_expected_annotations_from_param_map(
            param_names,
            projected_args,
            projected_kwargs,
            {"iterable": source_expected, "value": value_expected},
        )

    def _dict_update_method_expected_annotations(
        self: _MethodExpectedTypesHost,
        expr: MethodCall,
        receiver_value: AbstractValue,
        env: TypeEnv,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        dict_receiver_expected_entry_annotations = (
            # Cross-responsibility host contract.
            self._dict_receiver_expected_entry_annotations  # pyright: ignore[reportPrivateUsage]
        )
        dict_constructor_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._dict_constructor_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 1:
            return None
        entry_expected = dict_receiver_expected_entry_annotations(receiver_value)
        if entry_expected is None:
            return None
        key_expected, value_expected = entry_expected
        source_expected = (
            dict_constructor_source_expected_annotation(
                projected_args[0], env, key_expected, value_expected
            )
            if projected_args
            else None
        )
        positional_expected = tuple(source_expected for _ in projected_args)
        keyword_expected: dict[str, str | None] = {}
        for name, value in projected_kwargs:
            is_source_keyword = (
                name == "source" and not projected_args and len(projected_kwargs) == 1
            )
            keyword_expected[name] = (
                dict_constructor_source_expected_annotation(
                    value, env, key_expected, value_expected
                )
                if is_source_keyword
                else value_expected
            )
        if not positional_expected and not any(
            expected is not None for expected in keyword_expected.values()
        ):
            return None
        return positional_expected, keyword_expected

    def _iterable_source_method_expected_annotations(
        self: _MethodExpectedTypesHost,
        expr: MethodCall,
        receiver_value: AbstractValue,
        container_kind: TypeKind,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        receiver_single_container_element_annotation = (
            # Cross-responsibility host contract.
            self._receiver_single_container_element_annotation  # pyright: ignore[reportPrivateUsage]
        )
        iterable_source_expected_annotation = (
            # Cross-responsibility host contract.
            self._iterable_source_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        element_expected = receiver_single_container_element_annotation(
            receiver_value, container_kind
        )
        if element_expected is None:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(
            name != "iterable" for name in keyword_map
        ):
            return None
        if "iterable" in keyword_map and projected_args:
            return None
        if container_kind == TypeKind.LIST and len(projected_args) > 1:
            return None
        positional_expected = tuple(
            iterable_source_expected_annotation(arg, element_expected)
            for arg in projected_args
        )
        keyword_expected: dict[str, str | None] = {
            name: iterable_source_expected_annotation(value, element_expected)
            for name, value in keyword_map.items()
        }
        if not positional_expected and not keyword_expected:
            return None
        return positional_expected, keyword_expected

    def _single_iterable_source_method_expected_annotations(
        self: _MethodExpectedTypesHost,
        expr: MethodCall,
        element_expected: str,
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
        if len(projected_args) > 1:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(
            name != "iterable" for name in keyword_map
        ):
            return None
        if "iterable" in keyword_map and projected_args:
            return None
        source_expr: Expr | None = (
            projected_args[0] if projected_args else keyword_map.get("iterable")
        )
        if source_expr is None:
            return None
        source_expected = iterable_source_expected_annotation(
            source_expr, element_expected
        )
        positional_expected = (source_expected,) if projected_args else ()
        keyword_expected: dict[str, str | None] = {
            name: source_expected for name in keyword_map
        }
        return positional_expected, keyword_expected

    def _receiver_single_container_element_annotation(
        self: _MethodExpectedTypesHost,
        receiver_value: AbstractValue,
        container_kind: TypeKind,
    ) -> str | None:
        single_container_element_storage = (
            # Cross-responsibility host contract.
            self._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
        )
        element_types: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            if typ.kind != container_kind or not typ.args:
                return None
            storage_element = single_container_element_storage(
                receiver_value, container_kind
            )
            if storage_element is not None:
                try:
                    element_types.extend(
                        type_members_from_storage_type(storage_element)
                    )
                except ValueError:
                    return storage_element
                continue
            element_types.append(typ.args[0])
        if not element_types:
            return None
        return TypeSet.from_iterable(element_types).to_storage_type()

    def _dict_receiver_expected_value_annotation(
        self: _MethodExpectedTypesHost, receiver_value: AbstractValue
    ) -> str | None:
        dict_receiver_expected_entry_annotations = (
            # Cross-responsibility host contract.
            self._dict_receiver_expected_entry_annotations  # pyright: ignore[reportPrivateUsage]
        )
        entry_expected = dict_receiver_expected_entry_annotations(receiver_value)
        if entry_expected is None:
            return None
        return entry_expected[1]

    def _dict_receiver_expected_entry_annotations(
        self: _MethodExpectedTypesHost, receiver_value: AbstractValue
    ) -> tuple[str, str] | None:
        dict_receiver_key_value_types = (
            # Cross-responsibility host contract.
            self._dict_receiver_key_value_types  # pyright: ignore[reportPrivateUsage]
        )
        key_types: list[TypeKey] = []
        value_types: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            if typ.kind != TypeKind.DICT or len(typ.args) != 2:
                return None
            key_type, value_type = dict_receiver_key_value_types(receiver_value, typ)
            key_types.append(key_type)
            value_types.append(value_type)
        if not key_types or not value_types:
            return None
        return TypeSet.from_iterable(
            key_types
        ).to_storage_type(), TypeSet.from_iterable(value_types).to_storage_type()

    def _call_layout_expected_annotations_from_param_map(
        self: _MethodExpectedTypesHost,
        param_names: tuple[str, ...],
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        param_expected: dict[str, str | None],
    ) -> tuple[tuple[str | None, ...], dict[str, str | None]] | None:
        if len(projected_args) > len(param_names):
            return None
        name_to_index = {name: index for index, name in enumerate(param_names)}
        supplied: set[str] = set()
        positional_expected: list[str | None] = []
        for index, _ in enumerate(projected_args):
            name = param_names[index]
            supplied.add(name)
            positional_expected.append(param_expected.get(name))
        keyword_expected: dict[str, str | None] = {}
        for name, _ in projected_kwargs:
            if name in supplied:
                return None
            if name not in name_to_index:
                return None
            supplied.add(name)
            keyword_expected[name] = param_expected.get(name)
        return tuple(positional_expected), keyword_expected

    def _builtin_method_param_expected_annotations(
        self: _MethodExpectedTypesHost,
        receiver_value: AbstractValue,
        method_name: str,
        *,
        expected_return: str | None = None,
    ) -> dict[str, str | None] | None:
        method_receiver_dispatch_types = (
            # Cross-responsibility host contract.
            self._method_receiver_dispatch_types  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_param_expected_annotations_for_type = (
            # Cross-responsibility host contract.
            self._builtin_method_param_expected_annotations_for_type  # pyright: ignore[reportPrivateUsage]
        )
        merged: dict[str, str | None] = {}
        saw_expected = False
        for typ in method_receiver_dispatch_types(receiver_value):
            expected = builtin_method_param_expected_annotations_for_type(
                receiver_value,
                typ,
                method_name,
                expected_return=expected_return,
            )
            if expected is None:
                return None
            for name, annotation in expected.items():
                existing = merged.get(name)
                if (
                    existing is not None
                    and annotation is not None
                    and existing != annotation
                ):
                    return None
                if name in merged and merged[name] != annotation:
                    return None
                merged[name] = annotation
                saw_expected = saw_expected or annotation is not None
        return merged if saw_expected else None

    def _builtin_method_param_expected_annotations_for_type(
        self: _MethodExpectedTypesHost,
        receiver_value: AbstractValue,
        typ: TypeKey,
        method_name: str,
        *,
        expected_return: str | None = None,
    ) -> dict[str, str | None] | None:
        builtin_contains_value_expected_annotation = (
            # Cross-responsibility host contract.
            self._builtin_contains_value_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        contains_expected = builtin_contains_value_expected_annotation(
            receiver_value, typ
        )
        if method_name == "contains" and contains_expected is not None:
            return {"value": contains_expected}
        if typ == parse_type("str"):
            return _string_expected_annotations(method_name)
        sequence_expected = _sequence_expected_annotations(
            self, receiver_value, typ, method_name
        )
        if sequence_expected is not None:
            return sequence_expected
        dict_expected = _dict_expected_annotations(
            self, receiver_value, typ, method_name, expected_return
        )
        if dict_expected is not None:
            return dict_expected
        set_expected = _set_expected_annotations(self, receiver_value, typ, method_name)
        if set_expected is not None:
            return set_expected
        return {}

    def _builtin_contains_value_expected_annotation(
        self: _MethodExpectedTypesHost, receiver_value: AbstractValue, typ: TypeKey
    ) -> str | None:
        single_container_element_storage = (
            # Cross-responsibility host contract.
            self._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
        )
        dict_receiver_key_value_types = (
            # Cross-responsibility host contract.
            self._dict_receiver_key_value_types  # pyright: ignore[reportPrivateUsage]
        )
        if typ == parse_type("str"):
            return "str"
        if typ == parse_type("range"):
            return "int64"
        if (
            typ.kind
            in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ITER,
                TypeKind.ARRAY,
            }
            and typ.args
        ):
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET}:
                return single_container_element_storage(
                    receiver_value, typ.kind
                ) or str(typ.args[0])
            return str(typ.args[0])
        if typ.kind == TypeKind.TUPLE:
            return (
                TypeSet.from_iterable(typ.args).to_storage_type()
                if typ.args
                else "never"
            )
        if typ.kind == TypeKind.DICT and len(typ.args) == 2:
            key_type, _ = dict_receiver_key_value_types(receiver_value, typ)
            return str(key_type)
        if typ.kind in {TypeKind.DICT_KEYS, TypeKind.DICT_VALUES} and typ.args:
            return str(typ.args[0])
        if typ.kind == TypeKind.DICT_ITEMS and len(typ.args) == 2:
            return f"tuple[{typ.args[0]}, {typ.args[1]}]"
        return None
