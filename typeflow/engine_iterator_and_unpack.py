"""TypeFlow iterator and argument-unpack responsibilities."""

from __future__ import annotations

__all__ = ["IteratorAndUnpack"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol, cast

from typeflow.domain import (
    AbstractValue,
    LazyIteratorEffect,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_helpers import (
    kwstar_value,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import (
    FunctionDef,
    FunctionParam,
)
from typeflow.lvalue_analysis import (
    is_potential_lvalue_expression,
    lvalue_owner_expression_from_target,
)
from typeflow.model import (
    Call,
    Deref,
    DictLiteral,
    Expr,
    FieldAccess,
    IndexAccess,
    Literal,
    Name,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    type_members_from_storage_type,
)


class _IteratorAndUnpackHost(Protocol):
    """Minimal host collaboration contract required for iterator cursor and star/kwstar unpacking."""

    current_module: str | None = None
    max_variant_members: int
    max_static_iter_entries: int
    _substitute_annotation: Callable[..., str | None]
    _resolve_annotation: Callable[..., str | None]
    _infer_lvalue_expr_for_statement: Callable[
        ..., tuple[AbstractValue, TypeEnv, str | None, object]
    ]
    _infer_expr_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _dynamic_tuple_entries_from_sized_iterable: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _static_tuple_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_entries_within_limit: Callable[..., bool]
    _tuple_runtime_const: Callable[..., object]
    _static_list_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _normalize_builtin_call_expr_kwargs: Callable[
        ..., tuple[tuple[str, Expr], ...] | None
    ]
    infer_expr: Callable[..., AbstractValue]
    _static_iter_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _values_local_ref_targets: Callable[..., frozenset[str]]
    _values_contained_object_ids: Callable[..., frozenset[str]]
    _static_iter_prefix_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _replace_iter_prefix_value: Callable[..., AbstractValue]
    _static_iter_len_value: Callable[..., int | None]
    _assign_field_value: Callable[..., TypeEnv]
    _assign_ref_value: Callable[..., TypeEnv]
    _assign_index_value: Callable[..., TypeEnv]
    _normalize_builtin_call_kwargs: Callable[..., list[AbstractValue] | None]
    _expand_kwstar_arg: Callable[..., tuple[tuple[str, AbstractValue], ...]]
    _dict_literal_from_values: Callable[..., AbstractValue]

    _function_param_expected_annotation: Callable[..., str | None]
    _infer_call_kwarg_for_statement: Callable[
        ..., tuple[str, AbstractValue, Expr, TypeEnv]
    ]
    _expand_star_arg: Callable[..., list[AbstractValue]]
    _declared_star_arg_tuple_members: Callable[..., tuple[TypeKey, ...] | None]
    _static_star_arg_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _advance_static_next_iterator: Callable[..., TypeEnv]
    _exhaust_static_iterator_expr: Callable[..., TypeEnv]
    _is_saved_iterator_value: Callable[..., bool]
    _advance_static_iterator_expr_by_one: Callable[..., TypeEnv]
    _can_rewrite_static_iterator_cursor: Callable[..., bool]
    _assign_static_iterator_expr: Callable[..., TypeEnv]
    _can_assign_static_iterator_expr: Callable[..., bool]
    _next_call_is_definitely_exhausted: Callable[..., bool]
    _advance_lazy_iterator_effects: Callable[..., TypeEnv]
    _infer_kwarg_unpacks: Callable[..., tuple[tuple[str, AbstractValue], ...]]
    _kwarg_unpack_exprs: Callable[..., tuple[tuple[str, Expr], ...]]
    _infer_kwarg_unpack_for_statement: Callable[
        ...,
        tuple[list[tuple[str, AbstractValue]], list[tuple[str, Expr]], TypeEnv],
    ]
    _infer_static_kwarg_unpack_literal_for_statement: Callable[
        ...,
        tuple[list[tuple[str, AbstractValue]], list[tuple[str, Expr]], TypeEnv],
    ]
    _kwstar_literal_value_exprs: Callable[..., dict[str, Expr]]


class IteratorAndUnpack:
    """Handle static iterator cursors, star/kwstar unpacking, and lazy effects."""

    def _function_param_expected_annotation(
        self: _IteratorAndUnpackHost,
        function: FunctionDef,
        param: FunctionParam,
        generic_bindings: dict[str, TypeSet] | None = None,
    ) -> str | None:
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if param.annotation is None:
            return None
        previous_module = self.current_module
        if function.module is not None:
            object.__setattr__(self, "current_module", function.module)
        try:
            annotation = param.annotation
            if generic_bindings:
                storage_bindings = {
                    name: binding.to_storage_type()
                    for name, binding in generic_bindings.items()
                }
                annotation = (
                    substitute_annotation(annotation, storage_bindings) or annotation
                )
            return resolve_annotation(annotation)
        finally:
            object.__setattr__(self, "current_module", previous_module)

    def _infer_call_kwarg_for_statement(
        self: _IteratorAndUnpackHost,
        name: str,
        value_expr: Expr,
        env: TypeEnv,
        expected: str | None = None,
    ) -> tuple[str, AbstractValue, Expr, TypeEnv]:
        infer_lvalue_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_lvalue_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        if is_potential_lvalue_expression(value_expr):
            value, env, _, lvalue_target = infer_lvalue_expr_for_statement(
                value_expr, env
            )
            stable_expr = lvalue_owner_expression_from_target(lvalue_target)
            return name, value, stable_expr or value_expr, env
        value, env = (
            infer_expr_for_statement_with_expected(value_expr, env, expected)
            if expected is not None
            else infer_expr_for_statement(value_expr, env)
        )
        return name, value, value_expr, env

    def _expand_star_arg(
        self: _IteratorAndUnpackHost, value: AbstractValue
    ) -> list[AbstractValue]:
        static_star_arg_entries = (
            # Cross-responsibility host contract.
            self._static_star_arg_entries  # pyright: ignore[reportPrivateUsage]
        )
        declared_star_arg_tuple_members = (
            # Cross-responsibility host contract.
            self._declared_star_arg_tuple_members  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_tuple_entries_from_sized_iterable = (
            # Cross-responsibility host contract.
            self._dynamic_tuple_entries_from_sized_iterable  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_top:
            raise TypeFlowError(
                "dynamic *args requires a statically known tuple/list value"
            )
        static_entries = static_star_arg_entries(value)
        if static_entries is not None:
            return [
                entry.with_type_set(entry.type_set, origin="*args")
                for entry in static_entries
            ]
        declared_tuple_members = declared_star_arg_tuple_members(value)
        if declared_tuple_members is not None:
            tuple_members = declared_tuple_members
        else:
            tuple_members = tuple(
                member
                for member in value.type_set.members
                if member.kind == TypeKind.TUPLE
            )
            if len(tuple_members) != len(value.type_set.members):
                dynamic_entries = dynamic_tuple_entries_from_sized_iterable(value)
                if dynamic_entries is not None:
                    return [
                        entry.with_type_set(entry.type_set, origin="*args")
                        for entry in dynamic_entries
                    ]
                raise TypeFlowError(
                    f"*args expects tuple value, got {value.type_set.to_storage_type()}"
                )
        arities = {len(member.args) for member in tuple_members}
        if len(arities) != 1:
            raise TypeFlowError("*args tuple arity must be statically known")
        arity = next(iter(arities), 0)
        args = [TypeSet.bottom() for _ in range(arity)]
        for member in tuple_members:
            for index, element_type in enumerate(member.args):
                args[index] = args[index].join(
                    TypeSet.from_iterable(type_members_from_storage_type(element_type)),
                    max_members=self.max_variant_members,
                )
        return [
            AbstractValue.from_type_set(
                arg_set, storage_type=arg_set.to_storage_type(), origin="*args"
            )
            for arg_set in args
        ]

    def _declared_star_arg_tuple_members(
        self: _IteratorAndUnpackHost, value: AbstractValue
    ) -> tuple[TypeKey, ...] | None:
        current_storage = (
            value.type_set.to_storage_type()
            if not value.type_set.is_top and not value.type_set.is_bottom
            else None
        )
        storage_type = value.storage_type
        if storage_type in {None, "unknown"} or storage_type == current_storage:
            return None
        assert storage_type is not None
        members = type_members_from_storage_type(storage_type)
        tuple_members = tuple(
            member for member in members if member.kind == TypeKind.TUPLE
        )
        if len(tuple_members) != len(members):
            raise TypeFlowError(f"*args expects tuple value, got {value.storage_type}")
        return tuple_members

    def _static_star_arg_entries(
        self: _IteratorAndUnpackHost, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None:
        static_tuple_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_entries_within_limit = (
            # Cross-responsibility host contract.
            self._static_entries_within_limit  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_bottom or len(value.type_set.members) != 1:
            return None
        typ = next(iter(value.type_set.members))
        if typ.kind == TypeKind.TUPLE:
            entries = static_tuple_entries(value)
            if entries is not None and static_entries_within_limit(entries):
                return entries
            runtime_const = tuple_runtime_const(value)
            if isinstance(runtime_const, tuple):
                runtime_items = cast(tuple[object, ...], runtime_const)
                if len(runtime_items) != len(typ.args):
                    return None
                if len(runtime_items) > self.max_static_iter_entries:
                    return None
                return tuple(
                    AbstractValue.of_type(
                        str(arg_type), const_value=item, origin="*args"
                    )
                    for arg_type, item in zip(typ.args, runtime_items, strict=True)
                )
            return None
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
            entries = static_list_entries(value)
            if entries is not None and static_entries_within_limit(entries):
                return entries
        return None

    def _advance_static_next_iterator(
        self: _IteratorAndUnpackHost,
        expr: Call,
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
    ) -> TypeEnv:
        normalize_builtin_call_expr_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        advance_static_iterator_expr_by_one = (
            # Cross-responsibility host contract.
            self._advance_static_iterator_expr_by_one  # pyright: ignore[reportPrivateUsage]
        )
        if expr.name != "next":
            return env
        ordered_exprs = normalize_builtin_call_expr_kwargs(
            "next", positional_exprs, kwarg_exprs
        )
        if ordered_exprs is None or len(ordered_exprs) not in {1, 2}:
            return env
        iterator_expr = ordered_exprs[0]
        if isinstance(iterator_expr, Name):
            binding = env.lookup(iterator_expr.name)
            if (
                binding is None
                or not binding.initialized
                or binding.deleted
                or binding.moved
            ):
                return env
            iterator_value = binding.value
        elif isinstance(iterator_expr, (FieldAccess, IndexAccess, Deref)):
            iterator_value = self.infer_expr(iterator_expr, env)
        else:
            return env
        return advance_static_iterator_expr_by_one(iterator_expr, iterator_value, env)

    def _exhaust_static_iterator_expr(
        self: _IteratorAndUnpackHost,
        iterator_expr: Expr,
        iterator_value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        is_saved_iterator_value = (
            # Cross-responsibility host contract.
            self._is_saved_iterator_value  # pyright: ignore[reportPrivateUsage]
        )
        assign_static_iterator_expr = (
            # Cross-responsibility host contract.
            self._assign_static_iterator_expr  # pyright: ignore[reportPrivateUsage]
        )
        if not is_saved_iterator_value(iterator_value):
            return env
        exhausted = replace(
            iterator_value,
            const_value=("iter_static", ()),
            local_ref_targets=frozenset(),
            contained_object_ids=frozenset(),
            lazy_iterator_effects=(),
        )
        return assign_static_iterator_expr(iterator_expr, exhausted, env)

    def _is_saved_iterator_value(
        self: _IteratorAndUnpackHost, iterator_value: AbstractValue
    ) -> bool:
        if iterator_value.type_set.is_top or iterator_value.type_set.is_bottom:
            return False
        return all(
            member.kind == TypeKind.ITER for member in iterator_value.type_set.members
        )

    def _advance_static_iterator_expr_by_one(
        self: _IteratorAndUnpackHost,
        iterator_expr: Expr,
        iterator_value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        can_rewrite_static_iterator_cursor = (
            # Cross-responsibility host contract.
            self._can_rewrite_static_iterator_cursor  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_entries = (
            # Cross-responsibility host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        advance_lazy_iterator_effects = (
            # Cross-responsibility host contract.
            self._advance_lazy_iterator_effects  # pyright: ignore[reportPrivateUsage]
        )
        assign_static_iterator_expr = (
            # Cross-responsibility host contract.
            self._assign_static_iterator_expr  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iter_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        replace_iter_prefix_value = (
            # Cross-responsibility host contract.
            self._replace_iter_prefix_value  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_len_value = (
            # Cross-responsibility host contract.
            self._static_iter_len_value  # pyright: ignore[reportPrivateUsage]
        )
        if not can_rewrite_static_iterator_cursor(iterator_value):
            return env
        entries = static_iter_entries(iterator_value)
        if entries is not None:
            if not entries:
                return env
            remaining = entries[1:]
            advanced = replace(
                iterator_value,
                const_value=("iter_static", remaining),
                local_ref_targets=values_local_ref_targets(remaining),
                contained_object_ids=values_contained_object_ids(remaining),
                lazy_iterator_effects=advance_lazy_iterator_effects(
                    iterator_value.lazy_iterator_effects
                ),
            )
            return assign_static_iterator_expr(iterator_expr, advanced, env)
        prefix_entries = static_iter_prefix_entries(iterator_value)
        if prefix_entries is not None:
            if not prefix_entries:
                return env
            remaining_prefix = prefix_entries[1:]
            advanced = replace_iter_prefix_value(
                iterator_value,
                remaining_prefix,
                lazy_iterator_effects=advance_lazy_iterator_effects(
                    iterator_value.lazy_iterator_effects
                ),
            )
            return assign_static_iterator_expr(iterator_expr, advanced, env)
        length = static_iter_len_value(iterator_value)
        if length is None or length <= 0:
            return env
        remaining_len = length - 1
        advanced = replace(
            iterator_value,
            const_value=("iter_len", remaining_len),
            local_ref_targets=frozenset(),
            contained_object_ids=frozenset(),
            lazy_iterator_effects=advance_lazy_iterator_effects(
                iterator_value.lazy_iterator_effects
            ),
        )
        return assign_static_iterator_expr(iterator_expr, advanced, env)

    def _can_rewrite_static_iterator_cursor(
        self: _IteratorAndUnpackHost, iterator_value: AbstractValue
    ) -> bool:
        static_iter_entries = (
            # Cross-responsibility host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iter_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_len_value = (
            # Cross-responsibility host contract.
            self._static_iter_len_value  # pyright: ignore[reportPrivateUsage]
        )
        if iterator_value.type_set.is_top or iterator_value.type_set.is_bottom:
            return False
        if any(
            member.kind != TypeKind.ITER for member in iterator_value.type_set.members
        ):
            return False
        return (
            static_iter_entries(iterator_value) is not None
            or static_iter_prefix_entries(iterator_value) is not None
            or static_iter_len_value(iterator_value) is not None
            or bool(iterator_value.lazy_iterator_effects)
        )

    def _assign_static_iterator_expr(
        self: _IteratorAndUnpackHost,
        iterator_expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        assign_field_value = (
            # Cross-responsibility host contract.
            self._assign_field_value  # pyright: ignore[reportPrivateUsage]
        )
        assign_ref_value = (
            # Cross-responsibility host contract.
            self._assign_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        assign_index_value = (
            # Cross-responsibility host contract.
            self._assign_index_value  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(iterator_expr, Name):
            binding = env.lookup(iterator_expr.name)
            if (
                binding is None
                or not binding.initialized
                or binding.deleted
                or binding.moved
            ):
                return env
            return env.assign(
                iterator_expr.name,
                value,
                declared_type=binding.declared_type,
                storage_type=binding.storage_type,
                scope=binding.scope,
            )
        if isinstance(iterator_expr, FieldAccess):
            return assign_field_value(
                iterator_expr.receiver, iterator_expr.field_name, value, env
            )
        if isinstance(iterator_expr, Deref):
            return assign_ref_value(iterator_expr.ref, value, env)
        if isinstance(iterator_expr, IndexAccess):
            return assign_index_value(
                iterator_expr.receiver, iterator_expr.index, value, env
            )
        return env

    def _can_assign_static_iterator_expr(
        self: _IteratorAndUnpackHost, iterator_expr: Expr
    ) -> bool:
        return isinstance(iterator_expr, (Name, FieldAccess, IndexAccess, Deref))

    def _next_call_is_definitely_exhausted(
        self: _IteratorAndUnpackHost,
        expr: Call,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> bool:
        normalize_builtin_call_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_entries = (
            # Cross-responsibility host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_len_value = (
            # Cross-responsibility host contract.
            self._static_iter_len_value  # pyright: ignore[reportPrivateUsage]
        )
        if expr.name != "next":
            return False
        ordered_args = (
            normalize_builtin_call_kwargs("next", args, kwargs) if kwargs else args
        )
        if ordered_args is None or len(ordered_args) != 1:
            return False
        return (
            static_iter_entries(ordered_args[0]) == ()
            or static_iter_len_value(ordered_args[0]) == 0
        )

    def _advance_lazy_iterator_effects(
        self: _IteratorAndUnpackHost,
        effects: tuple[LazyIteratorEffect, ...],
    ) -> tuple[LazyIteratorEffect, ...]:
        advanced: list[LazyIteratorEffect] = []
        for effect in effects:
            updates: dict[str, object] = {}
            if effect.arg_groups:
                drop = (
                    len(effect.arg_group_batches[0]) if effect.arg_group_batches else 1
                )
                if not effect.arg_group_batches and effect.pending_arg_groups:
                    drop = len(effect.pending_arg_groups)
                updates["arg_groups"] = effect.arg_groups[drop:]
            if effect.arg_group_batches:
                updates["arg_group_batches"] = effect.arg_group_batches[1:]
            elif effect.pending_arg_groups:
                updates["pending_arg_groups"] = ()
            advanced.append(replace(effect, **updates) if updates else effect)
        return tuple(advanced)

    def _infer_kwarg_unpacks(
        self: _IteratorAndUnpackHost,
        kwarg_unpacks: tuple[Expr, ...],
        env: TypeEnv,
    ) -> tuple[tuple[str, AbstractValue], ...]:
        expand_kwstar_arg = (
            # Cross-responsibility host contract.
            self._expand_kwstar_arg  # pyright: ignore[reportPrivateUsage]
        )
        kwargs: list[tuple[str, AbstractValue]] = []
        for kwarg_unpack in kwarg_unpacks:
            kwargs.extend(
                expand_kwstar_arg(self.infer_expr(kwstar_value(kwarg_unpack), env))
            )
        return tuple(kwargs)

    def _kwarg_unpack_exprs(
        self: _IteratorAndUnpackHost,
        kwarg_unpacks: tuple[Expr, ...],
        env: TypeEnv,
    ) -> tuple[tuple[str, Expr], ...]:
        expand_kwstar_arg = (
            # Cross-responsibility host contract.
            self._expand_kwstar_arg  # pyright: ignore[reportPrivateUsage]
        )
        kwstar_literal_value_exprs = (
            # Cross-responsibility host contract.
            self._kwstar_literal_value_exprs  # pyright: ignore[reportPrivateUsage]
        )
        exprs: list[tuple[str, Expr]] = []
        for kwarg_unpack in kwarg_unpacks:
            source_expr = kwstar_value(kwarg_unpack)
            expanded = expand_kwstar_arg(self.infer_expr(source_expr, env))
            literal_exprs = kwstar_literal_value_exprs(source_expr)
            for name, _ in expanded:
                exprs.append((name, literal_exprs.get(name, source_expr)))
        return tuple(exprs)

    def _infer_kwarg_unpack_for_statement(
        self: _IteratorAndUnpackHost,
        kwarg_unpack: Expr,
        env: TypeEnv,
        keyword_expected: dict[str, str | None] | None = None,
    ) -> tuple[list[tuple[str, AbstractValue]], list[tuple[str, Expr]], TypeEnv]:
        infer_static_kwarg_unpack_literal_for_statement = (
            # Cross-responsibility host contract.
            self._infer_static_kwarg_unpack_literal_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        expand_kwstar_arg = (
            # Cross-responsibility host contract.
            self._expand_kwstar_arg  # pyright: ignore[reportPrivateUsage]
        )
        kwstar_literal_value_exprs = (
            # Cross-responsibility host contract.
            self._kwstar_literal_value_exprs  # pyright: ignore[reportPrivateUsage]
        )
        source_expr = kwstar_value(kwarg_unpack)
        if isinstance(source_expr, DictLiteral):
            return infer_static_kwarg_unpack_literal_for_statement(
                source_expr, env, keyword_expected
            )
        value, env = infer_expr_for_statement(source_expr, env)
        expanded = expand_kwstar_arg(value)
        literal_exprs = kwstar_literal_value_exprs(source_expr)
        return (
            list(expanded),
            [(name, literal_exprs.get(name, source_expr)) for name, _ in expanded],
            env,
        )

    def _infer_static_kwarg_unpack_literal_for_statement(
        self: _IteratorAndUnpackHost,
        source_expr: DictLiteral,
        env: TypeEnv,
        keyword_expected: dict[str, str | None] | None = None,
    ) -> tuple[list[tuple[str, AbstractValue]], list[tuple[str, Expr]], TypeEnv]:
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_lvalue_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_lvalue_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        dict_literal_from_values = (
            # Cross-responsibility host contract.
            self._dict_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        expand_kwstar_arg = (
            # Cross-responsibility host contract.
            self._expand_kwstar_arg  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        entries: list[tuple[AbstractValue, AbstractValue]] = []
        literal_exprs: dict[str, Expr] = {}
        for key_expr, value_expr in source_expr.entries:
            key_value, current = infer_expr_for_statement(key_expr, current)
            if is_potential_lvalue_expression(value_expr):
                value, current, _, lvalue_target = infer_lvalue_expr_for_statement(
                    value_expr, current
                )
                stable_expr = lvalue_owner_expression_from_target(lvalue_target)
            else:
                expected = (
                    keyword_expected.get(key_value.const_value)
                    if keyword_expected is not None
                    and isinstance(key_value.const_value, str)
                    else None
                )
                value, current = (
                    infer_expr_for_statement_with_expected(
                        value_expr, current, expected
                    )
                    if expected is not None
                    else infer_expr_for_statement(value_expr, current)
                )
                stable_expr = value_expr
            entries.append((key_value, value))
            if isinstance(key_value.const_value, str):
                literal_exprs[key_value.const_value] = stable_expr or value_expr
        value = dict_literal_from_values(source_expr, entries, env=current)
        expanded = expand_kwstar_arg(value)
        return (
            list(expanded),
            [(name, literal_exprs.get(name, source_expr)) for name, _ in expanded],
            current,
        )

    def _kwstar_literal_value_exprs(
        self: _IteratorAndUnpackHost, source_expr: Expr
    ) -> dict[str, Expr]:
        if not isinstance(source_expr, DictLiteral):
            return {}
        result: dict[str, Expr] = {}
        for key_expr, value_expr in source_expr.entries:
            if isinstance(key_expr, Literal) and isinstance(key_expr.value, str):
                result[key_expr.value] = value_expr
        return result
