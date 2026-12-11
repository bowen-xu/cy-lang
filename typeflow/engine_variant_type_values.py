"""TypeFlow variant, unsafe-cast, and type-reflection responsibilities."""

from __future__ import annotations

__all__ = ["VariantTypeValues"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.model import (
    Expr,
    NewObject,
    TypeIs,
    TypeOf,
    UnsafeCast,
    VariantCons,
)


class _VariantTypeValuesHost(Protocol):
    """Minimal host collaboration contract required for variant/unsafe-cast/type reflection analysis."""

    max_variant_members: int
    _summaries: dict[FunctionKey, FunctionSummary]
    _substitute_annotation: Callable[..., str | None]
    _annotation_members: Callable[..., tuple[TypeKey, ...]]
    _type_set_assignable_to: Callable[..., bool]
    _resolve_annotation: Callable[..., str | None]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _substitute_ir_type_annotations: Callable[..., object]
    _substitute_declared_field_write_annotations: Callable[
        ..., dict[tuple[int, str], str]
    ]
    _substitute_declared_index_write_annotations: Callable[
        ..., dict[tuple[int, object], str]
    ]
    _substitute_declared_write_annotations: Callable[..., dict[object, str]]
    _substitute_declared_return_field_specs: Callable[..., dict[str, object]]
    _substitute_declared_global_write_annotations: Callable[..., dict[str, str]]
    _substitute_function_write_annotations: Callable[..., FunctionDef]
    _is_ref_like_type: Callable[..., bool]
    _class_type_arg_bindings: Callable[..., dict[str, str]]
    _resolve_import_alias_name: Callable[..., str]
    _lookup_methods: Callable[..., tuple[FunctionDef, ...]]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr, ...] | None]
    _prepare_method_call_candidates: Callable[
        ..., tuple[tuple[FunctionDef, AbstractValue, list[AbstractValue]], ...]
    ]
    _method_key: Callable[..., FunctionKey]
    _function_may_raise_stop_iteration: Callable[..., bool]
    _solve_method_summary: Callable[..., AbstractValue]
    _apply_summary_effects: Callable[..., TypeEnv]
    _narrow_type_set_to_annotation: Callable[..., TypeSet]
    _check_assignable: Callable[..., None]
    _type_assignable_to: Callable[..., bool]
    _validate_vref_annotation: Callable[..., None]
    infer_expr: Callable[..., AbstractValue]
    _type_of_value: Callable[..., AbstractValue]
    _type_is_subject_type_set: Callable[..., TypeSet]
    _apply_constructor_effects: Callable[..., TypeEnv]
    _infer_variant_cons: Callable[..., AbstractValue]
    _variant_selected_ref_storage_upcast_assignable: Callable[..., bool]
    _infer_unsafe_cast: Callable[..., AbstractValue]
    _unsafe_cast_source_can_be_reference: Callable[..., bool]
    _infer_type_of: Callable[..., AbstractValue]
    _infer_type_is_expr: Callable[..., AbstractValue]
    _partition_mangled_type_args: Callable[..., list[tuple[str, ...]]]
    _mangled_type_arg_is_plausible: Callable[..., bool]
    _substitute_function_annotations: Callable[..., FunctionDef]


from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
    variant_members_in_source_order,
)


class VariantTypeValues:
    """Handle variant construction, unsafe cast, and type-of/type-is values."""

    def _check_class_type_arg_bounds(
        self: _VariantTypeValuesHost,
        class_def: ClassDef,
        storage_bindings: dict[str, str],
        explicit_count: int,
    ) -> None:
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        bounds = class_def.type_param_bounds or {}
        for index, generic_name in enumerate(class_def.type_params):
            bound = bounds.get(generic_name)
            binding = storage_bindings.get(generic_name)
            if bound is None or binding is None:
                continue
            resolved_bound = substitute_annotation(bound, storage_bindings) or bound
            binding_set = TypeSet.from_iterable(annotation_members(binding))
            if type_set_assignable_to(binding_set, resolved_bound):
                continue
            source = (
                "class type argument"
                if index < explicit_count
                else "class generic default"
            )
            raise TypeFlowError(
                f"{source} {generic_name}={binding} does not satisfy bound {resolved_bound}"
            )

    def _split_mangled_class_type_args(
        self: _VariantTypeValuesHost, raw_args: str, expected_count: int
    ) -> tuple[str, ...]:
        if expected_count <= 1:
            return (raw_args,) if raw_args else ()
        parts = raw_args.split("_")
        if len(parts) < expected_count:
            return ()
        partition_mangled_type_args = (
            # Cross-responsibility host contract.
            self._partition_mangled_type_args  # pyright: ignore[reportPrivateUsage]
        )
        candidates = partition_mangled_type_args(parts, expected_count)
        return candidates[0] if candidates else ()

    def _partition_mangled_type_args(
        self: _VariantTypeValuesHost, parts: list[str], count: int
    ) -> list[tuple[str, ...]]:
        mangled_type_arg_is_plausible = (
            # Cross-responsibility host contract.
            self._mangled_type_arg_is_plausible  # pyright: ignore[reportPrivateUsage]
        )
        partition_mangled_type_args = (
            # Cross-responsibility host contract.
            self._partition_mangled_type_args  # pyright: ignore[reportPrivateUsage]
        )
        if count == 1:
            candidate = "_".join(parts)
            return [(candidate,)] if mangled_type_arg_is_plausible(candidate) else []
        result: list[tuple[str, ...]] = []
        for end in range(1, len(parts) - count + 2):
            head = "_".join(parts[:end])
            if not mangled_type_arg_is_plausible(head):
                continue
            for tail in partition_mangled_type_args(parts[end:], count - 1):
                result.append((head, *tail))
        return result

    def _mangled_type_arg_is_plausible(
        self: _VariantTypeValuesHost, value: str
    ) -> bool:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        try:
            _ = parse_type(resolve_annotation(value) or value)
            return True
        except ValueError:
            return lookup_class_by_name(value) is not None

    def _substitute_function_annotations(
        self: _VariantTypeValuesHost,
        function: FunctionDef,
        bindings: dict[str, str],
    ) -> FunctionDef:
        if not bindings:
            return function
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        substitute_ir_type_annotations = (
            # Cross-responsibility host contract.
            self._substitute_ir_type_annotations  # pyright: ignore[reportPrivateUsage]
        )
        substituted = replace(
            function,
            params=tuple(
                replace(
                    param,
                    annotation=substitute_annotation(param.annotation, bindings),
                )
                for param in function.params
            ),
            body=tuple(
                substitute_ir_type_annotations(stmt, bindings) for stmt in function.body
            ),
            return_annotation=substitute_annotation(
                function.return_annotation, bindings
            ),
            generic_bindings={**function.generic_bindings, **bindings},
        )
        substitute_function_write_annotations = (
            # Cross-responsibility host contract.
            self._substitute_function_write_annotations  # pyright: ignore[reportPrivateUsage]
        )
        return substitute_function_write_annotations(substituted, bindings)

    def _substitute_function_write_annotations(
        self: _VariantTypeValuesHost,
        function: FunctionDef,
        bindings: dict[str, str],
    ) -> FunctionDef:
        substitute_declared_field_write_annotations = (
            # Cross-responsibility host contract.
            self._substitute_declared_field_write_annotations  # pyright: ignore[reportPrivateUsage]
        )
        substitute_declared_index_write_annotations = (
            # Cross-responsibility host contract.
            self._substitute_declared_index_write_annotations  # pyright: ignore[reportPrivateUsage]
        )
        substitute_declared_write_annotations = (
            # Cross-responsibility host contract.
            self._substitute_declared_write_annotations  # pyright: ignore[reportPrivateUsage]
        )
        substitute_declared_return_field_specs = (
            # Cross-responsibility host contract.
            self._substitute_declared_return_field_specs  # pyright: ignore[reportPrivateUsage]
        )
        substitute_declared_global_write_annotations = (
            # Cross-responsibility host contract.
            self._substitute_declared_global_write_annotations  # pyright: ignore[reportPrivateUsage]
        )
        return replace(
            function,
            declared_param_field_writes=substitute_declared_field_write_annotations(
                function.declared_param_field_writes,
                bindings,
            ),
            declared_maybe_param_field_writes=substitute_declared_field_write_annotations(
                function.declared_maybe_param_field_writes,
                bindings,
            ),
            declared_param_index_writes=substitute_declared_index_write_annotations(
                function.declared_param_index_writes,
                bindings,
            ),
            declared_maybe_param_index_writes=substitute_declared_index_write_annotations(
                function.declared_maybe_param_index_writes,
                bindings,
            ),
            declared_param_field_index_writes=substitute_declared_write_annotations(
                function.declared_param_field_index_writes,
                bindings,
            ),
            declared_maybe_param_field_index_writes=substitute_declared_write_annotations(
                function.declared_maybe_param_field_index_writes,
                bindings,
            ),
            declared_param_index_field_writes=substitute_declared_write_annotations(
                function.declared_param_index_field_writes,
                bindings,
            ),
            declared_maybe_param_index_field_writes=substitute_declared_write_annotations(
                function.declared_maybe_param_index_field_writes,
                bindings,
            ),
            declared_param_field_index_field_writes=substitute_declared_write_annotations(
                function.declared_param_field_index_field_writes,
                bindings,
            ),
            declared_maybe_param_field_index_field_writes=(
                substitute_declared_write_annotations(
                    function.declared_maybe_param_field_index_field_writes,
                    bindings,
                )
            ),
            declared_param_contained_field_writes=substitute_declared_field_write_annotations(
                function.declared_param_contained_field_writes,
                bindings,
            ),
            declared_maybe_param_contained_field_writes=(
                substitute_declared_field_write_annotations(
                    function.declared_maybe_param_contained_field_writes,
                    bindings,
                )
            ),
            declared_return_field_writes=substitute_declared_return_field_specs(
                function.declared_return_field_writes,
                bindings,
            ),
            declared_maybe_return_field_writes=substitute_declared_return_field_specs(
                function.declared_maybe_return_field_writes,
                bindings,
            ),
            declared_global_writes=substitute_declared_global_write_annotations(
                function.declared_global_writes,
                bindings,
            ),
            declared_maybe_global_writes=substitute_declared_global_write_annotations(
                function.declared_maybe_global_writes,
                bindings,
            ),
        )

    def _substitute_method_for_receiver_type(
        self: _VariantTypeValuesHost,
        method: FunctionDef,
        receiver_type: TypeKey,
        class_def: ClassDef,
    ) -> FunctionDef:
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        class_type_arg_bindings = (
            # Cross-responsibility host contract.
            self._class_type_arg_bindings  # pyright: ignore[reportPrivateUsage]
        )
        substitute_function_annotations = (
            # Cross-responsibility host contract.
            self._substitute_function_annotations  # pyright: ignore[reportPrivateUsage]
        )
        candidate = receiver_type
        if is_ref_like_type(candidate) and candidate.args:
            candidate = candidate.args[0]
        bindings = class_type_arg_bindings(str(candidate), class_def)
        if not bindings:
            return method
        return substitute_function_annotations(method, bindings)

    def _apply_constructor_effects(
        self: _VariantTypeValuesHost,
        expr: NewObject,
        receiver: AbstractValue,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        resolve_import_alias_name = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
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
        method_key = (
            # Cross-responsibility host contract.
            self._method_key  # pyright: ignore[reportPrivateUsage]
        )
        function_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        solve_method_summary = (
            # Cross-responsibility host contract.
            self._solve_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        apply_summary_effects = (
            # Cross-responsibility host contract.
            self._apply_summary_effects  # pyright: ignore[reportPrivateUsage]
        )
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        class_def = lookup_class_by_name(resolve_import_alias_name(expr.class_name))
        if class_def is None:
            return env
        methods = lookup_methods(class_def, "__init__")
        if not methods:
            return env
        current = TypeEnv.unreachable()
        matched = False
        for init in methods:
            ordered_tail = complete_call_args(init.params[1:], args, kwargs, env)
            ordered_tail_exprs = complete_call_exprs(
                init.params[1:], positional_exprs, kwarg_exprs
            )
            if ordered_tail is None or ordered_tail_exprs is None:
                continue
            prepared_candidates = prepare_method_call_candidates(
                init,
                receiver,
                ordered_tail,
                ordered_tail_exprs,
                env,
                class_def=class_def,
            )
            if not prepared_candidates:
                continue
            for specialized, narrowed_receiver, narrowed_tail in prepared_candidates:
                call_args = [narrowed_receiver, *narrowed_tail]
                key = method_key(class_def, specialized, call_args)
                summary = summaries.get(key)
                if stop_iteration_only and not function_may_raise_stop_iteration(
                    specialized
                ):
                    continue
                if summary is None:
                    _ = solve_method_summary(
                        class_def,
                        specialized,
                        narrowed_receiver,
                        narrowed_tail,
                        env=env,
                    )
                    summary = summaries.get(key)
                if summary is not None:
                    branch = apply_summary_effects(
                        summary, (expr, *ordered_tail_exprs), call_args, env
                    )
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else env

    def _infer_variant_cons(
        self: _VariantTypeValuesHost, expr: VariantCons, value: AbstractValue
    ) -> AbstractValue:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        narrow_type_set_to_annotation = (
            # Cross-responsibility host contract.
            self._narrow_type_set_to_annotation  # pyright: ignore[reportPrivateUsage]
        )
        variant_selected_ref_storage_upcast_assignable = (
            # Cross-responsibility host contract.
            self._variant_selected_ref_storage_upcast_assignable  # pyright: ignore[reportPrivateUsage]
        )
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        variant_type = resolve_annotation(expr.variant_type)
        if variant_type is None:
            raise TypeFlowError("variant constructor requires an explicit variant type")
        storage = parse_type(variant_type)
        if storage.kind != TypeKind.VARIANT:
            raise TypeFlowError(
                f"variant constructor target must be variant storage, got {variant_type}"
            )
        selected_type = None
        if expr.selected_index is not None:
            source_order_members = (
                variant_members_in_source_order(expr.variant_type) or storage.args
            )
            if expr.selected_index < 0 or expr.selected_index >= len(
                source_order_members
            ):
                raise TypeFlowError(
                    f"variant constructor selected index {expr.selected_index} is "
                    +
                    f"out of range for {variant_type}"
                )
            selected_type = (
                resolve_annotation(str(source_order_members[expr.selected_index]))
                or source_order_members[expr.selected_index]
            )
            selected_type = parse_type(selected_type)
            if type_set_assignable_to(
                value.type_set,
                str(selected_type),
                allow_storage_container_variance=True,
            ):
                active_set = narrow_type_set_to_annotation(
                    value.type_set, str(selected_type)
                )
            elif variant_selected_ref_storage_upcast_assignable(value, selected_type):
                active_set = TypeSet.of(selected_type)
            else:
                check_assignable(str(selected_type), value)
                active_set = narrow_type_set_to_annotation(
                    value.type_set, str(selected_type)
                )
        else:
            check_assignable(variant_type, value)
            active_set = narrow_type_set_to_annotation(value.type_set, variant_type)
        if active_set.is_bottom:
            target = str(selected_type) if selected_type is not None else variant_type
            source_type = value.type_set.to_storage_type()
            raise TypeFlowError(
                f"cannot construct {variant_type} from {source_type} for {target}"
            )
        constructed = AbstractValue.from_type_set(
            active_set,
            storage_type=variant_type,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            ref_targets=value.ref_targets,
            borrow_targets=value.borrow_targets,
            lvalue_targets=value.lvalue_targets,
            local_ref_targets=value.local_ref_targets,
            callable_ids=value.callable_ids,
            origin=f"variant constructor {variant_type}",
        )
        return replace(constructed, const_value=value.const_value)

    def _variant_selected_ref_storage_upcast_assignable(
        self: _VariantTypeValuesHost, value: AbstractValue, selected_type: TypeKey
    ) -> bool:
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        if (
            selected_type.kind not in {TypeKind.REF, TypeKind.CREF}
            or not selected_type.args
        ):
            return False
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        for member in value.type_set.members:
            if member.kind != selected_type.kind or not member.args:
                return False
            if not type_assignable_to(member.args[0], selected_type.args[0]):
                return False
        return True

    def _infer_unsafe_cast(
        self: _VariantTypeValuesHost, expr: UnsafeCast, value: AbstractValue
    ) -> AbstractValue:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        unsafe_cast_source_can_be_reference = (
            # Cross-responsibility host contract.
            self._unsafe_cast_source_can_be_reference  # pyright: ignore[reportPrivateUsage]
        )
        validate_vref_annotation = (
            # Cross-responsibility host contract.
            self._validate_vref_annotation  # pyright: ignore[reportPrivateUsage]
        )
        target = resolve_annotation(expr.target_type)
        if target is None:
            raise TypeFlowError("unsafe_cast target type must be explicit")
        target_type = parse_type(target)
        if target_type.kind == TypeKind.UREF and target_type.args:
            target = "uref"
            target_type = parse_type(target)
        if target_type.kind == TypeKind.UREF and value.type_set.is_top:
            return AbstractValue.of_type(target, origin=f"unsafe_cast {target}")
        if target_type.kind == TypeKind.UREF:
            if not unsafe_cast_source_can_be_reference(value):
                raise TypeFlowError(
                    f"cannot unsafe_cast {value.type_set.to_storage_type()} to uref"
                )
            return AbstractValue.of_type(
                target,
                object_ids=value.object_ids,
                contained_object_ids=value.contained_object_ids,
                ref_targets=value.ref_targets,
                borrow_targets=value.borrow_targets,
                lvalue_targets=value.lvalue_targets,
                local_ref_targets=value.local_ref_targets,
                param_ref_targets=value.param_ref_targets,
                origin=f"unsafe_cast {target}",
            )
        if (
            target_type.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF}
            and target_type.args
        ):
            if not unsafe_cast_source_can_be_reference(value):
                raise TypeFlowError(
                    f"cannot unsafe_cast {value.type_set.to_storage_type()} to {target}"
                )
            if target_type.kind == TypeKind.VREF:
                validate_vref_annotation(target)
            return AbstractValue.of_type(
                target,
                object_ids=value.object_ids,
                contained_object_ids=value.contained_object_ids,
                ref_targets=value.ref_targets,
                borrow_targets=value.borrow_targets,
                lvalue_targets=value.lvalue_targets,
                local_ref_targets=value.local_ref_targets,
                param_ref_targets=value.param_ref_targets,
                origin=f"unsafe_cast {target}",
            )
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(target)),
            storage_type=target,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            callable_ids=value.callable_ids,
            origin=f"unsafe_cast {target}",
        )

    def _unsafe_cast_source_can_be_reference(
        self: _VariantTypeValuesHost, value: AbstractValue
    ) -> bool:
        if value.type_set.is_top:
            return True
        if value.type_set.is_bottom:
            return True
        return all(
            member.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF}
            for member in value.type_set.members
        )

    def _infer_type_of(
        self: _VariantTypeValuesHost, expr: TypeOf, env: TypeEnv
    ) -> AbstractValue:
        type_of_value = (
            # Cross-responsibility host contract.
            self._type_of_value  # pyright: ignore[reportPrivateUsage]
        )
        value = self.infer_expr(expr.expr, env)
        return type_of_value(value, env)

    def _infer_type_is_expr(
        self: _VariantTypeValuesHost,
        expr: TypeIs,
        value: AbstractValue,
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        type_is_subject_type_set = (
            # Cross-responsibility host contract.
            self._type_is_subject_type_set  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin=f"type is {expr.type_name}")
        target = TypeSet.from_iterable(annotation_members(expr.type_name))
        if target.is_bottom:
            return AbstractValue.bottom()
        current = type_is_subject_type_set(value, env)
        if current.meet(target) == current:
            return AbstractValue.of_type(
                "bool", const_value=True, origin=f"type is {expr.type_name}"
            )
        if current.meet(target).is_bottom:
            return AbstractValue.of_type(
                "bool", const_value=False, origin=f"type is {expr.type_name}"
            )
        return AbstractValue.of_type("bool", origin=f"type is {expr.type_name}")
