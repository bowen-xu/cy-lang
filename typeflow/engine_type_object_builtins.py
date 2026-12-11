"""TypeFlow type-object builtin responsibilities."""

from __future__ import annotations

__all__ = ["TypeObjectBuiltins"]

from collections.abc import Callable
from typing import Protocol, cast

from typeflow.classes import ClassDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
    literal_type,
)
from typeflow.engine_constants import (
    FLOAT_PRIMITIVES,
    INTEGER_PRIMITIVES,
)
from typeflow.engine_helpers import (
    dynamic_dict_key_marker,
    is_dynamic_dict_key_marker,
    is_static_dict_key,
    normalize_static_dict_entries,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.model import (
    Expr,
    NewObject,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _TypeObjectBuiltinsHost(Protocol):
    """Host contract required for type-object constructor, len, and iterator metadata."""

    max_variant_members: int
    _summaries: dict[FunctionKey, FunctionSummary]
    _is_ref_like_type: Callable[[TypeKey], bool]
    _static_or_dynamic_sized_iterable_entries: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _static_tuple_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _tuple_runtime_const: Callable[..., object]
    _dispatch_classes_for_type: Callable[[TypeKey], tuple[ClassDef, ...]]
    _lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]]
    _narrow_args_for_params: Callable[..., list[AbstractValue] | None]
    _solve_method_summary: Callable[..., AbstractValue]
    _type_set_assignable_to: Callable[[TypeSet, str], bool]
    _is_type_object_value: Callable[[AbstractValue], bool]
    _infer_new_object_with_values: Callable[..., AbstractValue]
    _infer_str_constructor_call: Callable[..., AbstractValue]
    _infer_none_type_constructor_call: Callable[..., AbstractValue]
    _infer_direct_primitive_constructor_call: Callable[..., AbstractValue]
    _type_object_value_members: Callable[[AbstractValue], tuple[TypeKey, ...]]
    _is_interface_type: Callable[[TypeKey], bool]
    _type_object_dispatch_classes_for_target: Callable[[TypeKey], tuple[ClassDef, ...]]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _qualified_class_name: Callable[[ClassDef], str]
    _static_list_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_set_entry_maybe_present: Callable[[AbstractValue], bool]
    _static_dict_entries: Callable[..., tuple[tuple[object, AbstractValue], ...] | None]
    _static_dict_view_entries: Callable[
        ..., tuple[tuple[object, AbstractValue], ...] | None
    ]
    _static_range_bounds: Callable[..., tuple[int, int, int] | None]
    _static_iter_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_iterable_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_iterable_prefix_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_iterable_prefix_tail_child_facts: Callable[
        ..., tuple[frozenset[str], frozenset[str]] | None
    ]
    _iter_prefix_const: Callable[..., object]
    _static_iterable_len: Callable[..., int | None]

    _dict_constructor_pair_type: Callable[..., tuple[TypeKey, TypeKey] | None]
    _static_dict_constructor_entries: Callable[
        ..., tuple[tuple[object, AbstractValue], ...] | None
    ]
    _static_pair_values: Callable[..., tuple[AbstractValue, AbstractValue] | None]
    _infer_class_str_overload: Callable[..., AbstractValue | None]
    _infer_class_str_like_overload: Callable[..., AbstractValue | None]
    _type_object_call_target: Callable[..., AbstractValue | None]
    _infer_type_object_call_named: Callable[..., AbstractValue]
    _infer_type_object_primitive_constructor_call: Callable[..., AbstractValue]
    _type_object_constructible_primitive_types: Callable[..., tuple[TypeKey, ...]]
    _primitive_zero_value: Callable[..., AbstractValue]
    _primitive_zero_const: Callable[..., object]
    _type_object_constructible_class_names: Callable[..., tuple[str, ...]]
    _constructible_class_name_for_type_object_target: Callable[..., str]
    _supports_len: Callable[[TypeKey], bool]
    _static_len_value: Callable[..., int | None]
    _static_iter_len_value: Callable[..., int | None]
    _static_iter_const: Callable[..., object]


class TypeObjectBuiltins:
    """Infer type-object constructors, len, and iterator metadata."""

    def _dict_constructor_storage_types(
        self: _TypeObjectBuiltinsHost,
        source: AbstractValue,
        fallback_key: TypeKey,
        fallback_value: TypeKey,
    ) -> tuple[TypeKey, TypeKey]:
        dict_constructor_pair_type = (
            # Cross-responsibility host contract.
            self._dict_constructor_pair_type  # pyright: ignore[reportPrivateUsage]
        )
        if source.storage_type is None:
            return fallback_key, fallback_value
        storage = parse_type(source.storage_type)
        if (
            storage.kind in {TypeKind.DICT, TypeKind.DICT_ITEMS}
            and len(storage.args) == 2
        ):
            return storage.args[0], storage.args[1]
        if (
            storage.kind
            in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.ITER,
            }
            and storage.args
        ):
            pair_type = dict_constructor_pair_type(storage)
            if pair_type is not None:
                return pair_type
        if storage.kind == TypeKind.TUPLE:
            pair_type = dict_constructor_pair_type(storage)
            if pair_type is not None:
                return pair_type
        return fallback_key, fallback_value

    def _dict_constructor_pair_type(
        self: _TypeObjectBuiltinsHost, typ: TypeKey
    ) -> tuple[TypeKey, TypeKey] | None:
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        dict_constructor_pair_type = (
            # Cross-responsibility host contract.
            self._dict_constructor_pair_type  # pyright: ignore[reportPrivateUsage]
        )
        if is_ref_like_type(typ):
            inner = TypeSet.from_iterable(type_members_from_storage_type(typ.args[0]))
            if len(inner.members) != 1:
                return None
            return dict_constructor_pair_type(next(iter(inner.members)))
        if typ.kind == TypeKind.DICT_ITEMS and len(typ.args) == 2:
            return typ.args[0], typ.args[1]
        if (
            typ.kind
            in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.ITER,
            }
            and typ.args
        ):
            element_members = type_members_from_storage_type(typ.args[0])
        elif typ.kind == TypeKind.TUPLE:
            element_members = typ.args
        else:
            return None
        key_set = TypeSet.bottom()
        value_set = TypeSet.bottom()
        for element_type in element_members:
            if element_type.kind != TypeKind.TUPLE or len(element_type.args) != 2:
                return None
            key_set = key_set.join(
                TypeSet.of(element_type.args[0]), max_members=self.max_variant_members
            )
            value_set = value_set.join(
                TypeSet.of(element_type.args[1]), max_members=self.max_variant_members
            )
        if key_set.is_bottom or value_set.is_bottom:
            return None
        return parse_type(key_set.to_storage_type()), parse_type(
            value_set.to_storage_type()
        )

    def _static_dict_constructor_entries(
        self: _TypeObjectBuiltinsHost, source: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        static_or_dynamic_sized_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_or_dynamic_sized_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_pair_values = (
            # Cross-responsibility host contract.
            self._static_pair_values  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_or_dynamic_sized_iterable_entries(source, "dict constructor")
        if entries is None:
            return None
        dict_entries: list[tuple[object, AbstractValue]] = []
        for entry in entries:
            pair = static_pair_values(entry)
            if pair is None:
                return None
            key_value, item_value = pair
            if not is_static_dict_key(key_value.const_value):
                if key_value.const_value is UNKNOWN_CONST:
                    dict_entries.append(
                        (dynamic_dict_key_marker(key_value), item_value)
                    )
                    continue
                return None
            dict_entries.append((key_value.const_value, item_value))
        return normalize_static_dict_entries(tuple(dict_entries))

    def _static_pair_values(
        self: _TypeObjectBuiltinsHost, value: AbstractValue
    ) -> tuple[AbstractValue, AbstractValue] | None:
        static_tuple_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_tuple_entries(value)
        if entries is not None:
            if len(entries) != 2:
                return None
            return entries[0], entries[1]
        if (
            value.const_value is UNKNOWN_CONST
            and not value.type_set.is_top
            and len(value.type_set.members) == 1
        ):
            typ = next(iter(value.type_set.members))
            if typ.kind == TypeKind.TUPLE and len(typ.args) == 2:
                return (
                    AbstractValue.of_type(
                        str(typ.args[0]), origin="dict constructor key"
                    ),
                    AbstractValue.of_type(
                        str(typ.args[1]), origin="dict constructor value"
                    ),
                )
        runtime_const = tuple_runtime_const(value)
        if not isinstance(runtime_const, tuple):
            return None
        runtime_pair = cast(tuple[object, ...], runtime_const)
        if len(runtime_pair) != 2:
            return None
        pair = runtime_pair
        if any(item is UNKNOWN_CONST for item in pair):
            return None
        if value.type_set.is_top or len(value.type_set.members) != 1:
            key_type = literal_type(pair[0])
            value_type = literal_type(pair[1])
        else:
            typ = next(iter(value.type_set.members))
            if typ.kind != TypeKind.TUPLE or len(typ.args) != 2:
                return None
            key_type = str(typ.args[0])
            value_type = str(typ.args[1])
        return (
            AbstractValue.of_type(
                key_type, const_value=pair[0], origin="dict constructor key"
            ),
            AbstractValue.of_type(
                value_type,
                const_value=pair[1],
                origin="dict constructor value",
            ),
        )

    def _infer_class_str_overload(
        self: _TypeObjectBuiltinsHost, value: AbstractValue, value_type: TypeKey
    ) -> AbstractValue | None:
        infer_class_str_like_overload = (
            # Cross-responsibility host contract.
            self._infer_class_str_like_overload  # pyright: ignore[reportPrivateUsage]
        )
        return infer_class_str_like_overload("str", "__str__", value, value_type)

    def _infer_class_str_like_overload(
        self: _TypeObjectBuiltinsHost,
        builtin_name: str,
        method_name: str,
        value: AbstractValue,
        value_type: TypeKey,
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
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        receiver = value.with_type_set(
            TypeSet.of(value_type), origin=f"{builtin_name} receiver"
        )
        result = AbstractValue.bottom()
        matched = False
        for class_def in dispatch_classes_for_type(value_type):
            methods = lookup_methods(class_def, method_name)
            if not methods:
                continue
            for method in methods:
                narrowed = narrow_args_for_params(method, [receiver])
                if narrowed is None:
                    continue
                matched = True
                str_value = solve_method_summary(class_def, method, narrowed[0], [])
                if not type_set_assignable_to(str_value.type_set, "str"):
                    raise TypeFlowError(
                        f"{builtin_name}(...) method '{method_name}' must return str, "
                        +
                        f"got {str_value.type_set.to_storage_type()}"
                    )
                result = result.join(str_value, max_members=self.max_variant_members)
        return result if matched else None

    def _type_object_call_target(
        self: _TypeObjectBuiltinsHost, name: str, env: TypeEnv
    ) -> AbstractValue | None:
        is_type_object_value = (
            # Cross-responsibility host contract.
            self._is_type_object_value  # pyright: ignore[reportPrivateUsage]
        )
        binding = env.lookup(name)
        if (
            binding is None
            or not binding.initialized
            or binding.deleted
            or binding.moved
        ):
            return None
        if is_type_object_value(binding.value):
            return binding.value
        return None

    def _infer_type_object_call_named(
        self: _TypeObjectBuiltinsHost,
        name: str,
        type_object: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        call_site: str | None = None,
    ) -> AbstractValue:
        type_object_constructible_primitive_types = (
            # Cross-responsibility host contract.
            self._type_object_constructible_primitive_types  # pyright: ignore[reportPrivateUsage]
        )
        infer_type_object_primitive_constructor_call = (
            # Cross-responsibility host contract.
            self._infer_type_object_primitive_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        type_object_constructible_class_names = (
            # Cross-responsibility host contract.
            self._type_object_constructible_class_names  # pyright: ignore[reportPrivateUsage]
        )
        infer_new_object_with_values = (
            # Cross-responsibility host contract.
            self._infer_new_object_with_values  # pyright: ignore[reportPrivateUsage]
        )
        result = AbstractValue.bottom()
        for typ in type_object_constructible_primitive_types(name, type_object):
            result = result.join(
                infer_type_object_primitive_constructor_call(typ, args, kwargs),
                max_members=self.max_variant_members,
            )
        for class_name in type_object_constructible_class_names(name, type_object):
            expr = NewObject(class_name, (), (), ())
            constructed = infer_new_object_with_values(
                expr,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
                allocation_site_key=("type-object-call", call_site, class_name),
            )
            result = result.join(constructed, max_members=self.max_variant_members)
        return result

    def _infer_type_object_primitive_constructor_call(
        self: _TypeObjectBuiltinsHost,
        typ: TypeKey,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> AbstractValue:
        infer_str_constructor_call = (
            # Cross-responsibility host contract.
            self._infer_str_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_none_type_constructor_call = (
            # Cross-responsibility host contract.
            self._infer_none_type_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_direct_primitive_constructor_call = (
            # Cross-responsibility host contract.
            self._infer_direct_primitive_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        if kwargs:
            raise TypeFlowError(
                f"type-object call target '{typ}' does not accept keyword arguments"
            )
        if typ == parse_type("str"):
            return infer_str_constructor_call(args)
        if typ == parse_type("NoneType"):
            return infer_none_type_constructor_call(args)
        return infer_direct_primitive_constructor_call(typ, args)

    def _type_object_constructible_primitive_types(
        self: _TypeObjectBuiltinsHost, _name: str, type_object: AbstractValue
    ) -> tuple[TypeKey, ...]:
        type_object_value_members = (
            # Cross-responsibility host contract.
            self._type_object_value_members  # pyright: ignore[reportPrivateUsage]
        )
        primitive_zero_const = (
            # Cross-responsibility host contract.
            self._primitive_zero_const  # pyright: ignore[reportPrivateUsage]
        )
        result: list[TypeKey] = []
        for member in sorted(type_object_value_members(type_object), key=str):
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                continue
            target = member.args[0]
            if primitive_zero_const(target) is not UNKNOWN_CONST:
                result.append(target)
        return tuple(result)

    def _primitive_zero_value(
        self: _TypeObjectBuiltinsHost, typ: TypeKey
    ) -> AbstractValue:
        primitive_zero_const = (
            # Cross-responsibility host contract.
            self._primitive_zero_const  # pyright: ignore[reportPrivateUsage]
        )
        return AbstractValue.of_type(
            typ,
            const_value=primitive_zero_const(typ),
            origin=f"type object zero {typ}",
        )

    def _primitive_zero_const(self: _TypeObjectBuiltinsHost, typ: TypeKey) -> object:
        if typ in INTEGER_PRIMITIVES:
            return 0
        if typ in FLOAT_PRIMITIVES:
            return 0.0
        if typ == parse_type("bool"):
            return False
        if typ == parse_type("str"):
            return ""
        if typ == parse_type("NoneType"):
            return None
        return UNKNOWN_CONST

    def _type_object_constructible_class_names(
        self: _TypeObjectBuiltinsHost, name: str, type_object: AbstractValue
    ) -> tuple[str, ...]:
        type_object_value_members = (
            # Cross-responsibility host contract.
            self._type_object_value_members  # pyright: ignore[reportPrivateUsage]
        )
        primitive_zero_const = (
            # Cross-responsibility host contract.
            self._primitive_zero_const  # pyright: ignore[reportPrivateUsage]
        )
        is_interface_type = (
            # Cross-responsibility host contract.
            self._is_interface_type  # pyright: ignore[reportPrivateUsage]
        )
        type_object_dispatch_classes_for_target = (
            # Cross-responsibility host contract.
            self._type_object_dispatch_classes_for_target  # pyright: ignore[reportPrivateUsage]
        )
        constructible_class_name_for_type_object_target = (
            # Cross-responsibility host contract.
            self._constructible_class_name_for_type_object_target  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_names: list[str] = []
        invalid: list[str] = []
        for member in sorted(type_object_value_members(type_object), key=str):
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                invalid.append(str(member))
                continue
            target = member.args[0]
            class_name = str(target)
            if primitive_zero_const(target) is not UNKNOWN_CONST:
                continue
            if is_interface_type(target):
                dispatch_classes = type_object_dispatch_classes_for_target(target)
                if not dispatch_classes:
                    invalid.append(str(member))
                    continue
                class_names.extend(
                    constructible_class_name_for_type_object_target(target, class_def)
                    for class_def in dispatch_classes
                )
                continue
            if (
                target.kind == TypeKind.CLASS
                and lookup_class_by_name(class_name) is not None
            ):
                class_names.append(class_name)
                continue
            invalid.append(str(member))
        if invalid:
            invalid_types = ", ".join(invalid)
            raise TypeFlowError(
                f"type-object call target '{name}' contains non-constructible "
                +
                f"type object(s): {invalid_types}"
            )
        return tuple(dict.fromkeys(class_names))

    def _constructible_class_name_for_type_object_target(
        self: _TypeObjectBuiltinsHost, target: TypeKey, class_def: ClassDef
    ) -> str:
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        qualified_class_name = (
            # Cross-responsibility host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        if (
            target.kind == TypeKind.CLASS
            and lookup_class_by_name(str(target)) is class_def
        ):
            return str(target)
        return qualified_class_name(class_def)

    def _supports_len(self: _TypeObjectBuiltinsHost, typ: TypeKey) -> bool:
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        supports_len = (
            # Cross-responsibility host contract.
            self._supports_len  # pyright: ignore[reportPrivateUsage]
        )
        if is_ref_like_type(typ):
            inner_types = TypeSet.from_iterable(
                type_members_from_storage_type(typ.args[0])
            )
            return all(supports_len(inner) for inner in inner_types.members)
        return (
            typ == parse_type("str")
            or typ == parse_type("range")
            or typ.kind
            in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.TUPLE,
                TypeKind.DICT,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_KEYS,
                TypeKind.DICT_VALUES,
                TypeKind.DICT_ITEMS,
            }
        )

    def _static_len_value(
        self: _TypeObjectBuiltinsHost, value: AbstractValue, typ: TypeKey
    ) -> int | None:
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_set_entry_maybe_present = (
            # Cross-responsibility host contract.
            self._static_set_entry_maybe_present  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_view_entries = (
            # Cross-responsibility host contract.
            self._static_dict_view_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_len_value = (
            # Cross-responsibility host contract.
            self._static_iter_len_value  # pyright: ignore[reportPrivateUsage]
        )
        static_range_bounds = (
            # Cross-responsibility host contract.
            self._static_range_bounds  # pyright: ignore[reportPrivateUsage]
        )
        if typ.kind == TypeKind.TUPLE:
            return len(typ.args)
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST}:
            entries = static_list_entries(value)
            return None if entries is None else len(entries)
        if typ.kind == TypeKind.SET:
            entries = static_list_entries(value)
            if entries is None or any(
                static_set_entry_maybe_present(entry) for entry in entries
            ):
                return None
            return len(entries)
        if typ.kind == TypeKind.ARRAY:
            entries = static_list_entries(value)
            if entries is not None:
                return len(entries)
            if typ.name is not None and typ.name.isdigit():
                return int(typ.name)
            return None
        if typ.kind == TypeKind.DICT:
            entries = static_dict_entries(value)
            if entries is None or any(
                is_dynamic_dict_key_marker(key) for key, _ in entries
            ):
                return None
            return len({key for key, _ in entries})
        if typ.kind in {TypeKind.DICT_KEYS, TypeKind.DICT_VALUES, TypeKind.DICT_ITEMS}:
            entries = static_dict_view_entries(value)
            if entries is None or any(
                is_dynamic_dict_key_marker(key) for key, _ in entries
            ):
                return None
            return len({key for key, _ in entries})
        if typ.kind == TypeKind.ITER:
            return static_iter_len_value(value)
        if typ == parse_type("range"):
            bounds = static_range_bounds(value)
            if bounds is None:
                return None
            try:
                return len(range(*bounds))
            except ValueError:
                return None
        if typ == parse_type("str") and isinstance(value.const_value, str):
            return len(value.const_value.encode("utf-8"))
        return None

    def _static_iter_len_value(
        self: _TypeObjectBuiltinsHost, value: AbstractValue
    ) -> int | None:
        static_iter_entries = (
            # Cross-responsibility host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iter_entries(value)
        if entries is not None:
            return len(entries)
        if not isinstance(value.const_value, tuple):
            return None
        runtime_const = cast(tuple[object, ...], value.const_value)
        if len(runtime_const) != 2:
            return None
        marker, length = runtime_const
        if (
            marker != "iter_len"
            or not isinstance(length, int)
            or isinstance(length, bool)
        ):
            return None
        return length

    def _static_iter_const(
        self: _TypeObjectBuiltinsHost, value: AbstractValue
    ) -> object:
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_tail_child_facts = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_tail_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        iter_prefix_const = (
            # Cross-responsibility host contract.
            self._iter_prefix_const  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iterable_entries(value)
        if entries is not None:
            return ("iter_static", entries)
        prefix_entries = static_iterable_prefix_entries(value)
        if prefix_entries is not None:
            tail_facts = static_iterable_prefix_tail_child_facts(value)
            if tail_facts is None:
                return iter_prefix_const(prefix_entries)
            tail_local_ref_targets, tail_contained_object_ids = tail_facts
            return iter_prefix_const(
                prefix_entries,
                tail_local_ref_targets=tail_local_ref_targets,
                tail_contained_object_ids=tail_contained_object_ids,
                tail_child_facts_known=True,
            )
        length = static_iterable_len(value)
        return ("iter_len", length) if length is not None else UNKNOWN_CONST
