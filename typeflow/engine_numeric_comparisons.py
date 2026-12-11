"""TypeFlow numeric comparison and builtin keyword responsibilities."""

from __future__ import annotations

__all__ = ["NumericComparisons"]

from typing import Protocol, cast

from typeflow.classes import ClassDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import (
    BOOL_PRIMITIVE,
    FLOAT_PRIMITIVES,
    INTEGER_LIKE_PRIMITIVES,
    INTEGER_PRIMITIVES,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _NumericComparisonsHost(Protocol):
    """Minimal host contract required for numeric comparison/builtin keyword analysis."""

    max_variant_members: int

    def _static_list_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_dict_entries(
        self, receiver: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None: ...

    def _static_dict_view_entries(
        self, value: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None: ...

    def _static_tuple_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _tuple_runtime_const(self, receiver: AbstractValue) -> object: ...

    def _integer_literal_fits_primitive(self, value: int, typ: TypeKey) -> bool: ...

    def _type_set_assignable_to(
        self,
        actual: TypeSet,
        expected: str,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool: ...

    def _dispatch_classes_for_type(self, typ: TypeKey) -> tuple[ClassDef, ...]: ...

    def _lookup_methods(
        self, class_def: ClassDef, method_name: str
    ) -> tuple[FunctionDef, ...]: ...

    def _narrow_args_for_params(
        self,
        function: FunctionDef,
        args: list[AbstractValue],
        *,
        allow_owned_to_ref: bool = False,
    ) -> list[AbstractValue] | None: ...

    def _solve_method_summary(
        self,
        class_def: ClassDef,
        method: FunctionDef,
        receiver: AbstractValue,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue: ...

    def _builtin_method_keyword_signature_for_type(
        self, typ: TypeKey, name: str
    ) -> tuple[tuple[str, ...], int] | None: ...

    def _static_equality_key(
        self, value: AbstractValue, typ: TypeKey | None
    ) -> object: ...

    def _static_abstract_value_equality_keys(
        self, values: tuple[AbstractValue, ...]
    ) -> object: ...

    def _raw_const_equality_key(self, value: object) -> object: ...

    def _is_static_numeric_const(self, value: object) -> bool: ...

    def _numeric_binop_result_type(
        self, op: str, left_type: TypeKey, right_type: TypeKey
    ) -> str | None: ...

    def _types_support_comparison(
        self, op: str, left_type: TypeKey, right_type: TypeKey
    ) -> bool: ...

    def _primitive_is_numeric(self, typ: TypeKey) -> bool: ...

    def _promote_integer_primitive(
        self, left_type: TypeKey, right_type: TypeKey
    ) -> str: ...

    def _promote_float_primitive(
        self, left_type: TypeKey, right_type: TypeKey
    ) -> str: ...

    def _modulo_result_type(
        self, left_type: TypeKey, right_type: TypeKey
    ) -> str | None: ...

    def _integer_primitive_shape(self, typ: TypeKey) -> tuple[bool, int]: ...

    def _infer_class_bool_overload(
        self, value: AbstractValue, value_type: TypeKey
    ) -> AbstractValue | None: ...

    def _value_is_none(self, value: AbstractValue) -> bool: ...

    def _value_is_bool_storage(self, value: AbstractValue) -> bool: ...


class NumericComparisons:
    """Handle numeric promotion, comparison, bool-like, and builtin kwargs."""

    def _static_equality_key(
        self: _NumericComparisonsHost, value: AbstractValue, typ: TypeKey | None
    ) -> object:
        raw_const_equality_key = (
            # Cross-responsibility host contract.
            self._raw_const_equality_key  # pyright: ignore[reportPrivateUsage]
        )
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_abstract_value_equality_keys = (
            # Cross-responsibility host contract.
            self._static_abstract_value_equality_keys  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_equality_key = (
            # Cross-responsibility host contract.
            self._static_equality_key  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_view_entries = (
            # Cross-responsibility host contract.
            self._static_dict_view_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_tuple_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        if typ is None and value.type_set.is_singleton:
            typ = value.type_set.singleton
        if typ is None:
            return raw_const_equality_key(value.const_value)
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
            entries = static_list_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            entry_keys = static_abstract_value_equality_keys(entries)
            if entry_keys is UNKNOWN_CONST:
                return UNKNOWN_CONST
            return (typ.kind.value, entry_keys)
        if typ.kind == TypeKind.SET:
            entries = static_list_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            entry_keys = static_abstract_value_equality_keys(entries)
            if entry_keys is UNKNOWN_CONST:
                return UNKNOWN_CONST
            if not isinstance(entry_keys, tuple):
                return UNKNOWN_CONST
            typed_entry_keys = cast(tuple[object, ...], entry_keys)
            return ("set", frozenset(typed_entry_keys))
        if typ.kind == TypeKind.DICT and len(typ.args) == 2:
            entries = static_dict_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            dict_item_keys: list[tuple[object, object]] = []
            for key, item in entries:
                key_key = raw_const_equality_key(key)
                item_key = static_equality_key(item, None)
                if key_key is UNKNOWN_CONST or item_key is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                dict_item_keys.append((key_key, item_key))
            return ("dict", frozenset(dict_item_keys))
        if typ.kind == TypeKind.DICT_KEYS:
            entries = static_dict_view_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            key_keys = tuple(raw_const_equality_key(key) for key, _ in entries)
            if any(key is UNKNOWN_CONST for key in key_keys):
                return UNKNOWN_CONST
            return ("dict_keys", frozenset(key_keys))
        if typ.kind == TypeKind.DICT_ITEMS:
            entries = static_dict_view_entries(value)
            if entries is None:
                return UNKNOWN_CONST
            dict_view_item_keys: list[tuple[object, object]] = []
            for key, item in entries:
                key_key = raw_const_equality_key(key)
                item_key = static_equality_key(item, None)
                if key_key is UNKNOWN_CONST or item_key is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                dict_view_item_keys.append((key_key, item_key))
            return ("dict_items", frozenset(dict_view_item_keys))
        if typ.kind == TypeKind.DICT_VALUES:
            return UNKNOWN_CONST
        if typ.kind == TypeKind.TUPLE:
            entries = static_tuple_entries(value)
            if entries is not None:
                entry_keys = static_abstract_value_equality_keys(entries)
                if entry_keys is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                return ("tuple", entry_keys)
            runtime_const = tuple_runtime_const(value)
            return raw_const_equality_key(runtime_const)
        return raw_const_equality_key(value.const_value)

    def _static_abstract_value_equality_keys(
        self: _NumericComparisonsHost, values: tuple[AbstractValue, ...]
    ) -> object:
        static_equality_key = (
            # Cross-responsibility host contract.
            self._static_equality_key  # pyright: ignore[reportPrivateUsage]
        )
        keys = tuple(static_equality_key(value, None) for value in values)
        if any(key is UNKNOWN_CONST for key in keys):
            return UNKNOWN_CONST
        return keys

    def _raw_const_equality_key(self: _NumericComparisonsHost, value: object) -> object:
        raw_const_equality_key = (
            # Cross-responsibility host contract.
            self._raw_const_equality_key  # pyright: ignore[reportPrivateUsage]
        )
        if value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        if isinstance(value, tuple):
            typed_items = cast(tuple[object, ...], value)
            item_keys = tuple(raw_const_equality_key(item) for item in typed_items)
            if any(key is UNKNOWN_CONST for key in item_keys):
                return UNKNOWN_CONST
            return ("tuple", item_keys)
        if isinstance(value, (str, int, float, bool, type(None))):
            return ("const", type(value).__name__, value)
        return UNKNOWN_CONST

    def _is_static_int_const(self, value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool)

    def _is_static_numeric_const(self: _NumericComparisonsHost, value: object) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def _const_value_fits_type(
        self: _NumericComparisonsHost, value: object, typ: TypeKey
    ) -> bool:
        integer_literal_fits_primitive = (
            # Cross-responsibility host contract.
            self._integer_literal_fits_primitive  # pyright: ignore[reportPrivateUsage]
        )
        is_static_numeric_const = (
            # Cross-responsibility host contract.
            self._is_static_numeric_const  # pyright: ignore[reportPrivateUsage]
        )
        if typ in INTEGER_PRIMITIVES:
            return (
                isinstance(value, int)
                and not isinstance(value, bool)
                and integer_literal_fits_primitive(value, typ)
            )
        if typ in FLOAT_PRIMITIVES:
            return is_static_numeric_const(value)
        if typ == parse_type("bool"):
            return isinstance(value, bool)
        if typ == parse_type("str"):
            return isinstance(value, str)
        return True

    def _binop_result_type(
        self: _NumericComparisonsHost,
        op: str,
        left_type: TypeKey,
        right_type: TypeKey,
    ) -> str | None:
        numeric_binop_result_type = (
            # Cross-responsibility host contract.
            self._numeric_binop_result_type  # pyright: ignore[reportPrivateUsage]
        )
        promote_integer_primitive = (
            # Cross-responsibility host contract.
            self._promote_integer_primitive  # pyright: ignore[reportPrivateUsage]
        )
        types_support_comparison = (
            # Cross-responsibility host contract.
            self._types_support_comparison  # pyright: ignore[reportPrivateUsage]
        )
        int64 = parse_type("int64")
        string = parse_type("str")
        if op in {"+", "-", "*", "/", "//", "%", "**"}:
            numeric = numeric_binop_result_type(op, left_type, right_type)
            if numeric is not None:
                return numeric
        if (
            op in {"&", "|", "^"}
            and left_type in INTEGER_LIKE_PRIMITIVES
            and right_type in INTEGER_LIKE_PRIMITIVES
        ):
            if left_type == BOOL_PRIMITIVE and right_type == BOOL_PRIMITIVE:
                return "bool"
            return promote_integer_primitive(left_type, right_type)
        if (
            op in {"<<", ">>"}
            and left_type in INTEGER_LIKE_PRIMITIVES
            and right_type in INTEGER_LIKE_PRIMITIVES
        ):
            return str(left_type)
        if (
            op == "-"
            and left_type.kind == TypeKind.REF
            and right_type.kind == TypeKind.REF
            and left_type.args == right_type.args
        ):
            return "int64"
        if (
            op in {"+", "-"}
            and left_type.kind == TypeKind.REF
            and left_type.args
            and right_type == int64
        ):
            return str(left_type)
        if op == "+" and left_type == string and right_type == string:
            return "str"
        if (
            op in {"and", "or"}
            and left_type == parse_type("bool")
            and right_type == parse_type("bool")
        ):
            return "bool"
        if op in {"==", "!=", "<", "<=", ">", ">="} and types_support_comparison(
            op, left_type, right_type
        ):
            return "bool"
        return None

    def _types_support_comparison(
        self: _NumericComparisonsHost, op: str, left_type: TypeKey, right_type: TypeKey
    ) -> bool:
        types_support_comparison = (
            # Cross-responsibility host contract.
            self._types_support_comparison  # pyright: ignore[reportPrivateUsage]
        )
        primitive_is_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        if op in {"==", "!="}:
            if (
                left_type.kind == TypeKind.TYPE_OBJECT
                and right_type.kind == TypeKind.TYPE_OBJECT
            ):
                return True
            if left_type == right_type:
                return True
            return left_type == parse_type("NoneType") or right_type == parse_type(
                "NoneType"
            )
        if left_type.kind == TypeKind.TUPLE or right_type.kind == TypeKind.TUPLE:
            if left_type.kind != TypeKind.TUPLE or right_type.kind != TypeKind.TUPLE:
                return False
            if len(left_type.args) != len(right_type.args):
                return False
            return all(
                types_support_comparison(op, left, right)
                for left, right in zip(left_type.args, right_type.args, strict=True)
            )
        ordered_primitives = {
            *INTEGER_PRIMITIVES,
            *FLOAT_PRIMITIVES,
            parse_type("str"),
        }
        if left_type == right_type and left_type in ordered_primitives:
            return True
        return primitive_is_numeric(left_type) and primitive_is_numeric(right_type)

    def _primitive_is_numeric(self: _NumericComparisonsHost, typ: TypeKey) -> bool:
        return typ in INTEGER_LIKE_PRIMITIVES or typ in FLOAT_PRIMITIVES

    def _numeric_binop_result_type(
        self: _NumericComparisonsHost, op: str, left_type: TypeKey, right_type: TypeKey
    ) -> str | None:
        modulo_result_type = (
            # Cross-responsibility host contract.
            self._modulo_result_type  # pyright: ignore[reportPrivateUsage]
        )
        primitive_is_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        promote_float_primitive = (
            # Cross-responsibility host contract.
            self._promote_float_primitive  # pyright: ignore[reportPrivateUsage]
        )
        promote_integer_primitive = (
            # Cross-responsibility host contract.
            self._promote_integer_primitive  # pyright: ignore[reportPrivateUsage]
        )
        if op == "%":
            return modulo_result_type(left_type, right_type)
        if left_type in FLOAT_PRIMITIVES or right_type in FLOAT_PRIMITIVES:
            if op not in {"+", "-", "*", "/", "//", "**"}:
                return None
            if not primitive_is_numeric(left_type) or not primitive_is_numeric(
                right_type
            ):
                return None
            return promote_float_primitive(left_type, right_type)
        if (
            left_type in INTEGER_LIKE_PRIMITIVES
            and right_type in INTEGER_LIKE_PRIMITIVES
        ):
            if op == "/":
                return "float64"
            return promote_integer_primitive(left_type, right_type)
        return None

    def _modulo_result_type(
        self: _NumericComparisonsHost, left_type: TypeKey, right_type: TypeKey
    ) -> str | None:
        integer_primitive_shape = (
            # Cross-responsibility host contract.
            self._integer_primitive_shape  # pyright: ignore[reportPrivateUsage]
        )
        if left_type not in INTEGER_PRIMITIVES or right_type not in INTEGER_PRIMITIVES:
            return None
        left_signed, left_bits = integer_primitive_shape(left_type)
        right_signed, right_bits = integer_primitive_shape(right_type)
        if left_signed != right_signed:
            return None
        prefix = "int" if left_signed else "uint"
        return f"{prefix}{max(left_bits, right_bits)}"

    def _promote_float_primitive(
        self: _NumericComparisonsHost, left_type: TypeKey, right_type: TypeKey
    ) -> str:
        if left_type == parse_type("float64") or right_type == parse_type("float64"):
            return "float64"
        return "float32"

    def _promote_integer_primitive(
        self: _NumericComparisonsHost, left_type: TypeKey, right_type: TypeKey
    ) -> str:
        integer_primitive_shape = (
            # Cross-responsibility host contract.
            self._integer_primitive_shape  # pyright: ignore[reportPrivateUsage]
        )
        if left_type == BOOL_PRIMITIVE and right_type == BOOL_PRIMITIVE:
            return "int8"
        if left_type == BOOL_PRIMITIVE:
            return str(right_type)
        if right_type == BOOL_PRIMITIVE:
            return str(left_type)
        left_signed, left_bits = integer_primitive_shape(left_type)
        right_signed, right_bits = integer_primitive_shape(right_type)
        if left_signed == right_signed:
            prefix = "int" if left_signed else "uint"
            return f"{prefix}{max(left_bits, right_bits)}"
        return f"int{max(left_bits, right_bits)}"

    def _integer_primitive_shape(
        self: _NumericComparisonsHost, typ: TypeKey
    ) -> tuple[bool, int]:
        if typ.name is None:
            raise TypeFlowError(f"invalid integer primitive {typ}")
        signed = typ.name.startswith("int")
        raw_width = typ.name[3:] if signed else typ.name[4:]
        if not raw_width.isdigit():
            raise TypeFlowError(f"invalid integer primitive {typ}")
        bits = int(raw_width)
        return signed, bits

    def _next_integer_width(self, bits: int) -> int:
        for width in (8, 16, 32, 64):
            if bits <= width:
                return width
        return 64

    def _integer_literal_fits_primitive(
        self: _NumericComparisonsHost, value: int, typ: TypeKey
    ) -> bool:
        integer_primitive_shape = (
            # Cross-responsibility host contract.
            self._integer_primitive_shape  # pyright: ignore[reportPrivateUsage]
        )
        if typ not in INTEGER_PRIMITIVES:
            return False
        if typ.name is None:
            return False
        signed, bits = integer_primitive_shape(typ)
        bit_width = bits
        if signed:
            lower_bound = -(1 << (bit_width - 1))
            upper_bound = (1 << (bit_width - 1)) - 1
            return lower_bound <= value <= upper_bound
        return 0 <= value <= (1 << bit_width) - 1

    def _check_bool_like(
        self: _NumericComparisonsHost, value: AbstractValue, context: str
    ) -> None:
        infer_class_bool_overload = (
            # Cross-responsibility host contract.
            self._infer_class_bool_overload  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_top:
            return
        invalid: list[TypeKey] = []
        for member in value.type_set.members:
            if member == parse_type("bool"):
                continue
            bool_result = infer_class_bool_overload(value, member)
            if bool_result is None:
                invalid.append(member)
                continue
            if not type_set_assignable_to(bool_result.type_set, "bool"):
                actual_type = bool_result.type_set.to_storage_type()
                raise TypeFlowError(
                    f"{context} method '__bool__' must return bool, got {actual_type}"
                )
        if invalid:
            invalid_types = ", ".join(str(item) for item in sorted(invalid))
            raise TypeFlowError(
                f"{context} expects bool, got possible type(s): {invalid_types}"
            )

    def _static_bool_like_value_truth(
        self: _NumericComparisonsHost, value: AbstractValue
    ) -> bool | None:
        infer_class_bool_overload = (
            # Cross-responsibility host contract.
            self._infer_class_bool_overload  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(value.const_value, bool):
            return value.const_value
        if value.type_set.is_top or value.type_set.is_bottom:
            return None
        truths: set[bool] = set()
        for member in value.type_set.members:
            if member == parse_type("bool"):
                return None
            bool_result = infer_class_bool_overload(value, member)
            if bool_result is None or not isinstance(bool_result.const_value, bool):
                return None
            truths.add(bool_result.const_value)
        return next(iter(truths)) if len(truths) == 1 else None

    def _value_is_none(self: _NumericComparisonsHost, value: AbstractValue) -> bool:
        return value.type_set == TypeSet.of("NoneType") and value.const_value is None

    def _value_is_bool_storage(
        self: _NumericComparisonsHost, value: AbstractValue
    ) -> bool:
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        return not value.type_set.is_top and type_set_assignable_to(
            value.type_set, "bool"
        )

    def _list_sort_key_reverse_args(
        self: _NumericComparisonsHost,
        args: list[AbstractValue],
    ) -> tuple[AbstractValue | None, AbstractValue | None]:
        value_is_none = (
            # Cross-responsibility host contract.
            self._value_is_none  # pyright: ignore[reportPrivateUsage]
        )
        value_is_bool_storage = (
            # Cross-responsibility host contract.
            self._value_is_bool_storage  # pyright: ignore[reportPrivateUsage]
        )
        if not args:
            return None, None
        if len(args) == 1:
            arg = args[0]
            if value_is_none(arg):
                return None, None
            if value_is_bool_storage(arg):
                return None, arg
            return arg, None
        if len(args) == 2:
            key = None if value_is_none(args[0]) else args[0]
            return key, args[1]
        raise TypeFlowError("list.sort expects key and/or reverse")

    def _sorted_key_reverse_args(
        self: _NumericComparisonsHost,
        args: list[AbstractValue],
    ) -> tuple[AbstractValue, AbstractValue | None, AbstractValue | None]:
        value_is_none = (
            # Cross-responsibility host contract.
            self._value_is_none  # pyright: ignore[reportPrivateUsage]
        )
        value_is_bool_storage = (
            # Cross-responsibility host contract.
            self._value_is_bool_storage  # pyright: ignore[reportPrivateUsage]
        )
        if not args:
            raise TypeFlowError("sorted(...) expects 1 or 2 arguments")
        if len(args) == 1:
            return args[0], None, None
        if len(args) == 2:
            if value_is_none(args[1]):
                return args[0], None, None
            if value_is_bool_storage(args[1]):
                return args[0], None, args[1]
            return args[0], args[1], None
        if len(args) == 3:
            key = None if value_is_none(args[1]) else args[1]
            return args[0], key, args[2]
        raise TypeFlowError("sorted(...) expects iterable, key, and/or reverse")

    def _check_numeric_like(
        self: _NumericComparisonsHost, value: AbstractValue, context: str
    ) -> None:
        primitive_is_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_top:
            return
        invalid = [
            member
            for member in value.type_set.members
            if not primitive_is_numeric(member)
        ]
        if invalid:
            invalid_types = ", ".join(str(item) for item in sorted(invalid))
            raise TypeFlowError(
                f"{context} expects numeric, got possible type(s): {invalid_types}"
            )

    def _infer_class_bool_overload(
        self: _NumericComparisonsHost, value: AbstractValue, value_type: TypeKey
    ) -> AbstractValue | None:
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        narrow_args_for_params = (
            # Cross-responsibility host contract.
            self._narrow_args_for_params  # pyright: ignore[reportPrivateUsage]
        )
        solve_method_summary = (
            # Cross-responsibility host contract.
            self._solve_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        receiver = value.with_type_set(
            TypeSet.of(value_type), origin="bool-like receiver"
        )
        result = AbstractValue.bottom()
        matched = False
        for class_def in dispatch_classes_for_type(value_type):
            methods = lookup_methods(class_def, "__bool__")
            if not methods:
                continue
            for method in methods:
                narrowed = narrow_args_for_params(method, [receiver])
                if narrowed is None:
                    continue
                matched = True
                value = solve_method_summary(class_def, method, narrowed[0], [])
                result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _builtin_method_keyword_signature(
        self: _NumericComparisonsHost, receiver: AbstractValue, name: str
    ) -> tuple[tuple[str, ...], int] | None:
        signatures: set[tuple[tuple[str, ...], int]] = set()
        builtin_method_keyword_signature_for_type = (
            # Cross-responsibility host contract.
            self._builtin_method_keyword_signature_for_type  # pyright: ignore[reportPrivateUsage]
        )
        for typ in receiver.type_set.members:
            signature = builtin_method_keyword_signature_for_type(typ, name)
            if signature is None:
                return None
            signatures.add(signature)
        if len(signatures) != 1:
            return None
        return next(iter(signatures))
