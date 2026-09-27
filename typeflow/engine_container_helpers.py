"""TypeFlow container and higher-order callable helpers."""

from __future__ import annotations

__all__ = ["ContainerHelpers"]

from collections.abc import Sequence

from typeflow._engine_helpers import (
    _dynamic_dict_key_marker,
    _is_static_dict_key,
    _normalize_static_dict_entries,
)
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.type_key_analysis import type_key_contains
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class ContainerHelpers:
    """处理 container storage、copy 和高阶 callable compatibility。"""

    def _static_dict_dynamic_update_entry(
        self,
        entries: tuple[tuple[object, AbstractValue], ...],
        source: AbstractValue,
        *,
        require_disjoint: bool = True,
    ) -> tuple[object, AbstractValue] | None:
        if source.type_set.is_top or source.type_set.is_bottom:
            return None
        key_set = TypeSet.bottom()
        value_set = TypeSet.bottom()
        for member in source.type_set.members:
            update_types = self._dict_update_source_key_value_types(source, member)
            if update_types is None:
                return None
            key_type, value_type = update_types
            key_set = key_set.join(
                TypeSet.of(key_type), max_members=self.max_variant_members
            )
            value_set = value_set.join(
                TypeSet.of(value_type), max_members=self.max_variant_members
            )
        if key_set.is_bottom or value_set.is_bottom:
            return None
        key_value = AbstractValue.from_type_set(
            key_set,
            storage_type=key_set.to_storage_type(),
            origin="dict.update dynamic key",
        )
        if require_disjoint and not self._static_dict_dynamic_key_cannot_match(
            entries, key_value
        ):
            return None
        value = AbstractValue.from_type_set(
            value_set,
            storage_type=value_set.to_storage_type(),
            object_ids=source.contained_object_ids,
            contained_object_ids=source.contained_object_ids,
            local_ref_targets=source.local_ref_targets,
            origin="dict.update dynamic value",
        )
        return _dynamic_dict_key_marker(key_value), value

    def _static_dict_prefix_update_entries(
        self,
        entries: tuple[tuple[object, AbstractValue], ...],
        source: AbstractValue,
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        prefix = self._static_iterable_prefix_entries(source)
        if prefix is None:
            return None
        updated = entries
        for entry in prefix:
            pair = self._static_pair_values(entry)
            if pair is None:
                return None
            key_value, item_value = pair
            if _is_static_dict_key(key_value.const_value):
                updated = tuple(
                    (key, value)
                    for key, value in updated
                    if key != key_value.const_value
                )
                updated = (*updated, (key_value.const_value, item_value))
                continue
            if key_value.const_value is UNKNOWN_CONST:
                updated = _normalize_static_dict_entries(
                    (*updated, (_dynamic_dict_key_marker(key_value), item_value))
                )
                continue
            return None
        dynamic_tail = self._static_dict_dynamic_update_entry(
            updated, source, require_disjoint=False
        )
        if dynamic_tail is None:
            return None
        return _normalize_static_dict_entries((*updated, dynamic_tail))

    def _dict_update_has_keyword_source(self, args: Sequence[AbstractValue]) -> bool:
        keyword_origins = {
            "dict.update keyword arguments",
            "dict.update dynamic keyword arguments",
        }
        return any(
            any(origin.reason in keyword_origins for origin in arg.origins)
            for arg in args
        )

    def _set_binary_result_local_ref_targets(
        self,
        name: str,
        receiver: AbstractValue,
        arguments: Sequence[AbstractValue],
    ) -> frozenset[str]:
        if name in {"union", "symmetric_difference", "intersection"}:
            targets = set(receiver.local_ref_targets)
            for argument in arguments:
                targets.update(argument.local_ref_targets)
            return frozenset(targets)
        if name == "difference":
            return receiver.local_ref_targets
        return frozenset()

    def _set_binary_result_contained_object_ids(
        self,
        name: str,
        receiver: AbstractValue,
        arguments: Sequence[AbstractValue],
    ) -> frozenset[str]:
        if name in {"union", "symmetric_difference", "intersection"}:
            object_ids = set(receiver.contained_object_ids)
            for argument in arguments:
                object_ids.update(self._iter_element_contained_object_ids(argument))
            return frozenset(object_ids)
        if name == "difference":
            return receiver.contained_object_ids
        return frozenset()

    def _container_copy_result_type(
        self, receiver: AbstractValue, typ: TypeKey
    ) -> TypeKey:
        storage: TypeKey | None = None
        if receiver.storage_type is not None:
            parsed = parse_type(receiver.storage_type)
            if parsed.kind == typ.kind:
                storage = parsed
        if typ.kind == TypeKind.ILIST:
            source = storage if storage is not None else typ
            return TypeKey(TypeKind.LIST, args=source.args)
        return storage if storage is not None else typ

    def _single_container_element_storage(
        self, receiver: AbstractValue, kind: TypeKind
    ) -> str | None:
        if receiver.storage_type is not None:
            storage = parse_type(receiver.storage_type)
            if storage.kind == kind and storage.args:
                return str(storage.args[0])
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return None
        element_types = {
            str(member.args[0])
            for member in receiver.type_set.members
            if member.kind == kind and member.args
        }
        if len(element_types) != 1:
            return None
        return next(iter(element_types))

    def _iter_element_storage_type(
        self, value: AbstractValue, fallback: TypeSet | None = None
    ) -> str:
        if value.storage_type is not None:
            storage = parse_type(value.storage_type)
            if (
                storage.kind
                in {
                    TypeKind.LIST,
                    TypeKind.ILIST,
                    TypeKind.SET,
                    TypeKind.ARRAY,
                    TypeKind.ITER,
                    TypeKind.DICT_KEYS,
                    TypeKind.DICT_VALUES,
                }
                and storage.args
            ):
                return str(storage.args[0])
            if storage.kind == TypeKind.DICT_ITEMS and len(storage.args) == 2:
                return str(
                    TypeKey(TypeKind.TUPLE, args=(storage.args[0], storage.args[1]))
                )
            if storage.kind == TypeKind.DICT and len(storage.args) == 2:
                return str(storage.args[0])
            if storage.kind == TypeKind.TUPLE:
                return TypeSet.from_iterable(storage.args).to_storage_type()
        return (fallback or self._iter_element_type_set(value)).to_storage_type()

    def _iter_element_value_from_storage(
        self,
        value: AbstractValue,
        origin: str,
        storage_type: str | None = None,
    ) -> AbstractValue:
        element_type = storage_type or self._iter_element_storage_type(
            value, self._iter_element_type_set(value)
        )
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(element_type)),
            storage_type=element_type,
            object_ids=self._iter_element_contained_object_ids(value),
            local_ref_targets=value.local_ref_targets,
            origin=origin,
        )

    def _check_higher_order_callable_accepts_all(
        self,
        name: str,
        callback: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> None:
        missing_definition = False
        for callable_id in sorted(callback.callable_ids):
            lambda_def = self._lambda_defs.get(callable_id)
            if lambda_def is None:
                missing_definition = True
                continue
            function, _ = lambda_def
            ordered = self._complete_call_args(function.params, args, (), env)
            if ordered is None:
                raise TypeFlowError(
                    f"{name}(...) callback does not accept {len(args)} argument(s)"
                )
            self._check_function_params_accept_all(name, function, ordered)
        if not callback.callable_ids or missing_definition:
            signatures = self._callable_signature_members(callback)
            if signatures and not any(
                self._callable_signature_accepts_all_args(signature, args)
                for signature in signatures
            ):
                arg_types = ", ".join(
                    arg.storage_type or arg.type_set.to_storage_type() for arg in args
                )
                raise TypeFlowError(
                    f"{name}(...) callback may receive argument type(s): {arg_types}"
                )

    def _check_function_params_accept_all(
        self,
        name: str,
        function: FunctionDef,
        args: list[AbstractValue],
    ) -> None:
        type_params = set(function.type_params)
        generic_bindings: dict[str, TypeSet] = {}
        invariant_generic_bindings: set[str] = set()
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            for param, arg in zip(function.params, args, strict=True):
                param_annotation = self._effective_param_annotation(param, arg)
                if param_annotation is None:
                    continue
                if type_params and self._annotation_contains_generic(
                    param_annotation, type_params
                ):
                    pattern = self._resolve_import_alias_type(
                        self.type_resolver.resolve(
                            param_annotation, module=self.current_module
                        )
                    )
                    if self._bind_generic_annotation(
                        pattern,
                        self._accept_all_arg_type_set(arg),
                        type_params,
                        generic_bindings,
                        invariant_generic_bindings,
                    ):
                        continue
                elif self._value_assignable_to_storage(arg, param_annotation):
                    continue
                actual = arg.storage_type or arg.type_set.to_storage_type()
                raise TypeFlowError(
                    f"{name}(...) callback may receive {actual} but parameter '{param.name}' expects {param_annotation}"
                )
        finally:
            self.current_module = previous_module

    def _callable_signature_accepts_all_args(
        self, typ: TypeKey, args: list[AbstractValue]
    ) -> bool:
        if typ.kind != TypeKind.CALLABLE or not typ.args:
            return False
        params = typ.args[:-1]
        if len(params) != len(args):
            return False
        generic_bindings: dict[str, TypeSet] = {}
        invariant_generic_bindings: set[str] = set()
        for param_type, arg in zip(params, args, strict=True):
            if type_key_contains(
                param_type, lambda item: self._callable_generic_name(item) is not None
            ):
                if self._bind_callable_generic_annotation(
                    param_type,
                    self._accept_all_arg_type_set(arg),
                    generic_bindings,
                    invariant_generic_bindings,
                ):
                    continue
                return False
            if not self._value_assignable_to_storage(arg, str(param_type)):
                return False
        return True

    def _accept_all_arg_type_set(self, value: AbstractValue) -> TypeSet:
        if value.storage_type is None:
            return value.type_set
        try:
            return TypeSet.from_iterable(
                type_members_from_storage_type(value.storage_type)
            )
        except ValueError:
            return value.type_set

    def _coerce_value_for_static_container_storage(
        self,
        value: AbstractValue,
        storage_type: str | None,
    ) -> AbstractValue:
        if storage_type is None:
            return value
        expected_members = self._annotation_members(storage_type)
        coerced = self._coerce_numeric_value_to_declared_primitive(
            expected_members, value
        )
        if coerced is not None:
            return coerced
        if self._empty_container_assignable_to(value, storage_type):
            return self._coerce_value_for_declared_storage(storage_type, value)
        return value
