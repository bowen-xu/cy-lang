"""TypeFlow slice and protocol value responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

__all__ = ["SliceValues"]

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_helpers import (
    slice_const,
)
from typeflow.functions import (
    FunctionDef,
    FunctionKey,
    FunctionSummary,
)
from typeflow.model import (
    Expr,
    IndexAccess,
    Literal,
    SliceExpr,
)
from typeflow.policy import TypeFlowPolicy
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _SliceValuesHost(Protocol):
    """Minimal host contract required for slice value and sequence protocol analysis."""

    policy: TypeFlowPolicy
    max_variant_members: int
    _summaries: dict[FunctionKey, FunctionSummary]

    _apply_unknown_external_call_effects: Callable[..., TypeEnv]
    _is_ref_like_type: Callable[[TypeKey], bool]
    _read_ref_like_value: Callable[..., AbstractValue]
    _dispatch_classes_for_type: Callable[[TypeKey], tuple[ClassDef, ...]]
    _lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]]
    _prepare_method_call: Callable[
        ...,
        tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None,
    ]
    _function_may_raise_stop_iteration: Callable[[FunctionDef], bool]
    _arg_storage_signature: Callable[[list[AbstractValue]], tuple[str, ...]]
    _solve_prepared_method_summary: Callable[..., AbstractValue]
    _apply_summary_effects: Callable[..., TypeEnv]
    _container_site_id: Callable[[Expr | None, str], str]
    _static_list_entries: Callable[[AbstractValue], tuple[AbstractValue, ...] | None]
    _static_list_prefix_entries: Callable[
        [AbstractValue], tuple[AbstractValue, ...] | None
    ]
    _values_local_ref_targets: Callable[[tuple[AbstractValue, ...]], frozenset[str]]
    _values_contained_object_ids: Callable[[tuple[AbstractValue, ...]], frozenset[str]]
    _list_prefix_const_preserving_tail: Callable[..., object]
    _static_tuple_entries: Callable[[AbstractValue], tuple[AbstractValue, ...] | None]
    _tuple_const_from_values: Callable[[tuple[AbstractValue, ...]], object]
    _tuple_runtime_const: Callable[[AbstractValue], object]

    def _apply_sequence_setitem_stop_iteration_prefix_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_prepared_protocol_method_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _is_builtin_indexable_type(self, typ: TypeKey) -> bool: ...

    def _slice_has_constant_bounds(self, expr: SliceExpr) -> bool: ...

    def _list_like_result_storage_from_receiver(
        self, receiver: AbstractValue, typ: TypeKey
    ) -> str: ...

    def _list_prefix_static_slice_entries(
        self, prefix: tuple[AbstractValue, ...], slice_expr: SliceExpr
    ) -> tuple[AbstractValue, ...] | None: ...

    def _list_prefix_static_slice_prefix_entries(
        self, prefix: tuple[AbstractValue, ...], slice_expr: SliceExpr
    ) -> tuple[AbstractValue, ...] | None: ...


def _apply_protocol_setitem_stop_effects(
    *,
    receiver_expr: Expr,
    receiver: AbstractValue,
    index_expr: Expr,
    index: AbstractValue,
    value_expr: Expr,
    value: AbstractValue,
    current: TypeEnv,
    receiver_type: TypeKey,
    dispatch_classes_for_type: Callable[..., tuple[ClassDef, ...]],
    lookup_methods: Callable[..., tuple[FunctionDef, ...]],
    prepare_method_call: Callable[
        ..., tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None
    ],
    function_may_raise_stop_iteration: Callable[..., bool],
    apply_protocol_effects: Callable[..., TypeEnv],
) -> TypeEnv:
    """Apply the stop effect of user-defined sequence ``__setitem__``/``__getitem__``."""

    receiver_value = receiver.with_type_set(
        TypeSet.of(receiver_type), origin="sequence __setitem__ receiver"
    )
    for class_def in dispatch_classes_for_type(receiver_type):
        matched_setitem = False
        for method in lookup_methods(class_def, "__setitem__"):
            prepared = prepare_method_call(
                method,
                receiver_value,
                [index, value],
                (index_expr, value_expr),
                current,
                class_def=class_def,
            )
            if prepared is None:
                continue
            matched_setitem = True
            specialized, narrowed_receiver, narrowed_tail = prepared
            if not function_may_raise_stop_iteration(specialized):
                continue
            current = apply_protocol_effects(
                class_def,
                specialized,
                [narrowed_receiver, *narrowed_tail],
                (receiver_expr, index_expr, value_expr),
                current,
                materialization_site=(
                    f"setitem:stop:{id(receiver_expr)}:{id(index_expr)}:"
                    f"{id(value_expr)}"
                ),
            )
        if matched_setitem:
            continue
        for method in lookup_methods(class_def, "__getitem__"):
            prepared = prepare_method_call(
                method,
                receiver_value,
                [index],
                (index_expr,),
                current,
                class_def=class_def,
            )
            if prepared is None:
                continue
            specialized, narrowed_receiver, narrowed_tail = prepared
            if not function_may_raise_stop_iteration(specialized):
                continue
            current = apply_protocol_effects(
                class_def,
                specialized,
                [narrowed_receiver, *narrowed_tail],
                (receiver_expr, index_expr),
                current,
                materialization_site=f"getitem:setitem:stop:{id(receiver_expr)}:{id(index_expr)}",
            )
    return current


class SliceValues:
    """Infer slice access, sequence protocol, and static slice values."""

    def _apply_sequence_setitem_stop_iteration_prefix_effects(
        self: _SliceValuesHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index_expr: Expr,
        index: AbstractValue,
        value_expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        apply_unknown_external_call_effects = (
            # Cross-responsibility host contract.
            self._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        is_builtin_indexable_type = (
            # Cross-responsibility host contract.
            self._is_builtin_indexable_type  # pyright: ignore[reportPrivateUsage]
        )
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        apply_setitem_effects = (
            # Cross-responsibility host contract.
            self._apply_sequence_setitem_stop_iteration_prefix_effects  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        prepare_method_call = (
            # Cross-responsibility host contract.
            self._prepare_method_call  # pyright: ignore[reportPrivateUsage]
        )
        function_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_protocol_effects = (
            # Cross-responsibility host contract.
            self._apply_prepared_protocol_method_effects  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver, preserve_possible=True)
            if self.policy.unknown_external_calls == "allow":
                current = apply_unknown_external_call_effects(
                    (index_expr, value_expr), [index, value], current
                )
            return current
        current = env
        for receiver_type in receiver.type_set.members:
            if is_builtin_indexable_type(receiver_type):
                continue
            if is_ref_like_type(receiver_type):
                inner = read_ref_like_value(
                    receiver.with_type_set(
                        TypeSet.of(receiver_type),
                        origin="sequence __setitem__ ref receiver",
                    )
                )
                current = apply_setitem_effects(
                    receiver_expr,
                    inner,
                    index_expr,
                    index,
                    value_expr,
                    value,
                    current,
                )
                continue
            current = _apply_protocol_setitem_stop_effects(
                receiver_expr=receiver_expr,
                receiver=receiver,
                index_expr=index_expr,
                index=index,
                value_expr=value_expr,
                value=value,
                current=current,
                receiver_type=receiver_type,
                dispatch_classes_for_type=dispatch_classes_for_type,
                lookup_methods=lookup_methods,
                prepare_method_call=prepare_method_call,
                function_may_raise_stop_iteration=function_may_raise_stop_iteration,
                apply_protocol_effects=apply_protocol_effects,
            )
        return current

    def _apply_prepared_protocol_method_effects(
        self: _SliceValuesHost,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        env: TypeEnv,
        *,
        materialization_site: str,
    ) -> TypeEnv:
        arg_storage_signature = (
            # Cross-responsibility host contract.
            self._arg_storage_signature  # pyright: ignore[reportPrivateUsage]
        )
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        solve_prepared_method_summary = (
            # Cross-responsibility host contract.
            self._solve_prepared_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        apply_summary_effects = (
            # Cross-responsibility host contract.
            self._apply_summary_effects  # pyright: ignore[reportPrivateUsage]
        )
        key = FunctionKey(
            name=f"{class_def.name}.{method.name}",
            arg_storage_types=arg_storage_signature(call_args),
            module=method.module,
            param_signature=tuple(param.annotation for param in method.params),
        )
        summary = summaries.get(key)
        if summary is None:
            _ = solve_prepared_method_summary(class_def, method, call_args)
            summary = summaries.get(key)
        if summary is None:
            return env
        return apply_summary_effects(
            summary,
            arg_exprs,
            call_args,
            env,
            materialization_site=materialization_site,
        )

    def _is_builtin_indexable_type(self: _SliceValuesHost, typ: TypeKey) -> bool:
        return typ.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.TUPLE,
            TypeKind.DICT,
        }

    def _read_sequence_item_value(
        self: _SliceValuesHost, value: AbstractValue
    ) -> AbstractValue:
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="sequence __getitem__")
        read_set = TypeSet.bottom()
        saw_ref_like = False
        for member in value.type_set.members:
            if (
                member.kind
                in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF}
                and member.args
            ):
                saw_ref_like = True
                read_set = read_set.join(
                    TypeSet.from_iterable(
                        type_members_from_storage_type(member.args[0])
                    ),
                    max_members=self.max_variant_members,
                )
            else:
                read_set = read_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
        if not saw_ref_like:
            return value.with_type_set(read_set, origin="sequence __getitem__")
        return AbstractValue.from_type_set(read_set, origin="sequence __getitem__")

    def _slice_result_type(
        self: _SliceValuesHost,
        receiver: AbstractValue,
        typ: TypeKey,
        expr: SliceExpr,
    ) -> str | None:
        list_like_result_storage = (
            # Cross-responsibility host contract.
            self._list_like_result_storage_from_receiver  # pyright: ignore[reportPrivateUsage]
        )
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST} and typ.args:
            return list_like_result_storage(receiver, typ)
        if typ.kind == TypeKind.ARRAY and typ.args:
            return list_like_result_storage(receiver, typ)
        if typ.kind == TypeKind.TUPLE:
            if slice_has_constant_bounds(expr):
                return str(
                    TypeKey(
                        TypeKind.TUPLE,
                        args=typ.args[
                            slice(
                                slice_const(expr.start),
                                slice_const(expr.stop),
                                slice_const(expr.step),
                            )
                        ],
                    )
                )
            return str(TypeKey(TypeKind.TUPLE, args=typ.args))
        return None

    def _dynamic_slice_result_type(
        self: _SliceValuesHost, receiver: AbstractValue, typ: TypeKey
    ) -> str | None:
        list_like_result_storage = (
            # Cross-responsibility host contract.
            self._list_like_result_storage_from_receiver  # pyright: ignore[reportPrivateUsage]
        )
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST} and typ.args:
            return list_like_result_storage(receiver, typ)
        if typ.kind == TypeKind.ARRAY and typ.args:
            return list_like_result_storage(receiver, typ)
        if typ.kind == TypeKind.TUPLE:
            return str(TypeKey(TypeKind.TUPLE, args=typ.args))
        return None

    def _list_like_result_storage_from_receiver(
        self: _SliceValuesHost, receiver: AbstractValue, typ: TypeKey
    ) -> str:
        if receiver.storage_type is not None:
            storage = parse_type(receiver.storage_type)
            if storage.kind in {TypeKind.LIST, TypeKind.ILIST} and storage.args:
                return str(TypeKey(TypeKind.LIST, args=storage.args))
            if storage.kind == TypeKind.ARRAY and storage.args:
                return str(TypeKey(TypeKind.LIST, args=(storage.args[0],)))
        return f"list[{typ.args[0]}]"

    def _dynamic_slice_access_value(
        self: _SliceValuesHost,
        access_expr: IndexAccess,
        typ: TypeKey,
        receiver: AbstractValue,
        storage_type: str,
    ) -> AbstractValue:
        container_site_id = (
            # Cross-responsibility host contract.
            self._container_site_id  # pyright: ignore[reportPrivateUsage]
        )
        object_ids: tuple[str, ...] = ()
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
            object_ids = (container_site_id(access_expr, "list"),)
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(storage_type)),
            storage_type=storage_type,
            object_ids=object_ids,
            local_ref_targets=receiver.local_ref_targets,
            contained_object_ids=receiver.contained_object_ids,
            origin="index",
        )

    def _slice_access_value(
        self: _SliceValuesHost,
        access_expr: IndexAccess,
        typ: TypeKey,
        receiver: AbstractValue,
        slice_expr: SliceExpr,
        storage_type: str,
    ) -> AbstractValue:
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_list_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_list_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_static_slice_entries = (
            # Cross-responsibility host contract.
            self._list_prefix_static_slice_entries  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_static_slice_prefix_entries = (
            # Cross-responsibility host contract.
            self._list_prefix_static_slice_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_const_preserving_tail = (
            # Cross-responsibility host contract.
            self._list_prefix_const_preserving_tail  # pyright: ignore[reportPrivateUsage]
        )
        static_tuple_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
        )
        tuple_const_from_values = (
            # Cross-responsibility host contract.
            self._tuple_const_from_values  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        container_site_id = (
            # Cross-responsibility host contract.
            self._container_site_id  # pyright: ignore[reportPrivateUsage]
        )
        type_set = TypeSet.from_iterable(type_members_from_storage_type(storage_type))
        if slice_has_constant_bounds(slice_expr):
            selection = slice(
                slice_const(slice_expr.start),
                slice_const(slice_expr.stop),
                slice_const(slice_expr.step),
            )
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
                entries = static_list_entries(receiver)
                if entries is not None:
                    sliced_entries = tuple(entries[selection])
                    sliced_storage_type = storage_type
                    if receiver.storage_type is None:
                        sliced_element_set = TypeSet.bottom()
                        for entry in sliced_entries:
                            sliced_element_set = sliced_element_set.join(
                                entry.type_set, max_members=self.max_variant_members
                            )
                        sliced_element_storage = (
                            "unknown"
                            if sliced_element_set.is_bottom or sliced_element_set.is_top
                            else sliced_element_set.to_storage_type()
                        )
                        sliced_storage_type = f"list[{sliced_element_storage}]"
                    return AbstractValue.of_type(
                        sliced_storage_type,
                        object_ids=(container_site_id(access_expr, "list"),),
                        local_ref_targets=values_local_ref_targets(sliced_entries),
                        contained_object_ids=values_contained_object_ids(
                            sliced_entries
                        ),
                        const_value=sliced_entries,
                        origin="index",
                    )
                prefix = static_list_prefix_entries(receiver)
                if prefix is not None:
                    selected = list_prefix_static_slice_entries(prefix, slice_expr)
                    if selected is not None:
                        sliced_storage_type = storage_type
                        if receiver.storage_type is None:
                            sliced_element_set = TypeSet.bottom()
                            for entry in selected:
                                sliced_element_set = sliced_element_set.join(
                                    entry.type_set, max_members=self.max_variant_members
                                )
                            sliced_element_storage = (
                                "unknown"
                                if sliced_element_set.is_bottom
                                or sliced_element_set.is_top
                                else sliced_element_set.to_storage_type()
                            )
                            sliced_storage_type = f"list[{sliced_element_storage}]"
                        return AbstractValue.of_type(
                            sliced_storage_type,
                            object_ids=(container_site_id(access_expr, "list"),),
                            local_ref_targets=values_local_ref_targets(selected),
                            contained_object_ids=values_contained_object_ids(selected),
                            const_value=selected,
                            origin="index",
                        )
                    selected_prefix = list_prefix_static_slice_prefix_entries(
                        prefix, slice_expr
                    )
                    if selected_prefix is not None:
                        return AbstractValue.of_type(
                            storage_type,
                            object_ids=(container_site_id(access_expr, "list"),),
                            local_ref_targets=receiver.local_ref_targets
                            | values_local_ref_targets(selected_prefix),
                            contained_object_ids=receiver.contained_object_ids
                            | values_contained_object_ids(selected_prefix),
                            const_value=list_prefix_const_preserving_tail(
                                receiver, selected_prefix
                            ),
                            origin="index",
                        )
            if typ.kind == TypeKind.TUPLE:
                entries = static_tuple_entries(receiver)
                if entries is not None:
                    sliced_entries = tuple(entries[selection])
                    return AbstractValue.of_type(
                        storage_type,
                        local_ref_targets=values_local_ref_targets(sliced_entries),
                        contained_object_ids=values_contained_object_ids(
                            sliced_entries
                        ),
                        const_value=tuple_const_from_values(sliced_entries),
                        origin="index",
                    )
                const_tuple = tuple_runtime_const(receiver)
                if isinstance(const_tuple, tuple):
                    return AbstractValue.of_type(
                        storage_type,
                        const_value=tuple(
                            cast(tuple[object, ...], const_tuple)[selection]
                        ),
                        origin="index",
                    )
        object_ids: tuple[str, ...] = ()
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
            object_ids = (container_site_id(access_expr, "list"),)
        return AbstractValue.from_type_set(
            type_set,
            storage_type=storage_type,
            object_ids=object_ids,
            local_ref_targets=receiver.local_ref_targets,
            contained_object_ids=receiver.contained_object_ids,
            origin="index",
        )

    def _slice_has_constant_bounds(self: _SliceValuesHost, expr: SliceExpr) -> bool:
        return all(
            part is None or isinstance(part, Literal) and isinstance(part.value, int)
            for part in (expr.start, expr.stop, expr.step)
        )

    def _list_prefix_static_slice_entries(
        self: _SliceValuesHost,
        prefix: tuple[AbstractValue, ...],
        slice_expr: SliceExpr,
    ) -> tuple[AbstractValue, ...] | None:
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        if not slice_has_constant_bounds(slice_expr):
            return None
        start = slice_const(slice_expr.start)
        stop = slice_const(slice_expr.stop)
        step = slice_const(slice_expr.step)
        if (
            (isinstance(start, int) and start < 0)
            or not isinstance(stop, int)
            or stop < 0
            or stop > len(prefix)
            or (step is not None and step <= 0)
        ):
            return None
        if isinstance(start, int) and start > len(prefix):
            return None
        selected_indices = tuple(range(len(prefix))[slice(start, stop, step)])
        return tuple(prefix[index] for index in selected_indices)

    def _list_prefix_static_slice_prefix_entries(
        self: _SliceValuesHost,
        prefix: tuple[AbstractValue, ...],
        slice_expr: SliceExpr,
    ) -> tuple[AbstractValue, ...] | None:
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        if not slice_has_constant_bounds(slice_expr):
            return None
        start = slice_const(slice_expr.start)
        stop = slice_const(slice_expr.stop)
        step = slice_const(slice_expr.step)
        if (isinstance(start, int) and start < 0) or (step is not None and step <= 0):
            return None
        safe_stop = stop
        if isinstance(stop, int) and stop < 0:
            safe_stop = max(0, len(prefix) + stop)
        if isinstance(start, int) and start >= len(prefix):
            return None
        if (
            isinstance(safe_stop, int)
            and safe_stop <= len(prefix)
            and not (isinstance(stop, int) and stop < 0)
        ):
            return None
        selected_indices = tuple(range(len(prefix))[slice(start, safe_stop, step)])
        if not selected_indices:
            return None
        return tuple(prefix[index] for index in selected_indices)
