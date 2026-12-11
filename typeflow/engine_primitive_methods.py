"""TypeFlow primitive and dict type-object method responsibilities."""

from __future__ import annotations

__all__ = ["PrimitiveMethods"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    LazyIteratorEffect,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import (
    BOOL_PRIMITIVE,
    INTEGER_LIKE_PRIMITIVES,
    INTEGER_PRIMITIVES,
)
from typeflow.engine_helpers import (
    dynamic_dict_key_marker,
    is_static_dict_key,
    normalize_static_dict_entries,
    operator_method_binary_op,
    operator_method_reflected_binary_op,
    operator_method_unary_op,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import MethodCall
from typeflow.policy import TypeFlowPolicy
from typeflow.types import (
    TypeKey,
    TypeKind,
    type_members_from_storage_type,
)


class _PrimitiveMethodsHost(Protocol):
    """Host contract for primitive, dict type-object, and iterator constructors."""

    max_variant_members: int
    policy: TypeFlowPolicy

    _primitive_is_numeric: Callable[..., bool]
    _infer_abs_call: Callable[..., AbstractValue]
    _infer_unaryop: Callable[..., AbstractValue]
    _infer_binop: Callable[..., AbstractValue]
    _iter_element_type_set: Callable[..., TypeSet]
    _iter_element_storage_type: Callable[..., str]
    _check_hashable_type_set: Callable[..., None]
    _container_site_id: Callable[..., str]
    _values_local_ref_targets: Callable[..., frozenset[str]]
    _values_contained_object_ids: Callable[..., frozenset[str]]
    _static_or_dynamic_sized_iterable_entries: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _static_iterable_prefix_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _direct_primitive_constructor_type: Callable[..., TypeKey | None]
    _infer_direct_primitive_constructor_call: Callable[..., AbstractValue]
    _infer_str_constructor_call: Callable[..., AbstractValue]
    _infer_none_type_constructor_call: Callable[..., AbstractValue]
    _infer_container_constructor_call: Callable[..., AbstractValue]
    _infer_slice_call: Callable[..., AbstractValue]
    _infer_alloc_call: Callable[..., AbstractValue]
    _infer_dealloc_call: Callable[..., AbstractValue]
    _infer_next_call: Callable[..., AbstractValue]
    _infer_iterable_to_list_call: Callable[..., AbstractValue]
    _infer_iterable_bool_reduction_call: Callable[..., AbstractValue]
    _infer_iterable_sum_call: Callable[..., AbstractValue]
    _infer_round_call: Callable[..., AbstractValue]
    _infer_min_max_call: Callable[..., AbstractValue]
    _infer_pow_call: Callable[..., AbstractValue]
    _infer_divmod_call: Callable[..., AbstractValue]
    _infer_ord_call: Callable[..., AbstractValue]
    _infer_chr_call: Callable[..., AbstractValue]
    _infer_print_call: Callable[..., AbstractValue]
    _type_set_assignable_to: Callable[..., bool]
    _static_range_const: Callable[..., object]
    _supports_len: Callable[..., bool]
    _static_len_value: Callable[..., int | None]
    _infer_sequence_len: Callable[..., AbstractValue | None]
    _explicit_iterator_protocol_value: Callable[..., AbstractValue | None]
    _static_iter_const: Callable[..., object]
    _iterator_result_child_facts: Callable[..., tuple[frozenset[str], frozenset[str]]]
    _static_enumerate_iter_const: Callable[..., object]
    _zip_call_parts: Callable[..., tuple[list[AbstractValue], AbstractValue | None]]
    _check_bool_like: Callable[..., None]
    _static_iterable_len: Callable[..., int | None]
    _static_zip_iter_const: Callable[..., object]
    _zip_result_child_facts: Callable[..., tuple[frozenset[str], frozenset[str]]]
    _zip_lazy_iterator_effects: Callable[..., tuple[LazyIteratorEffect, ...]]

    _primitive_supports_unary_operator: Callable[..., bool]
    _primitive_supports_binary_operator: Callable[..., bool]
    _infer_iterator_constructor_call: Callable[..., AbstractValue | None]
    _infer_len_call: Callable[..., AbstractValue | None]
    _infer_range_or_len_call: Callable[..., AbstractValue | None]

    _is_dict_type_object_target: Callable[..., bool]
    _is_dict_type_object_value: Callable[..., bool]
    _dict_type_object_has_builtin_method: Callable[..., bool]
    _dict_fromkeys_result_child_facts: Callable[
        ..., tuple[frozenset[str], frozenset[str]]
    ]
    _static_dict_fromkeys_entries: Callable[
        ..., tuple[tuple[object, AbstractValue], ...] | None
    ]
    _static_dict_fromkeys_prefix_entries: Callable[
        ..., tuple[tuple[object, AbstractValue], ...] | None
    ]


class PrimitiveMethods:
    """Infer primitive operator, dict type-object, and generic calls."""

    def _infer_primitive_operator_method(
        self: _PrimitiveMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue | None:
        primitive_is_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        primitive_supports_unary_operator = (
            # Cross-responsibility host contract.
            self._primitive_supports_unary_operator  # pyright: ignore[reportPrivateUsage]
        )
        infer_abs_call = (
            # Cross-responsibility host contract.
            self._infer_abs_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_unaryop = (
            # Cross-responsibility host contract.
            self._infer_unaryop  # pyright: ignore[reportPrivateUsage]
        )
        primitive_supports_binary_operator = (
            # Cross-responsibility host contract.
            self._primitive_supports_binary_operator  # pyright: ignore[reportPrivateUsage]
        )
        infer_binop = (
            # Cross-responsibility host contract.
            self._infer_binop  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return None
        if not all(
            primitive_is_numeric(member) for member in receiver.type_set.members
        ):
            return None
        unary_op = operator_method_unary_op(name)
        if unary_op is not None:
            if not all(
                primitive_supports_unary_operator(member, unary_op)
                for member in receiver.type_set.members
            ):
                return None
            if args:
                raise TypeFlowError(f"{name} expects 0 arguments")
            if unary_op == "abs":
                return infer_abs_call([receiver])
            return infer_unaryop(unary_op, receiver)
        binary_op = operator_method_binary_op(name)
        if binary_op is not None:
            if not all(
                primitive_supports_binary_operator(member, binary_op)
                for member in receiver.type_set.members
            ):
                return None
            if len(args) != 1:
                raise TypeFlowError(f"{name} expects 1 argument")
            return infer_binop(binary_op, receiver, args[0])
        reflected_binary_op = operator_method_reflected_binary_op(name)
        if reflected_binary_op is not None:
            if not all(
                primitive_supports_binary_operator(member, reflected_binary_op)
                for member in receiver.type_set.members
            ):
                return None
            if len(args) != 1:
                raise TypeFlowError(f"{name} expects 1 argument")
            return infer_binop(reflected_binary_op, args[0], receiver)
        return None

    def _primitive_operator_method_exists(
        self: _PrimitiveMethodsHost, typ: TypeKey, name: str
    ) -> bool:
        primitive_supports_unary_operator = (
            # Cross-responsibility host contract.
            self._primitive_supports_unary_operator  # pyright: ignore[reportPrivateUsage]
        )
        primitive_supports_binary_operator = (
            # Cross-responsibility host contract.
            self._primitive_supports_binary_operator  # pyright: ignore[reportPrivateUsage]
        )
        unary_op = operator_method_unary_op(name)
        if unary_op is not None:
            return primitive_supports_unary_operator(typ, unary_op)
        binary_op = operator_method_binary_op(name)
        if binary_op is not None:
            return primitive_supports_binary_operator(typ, binary_op)
        reflected_binary_op = operator_method_reflected_binary_op(name)
        return reflected_binary_op is not None and primitive_supports_binary_operator(
            typ, reflected_binary_op
        )

    def _primitive_supports_unary_operator(
        self: _PrimitiveMethodsHost, typ: TypeKey, op: str
    ) -> bool:
        primitive_is_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        if op == "+":
            return primitive_is_numeric(typ)
        if op == "-":
            return primitive_is_numeric(typ) and typ != BOOL_PRIMITIVE
        if op == "~":
            return typ in INTEGER_LIKE_PRIMITIVES
        if op == "abs":
            return primitive_is_numeric(typ)
        return False

    def _primitive_supports_binary_operator(
        self: _PrimitiveMethodsHost, typ: TypeKey, op: str
    ) -> bool:
        primitive_is_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        if not primitive_is_numeric(typ):
            return False
        if op == "%":
            return typ in INTEGER_PRIMITIVES
        return True

    def _infer_builtin_type_object_method(
        self: _PrimitiveMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue | None:
        is_dict_type_object_value = (
            # Cross-responsibility host contract.
            self._is_dict_type_object_value  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_type_set = (
            # Cross-responsibility host contract.
            self._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-responsibility host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        check_hashable_type_set = (
            # Cross-responsibility host contract.
            self._check_hashable_type_set  # pyright: ignore[reportPrivateUsage]
        )
        container_site_id = (
            # Cross-responsibility host contract.
            self._container_site_id  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_fromkeys_entries = (
            # Cross-responsibility host contract.
            self._static_dict_fromkeys_entries  # pyright: ignore[reportPrivateUsage]
        )
        dict_fromkeys_result_child_facts = (
            # Cross-responsibility host contract.
            self._dict_fromkeys_result_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        if name != "fromkeys" or not is_dict_type_object_value(receiver):
            return None
        if len(args) not in {1, 2}:
            raise TypeFlowError("dict.fromkeys expects 1 or 2 arguments")
        keys = args[0]
        default = (
            args[1]
            if len(args) == 2
            else AbstractValue.of_type(
                "NoneType", const_value=None, origin="dict.fromkeys default"
            )
        )
        key_set = iter_element_type_set(keys)
        key_storage_type = iter_element_storage_type(keys, key_set)
        check_hashable_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(key_storage_type)),
            "dict key",
        )
        value_type = default.type_set.to_storage_type()
        result = AbstractValue.of_type(
            f"dict[{key_storage_type}, {value_type}]",
            object_ids=(container_site_id(call_expr, "dict"),)
            if call_expr is not None
            else (),
            local_ref_targets=keys.local_ref_targets | default.local_ref_targets,
            contained_object_ids=keys.contained_object_ids
            | default.object_ids
            | default.contained_object_ids,
            origin="dict.fromkeys",
        )
        entries = static_dict_fromkeys_entries(keys, default)
        if entries is None:
            return result
        local_ref_targets, contained_object_ids = dict_fromkeys_result_child_facts(
            keys, default, entries
        )
        return replace(
            result,
            const_value=entries,
            local_ref_targets=local_ref_targets,
            contained_object_ids=contained_object_ids,
        )

    def _is_dict_type_object_value(
        self: _PrimitiveMethodsHost, value: AbstractValue
    ) -> bool:
        is_dict_type_object_target = (
            # Cross-responsibility host contract.
            self._is_dict_type_object_target  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        for member in value.type_set.members:
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                return False
            target = member.args[0]
            if is_dict_type_object_target(target):
                continue
            return False
        return True

    def _dict_type_object_has_builtin_method(
        self: _PrimitiveMethodsHost, target: TypeKey, name: str
    ) -> bool:
        is_dict_type_object_target = (
            # Cross-responsibility host contract.
            self._is_dict_type_object_target  # pyright: ignore[reportPrivateUsage]
        )
        return name == "fromkeys" and is_dict_type_object_target(target)

    def _is_dict_type_object_target(
        self: _PrimitiveMethodsHost, target: TypeKey
    ) -> bool:
        return target.kind == TypeKind.DICT or (
            target.kind == TypeKind.CLASS and target.name == "dict" and not target.args
        )

    def _dict_fromkeys_result_child_facts(
        self: _PrimitiveMethodsHost,
        keys: AbstractValue,
        default: AbstractValue,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> tuple[frozenset[str], frozenset[str]]:
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        if not entries:
            return frozenset(), frozenset()
        values = tuple(value for _, value in entries)
        return (
            keys.local_ref_targets
            | default.local_ref_targets
            | values_local_ref_targets(values),
            keys.contained_object_ids
            | default.object_ids
            | default.contained_object_ids
            | values_contained_object_ids(values),
        )

    def _static_dict_fromkeys_entries(
        self: _PrimitiveMethodsHost,
        keys: AbstractValue,
        default: AbstractValue,
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        static_or_dynamic_sized_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_or_dynamic_sized_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_fromkeys_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_dict_fromkeys_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        key_entries = static_or_dynamic_sized_iterable_entries(keys, "dict.fromkeys")
        if key_entries is None:
            return static_dict_fromkeys_prefix_entries(keys, default)
        entries: list[tuple[object, AbstractValue]] = []
        for key in key_entries:
            value = default.with_type_set(
                default.type_set, origin="dict.fromkeys value"
            )
            if not is_static_dict_key(key.const_value):
                if key.const_value is UNKNOWN_CONST:
                    entries.append((dynamic_dict_key_marker(key), value))
                    continue
                return None
            entries.append((key.const_value, value))
        return normalize_static_dict_entries(tuple(entries))

    def _static_dict_fromkeys_prefix_entries(
        self: _PrimitiveMethodsHost,
        keys: AbstractValue,
        default: AbstractValue,
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        static_iterable_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_type_set = (
            # Cross-responsibility host contract.
            self._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-responsibility host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        prefix = static_iterable_prefix_entries(keys)
        if prefix is None:
            return None
        entries: list[tuple[object, AbstractValue]] = []
        for key in prefix:
            value = default.with_type_set(
                default.type_set, origin="dict.fromkeys value"
            )
            if is_static_dict_key(key.const_value):
                entries.append((key.const_value, value))
                continue
            if key.const_value is UNKNOWN_CONST:
                entries.append((dynamic_dict_key_marker(key), value))
                continue
            return None
        key_set = iter_element_type_set(keys)
        key_value = AbstractValue.from_type_set(
            key_set,
            storage_type=iter_element_storage_type(keys, key_set),
            origin="dict.fromkeys prefix tail key",
        )
        value = default.with_type_set(default.type_set, origin="dict.fromkeys value")
        entries.append((dynamic_dict_key_marker(key_value), value))
        return normalize_static_dict_entries(tuple(entries))

    def _infer_call(
        self: _PrimitiveMethodsHost,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        direct_primitive_constructor_type = (
            # Cross-responsibility host contract.
            self._direct_primitive_constructor_type  # pyright: ignore[reportPrivateUsage]
        )
        infer_direct_primitive_constructor_call = (
            # Cross-responsibility host contract.
            self._infer_direct_primitive_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_str_constructor_call = (
            # Cross-responsibility host contract.
            self._infer_str_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_none_type_constructor_call = (
            # Cross-responsibility host contract.
            self._infer_none_type_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_container_constructor_call = (
            # Cross-responsibility host contract.
            self._infer_container_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_slice_call = (
            # Cross-responsibility host contract.
            self._infer_slice_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_alloc_call = (
            # Cross-responsibility host contract.
            self._infer_alloc_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_dealloc_call = (
            # Cross-responsibility host contract.
            self._infer_dealloc_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_iterator_constructor_call = (
            # Cross-responsibility host contract.
            self._infer_iterator_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_next_call = (
            # Cross-responsibility host contract.
            self._infer_next_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_iterable_to_list_call = (
            # Cross-responsibility host contract.
            self._infer_iterable_to_list_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_iterable_bool_reduction_call = (
            # Cross-responsibility host contract.
            self._infer_iterable_bool_reduction_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_iterable_sum_call = (
            # Cross-responsibility host contract.
            self._infer_iterable_sum_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_abs_call = (
            # Cross-responsibility host contract.
            self._infer_abs_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_round_call = (
            # Cross-responsibility host contract.
            self._infer_round_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_min_max_call = (
            # Cross-responsibility host contract.
            self._infer_min_max_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_pow_call = (
            # Cross-responsibility host contract.
            self._infer_pow_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_divmod_call = (
            # Cross-responsibility host contract.
            self._infer_divmod_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_ord_call = (
            # Cross-responsibility host contract.
            self._infer_ord_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_chr_call = (
            # Cross-responsibility host contract.
            self._infer_chr_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_print_call = (
            # Cross-responsibility host contract.
            self._infer_print_call  # pyright: ignore[reportPrivateUsage]
        )
        primitive_constructor = direct_primitive_constructor_type(name)
        if primitive_constructor is not None:
            return infer_direct_primitive_constructor_call(primitive_constructor, args)
        if name == "str":
            return infer_str_constructor_call(args)
        if name == "NoneType":
            return infer_none_type_constructor_call(args)
        if name in {"list", "set", "tuple", "dict"}:
            return infer_container_constructor_call(name, args, call_site=call_site)
        if name == "slice":
            return infer_slice_call(args)
        if name == "alloc":
            return infer_alloc_call(args, env, call_site=call_site)
        if name == "dealloc":
            return infer_dealloc_call(args)
        iterator_result = infer_iterator_constructor_call(name, args, env)
        if iterator_result is not None:
            return iterator_result
        if name == "next":
            return infer_next_call(args)
        if name in {"sorted", "reversed"}:
            return infer_iterable_to_list_call(name, args, call_site=call_site)
        if name in {"all", "any"}:
            return infer_iterable_bool_reduction_call(name, args, env)
        if name == "sum":
            return infer_iterable_sum_call(args)
        if name == "abs":
            return infer_abs_call(args)
        if name == "round":
            return infer_round_call(args)
        if name in {"min", "max"}:
            return infer_min_max_call(name, args)
        if name == "pow":
            return infer_pow_call(args)
        if name == "divmod":
            return infer_divmod_call(args, call_site=call_site)
        if name == "ord":
            return infer_ord_call(args)
        if name == "chr":
            return infer_chr_call(args)
        if name == "print":
            return infer_print_call(args)
        # Narrow-responsibility collaborator
        range_or_len = self._infer_range_or_len_call(name, args)  # pyright: ignore[reportPrivateUsage]
        if range_or_len is not None:
            return range_or_len
        if self.policy.unknown_external_calls == "allow":
            return AbstractValue.unknown(origin=f"external call {name}")
        raise TypeFlowError(f"unknown call target '{name}'")

    def _infer_range_or_len_call(
        self: _PrimitiveMethodsHost,
        name: str,
        args: list[AbstractValue],
    ) -> AbstractValue | None:
        """Handle range argument validation and static len dispatch."""

        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        static_range_const = (
            # Cross-responsibility host contract.
            self._static_range_const  # pyright: ignore[reportPrivateUsage]
        )
        if name == "range":
            if len(args) not in {1, 2, 3}:
                raise TypeFlowError("range(...) expects 1 to 3 arguments")
            range_invalid = [
                str(arg.type_set.to_storage_type())
                for arg in args
                if not type_set_assignable_to(arg.type_set, "int64")
            ]
            if range_invalid:
                raise TypeFlowError(
                    f"range(...) expects int64 argument(s), got {', '.join(range_invalid)}"
                )
            if len(args) == 3 and args[2].const_value == 0:
                raise TypeFlowError("range(...) step cannot be 0")
            return AbstractValue.of_type(
                "range", const_value=static_range_const(args), origin="range"
            )
        if name == "len":
            infer_len_call = (
                # Cross-responsibility host contract.
                self._infer_len_call  # pyright: ignore[reportPrivateUsage]
            )
            return infer_len_call(args)
        return None

    def _infer_len_call(
        self: _PrimitiveMethodsHost,
        args: list[AbstractValue],
    ) -> AbstractValue | None:
        """Infer static length, protocol length, and variant join for len."""

        if len(args) != 1:
            return None
        supports_len = (
            # Cross-responsibility host contract.
            self._supports_len  # pyright: ignore[reportPrivateUsage]
        )
        static_len_value = (
            # Cross-responsibility host contract.
            self._static_len_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_sequence_len = (
            # Cross-responsibility host contract.
            self._infer_sequence_len  # pyright: ignore[reportPrivateUsage]
        )
        arg = args[0]
        if arg.type_set.is_top:
            return AbstractValue.of_type("int64", origin="len")
        invalid: list[TypeKey] = []
        protocol_result = AbstractValue.bottom()
        const_lengths: list[int] = []
        for member in arg.type_set.members:
            if supports_len(member):
                const_length = static_len_value(arg, member)
                if const_length is not None:
                    const_lengths.append(const_length)
                continue
            sequence_len = infer_sequence_len(arg, member)
            if sequence_len is None:
                invalid.append(member)
            else:
                protocol_result = protocol_result.join(
                    sequence_len,
                    max_members=self.max_variant_members,
                )
        if invalid:
            invalid_types = ", ".join(str(item) for item in sorted(invalid))
            raise TypeFlowError(
                f"len(...) is not valid for possible type(s): {invalid_types}"
            )
        if not protocol_result.type_set.is_bottom:
            if len(const_lengths) == 1 and len(arg.type_set.members) == 1:
                return AbstractValue.of_type(
                    "int64",
                    const_value=const_lengths[0],
                    origin="len",
                )
            return AbstractValue.of_type("int64", origin="len")
        if (
            const_lengths
            and len(set(const_lengths)) == 1
            and len(const_lengths) == len(arg.type_set.members)
        ):
            return AbstractValue.of_type(
                "int64",
                const_value=const_lengths[0],
                origin="len",
            )
        return AbstractValue.of_type("int64", origin="len")

    def _infer_iterator_constructor_call(
        self: _PrimitiveMethodsHost,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> AbstractValue | None:
        """Infer element, constant, and ownership facts for iter, enumerate, and zip."""
        explicit_iterator_protocol_value = (
            # Cross-responsibility host contract.
            self._explicit_iterator_protocol_value  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_type_set = (
            # Cross-responsibility host contract.
            self._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-responsibility host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_const = (
            # Cross-responsibility host contract.
            self._static_iter_const  # pyright: ignore[reportPrivateUsage]
        )
        iterator_result_child_facts = (
            # Cross-responsibility host contract.
            self._iterator_result_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        static_enumerate_iter_const = (
            # Cross-responsibility host contract.
            self._static_enumerate_iter_const  # pyright: ignore[reportPrivateUsage]
        )
        zip_call_parts = (
            # Cross-responsibility host contract.
            self._zip_call_parts  # pyright: ignore[reportPrivateUsage]
        )
        check_bool_like = (
            # Cross-responsibility host contract.
            self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        static_zip_iter_const = (
            # Cross-responsibility host contract.
            self._static_zip_iter_const  # pyright: ignore[reportPrivateUsage]
        )
        zip_result_child_facts = (
            # Cross-responsibility host contract.
            self._zip_result_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        zip_lazy_iterator_effects = (
            # Cross-responsibility host contract.
            self._zip_lazy_iterator_effects  # pyright: ignore[reportPrivateUsage]
        )
        if name == "iter":
            if len(args) != 1:
                raise TypeFlowError("iter(...) expects 1 argument")
            protocol_iter = explicit_iterator_protocol_value(args[0])
            if protocol_iter is not None:
                return protocol_iter
            element_set = iter_element_type_set(args[0])
            item_type = iter_element_storage_type(args[0], element_set)
            const_value = static_iter_const(args[0])
            local_ref_targets, contained_object_ids = iterator_result_child_facts(
                args[0], const_value
            )
            return AbstractValue.of_type(
                f"iter[{item_type}]",
                local_ref_targets=local_ref_targets,
                contained_object_ids=contained_object_ids,
                lazy_iterator_effects=args[0].lazy_iterator_effects,
                const_value=const_value,
                origin="iter",
            )
        if name == "enumerate":
            if len(args) not in {1, 2}:
                raise TypeFlowError("enumerate(...) expects 1 or 2 arguments")
            start = (
                args[1]
                if len(args) == 2
                else AbstractValue.of_type(
                    "int64", const_value=0, origin="enumerate default start"
                )
            )
            if not type_set_assignable_to(start.type_set, "int64"):
                raise TypeFlowError(
                    f"enumerate(...) start expects int64, got {start.type_set.to_storage_type()}"
                )
            element_set = iter_element_type_set(args[0])
            item_type = iter_element_storage_type(args[0], element_set)
            const_value = static_enumerate_iter_const(args[0], start)
            local_ref_targets, contained_object_ids = iterator_result_child_facts(
                args[0], const_value
            )
            return AbstractValue.of_type(
                f"iter[tuple[int64, {item_type}]]",
                local_ref_targets=local_ref_targets,
                contained_object_ids=contained_object_ids,
                lazy_iterator_effects=args[0].lazy_iterator_effects,
                const_value=const_value,
                origin="enumerate",
            )
        if name != "zip":
            return None
        args, strict = zip_call_parts(args)
        if strict is not None:
            check_bool_like(strict, "zip strict")
            if strict.const_value is True:
                lengths = [static_iterable_len(arg) for arg in args]
                known_lengths = [length for length in lengths if length is not None]
                if len(known_lengths) == len(lengths) and len(set(known_lengths)) > 1:
                    raise TypeFlowError(
                        "zip(strict=True) static iterable lengths differ"
                    )
        item_types = tuple(
            iter_element_storage_type(arg, iter_element_type_set(arg)) for arg in args
        )
        const_value = static_zip_iter_const(args, env)
        local_ref_targets, contained_object_ids = zip_result_child_facts(
            args, const_value, env
        )
        return AbstractValue.of_type(
            f"iter[tuple[{', '.join(item_types)}]]",
            local_ref_targets=local_ref_targets,
            contained_object_ids=contained_object_ids,
            lazy_iterator_effects=zip_lazy_iterator_effects(args),
            const_value=const_value,
            origin="zip",
        )
