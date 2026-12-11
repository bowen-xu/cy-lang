"""TypeFlow string method and static string-result responsibilities."""

from __future__ import annotations

__all__ = ["StringMethods"]

from collections.abc import Callable, Sequence
from typing import Protocol, cast

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeSet,
)
from typeflow.engine_constants import (
    STATIC_SEARCH_MISSING,
    STR_PREDICATE_METHODS,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import MethodCall
from typeflow.types import TypeKind


class _StringMethodsHost(Protocol):
    """Minimal host collaboration contract required for string method/static result analysis."""

    def _check_int_index(self, index: AbstractValue, context: str) -> None: ...

    def _container_site_id(self, expr: MethodCall | None, prefix: str) -> str: ...

    def _check_bool_like(self, value: AbstractValue, context: str) -> None: ...

    def _iter_element_value_from_storage(
        self,
        value: AbstractValue,
        origin: str,
        storage_type: str | None = None,
    ) -> AbstractValue: ...

    def _type_set_assignable_to(
        self,
        actual: TypeSet,
        expected: str,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool: ...

    def _static_iterable_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_iterable_len(self, value: AbstractValue) -> int | None: ...

    def _infer_str_scalar_method(
        self, name: str, receiver: AbstractValue, args: list[AbstractValue]
    ) -> AbstractValue | None: ...

    def _infer_str_search_method(
        self, name: str, receiver: AbstractValue, args: list[AbstractValue]
    ) -> AbstractValue | None: ...

    def _infer_str_transform_method(
        self, name: str, receiver: AbstractValue, args: list[AbstractValue]
    ) -> AbstractValue | None: ...

    def _infer_str_trim_method(
        self, name: str, receiver: AbstractValue, args: list[AbstractValue]
    ) -> AbstractValue | None: ...

    def _infer_str_collection_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue | None: ...

    def _infer_str_split_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue: ...

    def _infer_str_splitlines_method(
        self,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue: ...

    def _infer_str_partition_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue: ...

    def _infer_str_join_method(
        self,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue: ...

    def _check_str_argument(self, value: AbstractValue, context: str) -> None: ...

    def _check_non_empty_static_str_argument(
        self, value: AbstractValue, context: str
    ) -> None: ...

    def _static_str_splitlines_result(
        self, receiver: AbstractValue, args: list[AbstractValue]
    ) -> object: ...

    def _static_str_join_result(
        self, receiver: AbstractValue, iterable: AbstractValue
    ) -> str | None: ...

    def _static_str_byte_at(
        self, receiver: AbstractValue, index: AbstractValue
    ) -> int | None: ...

    def _static_str_byte_slice(
        self,
        receiver: AbstractValue,
        start: AbstractValue,
        stop: AbstractValue,
    ) -> str | None: ...

    def _static_str_codepoint_at(
        self, receiver: AbstractValue, index: AbstractValue
    ) -> int | None: ...

    def _static_ascii_grapheme_len(self, receiver: AbstractValue) -> int | None: ...

    def _check_optional_str_bounds(
        self, args: Sequence[AbstractValue], context: str
    ) -> None: ...

    def _static_str_bounds(
        self, args: Sequence[AbstractValue]
    ) -> tuple[int, ...] | None: ...


class StringMethods:
    """Infer static results for string methods, indexing, slicing, and searching."""

    def _infer_str_method(
        self: _StringMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue:
        infer_str_scalar_method = (
            # Cross-responsibility host contract.
            self._infer_str_scalar_method  # pyright: ignore[reportPrivateUsage]
        )
        infer_str_search_method = (
            # Cross-responsibility host contract.
            self._infer_str_search_method  # pyright: ignore[reportPrivateUsage]
        )
        infer_str_transform_method = (
            # Cross-responsibility host contract.
            self._infer_str_transform_method  # pyright: ignore[reportPrivateUsage]
        )
        infer_str_trim_method = (
            # Cross-responsibility host contract.
            self._infer_str_trim_method  # pyright: ignore[reportPrivateUsage]
        )
        infer_str_collection_method = (
            # Cross-responsibility host contract.
            self._infer_str_collection_method  # pyright: ignore[reportPrivateUsage]
        )
        scalar_result = infer_str_scalar_method(name, receiver, args)
        if scalar_result is not None:
            return scalar_result
        if name in STR_PREDICATE_METHODS:
            if args:
                raise TypeFlowError(f"str.{name} expects 0 arguments")
            if isinstance(receiver.const_value, str):
                predicate = cast(
                    Callable[[], bool], getattr(receiver.const_value, name)
                )
                const_value = predicate()
                return AbstractValue.of_type(
                    "bool", const_value=const_value, origin=f"str.{name}"
                )
            return AbstractValue.of_type("bool", origin=f"str.{name}")
        search_result = infer_str_search_method(name, receiver, args)
        if search_result is not None:
            return search_result
        transform_result = infer_str_transform_method(name, receiver, args)
        if transform_result is not None:
            return transform_result
        trim_result = infer_str_trim_method(name, receiver, args)
        if trim_result is not None:
            return trim_result
        collection_result = infer_str_collection_method(name, receiver, args, call_expr)
        if collection_result is not None:
            return collection_result
        raise TypeFlowError(f"unsupported str method {name}")

    def _infer_str_transform_method(
        self: _StringMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue | None:
        """Infer string replacement, case conversion, alignment, and tab expansion methods."""
        check_str_argument = (
            # Cross-responsibility host contract.
            self._check_str_argument  # pyright: ignore[reportPrivateUsage]
        )
        check_int_index = (
            # Cross-responsibility host contract.
            self._check_int_index  # pyright: ignore[reportPrivateUsage]
        )
        if name == "replace":
            if len(args) not in {2, 3}:
                raise TypeFlowError("str.replace expects 2 or 3 arguments")
            check_str_argument(args[0], "str.replace")
            check_str_argument(args[1], "str.replace")
            if len(args) == 3:
                check_int_index(args[2], "str.replace count")
            if (
                isinstance(receiver.const_value, str)
                and isinstance(args[0].const_value, str)
                and isinstance(args[1].const_value, str)
                and (len(args) == 2 or isinstance(args[2].const_value, int))
            ):
                count = (
                    args[2].const_value
                    if len(args) == 3 and isinstance(args[2].const_value, int)
                    else -1
                )
                return AbstractValue.of_type(
                    "str",
                    const_value=receiver.const_value.replace(
                        args[0].const_value, args[1].const_value, count
                    ),
                    origin="str.replace",
                )
            return AbstractValue.of_type("str", origin="str.replace")
        if name in {"lower", "upper", "casefold", "capitalize", "title", "swapcase"}:
            if args:
                raise TypeFlowError(f"str.{name} expects 0 arguments")
            if isinstance(receiver.const_value, str):
                transform = cast(Callable[[], str], getattr(receiver.const_value, name))
                value = transform()
                return AbstractValue.of_type(
                    "str", const_value=value, origin=f"str.{name}"
                )
            return AbstractValue.of_type("str", origin=f"str.{name}")
        if name in {"center", "ljust", "rjust"}:
            if len(args) not in {1, 2}:
                raise TypeFlowError(f"str.{name} expects 1 or 2 arguments")
            check_int_index(args[0], f"str.{name} width")
            if len(args) == 2:
                check_str_argument(args[1], f"str.{name}")
                if (
                    isinstance(args[1].const_value, str)
                    and len(args[1].const_value) != 1
                ):
                    raise TypeFlowError(
                        f"str.{name} fill character must be exactly one Unicode scalar"
                    )
            if (
                isinstance(receiver.const_value, str)
                and isinstance(args[0].const_value, int)
                and (len(args) == 1 or isinstance(args[1].const_value, str))
            ):
                fill = cast(str, args[1].const_value if len(args) == 2 else " ")
                align = cast(
                    Callable[[int, str], str], getattr(receiver.const_value, name)
                )
                value = align(args[0].const_value, fill)
                return AbstractValue.of_type(
                    "str", const_value=value, origin=f"str.{name}"
                )
            return AbstractValue.of_type("str", origin=f"str.{name}")
        if name == "zfill":
            if len(args) != 1:
                raise TypeFlowError("str.zfill expects 1 argument")
            check_int_index(args[0], "str.zfill width")
            if isinstance(receiver.const_value, str) and isinstance(
                args[0].const_value, int
            ):
                return AbstractValue.of_type(
                    "str",
                    const_value=receiver.const_value.zfill(args[0].const_value),
                    origin="str.zfill",
                )
            return AbstractValue.of_type("str", origin="str.zfill")
        if name != "expandtabs":
            return None
        if len(args) > 1:
            raise TypeFlowError("str.expandtabs expects 0 or 1 argument")
        if args:
            check_int_index(args[0], "str.expandtabs tabsize")
        if isinstance(receiver.const_value, str) and (
            not args or isinstance(args[0].const_value, int)
        ):
            tabsize = (
                args[0].const_value
                if args and isinstance(args[0].const_value, int)
                else 8
            )
            return AbstractValue.of_type(
                "str",
                const_value=receiver.const_value.expandtabs(tabsize),
                origin="str.expandtabs",
            )
        return AbstractValue.of_type("str", origin="str.expandtabs")

    def _infer_str_trim_method(
        self: _StringMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue | None:
        """Infer string trim and prefix/suffix removal methods."""
        check_str_argument = (
            # Cross-responsibility host contract.
            self._check_str_argument  # pyright: ignore[reportPrivateUsage]
        )
        if name in {"strip", "lstrip", "rstrip"}:
            if len(args) > 1:
                raise TypeFlowError(f"str.{name} expects 0 or 1 argument")
            if args:
                check_str_argument(args[0], f"str.{name}")
            if isinstance(receiver.const_value, str) and (
                not args or isinstance(args[0].const_value, str)
            ):
                chars = (
                    args[0].const_value
                    if args and isinstance(args[0].const_value, str)
                    else None
                )
                if name == "strip":
                    value = receiver.const_value.strip(chars)
                elif name == "lstrip":
                    value = receiver.const_value.lstrip(chars)
                else:
                    value = receiver.const_value.rstrip(chars)
                return AbstractValue.of_type(
                    "str", const_value=value, origin=f"str.{name}"
                )
            return AbstractValue.of_type("str", origin=f"str.{name}")
        if name not in {"removeprefix", "removesuffix"}:
            return None
        if len(args) != 1:
            raise TypeFlowError(f"str.{name} expects 1 argument")
        check_str_argument(args[0], f"str.{name}")
        if isinstance(receiver.const_value, str) and isinstance(
            args[0].const_value, str
        ):
            value = (
                receiver.const_value.removeprefix(args[0].const_value)
                if name == "removeprefix"
                else receiver.const_value.removesuffix(args[0].const_value)
            )
            return AbstractValue.of_type("str", const_value=value, origin=f"str.{name}")
        return AbstractValue.of_type("str", origin=f"str.{name}")

    def _infer_str_collection_method(
        self: _StringMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue | None:
        """Infer collection results for string split, partition, and join."""
        if name in {"split", "rsplit"}:
            # Cross-host
            return self._infer_str_split_method(  # pyright: ignore[reportPrivateUsage]
                name, receiver, args, call_expr
            )
        if name == "splitlines":
            # Cross
            return self._infer_str_splitlines_method(  # pyright: ignore[reportPrivateUsage]
                receiver, args, call_expr
            )
        if name in {"partition", "rpartition"}:
            # Cross-host
            return self._infer_str_partition_method(  # pyright: ignore[reportPrivateUsage]
                name, receiver, args
            )
        if name == "join":
            # Cross-host
            return self._infer_str_join_method(  # pyright: ignore[reportPrivateUsage]
                receiver, args
            )
        return None

    def _infer_str_split_method(
        self: _StringMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue:
        """Infer split/rsplit while preserving available static element values."""

        check_str_argument = (
            # Cross-host
            self._check_str_argument  # pyright: ignore[reportPrivateUsage]
        )
        check_non_empty = (
            # Cross
            self._check_non_empty_static_str_argument  # pyright: ignore[reportPrivateUsage]
        )
        check_int_index = (
            # Cross-host
            self._check_int_index  # pyright: ignore[reportPrivateUsage]
        )
        container_site_id = (
            # Cross-host
            self._container_site_id  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) > 2:
            raise TypeFlowError(f"str.{name} expects 0 to 2 arguments")
        if args:
            check_str_argument(args[0], f"str.{name}")
            check_non_empty(args[0], f"str.{name} separator")
        if len(args) == 2:
            check_int_index(args[1], f"str.{name} maxsplit")

        split_result: object = UNKNOWN_CONST
        if (
            isinstance(receiver.const_value, str)
            and (not args or isinstance(args[0].const_value, str))
            and (len(args) < 2 or isinstance(args[1].const_value, int))
        ):
            if not args:
                split = cast(
                    Callable[[], list[str]],
                    getattr(receiver.const_value, name),
                )
                parts = split()
            elif len(args) == 1:
                split = cast(
                    Callable[[str], list[str]],
                    getattr(receiver.const_value, name),
                )
                parts = split(cast(str, args[0].const_value))
            else:
                split = cast(
                    Callable[[str, int], list[str]],
                    getattr(receiver.const_value, name),
                )
                parts = split(
                    cast(str, args[0].const_value),
                    cast(int, args[1].const_value),
                )
            split_result = tuple(
                AbstractValue.of_type(
                    "str",
                    const_value=part,
                    origin=f"str.{name} item",
                )
                for part in parts
            )
        object_ids = (
            (container_site_id(call_expr, "list"),) if call_expr is not None else ()
        )
        return AbstractValue.of_type(
            "list[str]",
            object_ids=object_ids,
            const_value=split_result,
            origin=f"str.{name}",
        )

    def _infer_str_splitlines_method(
        self: _StringMethodsHost,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue:
        """Infer splitlines and register the list allocation site."""

        check_bool_like = (
            # Cross-host
            self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        )
        static_result = (
            # Cross-host
            self._static_str_splitlines_result  # pyright: ignore[reportPrivateUsage]
        )
        container_site_id = (
            # Cross-host
            self._container_site_id  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) > 1:
            raise TypeFlowError("str.splitlines expects 0 or 1 argument")
        if args:
            check_bool_like(args[0], "str.splitlines keepends")
        object_ids = (
            (container_site_id(call_expr, "list"),) if call_expr is not None else ()
        )
        return AbstractValue.of_type(
            "list[str]",
            object_ids=object_ids,
            const_value=static_result(receiver, args),
            origin="str.splitlines",
        )

    def _infer_str_partition_method(
        self: _StringMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue:
        """Infer 3-tuple results for partition/rpartition."""

        check_str_argument = (
            # Cross-host
            self._check_str_argument  # pyright: ignore[reportPrivateUsage]
        )
        check_non_empty = (
            # Cross-host
            self._check_non_empty_static_str_argument  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) != 1:
            raise TypeFlowError(f"str.{name} expects 1 argument")
        check_str_argument(args[0], f"str.{name}")
        check_non_empty(args[0], f"str.{name} separator")
        const_value: object = UNKNOWN_CONST
        if isinstance(receiver.const_value, str) and isinstance(
            args[0].const_value,
            str,
        ):
            parts = (
                receiver.const_value.partition(args[0].const_value)
                if name == "partition"
                else receiver.const_value.rpartition(args[0].const_value)
            )
            const_value = tuple(
                AbstractValue.of_type(
                    "str",
                    const_value=part,
                    origin=f"str.{name} item",
                )
                for part in parts
            )
        return AbstractValue.of_type(
            "tuple[str, str, str]",
            const_value=const_value,
            origin=f"str.{name}",
        )

    def _infer_str_join_method(
        self: _StringMethodsHost,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue:
        """Infer element constraints and static string results for join."""

        iter_element = (
            # Cross-host
            self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-host
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        static_join = (
            # Cross-host
            self._static_str_join_result  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) != 1:
            raise TypeFlowError("str.join expects 1 argument")
        item = iter_element(args[0], "str.join item")
        if not type_set_assignable_to(item.type_set, "str"):
            raise TypeFlowError(
                f"str.join cannot accept element type {item.type_set.to_storage_type()} "
                + "for str iterable"
            )
        const_value = static_join(receiver, args[0])
        return (
            AbstractValue.of_type("str", const_value=const_value, origin="str.join")
            if const_value is not None
            else AbstractValue.of_type("str", origin="str.join")
        )

    def _static_str_splitlines_result(
        self: _StringMethodsHost,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> object:
        """Compute the static element sequence for splitlines; return UNKNOWN_CONST when unknown."""
        if not isinstance(receiver.const_value, str) or (
            args and not isinstance(args[0].const_value, bool)
        ):
            return UNKNOWN_CONST
        keepends = (
            args[0].const_value
            if args and isinstance(args[0].const_value, bool)
            else False
        )
        parts = receiver.const_value.splitlines(keepends)
        return tuple(
            AbstractValue.of_type("str", const_value=part, origin="str.splitlines item")
            for part in parts
        )

    def _infer_str_scalar_method(
        self: _StringMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue | None:
        """Infer scalar, byte, and code-point query methods on strings."""
        check_int_index = (
            # Cross-responsibility host contract.
            self._check_int_index  # pyright: ignore[reportPrivateUsage]
        )
        static_str_byte_at = (
            # Cross-responsibility host contract.
            self._static_str_byte_at  # pyright: ignore[reportPrivateUsage]
        )
        static_str_byte_slice = (
            # Cross-responsibility host contract.
            self._static_str_byte_slice  # pyright: ignore[reportPrivateUsage]
        )
        static_str_codepoint_at = (
            # Cross-responsibility host contract.
            self._static_str_codepoint_at  # pyright: ignore[reportPrivateUsage]
        )
        static_ascii_grapheme_len = (
            # Cross-responsibility host contract.
            self._static_ascii_grapheme_len  # pyright: ignore[reportPrivateUsage]
        )
        if name == "__str__":
            if args:
                raise TypeFlowError("str.__str__ expects 0 arguments")
            return AbstractValue.of_type(
                "str", const_value=receiver.const_value, origin="str.__str__"
            )
        if name == "byte_at":
            if len(args) != 1:
                raise TypeFlowError("str.byte_at expects 1 argument")
            check_int_index(args[0], "str.byte_at")
            const_value = static_str_byte_at(receiver, args[0])
            return (
                AbstractValue.of_type(
                    "uint8", const_value=const_value, origin="str.byte_at"
                )
                if const_value is not None
                else AbstractValue.of_type("uint8", origin="str.byte_at")
            )
        if name == "byte_slice":
            if len(args) != 2:
                raise TypeFlowError("str.byte_slice expects 2 arguments")
            check_int_index(args[0], "str.byte_slice start")
            check_int_index(args[1], "str.byte_slice stop")
            const_value = static_str_byte_slice(receiver, args[0], args[1])
            return (
                AbstractValue.of_type(
                    "str", const_value=const_value, origin="str.byte_slice"
                )
                if const_value is not None
                else AbstractValue.of_type("str", origin="str.byte_slice")
            )
        if name == "codepoint_at":
            if len(args) != 1:
                raise TypeFlowError("str.codepoint_at expects 1 argument")
            check_int_index(args[0], "str.codepoint_at")
            const_value = static_str_codepoint_at(receiver, args[0])
            return (
                AbstractValue.of_type(
                    "int64", const_value=const_value, origin="str.codepoint_at"
                )
                if const_value is not None
                else AbstractValue.of_type("int64", origin="str.codepoint_at")
            )
        if name == "codepoint_len":
            if args:
                raise TypeFlowError("str.codepoint_len expects 0 arguments")
            if isinstance(receiver.const_value, str):
                return AbstractValue.of_type(
                    "int64",
                    const_value=len(receiver.const_value),
                    origin="str.codepoint_len",
                )
            return AbstractValue.of_type("int64", origin="str.codepoint_len")
        if name != "grapheme_len":
            return None
        if args:
            raise TypeFlowError("str.grapheme_len expects 0 arguments")
        const_value = static_ascii_grapheme_len(receiver)
        return (
            AbstractValue.of_type(
                "int64", const_value=const_value, origin="str.grapheme_len"
            )
            if const_value is not None
            else AbstractValue.of_type("int64", origin="str.grapheme_len")
        )

    def _infer_str_search_method(
        self: _StringMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue | None:
        """Infer starts/ends/find/index/count search methods and their static results."""
        check_str_argument = (
            # Cross-responsibility host contract.
            self._check_str_argument  # pyright: ignore[reportPrivateUsage]
        )
        check_optional_str_bounds = (
            # Cross-responsibility host contract.
            self._check_optional_str_bounds  # pyright: ignore[reportPrivateUsage]
        )
        static_str_bounds = (
            # Cross-responsibility host contract.
            self._static_str_bounds  # pyright: ignore[reportPrivateUsage]
        )
        if name not in {
            "startswith",
            "endswith",
            "find",
            "rfind",
            "index",
            "rindex",
            "count",
        }:
            return None
        if len(args) not in {1, 2, 3}:
            raise TypeFlowError(f"str.{name} expects 1 to 3 arguments")
        check_str_argument(args[0], f"str.{name}")
        check_optional_str_bounds(args[1:], f"str.{name}")
        bounds = static_str_bounds(args[1:])
        if (
            isinstance(receiver.const_value, str)
            and isinstance(args[0].const_value, str)
            and bounds is not None
        ):
            if name == "startswith":
                return AbstractValue.of_type(
                    "bool",
                    const_value=receiver.const_value.startswith(
                        args[0].const_value, *bounds
                    ),
                    origin="str.startswith",
                )
            if name == "endswith":
                return AbstractValue.of_type(
                    "bool",
                    const_value=receiver.const_value.endswith(
                        args[0].const_value, *bounds
                    ),
                    origin="str.endswith",
                )
            if name == "find":
                return AbstractValue.of_type(
                    "int64",
                    const_value=receiver.const_value.find(args[0].const_value, *bounds),
                    origin="str.find",
                )
            if name == "rfind":
                return AbstractValue.of_type(
                    "int64",
                    const_value=receiver.const_value.rfind(
                        args[0].const_value, *bounds
                    ),
                    origin="str.rfind",
                )
            if name == "count":
                return AbstractValue.of_type(
                    "int64",
                    const_value=receiver.const_value.count(
                        args[0].const_value, *bounds
                    ),
                    origin="str.count",
                )
            if name == "index":
                position = receiver.const_value.find(args[0].const_value, *bounds)
                if position >= 0:
                    return AbstractValue.of_type(
                        "int64", const_value=position, origin="str.index"
                    )
                raise TypeFlowError(
                    f"str.index missing static substring {args[0].const_value!r}"
                )
            position = receiver.const_value.rfind(args[0].const_value, *bounds)
            if position >= 0:
                return AbstractValue.of_type(
                    "int64", const_value=position, origin="str.rindex"
                )
            raise TypeFlowError(
                f"str.rindex missing static substring {args[0].const_value!r}"
            )
        return AbstractValue.of_type(
            "bool" if name in {"startswith", "endswith"} else "int64",
            origin=f"str.{name}",
        )

    def _static_str_byte_at(
        self: _StringMethodsHost, receiver: AbstractValue, index: AbstractValue
    ) -> int | None:
        if not isinstance(receiver.const_value, str) or not isinstance(
            index.const_value, int
        ):
            return None
        data = receiver.const_value.encode("utf-8")
        position = index.const_value
        if position < 0 or position >= len(data):
            return None
        return data[position]

    def _static_str_byte_slice(
        self: _StringMethodsHost,
        receiver: AbstractValue,
        start: AbstractValue,
        stop: AbstractValue,
    ) -> str | None:
        if (
            not isinstance(receiver.const_value, str)
            or not isinstance(start.const_value, int)
            or not isinstance(stop.const_value, int)
        ):
            return None
        data = receiver.const_value.encode("utf-8")
        start_pos = start.const_value
        stop_pos = stop.const_value
        if start_pos < 0 or stop_pos < start_pos or stop_pos > len(data):
            return None
        try:
            return data[start_pos:stop_pos].decode("utf-8")
        except UnicodeDecodeError:
            return None

    def _static_str_codepoint_at(
        self: _StringMethodsHost, receiver: AbstractValue, index: AbstractValue
    ) -> int | None:
        if not isinstance(receiver.const_value, str) or not isinstance(
            index.const_value, int
        ):
            return None
        byte_offset = index.const_value
        if byte_offset < 0:
            return None
        position = 0
        for char in receiver.const_value:
            if position == byte_offset:
                return ord(char)
            position += len(char.encode("utf-8"))
            if position > byte_offset:
                return None
        return None

    def _static_ascii_grapheme_len(
        self: _StringMethodsHost, receiver: AbstractValue
    ) -> int | None:
        if (
            not isinstance(receiver.const_value, str)
            or not receiver.const_value.isascii()
        ):
            return None
        return len(receiver.const_value) - receiver.const_value.count("\r\n")

    def _static_str_join_result(
        self: _StringMethodsHost, receiver: AbstractValue, iterable: AbstractValue
    ) -> str | None:
        if not isinstance(receiver.const_value, str):
            return None
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iterable_entries(iterable)
        if entries is None:
            length = static_iterable_len(iterable)
            if length == 0:
                return ""
            return None
        parts: list[str] = []
        for entry in entries:
            if not isinstance(entry.const_value, str):
                return None
            parts.append(entry.const_value)
        return receiver.const_value.join(parts)

    def _check_str_argument(
        self: _StringMethodsHost, value: AbstractValue, context: str
    ) -> None:
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        if not type_set_assignable_to(value.type_set, "str"):
            raise TypeFlowError(
                f"{context} cannot accept {value.type_set.to_storage_type()} for str argument"
            )

    def _check_non_empty_static_str_argument(
        self: _StringMethodsHost, value: AbstractValue, context: str
    ) -> None:
        if isinstance(value.const_value, str) and value.const_value == "":
            raise TypeFlowError(f"{context} must not be empty")

    def _check_optional_str_bounds(
        self: _StringMethodsHost, args: Sequence[AbstractValue], context: str
    ) -> None:
        check_int_index = (
            # Cross-responsibility host contract.
            self._check_int_index  # pyright: ignore[reportPrivateUsage]
        )
        for index, arg in enumerate(args):
            check_int_index(arg, f"{context} {'start' if index == 0 else 'end'}")

    def _static_str_bounds(
        self: _StringMethodsHost, args: Sequence[AbstractValue]
    ) -> tuple[int, ...] | None:
        bounds: list[int] = []
        for arg in args:
            if not isinstance(arg.const_value, int):
                return None
            bounds.append(arg.const_value)
        return tuple(bounds)

    def _infer_dunder_str_method(
        self, receiver: AbstractValue, args: list[AbstractValue]
    ) -> AbstractValue | None:
        if args:
            raise TypeFlowError("__str__ expects 0 arguments")
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return None
        if not all(typ.kind == TypeKind.PRIMITIVE for typ in receiver.type_set.members):
            return None
        const_value = (
            str(receiver.const_value)
            if receiver.const_value is not UNKNOWN_CONST
            else UNKNOWN_CONST
        )
        return AbstractValue.of_type(
            "str", const_value=const_value, origin="primitive.__str__"
        )

    def _static_str_search_result(
        self,
        name: str,
        receiver: AbstractValue,
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None:
        if not isinstance(receiver.const_value, str) or not isinstance(
            target.const_value, str
        ):
            return None
        if name == "index":
            position = receiver.const_value.find(target.const_value, *bounds)
            return position if position >= 0 else STATIC_SEARCH_MISSING
        if name == "count":
            return receiver.const_value.count(target.const_value, *bounds)
        return None
