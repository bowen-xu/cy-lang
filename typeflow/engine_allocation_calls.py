"""TypeFlow allocation, slice, iterable, and named-call responsibilities."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, TypeVar

__all__ = ["AllocationCalls"]

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import (
    DYNAMIC_SLICE_BOUND,
    WIDENED_ALLOC_GENERATION,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    Expr,
    Literal,
    SliceExpr,
)
from typeflow.policy import TypeFlowPolicy

ValueT = TypeVar("ValueT")
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _AllocationCallsHost(Protocol):
    """Minimal host collaboration contract required for allocation/slice/named-call analysis."""

    max_variant_members: int
    policy: TypeFlowPolicy
    _allocation_sites: dict[object, str]
    _next_allocation_site: int

    def _type_set_assignable_to(self, value: TypeSet, expected: str) -> bool: ...

    def _alloc_site_key(
        self, call_site: str, storage_type: str
    ) -> tuple[str, str, str]: ...

    def _alloc_object_id(self, site_key: object, generation: int) -> str: ...

    def _check_slice_call_argument(self, arg: AbstractValue, context: str) -> None: ...

    def _slice_call_const_expr(self, arg: AbstractValue) -> Expr | None | object: ...

    def _type_may_carry_local_ref_target(self, typ: TypeKey) -> bool: ...

    def _iterator_protocol_iter_value(
        self, value: AbstractValue, typ: TypeKey
    ) -> AbstractValue | None: ...

    def _is_ref_like_type(self, typ: TypeKey) -> bool: ...

    def _is_builtin_iterable_type(self, typ: TypeKey) -> bool: ...

    def _normalize_builtin_call_kwargs(
        self,
        name: str,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue] | None: ...

    def _normalize_builtin_call_expr_kwargs(
        self: _AllocationCallsHost,
        name: str,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr] | None: ...

    def _infer_call_named(
        self,
        name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        call_site: str | None = None,
    ) -> AbstractValue: ...

    def _builtin_call_keyword_signature(
        self, name: str
    ) -> tuple[tuple[str, ...], int] | None: ...

    def _resolve_function_lookup(self, name: str) -> str | None: ...

    def _check_function_visible(self, name: str) -> None: ...

    def _infer_user_call_named(
        self,
        name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        call_site: str | None = None,
    ) -> AbstractValue: ...

    def _type_object_call_target(
        self, name: str, env: TypeEnv
    ) -> AbstractValue | None: ...

    def _infer_type_object_call_named(
        self,
        name: str,
        type_object: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        call_site: str | None = None,
    ) -> AbstractValue: ...

    def _type_of_value(
        self, value: AbstractValue, env: TypeEnv | None = None
    ) -> AbstractValue: ...

    def _has_attr_value(
        self, value: AbstractValue, attr_name: str
    ) -> AbstractValue: ...

    def _infer_isinstance_call(
        self, args: list[AbstractValue], env: TypeEnv
    ) -> AbstractValue: ...

    def _infer_issubclass_call(self, args: list[AbstractValue]) -> AbstractValue: ...

    def _infer_callable_builtin_call(
        self, args: list[AbstractValue]
    ) -> AbstractValue: ...

    def _infer_hash_call(
        self, args: list[AbstractValue], env: TypeEnv | None = None
    ) -> AbstractValue: ...

    def _infer_repr_call(
        self, name: str, args: list[AbstractValue]
    ) -> AbstractValue: ...

    def _infer_call(
        self,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> AbstractValue: ...

    def _read_ref_like_value(
        self, value: AbstractValue, env: TypeEnv | None = None
    ) -> AbstractValue: ...

    def _infer_map_call(
        self,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        arg_exprs: tuple[Expr, ...] | None = None,
        call_site: str | None,
    ) -> AbstractValue: ...

    def _infer_filter_call(
        self,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        arg_exprs: tuple[Expr, ...] | None = None,
        call_site: str | None,
    ) -> AbstractValue: ...

    def _infer_builtin_call_without_kwargs(
        self,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None,
        call_site: str | None,
    ) -> AbstractValue: ...

    def _direct_primitive_constructor_type(self, name: str) -> TypeKey | None: ...

    def _normalize_start_stop_step_call_kwargs(
        self,
        call_name: str,
        positional: Sequence[ValueT],
        kwargs: tuple[tuple[str, ValueT], ...],
    ) -> list[ValueT]: ...

    def _normalize_dict_constructor_call_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]: ...

    def _normalize_sorted_call_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]: ...

    def _normalize_zip_call_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]: ...

    def _normalize_print_call_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]: ...

    def _normalize_min_max_call_kwargs(
        self,
        name: str,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]: ...

    def _normalize_builtin_call_keyword_aliases(
        self, name: str, kwargs: tuple[tuple[str, ValueT], ...]
    ) -> tuple[tuple[str, ValueT], ...]: ...

    def _normalize_keyword_argument_layout(
        self,
        call_name: str,
        names: tuple[str, ...],
        required_count: int,
        positional: Sequence[ValueT],
        kwargs: tuple[tuple[str, ValueT], ...],
    ) -> list[ValueT]: ...

    def _normalize_dict_constructor_call_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]: ...

    def _normalize_sorted_call_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]: ...

    def _normalize_zip_call_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]: ...

    def _normalize_print_call_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]: ...

    def _normalize_min_max_call_expr_kwargs(
        self,
        name: str,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]: ...


class AllocationCalls:
    """Handle alloc/dealloc/slice, iterator, and named builtin calls."""

    def _infer_alloc_call(
        self: _AllocationCallsHost,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        alloc_site_key = (
            # Cross-responsibility host contract.
            self._alloc_site_key  # pyright: ignore[reportPrivateUsage]
        )
        alloc_object_id = (
            # Cross-responsibility host contract.
            self._alloc_object_id  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) != 2:
            raise TypeFlowError("alloc(...) expects type object and count")
        type_arg, count = args
        if not type_set_assignable_to(count.type_set, "int64"):
            raise TypeFlowError(
                f"alloc(...) expects int64 count, got {count.type_set.to_storage_type()}"
            )
        if type_arg.type_set.is_top:
            return AbstractValue.unknown(origin="alloc")
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        for member in type_arg.type_set.members:
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                invalid.append(member)
                continue
            object_ids: tuple[str, ...] = ()
            if call_site is not None:
                site_key = alloc_site_key(call_site, str(member.args[0]))
                object_id = alloc_object_id(
                    site_key, env.allocation_generation(site_key)
                )
                object_ids = (object_id,)
            result = result.join(
                AbstractValue.of_type(
                    f"ref[{member.args[0]}]", object_ids=object_ids, origin="alloc"
                ),
                max_members=self.max_variant_members,
            )
        if invalid:
            raise TypeFlowError(
                "alloc(...) expects type object, got "
                +
                f"{', '.join(str(item) for item in sorted(invalid))}"
            )
        return result

    def _advance_alloc_generations_for_call(
        self: _AllocationCallsHost,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> TypeEnv:
        alloc_site_key = (
            # Cross-responsibility host contract.
            self._alloc_site_key  # pyright: ignore[reportPrivateUsage]
        )
        if name != "alloc" or call_site is None or len(args) != 2 or not env.reachable:
            return env
        type_arg, _ = args
        if type_arg.type_set.is_top:
            return env
        current = env
        for member in type_arg.type_set.members:
            if member.kind != TypeKind.TYPE_OBJECT or not member.args:
                continue
            site_key = alloc_site_key(call_site, str(member.args[0]))
            current_generation = current.allocation_generation(site_key)
            if current_generation >= WIDENED_ALLOC_GENERATION:
                continue
            current = current.with_allocation_generation(
                site_key, current_generation + 1
            )
        return current

    def _alloc_site_key(
        self: _AllocationCallsHost, call_site: str, storage_type: str
    ) -> tuple[str, str, str]:
        return ("alloc", call_site, storage_type)

    def _alloc_object_id(
        self: _AllocationCallsHost, site_key: object, generation: int
    ) -> str:
        allocation_sites = (
            # Cross-responsibility host contract.
            self._allocation_sites  # pyright: ignore[reportPrivateUsage]
        )
        next_allocation_site = (
            # Cross-responsibility host contract.
            self._next_allocation_site  # pyright: ignore[reportPrivateUsage]
        )
        base_id = allocation_sites.get(site_key)
        if base_id is None:
            base_id = f"alloc{next_allocation_site}"
            object.__setattr__(self, "_next_allocation_site", next_allocation_site + 1)
            allocation_sites[site_key] = base_id
        if generation >= WIDENED_ALLOC_GENERATION:
            return f"{base_id}@*"
        if generation <= 0:
            return base_id
        return f"{base_id}@{generation}"

    def _infer_dealloc_call(
        self: _AllocationCallsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        if len(args) != 1:
            raise TypeFlowError("dealloc(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.of_type("NoneType", origin="dealloc")
        invalid = [
            member
            for member in value.type_set.members
            if not (
                (member.kind == TypeKind.REF and member.args)
                or member.kind == TypeKind.UREF
            )
        ]
        if invalid:
            raise TypeFlowError(
                "dealloc(...) expects ref or uref, got "
                +
                f"{', '.join(str(item) for item in sorted(invalid))}"
            )
        return AbstractValue.of_type("NoneType", origin="dealloc")

    def _infer_slice_call(
        self: _AllocationCallsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        check_slice_call_argument = (
            # Cross-responsibility host contract.
            self._check_slice_call_argument  # pyright: ignore[reportPrivateUsage]
        )
        slice_call_const_expr = (
            # Cross-responsibility host contract.
            self._slice_call_const_expr  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) not in {1, 2, 3}:
            raise TypeFlowError("slice(...) expects 1 to 3 arguments")
        for index, arg in enumerate(args):
            check_slice_call_argument(arg, f"slice(...) argument {index + 1}")
        const_value: object = UNKNOWN_CONST
        parts: list[Expr | None] = [None, None, None]
        dynamic_bound = False
        if len(args) == 1:
            bound = slice_call_const_expr(args[0])
            if isinstance(bound, Expr) or bound is None:
                parts[1] = bound
            else:
                dynamic_bound = True
        else:
            for index, arg in enumerate(args[:2]):
                bound = slice_call_const_expr(arg)
                if isinstance(bound, Expr) or bound is None:
                    parts[index] = bound
                else:
                    dynamic_bound = True
            if len(args) == 3:
                bound = slice_call_const_expr(args[2])
                if isinstance(bound, Expr) or bound is None:
                    parts[2] = bound
                else:
                    dynamic_bound = True
        if not dynamic_bound:
            const_value = SliceExpr(parts[0], parts[1], parts[2])
        return AbstractValue.of_type("slice", const_value=const_value, origin="slice")

    def _check_slice_call_argument(
        self: _AllocationCallsHost, arg: AbstractValue, context: str
    ) -> None:
        if arg.type_set.is_top:
            return
        allowed = TypeSet.of("int64", "NoneType")
        if not arg.type_set.is_subset_of(allowed):
            raise TypeFlowError(
                f"{context} expects int64 or NoneType, got {arg.type_set.to_storage_type()}"
            )

    def _slice_call_const_expr(
        self: _AllocationCallsHost, arg: AbstractValue
    ) -> Expr | None | object:
        if arg.const_value == None:
            return None
        if isinstance(arg.const_value, int):
            return Literal(arg.const_value)
        return DYNAMIC_SLICE_BOUND

    def _tuple_index_local_ref_targets(
        self: _AllocationCallsHost,
        receiver: AbstractValue,
        element_types: tuple[TypeKey, ...],
    ) -> frozenset[str]:
        type_may_carry_local_ref_target = (
            # Cross-responsibility host contract.
            self._type_may_carry_local_ref_target  # pyright: ignore[reportPrivateUsage]
        )
        if not receiver.local_ref_targets:
            return frozenset()
        if any(
            type_may_carry_local_ref_target(element_type)
            for element_type in element_types
        ):
            return receiver.local_ref_targets
        return frozenset()

    def _tuple_index_contained_object_ids(
        self: _AllocationCallsHost,
        receiver: AbstractValue,
        element_types: tuple[TypeKey, ...],
    ) -> frozenset[str]:
        type_may_carry_local_ref_target = (
            # Cross-responsibility host contract.
            self._type_may_carry_local_ref_target  # pyright: ignore[reportPrivateUsage]
        )
        contained = receiver.object_ids | receiver.contained_object_ids
        if not contained:
            return frozenset()
        if any(
            type_may_carry_local_ref_target(element_type)
            for element_type in element_types
        ):
            return contained
        return frozenset()

    def _explicit_iterator_protocol_value(
        self: _AllocationCallsHost, value: AbstractValue
    ) -> AbstractValue | None:
        is_builtin_iterable_type = (
            # Cross-responsibility host contract.
            self._is_builtin_iterable_type  # pyright: ignore[reportPrivateUsage]
        )
        iterator_protocol_iter_value = (
            # Cross-responsibility host contract.
            self._iterator_protocol_iter_value  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_top:
            return None
        result = AbstractValue.bottom()
        matched = False
        for typ in value.type_set.members:
            if is_builtin_iterable_type(typ):
                return None
            iterator = iterator_protocol_iter_value(value, typ)
            if iterator is None:
                return None
            matched = True
            result = result.join(iterator, max_members=self.max_variant_members)
        return result if matched else None

    def _is_builtin_iterable_type(self: _AllocationCallsHost, typ: TypeKey) -> bool:
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        is_builtin_iterable_type = (
            # Cross-responsibility host contract.
            self._is_builtin_iterable_type  # pyright: ignore[reportPrivateUsage]
        )
        if is_ref_like_type(typ):
            inner_types = TypeSet.from_iterable(
                type_members_from_storage_type(typ.args[0])
            )
            return all(is_builtin_iterable_type(inner) for inner in inner_types.members)
        return (
            typ == parse_type("str")
            or typ == parse_type("range")
            or typ.kind
            in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_KEYS,
                TypeKind.DICT_VALUES,
                TypeKind.DICT_ITEMS,
                TypeKind.DICT,
                TypeKind.TUPLE,
            }
        )

    def _infer_call_named(
        self: _AllocationCallsHost,
        name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        call_site: str | None = None,
    ) -> AbstractValue:
        resolve_function_lookup = (
            # Cross-responsibility host contract.
            self._resolve_function_lookup  # pyright: ignore[reportPrivateUsage]
        )
        check_function_visible = (
            # Cross-responsibility host contract.
            self._check_function_visible  # pyright: ignore[reportPrivateUsage]
        )
        infer_user_call_named = (
            # Cross-responsibility host contract.
            self._infer_user_call_named  # pyright: ignore[reportPrivateUsage]
        )
        type_object_call_target = (
            # Cross-responsibility host contract.
            self._type_object_call_target  # pyright: ignore[reportPrivateUsage]
        )
        infer_type_object_call_named = (
            # Cross-responsibility host contract.
            self._infer_type_object_call_named  # pyright: ignore[reportPrivateUsage]
        )
        normalize_builtin_call_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_builtin_call_expr_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_named = (
            # Cross-responsibility host contract.
            self._infer_call_named  # pyright: ignore[reportPrivateUsage]
        )
        infer_builtin_call_without_kwargs = (
            # Cross-responsibility host contract.
            self._infer_builtin_call_without_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        lookup_name = resolve_function_lookup(name)
        if lookup_name is not None:
            check_function_visible(lookup_name)
            return infer_user_call_named(
                lookup_name,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
        type_object = type_object_call_target(name, env)
        if type_object is not None:
            return infer_type_object_call_named(
                name,
                type_object,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
        builtin_args = (
            normalize_builtin_call_kwargs(name, args, kwargs) if kwargs else None
        )
        if builtin_args is not None:
            builtin_exprs = normalize_builtin_call_expr_kwargs(
                name,
                positional_exprs or (),
                kwarg_exprs,
            )
            return infer_call_named(
                name,
                builtin_args,
                (),
                env,
                tuple(builtin_exprs) if builtin_exprs is not None else None,
                (),
                call_site=call_site,
            )
        if not kwargs:
            return infer_builtin_call_without_kwargs(
                name,
                args,
                env,
                positional_exprs,
                call_site,
            )
        if self.policy.unknown_external_calls == "allow":
            return AbstractValue.unknown(origin=f"external call {name}")
        raise TypeFlowError(f"call target '{name}' does not accept keyword arguments")

    def _infer_builtin_call_without_kwargs(
        self: _AllocationCallsHost,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None,
        call_site: str | None,
    ) -> AbstractValue:
        type_of_value = (
            # Cross-responsibility host contract.
            self._type_of_value  # pyright: ignore[reportPrivateUsage]
        )
        has_attr_value = (
            # Cross-responsibility host contract.
            self._has_attr_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_isinstance_call = (
            # Cross-responsibility host contract.
            self._infer_isinstance_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_issubclass_call = (
            # Cross-responsibility host contract.
            self._infer_issubclass_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_callable_builtin_call = (
            # Cross-responsibility host contract.
            self._infer_callable_builtin_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_hash_call = (
            # Cross-responsibility host contract.
            self._infer_hash_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_repr_call = (
            # Cross-responsibility host contract.
            self._infer_repr_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_call = (
            # Cross-responsibility host contract.
            self._infer_call  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_map_call = (
            # Cross-responsibility host contract.
            self._infer_map_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_filter_call = (
            # Cross-responsibility host contract.
            self._infer_filter_call  # pyright: ignore[reportPrivateUsage]
        )
        if name == "type":
            if len(args) != 1:
                raise TypeFlowError("type(...) expects 1 argument")
            return type_of_value(args[0], env)
        if name == "hasattr":
            if len(args) != 2:
                raise TypeFlowError("hasattr(...) expects value and attribute name")
            attr_name = args[1].const_value
            if not isinstance(attr_name, str):
                raise TypeFlowError(
                    "hasattr(...) expects a statically known string attribute name"
                )
            return has_attr_value(args[0], attr_name)
        if name == "isinstance":
            return infer_isinstance_call(args, env)
        if name == "issubclass":
            return infer_issubclass_call(args)
        if name == "callable":
            return infer_callable_builtin_call(args)
        if name == "hash":
            return infer_hash_call(args, env)
        if name in {"repr", "ascii"}:
            return infer_repr_call(name, args)
        if name == "len" and len(args) == 1:
            return infer_call(
                name, [read_ref_like_value(args[0], env)], env, call_site=call_site
            )
        if name == "map":
            return infer_map_call(
                args, env, arg_exprs=positional_exprs, call_site=call_site
            )
        if name == "filter":
            return infer_filter_call(
                args, env, arg_exprs=positional_exprs, call_site=call_site
            )
        return infer_call(name, args, env, call_site=call_site)

    def _builtin_call_keyword_signature(
        self: _AllocationCallsHost, name: str
    ) -> tuple[tuple[str, ...], int] | None:
        direct_primitive_constructor_type = (
            # Cross-responsibility host contract.
            self._direct_primitive_constructor_type  # pyright: ignore[reportPrivateUsage]
        )
        if direct_primitive_constructor_type(name) is not None:
            return ("value",), 0
        if name in {"str", "bool", "list", "set", "tuple"}:
            return ("value",), 0
        if name == "dict":
            return ("source",), 0
        if name == "NoneType":
            return (), 0
        if name == "alloc":
            return ("type", "count"), 2
        if name == "dealloc":
            return ("ptr",), 1
        if name == "sorted":
            return ("obj", "key", "reverse"), 1
        if name in {
            "type",
            "callable",
            "hash",
            "len",
            "iter",
            "reversed",
            "all",
            "any",
            "abs",
            "ord",
            "chr",
            "repr",
            "ascii",
        }:
            return ("obj",), 1
        if name == "hasattr":
            return ("obj", "name"), 2
        if name == "isinstance":
            return ("obj", "type"), 2
        if name == "issubclass":
            return ("cls", "type"), 2
        if name == "enumerate":
            return ("iterable", "start"), 1
        if name == "next":
            return ("iterator", "default"), 1
        if name == "sum":
            return ("iterable", "start"), 1
        if name in {"min", "max"}:
            return ("iterable", "key", "default"), 1
        if name == "round":
            return ("number", "ndigits"), 1
        if name == "pow":
            return ("base", "exp", "mod"), 2
        if name == "divmod":
            return ("x", "y"), 2
        if name == "map":
            return ("function", "iterable"), 2
        if name == "filter":
            return ("predicate", "iterable"), 2
        return None

    def _normalize_builtin_call_kwargs(
        self: _AllocationCallsHost,
        name: str,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue] | None:
        normalize_start_stop_step_call_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_start_stop_step_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_dict_constructor_call_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_dict_constructor_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_sorted_call_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_sorted_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_zip_call_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_zip_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_print_call_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_print_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_min_max_call_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_min_max_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        builtin_call_keyword_signature = (
            # Cross-responsibility host contract.
            self._builtin_call_keyword_signature  # pyright: ignore[reportPrivateUsage]
        )
        normalize_builtin_call_keyword_aliases = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_keyword_aliases  # pyright: ignore[reportPrivateUsage]
        )
        normalize_keyword_argument_layout = (
            # Cross-responsibility host contract.
            self._normalize_keyword_argument_layout  # pyright: ignore[reportPrivateUsage]
        )
        if not kwargs:
            return positional
        if name in {"range", "slice"}:
            return normalize_start_stop_step_call_kwargs(name, positional, kwargs)
        if name == "dict":
            return normalize_dict_constructor_call_kwargs(positional, kwargs)
        if name == "sorted":
            return normalize_sorted_call_kwargs(positional, kwargs)
        if name == "zip":
            return normalize_zip_call_kwargs(positional, kwargs)
        if name == "print":
            return normalize_print_call_kwargs(positional, kwargs)
        if name in {"min", "max"}:
            return normalize_min_max_call_kwargs(name, positional, kwargs)
        signature = builtin_call_keyword_signature(name)
        if signature is None:
            return None
        names, required_count = signature
        kwargs = normalize_builtin_call_keyword_aliases(name, kwargs)
        return normalize_keyword_argument_layout(
            name, names, required_count, positional, kwargs
        )

    def _normalize_builtin_call_expr_kwargs(
        self: _AllocationCallsHost,
        name: str,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr] | None:
        normalize_start_stop_step_call_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_start_stop_step_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_dict_constructor_call_expr_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_dict_constructor_call_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_sorted_call_expr_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_sorted_call_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_zip_call_expr_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_zip_call_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_print_call_expr_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_print_call_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_min_max_call_expr_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_min_max_call_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        builtin_call_keyword_signature = (
            # Cross-responsibility host contract.
            self._builtin_call_keyword_signature  # pyright: ignore[reportPrivateUsage]
        )
        normalize_builtin_call_keyword_aliases = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_keyword_aliases  # pyright: ignore[reportPrivateUsage]
        )
        normalize_keyword_argument_layout = (
            # Cross-responsibility host contract.
            self._normalize_keyword_argument_layout  # pyright: ignore[reportPrivateUsage]
        )
        if not kwargs:
            return list(positional)
        if name in {"range", "slice"}:
            return normalize_start_stop_step_call_kwargs(name, list(positional), kwargs)
        if name == "dict":
            return normalize_dict_constructor_call_expr_kwargs(positional, kwargs)
        if name == "sorted":
            return normalize_sorted_call_expr_kwargs(positional, kwargs)
        if name == "zip":
            return normalize_zip_call_expr_kwargs(positional, kwargs)
        if name == "print":
            return normalize_print_call_expr_kwargs(positional, kwargs)
        if name in {"min", "max"}:
            return normalize_min_max_call_expr_kwargs(name, positional, kwargs)
        signature = builtin_call_keyword_signature(name)
        if signature is None:
            return None
        names, required_count = signature
        kwargs = normalize_builtin_call_keyword_aliases(name, kwargs)
        return normalize_keyword_argument_layout(
            name, names, required_count, list(positional), kwargs
        )
