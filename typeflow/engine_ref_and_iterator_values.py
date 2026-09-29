"""TypeFlow reference-like and iterator value responsibilities."""

from __future__ import annotations

__all__ = ["RefAndIteratorValues"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.model import Expr
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _RefAndIteratorValuesHost(Protocol):
    """声明 reference-like/iterator value 分析所需的最小宿主协作面。"""

    max_variant_members: int
    _is_ref_like_type: Callable[..., bool]
    _reject_deallocated_region_value: Callable[..., AbstractValue]
    _read_ref_lvalue_target: Callable[..., AbstractValue | None]
    _infer_sequence_len: Callable[..., int | None]
    _infer_sequence_getitem: Callable[..., AbstractValue | None]
    _dispatch_classes_for_type: Callable[..., tuple[ClassDef, ...]]
    _lookup_method: Callable[..., FunctionDef | None]
    _lookup_methods: Callable[..., tuple[FunctionDef, ...]]
    _narrow_args_for_params: Callable[..., list[AbstractValue] | None]
    _solve_method_summary: Callable[..., AbstractValue]
    _prepare_method_call: Callable[
        ..., tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None
    ]
    _function_may_raise_stop_iteration: Callable[..., bool]
    _method_key: Callable[..., FunctionKey]
    _summaries: dict[FunctionKey, FunctionSummary]
    _apply_summary_effects: Callable[..., TypeEnv]
    _read_sequence_item_value: Callable[..., AbstractValue]

    _deref_storage_value: Callable[..., AbstractValue]
    _has_derefable_ref_type: Callable[..., bool]
    _is_writable_typed_ref_value: Callable[..., bool]
    _read_ref_like_value: Callable[..., AbstractValue]
    _read_cref_value: Callable[..., AbstractValue]
    _read_vref_surface_value: Callable[..., AbstractValue]
    _iter_element_type_set: Callable[..., TypeSet]
    _sequence_protocol_element_type_set: Callable[..., TypeSet | None]
    _iterator_protocol_element_type_set: Callable[..., TypeSet | None]
    _iterator_protocol_iter_value: Callable[..., AbstractValue | None]
    _apply_iterator_iter_effects: Callable[..., TypeEnv]
    _iterator_next_type_set: Callable[..., TypeSet | None]
    _infer_iterator_next_value: Callable[..., AbstractValue | None]


class RefAndIteratorValues:
    """读取 reference-like value、iterator element 和 next values。"""

    def _deref_storage_value(
        self: _RefAndIteratorValuesHost, ref_value: AbstractValue
    ) -> AbstractValue:
        result = TypeSet.bottom()
        invalid: list[TypeKey] = []
        propagate_local_ref_targets = False
        for member in ref_value.type_set.members:
            if (
                member.kind
                in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF}
                and member.args
            ):
                target_members = type_members_from_storage_type(member.args[0])
                propagate_local_ref_targets = propagate_local_ref_targets or any(
                    self._is_ref_like_type(target_member)
                    for target_member in target_members
                )
                result = result.join(
                    TypeSet.from_iterable(target_members),
                    max_members=self.max_variant_members,
                )
            else:
                invalid.append(member)
        if invalid:
            raise TypeFlowError(
                "deref is not valid for possible type(s): "
                f"{', '.join(str(item) for item in sorted(invalid))}"
            )
        value = AbstractValue.from_type_set(
            result,
            object_ids=ref_value.object_ids,
            local_ref_targets=ref_value.local_ref_targets
            if propagate_local_ref_targets
            else (),
            param_ref_targets=ref_value.param_ref_targets,
            callable_ids=ref_value.callable_ids,
            origin="deref",
        )
        return replace(value, const_value=ref_value.const_value)

    def _has_derefable_ref_type(
        self: _RefAndIteratorValuesHost, value: AbstractValue
    ) -> bool:
        if value.type_set.is_top:
            return True
        if value.type_set.is_bottom:
            return False
        return all(self._is_ref_like_type(member) for member in value.type_set.members)

    def _is_writable_typed_ref_value(
        self: _RefAndIteratorValuesHost, value: AbstractValue
    ) -> bool:
        if value.type_set.is_top:
            return True
        if value.type_set.is_bottom:
            return False
        return all(
            member.kind in {TypeKind.REF, TypeKind.VREF, TypeKind.UREF}
            and bool(member.args)
            for member in value.type_set.members
        )

    def _is_ref_like_type(self: _RefAndIteratorValuesHost, typ: TypeKey) -> bool:
        return typ.kind in {
            TypeKind.REF,
            TypeKind.CREF,
            TypeKind.VREF,
            TypeKind.UREF,
        } and bool(typ.args)

    def _read_ref_like_value(
        self: _RefAndIteratorValuesHost,
        value: AbstractValue,
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        if value.type_set.is_top or value.type_set.is_bottom:
            return value
        if not any(self._is_ref_like_type(member) for member in value.type_set.members):
            return value
        if env is not None and value.ref_targets:
            result = AbstractValue.bottom()
            for target in sorted(value.ref_targets):
                binding = env.lookup(target)
                if binding is not None and binding.initialized and not binding.deleted:
                    checked = self._reject_deallocated_region_value(
                        binding.value, env, f"reference target '{target}'"
                    )
                    result = result.join(checked, max_members=self.max_variant_members)
            if not result.type_set.is_bottom:
                return result
        if env is not None and value.lvalue_targets:
            result = AbstractValue.bottom()
            for target in sorted(value.lvalue_targets, key=repr):
                checked = self._read_ref_lvalue_target(target, env)
                if checked is not None:
                    result = result.join(checked, max_members=self.max_variant_members)
            if not result.type_set.is_bottom:
                return result
        result_set = TypeSet.bottom()
        for member in value.type_set.members:
            if self._is_ref_like_type(member):
                result_set = result_set.join(
                    TypeSet.from_iterable(
                        type_members_from_storage_type(member.args[0])
                    ),
                    max_members=self.max_variant_members,
                )
            else:
                result_set = result_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
        result = AbstractValue.from_type_set(result_set, origin="ref-like read")
        if value.const_value is not UNKNOWN_CONST:
            result = replace(result, const_value=value.const_value)
        return (
            self._reject_deallocated_region_value(result, env, "ref-like read")
            if env is not None
            else result
        )

    def _read_cref_value(
        self: _RefAndIteratorValuesHost,
        value: AbstractValue,
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        if value.type_set.is_top or value.type_set.is_bottom:
            return value
        if not any(
            member.kind == TypeKind.CREF and member.args
            for member in value.type_set.members
        ):
            return value
        if env is not None and value.ref_targets:
            result = AbstractValue.bottom()
            for target in sorted(value.ref_targets):
                binding = env.lookup(target)
                if binding is not None and binding.initialized and not binding.deleted:
                    checked = self._reject_deallocated_region_value(
                        binding.value, env, f"reference target '{target}'"
                    )
                    result = result.join(checked, max_members=self.max_variant_members)
            if not result.type_set.is_bottom:
                return result
        if env is not None and value.lvalue_targets:
            result = AbstractValue.bottom()
            for target in sorted(value.lvalue_targets, key=repr):
                checked = self._read_ref_lvalue_target(target, env)
                if checked is not None:
                    result = result.join(checked, max_members=self.max_variant_members)
            if not result.type_set.is_bottom:
                return result
        result_set = TypeSet.bottom()
        for member in value.type_set.members:
            if member.kind == TypeKind.CREF and member.args:
                result_set = result_set.join(
                    TypeSet.from_iterable(
                        type_members_from_storage_type(member.args[0])
                    ),
                    max_members=self.max_variant_members,
                )
            else:
                result_set = result_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
        result = AbstractValue.from_type_set(result_set, origin="cref read")
        if value.const_value is not UNKNOWN_CONST:
            result = replace(result, const_value=value.const_value)
        return (
            self._reject_deallocated_region_value(result, env, "cref read")
            if env is not None
            else result
        )

    def _read_vref_surface_value(
        self: _RefAndIteratorValuesHost, value: AbstractValue
    ) -> AbstractValue:
        if value.type_set.is_top or value.type_set.is_bottom:
            return value
        result_set = TypeSet.bottom()
        matched = False
        for member in value.type_set.members:
            if member.kind == TypeKind.VREF and member.args:
                matched = True
                result_set = result_set.join(
                    TypeSet.from_iterable(
                        type_members_from_storage_type(member.args[0])
                    ),
                    max_members=self.max_variant_members,
                )
            else:
                result_set = result_set.join(
                    TypeSet.of(member), max_members=self.max_variant_members
                )
        if not matched:
            return value
        return AbstractValue.from_type_set(
            result_set,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            ref_targets=value.ref_targets,
            borrow_targets=value.borrow_targets,
            lvalue_targets=value.lvalue_targets,
            local_ref_targets=value.local_ref_targets,
            callable_ids=value.callable_ids,
            origin="vref surface",
        )

    def _iter_element_type_set(
        self: _RefAndIteratorValuesHost, value: AbstractValue
    ) -> TypeSet:
        if value.type_set.is_top:
            return TypeSet.top()
        element_set = TypeSet.bottom()
        invalid: list[TypeKey] = []
        for typ in value.type_set.members:
            if (
                typ.kind
                in {
                    TypeKind.LIST,
                    TypeKind.ILIST,
                    TypeKind.SET,
                    TypeKind.ARRAY,
                    TypeKind.ITER,
                    TypeKind.DICT_KEYS,
                    TypeKind.DICT_VALUES,
                }
                and typ.args
            ):
                element_set = element_set.join(
                    TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])),
                    max_members=self.max_variant_members,
                )
            elif typ.kind == TypeKind.DICT_ITEMS and len(typ.args) == 2:
                element_set = element_set.join(
                    TypeSet.of(
                        TypeKey(TypeKind.TUPLE, args=(typ.args[0], typ.args[1]))
                    ),
                    max_members=self.max_variant_members,
                )
            elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                element_set = element_set.join(
                    TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])),
                    max_members=self.max_variant_members,
                )
            elif self._is_ref_like_type(typ):
                inner = AbstractValue.from_type_set(
                    TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])),
                    origin="ref-like iterable",
                )
                element_set = element_set.join(
                    self._iter_element_type_set(inner),
                    max_members=self.max_variant_members,
                )
            elif typ.kind == TypeKind.TUPLE:
                element_set = element_set.join(
                    TypeSet.from_iterable(typ.args),
                    max_members=self.max_variant_members,
                )
            elif typ == parse_type("str"):
                element_set = element_set.join(
                    TypeSet.of("str"), max_members=self.max_variant_members
                )
            elif typ == parse_type("range"):
                element_set = element_set.join(
                    TypeSet.of("int64"), max_members=self.max_variant_members
                )
            else:
                sequence_element_set = self._sequence_protocol_element_type_set(
                    value, typ
                )
                if sequence_element_set is None:
                    iterator_element_set = self._iterator_protocol_element_type_set(
                        value, typ
                    )
                    if iterator_element_set is None:
                        invalid.append(typ)
                    else:
                        element_set = element_set.join(
                            iterator_element_set, max_members=self.max_variant_members
                        )
                else:
                    element_set = element_set.join(
                        sequence_element_set, max_members=self.max_variant_members
                    )
        if invalid:
            raise TypeFlowError(
                f"for-loop iterable has non-iterable possible type(s): "
                f"{', '.join(str(item) for item in sorted(invalid))}"
            )
        return element_set if not element_set.is_bottom else TypeSet.top()

    def _sequence_protocol_element_type_set(
        self: _RefAndIteratorValuesHost,
        receiver: AbstractValue,
        receiver_type: TypeKey,
    ) -> TypeSet | None:
        if self._infer_sequence_len(receiver, receiver_type) is None:
            return None
        index = AbstractValue.of_type("int64", origin="sequence protocol index")
        item = self._infer_sequence_getitem(receiver, receiver_type, index)
        return item.type_set if item is not None else None

    def _iterator_protocol_element_type_set(
        self: _RefAndIteratorValuesHost,
        receiver: AbstractValue,
        receiver_type: TypeKey,
    ) -> TypeSet | None:
        iterator = self._iterator_protocol_iter_value(receiver, receiver_type)
        if iterator is None:
            return None
        element_set = TypeSet.bottom()
        for iterator_type in iterator.type_set.members:
            next_set = self._iterator_next_type_set(iterator, iterator_type)
            if next_set is None:
                return None
            element_set = element_set.join(
                next_set, max_members=self.max_variant_members
            )
        return element_set

    def _iterator_protocol_iter_value(
        self: _RefAndIteratorValuesHost,
        receiver: AbstractValue,
        receiver_type: TypeKey,
    ) -> AbstractValue | None:
        narrowed_receiver = receiver.with_type_set(
            TypeSet.of(receiver_type), origin="iterator __iter__ receiver"
        )
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(receiver_type):
            method = self._lookup_method(class_def, "__iter__")
            if method is None:
                continue
            narrowed = self._narrow_args_for_params(method, [narrowed_receiver])
            if narrowed is None:
                continue
            matched = True
            iterator = self._solve_method_summary(class_def, method, narrowed[0], [])
            result = result.join(iterator, max_members=self.max_variant_members)
        return result if matched else None

    def _apply_iterator_iter_effects(
        self: _RefAndIteratorValuesHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        current = env
        for receiver_type in receiver.type_set.members:
            narrowed_receiver = receiver.with_type_set(
                TypeSet.of(receiver_type), origin="iterator __iter__ receiver"
            )
            for class_def in self._dispatch_classes_for_type(receiver_type):
                for method in self._lookup_methods(class_def, "__iter__"):
                    prepared = self._prepare_method_call(
                        method, narrowed_receiver, [], (), current, class_def=class_def
                    )
                    if prepared is None:
                        continue
                    specialized, prepared_receiver, _ = prepared
                    if (
                        stop_iteration_only
                        and not self._function_may_raise_stop_iteration(specialized)
                    ):
                        continue
                    call_args = [prepared_receiver]
                    key = self._method_key(class_def, specialized, call_args)
                    summary = self._summaries.get(key)
                    if summary is None:
                        self._solve_method_summary(
                            class_def, specialized, prepared_receiver, []
                        )
                        summary = self._summaries.get(key)
                    if summary is not None:
                        current = self._apply_summary_effects(
                            summary,
                            (receiver_expr,),
                            call_args,
                            current,
                            materialization_site=f"iter:{id(receiver_expr)}",
                        )
        return current

    def _iterator_next_type_set(
        self: _RefAndIteratorValuesHost,
        iterator: AbstractValue,
        iterator_type: TypeKey,
    ) -> TypeSet | None:
        value = self._infer_iterator_next_value(iterator, iterator_type)
        return value.type_set if value is not None else None

    def _infer_iterator_next_value(
        self: _RefAndIteratorValuesHost,
        iterator: AbstractValue,
        iterator_type: TypeKey,
        env: TypeEnv | None = None,
    ) -> AbstractValue | None:
        narrowed_iterator = iterator.with_type_set(
            TypeSet.of(iterator_type), origin="iterator __next__ receiver"
        )
        dispatch_receiver = self._read_ref_like_value(narrowed_iterator)
        result = AbstractValue.bottom()
        matched = False
        for dispatch_type in dispatch_receiver.type_set.members:
            receiver_value = dispatch_receiver.with_type_set(
                TypeSet.of(dispatch_type), origin="iterator __next__ receiver"
            )
            for class_def in self._dispatch_classes_for_type(dispatch_type):
                method = self._lookup_method(class_def, "__next__")
                if method is None:
                    continue
                narrowed = self._narrow_args_for_params(method, [receiver_value])
                if narrowed is None:
                    continue
                matched = True
                item = self._solve_method_summary(
                    class_def, method, narrowed[0], [], env=env
                )
                item = self._read_sequence_item_value(item)
                result = result.join(item, max_members=self.max_variant_members)
        return result if matched else None
