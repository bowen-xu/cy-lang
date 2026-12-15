"""TypeFlow placement-new and placement-array responsibilities."""

from __future__ import annotations

__all__ = ["PlacementValues"]

from collections.abc import Callable
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.lvalue_analysis import lvalue_expression_root_name
from typeflow.model import (
    Expr,
    FieldAccess,
    IndexAccess,
    Name,
    NewObject,
    PlacementArray,
    PlacementNew,
)


class _PlacementValuesHost(Protocol):
    """Minimal host collaboration contract required for placement new/array analysis."""

    _allocation_sites: dict[object, str]
    _next_allocation_site: int
    _resolve_import_alias_name: Callable[..., str]
    _check_type_visible: Callable[..., None]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _canonical_class_value_name: Callable[..., str]
    _class_type_arg_bindings: Callable[..., dict[str, str]]
    _closed_class_value_name: Callable[..., str]
    _lookup_methods: Callable[..., tuple[FunctionDef, ...]]
    _substitute_function_annotations: Callable[..., FunctionDef]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr, ...] | None]
    _prepare_method_call_candidates: Callable[
        ..., tuple[tuple[FunctionDef, AbstractValue, list[AbstractValue]], ...]
    ]
    _solve_method_summary: Callable[..., AbstractValue]
    _infer_call_args_and_exprs: Callable[..., tuple[list[AbstractValue], list[Expr]]]
    infer_expr: Callable[..., AbstractValue]
    _infer_kwarg_unpacks: Callable[..., tuple[tuple[str, AbstractValue], ...]]
    _kwarg_unpack_exprs: Callable[..., tuple[tuple[str, Expr], ...]]
    _infer_call_arg_for_statement: Callable[
        ..., tuple[list[AbstractValue], list[Expr], TypeEnv]
    ]
    _infer_call_kwarg_for_statement: Callable[
        ..., tuple[str, AbstractValue, Expr, TypeEnv]
    ]
    _infer_kwarg_unpack_for_statement: Callable[
        ...,
        tuple[
            tuple[tuple[str, AbstractValue], ...], tuple[tuple[str, Expr], ...], TypeEnv
        ],
    ]
    _apply_constructor_effects: Callable[..., TypeEnv]
    _lvalue_owner_target_for_expr: Callable[..., str | tuple[object, ...] | None]
    _is_ref_like_type: Callable[..., bool]
    _infer_lvalue_expr_for_statement: Callable[
        ..., tuple[AbstractValue, TypeEnv, str | None, str | tuple[object, ...] | None]
    ]
    _record_param_mutation: Callable[..., None]
    _is_current_effect_param: Callable[..., bool]
    _assign_known_ref_value: Callable[..., TypeEnv]
    _assign_lvalue_expr_value: Callable[..., TypeEnv]
    _assign_ref_lvalue_target: Callable[..., TypeEnv]
    _assign_value_to_target: Callable[..., TypeEnv]
    _check_assignable: Callable[..., None]
    _ref_value_for_lvalue: Callable[..., AbstractValue]
    _infer_array_literal: Callable[..., AbstractValue]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _class_type_base_matches: Callable[..., bool]
    _split_constraint_items: Callable[..., tuple[str, ...]]
    _split_mangled_class_type_args: Callable[..., tuple[str, ...] | None]
    _resolve_annotation: Callable[..., str | None]
    _substitute_annotation: Callable[..., str | None]
    _check_class_type_arg_bounds: Callable[..., None]
    _qualified_class_name: Callable[..., str]
    _placement_new_ref_value_from_target: Callable[..., AbstractValue]
    _placement_ref_value_from_target: Callable[..., AbstractValue]
    _placement_target_is_ref_value: Callable[..., bool]
    _infer_placement_target_for_statement: Callable[
        ..., tuple[AbstractValue, TypeEnv, str | None, str | tuple[object, ...] | None]
    ]
    _assign_placement_target_value: Callable[..., TypeEnv]
    _infer_placement_array_ref_value: Callable[..., AbstractValue]
    _infer_placement_array_ref_value_from_target: Callable[..., AbstractValue]
    _placement_new_ref_value: Callable[..., AbstractValue]
    _infer_new_object_with_values: Callable[..., AbstractValue]
    _placement_array_ref_value: Callable[..., AbstractValue]
    _placement_array_ref_value_from_target: Callable[..., AbstractValue]


from typeflow.types import (
    TypeKind,
    parse_type,
)


class PlacementValues:
    """Infer targets, references, and class values for placement new/array."""

    def _infer_new_object_with_values(
        self: _PlacementValuesHost,
        expr: NewObject,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        allocation_site_key: object | None = None,
    ) -> AbstractValue:
        resolve_import_alias_name = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        check_type_visible = (
            # Cross-responsibility host contract.
            self._check_type_visible  # pyright: ignore[reportPrivateUsage]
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
        closed_class_value_name = (
            # Cross-responsibility host contract.
            self._closed_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        substitute_function_annotations = (
            # Cross-responsibility host contract.
            self._substitute_function_annotations  # pyright: ignore[reportPrivateUsage]
        )
        complete_call_args = (
            # Cross-responsibility host contract.
            self._complete_call_args  # pyright: ignore[reportPrivateUsage]
        )
        complete_call_exprs = (
            # Cross-responsibility host contract.
            self._complete_call_exprs  # pyright: ignore[reportPrivateUsage]
        )
        prepare_method_call_candidates = (
            # Cross-responsibility host contract.
            self._prepare_method_call_candidates  # pyright: ignore[reportPrivateUsage]
        )
        solve_method_summary = (
            # Cross-responsibility host contract.
            self._solve_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        allocation_sites = (
            # Cross-responsibility host contract.
            self._allocation_sites  # pyright: ignore[reportPrivateUsage]
        )
        next_allocation_site = (
            # Cross-responsibility host contract.
            self._next_allocation_site  # pyright: ignore[reportPrivateUsage]
        )
        class_name = resolve_import_alias_name(expr.class_name)
        parsed_class = parse_type(class_name)
        check_type_visible(parsed_class)
        if (
            parsed_class.kind in {TypeKind.LIST, TypeKind.DICT, TypeKind.SET}
            and not args
            and not kwargs
        ):
            return AbstractValue.of_type(parsed_class)
        class_def = lookup_class_by_name(class_name)
        if class_def is None:
            raise TypeFlowError(f"unknown class '{expr.class_name}'")
        class_name = canonical_class_value_name(class_name, class_def)
        class_type_bindings = class_type_arg_bindings(class_name, class_def)
        class_name = closed_class_value_name(class_name, class_def, class_type_bindings)
        site_key = id(expr) if allocation_site_key is None else allocation_site_key
        object_id = allocation_sites.get(site_key)
        if object_id is None:
            object_id = f"obj{next_allocation_site}"
            object.__setattr__(self, "_next_allocation_site", next_allocation_site + 1)
            allocation_sites[site_key] = object_id
        value = AbstractValue.of_type(
            class_name, object_ids=(object_id,), origin=f"new {class_name}"
        )
        inits = lookup_methods(class_def, "__init__")
        if not inits:
            if args or kwargs:
                raise TypeFlowError(
                    f"constructor '{expr.class_name}' does not accept arguments"
                )
            return value
        saw_matching_arity = False
        for init in inits:
            candidate = (
                substitute_function_annotations(init, class_type_bindings)
                if class_type_bindings
                else init
            )
            ordered_tail = complete_call_args(candidate.params[1:], args, kwargs, env)
            ordered_tail_exprs = (
                complete_call_exprs(candidate.params[1:], positional_exprs, kwarg_exprs)
                if positional_exprs is not None
                else None
            )
            if ordered_tail is None or (
                positional_exprs is not None and ordered_tail_exprs is None
            ):
                continue
            saw_matching_arity = True
            prepared_candidates = prepare_method_call_candidates(
                candidate,
                value,
                ordered_tail,
                ordered_tail_exprs,
                env,
                class_def=class_def,
            )
            if not prepared_candidates:
                continue
            for specialized, narrowed_receiver, narrowed_tail in prepared_candidates:
                _ = solve_method_summary(
                    class_def,
                    specialized,
                    narrowed_receiver,
                    narrowed_tail,
                    env=env,
                )
            return value
        if not saw_matching_arity:
            raise TypeFlowError(
                f"constructor '{expr.class_name}' does not accept argument type(s)"
            )
        arg_types = ", ".join(
            [arg.type_set.to_storage_type() for arg in args]
            + [f"{name}={arg.type_set.to_storage_type()}" for name, arg in kwargs]
        )
        raise TypeFlowError(
            f"constructor '{expr.class_name}' does not accept argument type(s): {arg_types}"
        )

    def _infer_placement_new(
        self: _PlacementValuesHost, expr: PlacementNew, env: TypeEnv
    ) -> AbstractValue:
        current = env
        infer_call_args_and_exprs = (
            # Cross-responsibility host contract.
            self._infer_call_args_and_exprs  # pyright: ignore[reportPrivateUsage]
        )
        infer_kwarg_unpacks = (
            # Cross-responsibility host contract.
            self._infer_kwarg_unpacks  # pyright: ignore[reportPrivateUsage]
        )
        kwarg_unpack_exprs = (
            # Cross-responsibility host contract.
            self._kwarg_unpack_exprs  # pyright: ignore[reportPrivateUsage]
        )
        infer_new_object_with_values = (
            # Cross-responsibility host contract.
            self._infer_new_object_with_values  # pyright: ignore[reportPrivateUsage]
        )
        placement_new_ref_value = (
            # Cross-responsibility host contract.
            self._placement_new_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        args, arg_exprs = infer_call_args_and_exprs(expr.args, current)
        kwargs = tuple(
            (name, self.infer_expr(value, current)) for name, value in expr.kwargs
        )
        kwarg_exprs = tuple(expr.kwargs)
        kwargs = (*kwargs, *infer_kwarg_unpacks(expr.kwarg_unpacks, current))
        kwarg_exprs = (
            *kwarg_exprs,
            *kwarg_unpack_exprs(expr.kwarg_unpacks, current),
        )
        new_expr = NewObject(
            expr.class_name, expr.args, expr.kwargs, expr.kwarg_unpacks
        )
        _ = infer_new_object_with_values(
            new_expr,
            args,
            kwargs,
            current,
            tuple(arg_exprs),
            kwarg_exprs,
            allocation_site_key=("placement", id(expr)),
        )
        return placement_new_ref_value(expr, current)

    def _infer_placement_new_for_statement(
        self: _PlacementValuesHost, expr: PlacementNew, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        current = env
        infer_call_arg_for_statement = (
            # Cross-responsibility host contract.
            self._infer_call_arg_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_kwarg_for_statement = (
            # Cross-responsibility host contract.
            self._infer_call_kwarg_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_kwarg_unpack_for_statement = (
            # Cross-responsibility host contract.
            self._infer_kwarg_unpack_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_new_object_with_values = (
            # Cross-responsibility host contract.
            self._infer_new_object_with_values  # pyright: ignore[reportPrivateUsage]
        )
        apply_constructor_effects = (
            # Cross-responsibility host contract.
            self._apply_constructor_effects  # pyright: ignore[reportPrivateUsage]
        )
        infer_placement_target_for_statement = (
            # Cross-responsibility host contract.
            self._infer_placement_target_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        assign_placement_target_value = (
            # Cross-responsibility host contract.
            self._assign_placement_target_value  # pyright: ignore[reportPrivateUsage]
        )
        placement_new_ref_value_from_target = (
            # Cross-responsibility host contract.
            self._placement_new_ref_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        args: list[AbstractValue] = []
        arg_exprs: list[Expr] = []
        for arg_expr in expr.args:
            expanded, expanded_exprs, current = infer_call_arg_for_statement(
                arg_expr, current
            )
            args.extend(expanded)
            arg_exprs.extend(expanded_exprs)
        kwargs: list[tuple[str, AbstractValue]] = []
        kwarg_exprs: list[tuple[str, Expr]] = []
        for name, kwarg_expr in expr.kwargs:
            name, arg, stable_expr, current = infer_call_kwarg_for_statement(
                name, kwarg_expr, current
            )
            kwargs.append((name, arg))
            kwarg_exprs.append((name, stable_expr))
        for kwarg_unpack in expr.kwarg_unpacks:
            expanded, expanded_exprs, current = infer_kwarg_unpack_for_statement(
                kwarg_unpack, current
            )
            kwargs.extend(expanded)
            kwarg_exprs.extend(expanded_exprs)
        new_expr = NewObject(
            expr.class_name, expr.args, expr.kwargs, expr.kwarg_unpacks
        )
        value = infer_new_object_with_values(
            new_expr,
            args,
            tuple(kwargs),
            current,
            tuple(arg_exprs),
            tuple(kwarg_exprs),
            allocation_site_key=("placement", id(expr)),
        )
        current = apply_constructor_effects(
            new_expr,
            value,
            tuple(arg_exprs),
            tuple(kwarg_exprs),
            args,
            tuple(kwargs),
            current,
        )
        placement_value, current, root_name, lvalue_target = (
            infer_placement_target_for_statement(expr.placement, current)
        )
        current = assign_placement_target_value(
            expr.placement, placement_value, root_name, lvalue_target, value, current
        )
        return placement_new_ref_value_from_target(
            expr, placement_value, root_name, lvalue_target, current
        ), current

    def _assign_placement_new_target(
        self: _PlacementValuesHost,
        expr: PlacementNew,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        lvalue_owner_target_for_expr = (
            # Cross-responsibility host contract.
            self._lvalue_owner_target_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        assign_placement_target_value = (
            # Cross-responsibility host contract.
            self._assign_placement_target_value  # pyright: ignore[reportPrivateUsage]
        )
        placement_value = self.infer_expr(expr.placement, env)
        root_name = lvalue_expression_root_name(expr.placement)
        lvalue_target = lvalue_owner_target_for_expr(expr.placement, env)
        return assign_placement_target_value(
            expr.placement, placement_value, root_name, lvalue_target, value, env
        )

    def _placement_new_ref_value(
        self: _PlacementValuesHost, expr: PlacementNew, env: TypeEnv
    ) -> AbstractValue:
        lvalue_owner_target_for_expr = (
            # Cross-responsibility host contract.
            self._lvalue_owner_target_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        placement_new_ref_value_from_target = (
            # Cross-responsibility host contract.
            self._placement_new_ref_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        placement_value = self.infer_expr(expr.placement, env)
        root_name = lvalue_expression_root_name(expr.placement)
        lvalue_target = lvalue_owner_target_for_expr(expr.placement, env)
        return placement_new_ref_value_from_target(
            expr, placement_value, root_name, lvalue_target, env
        )

    def _placement_new_ref_value_from_target(
        self: _PlacementValuesHost,
        expr: PlacementNew,
        placement_value: AbstractValue,
        root_name: str | None,
        lvalue_target: str | tuple[object, ...] | None,
        env: TypeEnv,
    ) -> AbstractValue:
        resolve_import_alias_name = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        placement_ref_value_from_target = (
            # Cross-responsibility host contract.
            self._placement_ref_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        class_name = resolve_import_alias_name(expr.class_name)
        return placement_ref_value_from_target(
            expr.placement,
            placement_value,
            root_name,
            lvalue_target,
            class_name,
            env,
            origin=f"placement new {class_name}",
            error_message="placement new target must be ref[T] or writable T lvalue",
        )

    def _placement_target_is_ref_value(
        self: _PlacementValuesHost, value: AbstractValue
    ) -> bool:
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        if not any(is_ref_like_type(member) for member in value.type_set.members):
            return False
        if all(
            member.kind == TypeKind.REF and bool(member.args)
            for member in value.type_set.members
        ):
            return True
        raise TypeFlowError("placement new target must be ref[T] or writable T lvalue")

    def _infer_placement_target_for_statement(
        self: _PlacementValuesHost,
        target: Expr,
        env: TypeEnv,
    ) -> tuple[AbstractValue, TypeEnv, str | None, str | tuple[object, ...] | None]:
        infer_lvalue_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_lvalue_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        return infer_lvalue_expr_for_statement(target, env)

    def _assign_placement_target_value(
        self: _PlacementValuesHost,
        target: Expr,
        placement_value: AbstractValue,
        _root_name: str | None,
        lvalue_target: str | tuple[object, ...] | None,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        placement_target_is_ref_value = (
            # Cross-responsibility host contract.
            self._placement_target_is_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        record_param_mutation = (
            # Cross-responsibility host contract.
            self._record_param_mutation  # pyright: ignore[reportPrivateUsage]
        )
        is_current_effect_param = (
            # Cross-responsibility host contract.
            self._is_current_effect_param  # pyright: ignore[reportPrivateUsage]
        )
        assign_known_ref_value = (
            # Cross-responsibility host contract.
            self._assign_known_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        assign_lvalue_expr_value = (
            # Cross-responsibility host contract.
            self._assign_lvalue_expr_value  # pyright: ignore[reportPrivateUsage]
        )
        assign_ref_lvalue_target = (
            # Cross-responsibility host contract.
            self._assign_ref_lvalue_target  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_to_target = (
            # Cross-responsibility host contract.
            self._assign_value_to_target  # pyright: ignore[reportPrivateUsage]
        )
        if placement_target_is_ref_value(placement_value):
            if not placement_value.ref_targets and not placement_value.lvalue_targets:
                for target_name in sorted(placement_value.param_ref_targets):
                    record_param_mutation(target_name)
                if isinstance(target, Name) and is_current_effect_param(target.name):
                    record_param_mutation(target.name)
                return env
            return assign_known_ref_value(placement_value, target, value, env)
        if isinstance(lvalue_target, str):
            return assign_lvalue_expr_value(Name(lvalue_target), value, env)
        if isinstance(lvalue_target, tuple):
            return assign_ref_lvalue_target(lvalue_target, value, env)
        return assign_value_to_target(target, value, env)

    def _placement_ref_value_from_target(
        self: _PlacementValuesHost,
        target: Expr,
        placement_value: AbstractValue,
        root_name: str | None,
        lvalue_target: str | tuple[object, ...] | None,
        target_type: str,
        env: TypeEnv,
        *,
        origin: str,
        error_message: str,
    ) -> AbstractValue:
        placement_target_is_ref_value = (
            # Cross-responsibility host contract.
            self._placement_target_is_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        ref_value_for_lvalue = (
            # Cross-responsibility host contract.
            self._ref_value_for_lvalue  # pyright: ignore[reportPrivateUsage]
        )
        if placement_target_is_ref_value(placement_value):
            check_assignable(f"ref[{target_type}]", placement_value)
            return placement_value.with_type_set(
                TypeSet.of(f"ref[{target_type}]"), origin=origin
            )
        if not isinstance(target, (Name, FieldAccess, IndexAccess)):
            raise TypeFlowError(error_message)
        if isinstance(lvalue_target, str):
            binding = env.lookup(lvalue_target)
            if binding is None or not binding.initialized:
                raise TypeFlowError(
                    f"name '{lvalue_target}' is not definitely initialized"
                )
            if binding.deleted:
                raise TypeFlowError(
                    f"ref variable {lvalue_target} has already been deleted"
                )
            check_assignable(target_type, placement_value)
            return AbstractValue.of_type(
                f"ref[{target_type}]",
                ref_targets=(lvalue_target,),
                borrow_targets=(lvalue_target,),
                local_ref_targets=(lvalue_target,) if binding.scope == "local" else (),
                origin=origin,
            )
        if isinstance(lvalue_target, tuple) and root_name is not None:
            binding = env.lookup(root_name)
            if binding is None or not binding.initialized:
                raise TypeFlowError(f"name '{root_name}' is not definitely initialized")
            if binding.deleted:
                raise TypeFlowError(
                    f"ref variable {root_name} has already been deleted"
                )
            return ref_value_for_lvalue(
                kind="ref",
                target_type=target_type,
                actual_value=placement_value,
                owner_name=root_name,
                owner_scope=binding.scope,
                lvalue_target=lvalue_target,
                origin=origin,
            )
        raise TypeFlowError(error_message)

    def _infer_placement_array(
        self: _PlacementValuesHost, expr: PlacementArray, env: TypeEnv
    ) -> AbstractValue:
        infer_array_literal = (
            # Cross-responsibility host contract.
            self._infer_array_literal  # pyright: ignore[reportPrivateUsage]
        )
        placement_array_ref_value = (
            # Cross-responsibility host contract.
            self._placement_array_ref_value  # pyright: ignore[reportPrivateUsage]
        )
        array_value = infer_array_literal(expr.array, env)
        return placement_array_ref_value(expr, array_value, env)

    def _infer_placement_array_for_statement(
        self: _PlacementValuesHost, expr: PlacementArray, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_placement_target_for_statement = (
            # Cross-responsibility host contract.
            self._infer_placement_target_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        assign_placement_target_value = (
            # Cross-responsibility host contract.
            self._assign_placement_target_value  # pyright: ignore[reportPrivateUsage]
        )
        placement_array_ref_value_from_target = (
            # Cross-responsibility host contract.
            self._placement_array_ref_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        array_value, current = infer_expr_for_statement(expr.array, env)
        placement_value, current, root_name, lvalue_target = (
            infer_placement_target_for_statement(expr.placement, current)
        )
        current = assign_placement_target_value(
            expr.placement,
            placement_value,
            root_name,
            lvalue_target,
            array_value,
            current,
        )
        return placement_array_ref_value_from_target(
            expr, array_value, placement_value, root_name, lvalue_target, current
        ), current

    def _assign_placement_array_target(
        self: _PlacementValuesHost,
        expr: PlacementArray,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        lvalue_owner_target_for_expr = (
            # Cross-responsibility host contract.
            self._lvalue_owner_target_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        assign_placement_target_value = (
            # Cross-responsibility host contract.
            self._assign_placement_target_value  # pyright: ignore[reportPrivateUsage]
        )
        placement_value = self.infer_expr(expr.placement, env)
        root_name = lvalue_expression_root_name(expr.placement)
        lvalue_target = lvalue_owner_target_for_expr(expr.placement, env)
        return assign_placement_target_value(
            expr.placement, placement_value, root_name, lvalue_target, value, env
        )

    def _placement_array_ref_value(
        self: _PlacementValuesHost,
        expr: PlacementArray,
        value: AbstractValue,
        env: TypeEnv,
    ) -> AbstractValue:
        lvalue_owner_target_for_expr = (
            # Cross-responsibility host contract.
            self._lvalue_owner_target_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        placement_array_ref_value_from_target = (
            # Cross-responsibility host contract.
            self._placement_array_ref_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        placement_value = self.infer_expr(expr.placement, env)
        root_name = lvalue_expression_root_name(expr.placement)
        lvalue_target = lvalue_owner_target_for_expr(expr.placement, env)
        return placement_array_ref_value_from_target(
            expr, value, placement_value, root_name, lvalue_target, env
        )

    def _placement_array_ref_value_from_target(
        self: _PlacementValuesHost,
        expr: PlacementArray,
        value: AbstractValue,
        placement_value: AbstractValue,
        root_name: str | None,
        lvalue_target: str | tuple[object, ...] | None,
        env: TypeEnv,
    ) -> AbstractValue:
        array_type = value.storage_type or value.type_set.to_storage_type()
        placement_ref_value_from_target = (
            # Cross-responsibility host contract.
            self._placement_ref_value_from_target  # pyright: ignore[reportPrivateUsage]
        )
        return placement_ref_value_from_target(
            expr.placement,
            placement_value,
            root_name,
            lvalue_target,
            array_type,
            env,
            origin=f"placement new {array_type}",
            error_message=(
                "placement array target must be ref[array[T, N]] or writable array lvalue"
            ),
        )

    def _class_type_arg_bindings(
        self: _PlacementValuesHost, class_name: str, class_def: ClassDef
    ) -> dict[str, str]:
        class_type_base_matches = (
            # Cross-responsibility host contract.
            self._class_type_base_matches  # pyright: ignore[reportPrivateUsage]
        )
        split_constraint_items = (
            # Cross-responsibility host contract.
            self._split_constraint_items  # pyright: ignore[reportPrivateUsage]
        )
        split_mangled_class_type_args = (
            # Cross-responsibility host contract.
            self._split_mangled_class_type_args  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        check_class_type_arg_bounds = (
            # Cross-responsibility host contract.
            self._check_class_type_arg_bounds  # pyright: ignore[reportPrivateUsage]
        )
        if not class_def.type_params:
            return {}
        args: tuple[str, ...] = ()
        if "[" in class_name and class_name.endswith("]"):
            base, raw_args = class_name.split("[", 1)
            if class_type_base_matches(base, class_def):
                args = split_constraint_items(raw_args[:-1])
        elif "__" in class_name:
            base, raw_args = class_name.split("__", 1)
            if class_type_base_matches(base, class_def):
                args = tuple(part for part in raw_args.split("__") if part)
                if len(args) != len(class_def.type_params):
                    split_args = split_mangled_class_type_args(
                        raw_args, len(class_def.type_params)
                    )
                    if split_args:
                        args = split_args
        if len(args) > len(class_def.type_params):
            return {}
        explicit_count = len(args)
        bindings = {
            name: resolve_annotation(arg) or arg
            for name, arg in zip(class_def.type_params, args, strict=False)
        }
        defaults = class_def.type_param_defaults or {}
        for name in class_def.type_params[len(args) :]:
            default = defaults.get(name)
            if default is None:
                return {}
            bindings[name] = substitute_annotation(default, bindings) or default
        if len(bindings) != len(class_def.type_params):
            return {}
        check_class_type_arg_bounds(class_def, bindings, explicit_count)
        return bindings

    def _closed_type_literal_name(self: _PlacementValuesHost, type_name: str) -> str:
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
        closed_class_value_name = (
            # Cross-responsibility host contract.
            self._closed_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        typ = parse_type(type_name)
        if typ.kind != TypeKind.CLASS or not typ.name:
            return type_name
        class_def = lookup_class_by_name(typ.name)
        if class_def is None or not class_def.type_params:
            return type_name
        class_name = canonical_class_value_name(typ.name, class_def)
        bindings = class_type_arg_bindings(class_name, class_def)
        return closed_class_value_name(class_name, class_def, bindings)

    def _closed_class_value_name(
        self: _PlacementValuesHost,
        class_name: str,
        class_def: ClassDef,
        bindings: dict[str, str],
    ) -> str:
        if not class_def.type_params or len(bindings) != len(class_def.type_params):
            return class_name
        qualified_class_name = (
            # Cross-responsibility host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        qualified = qualified_class_name(class_def)
        args = ", ".join(bindings[name] for name in class_def.type_params)
        return f"{qualified}[{args}]"
