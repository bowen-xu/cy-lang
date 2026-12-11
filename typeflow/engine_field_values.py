"""TypeFlow field and method value responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

__all__ = ["FieldValues"]

from typeflow.classes import ClassDef
from typeflow.domain import (
    DELETED_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import ModuleDef
from typeflow.model import (
    Expr,
    FieldAccess,
    MatchPattern,
    MethodCall,
    Name,
)


class _FieldValuesHost(Protocol):
    """Minimal host collaboration contract required for field/method value analysis."""

    max_variant_members: int
    current_module: str | None
    modules: dict[str, ModuleDef]
    _reject_deallocated_region_value: Callable[..., AbstractValue]
    infer_expr: Callable[..., AbstractValue]
    _field_storage_type: Callable[..., str]
    _slice_field_value: Callable[..., AbstractValue | None]
    _annotation_members: Callable[[str], tuple[TypeKey, ...]]
    _static_function_value: Callable[..., AbstractValue | None]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _canonical_class_value_name: Callable[[str, ClassDef], str]
    _module_dependencies: Callable[..., tuple[str, ...]]
    _single_container_element_storage: Callable[..., str | None]
    _dict_receiver_key_value_types: Callable[..., tuple[TypeKey, TypeKey]]
    _infer_call_args_and_exprs: Callable[..., tuple[list[AbstractValue], list[Expr]]]
    _infer_kwarg_unpacks: Callable[..., tuple[tuple[str, AbstractValue], ...]]
    _kwarg_unpack_exprs: Callable[..., tuple[tuple[str, Expr], ...]]
    _method_call_surface_receiver: Callable[..., AbstractValue]
    _infer_method_call_named: Callable[..., AbstractValue]
    _infer_method_call_with_values: Callable[..., AbstractValue]
    _has_cref_receiver: Callable[..., bool]

    def _pattern_is_type_total(self, pattern: MatchPattern) -> bool: ...

    def _infer_field_access(self, expr: FieldAccess, env: TypeEnv) -> AbstractValue: ...

    def _field_access_with_value(
        self, expr: FieldAccess, receiver_value: AbstractValue, env: TypeEnv
    ) -> AbstractValue: ...

    def _module_namespace_attr_value(
        self, receiver_name: str, field_name: str
    ) -> AbstractValue | None: ...

    def _module_namespace_import_name(self, receiver_name: str) -> str | None: ...

    def _lookup_value_field(
        self,
        receiver_value: AbstractValue,
        field_name: str,
        env: TypeEnv,
        storage_type: str,
    ) -> AbstractValue | None: ...

    def _reject_deleted_slot_value(
        self, value: AbstractValue, context: str
    ) -> None: ...

    def _lookup_value_field_path(
        self,
        receiver_value: AbstractValue,
        field_path: tuple[str, ...],
        env: TypeEnv,
    ) -> AbstractValue | None: ...

    def _contained_object_owner_value(
        self, receiver_value: AbstractValue
    ) -> AbstractValue | None: ...

    def _lookup_contained_value_field(
        self,
        receiver_value: AbstractValue,
        field_name: str,
        env: TypeEnv,
        storage_type: str,
    ) -> AbstractValue | None: ...

    def _possible_value_field(
        self, receiver_value: AbstractValue, field_name: str, env: TypeEnv
    ) -> AbstractValue | None: ...

    def _infer_method_call(self, expr: MethodCall, env: TypeEnv) -> AbstractValue: ...


from typeflow.types import (
    TypeKey,
    TypeKind,
    type_members_from_storage_type,
)


class FieldValues:
    """Read module/class fields, contained fields, and method values."""

    def _pattern_is_type_total(self: _FieldValuesHost, pattern: MatchPattern) -> bool:
        pattern_is_type_total = (
            # Cross-responsibility host contract.
            self._pattern_is_type_total  # pyright: ignore[reportPrivateUsage]
        )
        if pattern.kind in {"wildcard", "type"}:
            return True
        if pattern.kind == "tuple":
            return all(pattern_is_type_total(element) for element in pattern.elements)
        if pattern.kind == "class":
            return all(
                pattern_is_type_total(field_pattern)
                for _, field_pattern in pattern.fields
            ) and all(pattern_is_type_total(element) for element in pattern.elements)
        return False

    def _infer_field_access(
        self: _FieldValuesHost, expr: FieldAccess, env: TypeEnv
    ) -> AbstractValue:
        module_namespace_attr_value = (
            # Cross-responsibility host contract.
            self._module_namespace_attr_value  # pyright: ignore[reportPrivateUsage]
        )
        reject_deleted_slot_value = (
            # Cross-responsibility host contract.
            self._reject_deleted_slot_value  # pyright: ignore[reportPrivateUsage]
        )
        reject_deallocated_region_value = (
            # Cross-responsibility host contract.
            self._reject_deallocated_region_value  # pyright: ignore[reportPrivateUsage]
        )
        field_access_with_value = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr.receiver, Name):
            binding = env.lookup(expr.receiver.name)
            if binding is None or not binding.initialized:
                module_attr = module_namespace_attr_value(
                    expr.receiver.name, expr.field_name
                )
                if module_attr is not None:
                    return module_attr
                raise TypeFlowError(
                    f"name '{expr.receiver.name}' is not definitely initialized"
                )
            if binding.deleted:
                raise TypeFlowError(
                    f"ref variable {expr.receiver.name} has already been deleted"
                )
            if binding.moved:
                raise TypeFlowError(f"binding '{expr.receiver.name}' has been moved")
            existing = env.lookup_field(expr.receiver.name, expr.field_name)
            if existing is not None:
                reject_deleted_slot_value(existing, f"field {expr.field_name}")
                return reject_deallocated_region_value(
                    existing, env, f"field {expr.field_name}"
                )
        receiver_value = self.infer_expr(expr.receiver, env)
        return field_access_with_value(expr, receiver_value, env)

    def _field_access_with_value(
        self: _FieldValuesHost,
        expr: FieldAccess,
        receiver_value: AbstractValue,
        env: TypeEnv,
    ) -> AbstractValue:
        reject_deleted_slot_value = (
            # Cross-responsibility host contract.
            self._reject_deleted_slot_value  # pyright: ignore[reportPrivateUsage]
        )
        reject_deallocated_region_value = (
            # Cross-responsibility host contract.
            self._reject_deallocated_region_value  # pyright: ignore[reportPrivateUsage]
        )
        field_storage_type = (
            # Cross-responsibility host contract.
            self._field_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        slice_field_value = (
            # Cross-responsibility host contract.
            self._slice_field_value  # pyright: ignore[reportPrivateUsage]
        )
        lookup_value_field = (
            # Cross-responsibility host contract.
            self._lookup_value_field  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr.receiver, Name):
            existing = env.lookup_field(expr.receiver.name, expr.field_name)
            if existing is not None:
                reject_deleted_slot_value(existing, f"field {expr.field_name}")
                return reject_deallocated_region_value(
                    existing, env, f"field {expr.field_name}"
                )
        storage_type = field_storage_type(receiver_value, expr.field_name)
        slice_value = slice_field_value(receiver_value, expr.field_name, storage_type)
        if slice_value is not None:
            return slice_value
        existing = lookup_value_field(
            receiver_value, expr.field_name, env, storage_type
        )
        if existing is not None:
            reject_deleted_slot_value(existing, f"field {expr.field_name}")
            return reject_deallocated_region_value(
                existing, env, f"field {expr.field_name}"
            )
        value = AbstractValue.from_type_set(
            TypeSet.from_iterable(annotation_members(storage_type)),
            storage_type=storage_type,
            origin=f"field {expr.field_name}",
        )
        return reject_deallocated_region_value(value, env, f"field {expr.field_name}")

    def _module_namespace_attr_value(
        self: _FieldValuesHost, receiver_name: str, field_name: str
    ) -> AbstractValue | None:
        module_namespace_import_name = (
            # Cross-responsibility host contract.
            self._module_namespace_import_name  # pyright: ignore[reportPrivateUsage]
        )
        static_function_value = (
            # Cross-responsibility host contract.
            self._static_function_value  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        canonical_class_value_name = (
            # Cross-responsibility host contract.
            self._canonical_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        module_name = module_namespace_import_name(receiver_name)
        if module_name is None:
            return None
        qualified = f"{module_name}.{field_name}"
        function_value = static_function_value(qualified)
        if function_value is not None:
            return function_value
        class_def = lookup_class_by_name(qualified)
        if class_def is None:
            return None
        class_name = canonical_class_value_name(qualified, class_def)
        return AbstractValue.of_type(
            f"type[{class_name}]",
            const_value=class_name,
            origin=f"module type {qualified}",
        )

    def _module_namespace_import_name(
        self: _FieldValuesHost, receiver_name: str
    ) -> str | None:
        if self.current_module is None:
            return None
        current = self.modules.get(self.current_module)
        if current is None:
            return None
        alias = current.import_aliases.get(receiver_name)
        if alias is not None:
            return alias
        module_dependencies = (
            # Cross-responsibility host contract.
            self._module_dependencies  # pyright: ignore[reportPrivateUsage]
        )
        if receiver_name in module_dependencies(current):
            return receiver_name
        return None

    def _lookup_value_field(
        self: _FieldValuesHost,
        receiver_value: AbstractValue,
        field_name: str,
        env: TypeEnv,
        storage_type: str,
    ) -> AbstractValue | None:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if not receiver_value.object_ids:
            return None
        result = AbstractValue.bottom()
        missing = False
        for object_id in sorted(receiver_value.object_ids):
            value = env.field_facts.get((object_id, field_name))
            if value is None:
                missing = True
                continue
            result = result.join(value, max_members=self.max_variant_members)
        if result.type_set.is_bottom:
            return None
        if missing:
            fallback = AbstractValue.from_type_set(
                TypeSet.from_iterable(annotation_members(storage_type)),
                storage_type=storage_type,
                origin=f"field {field_name}",
            )
            result = result.join(fallback, max_members=self.max_variant_members)
        return result

    def _reject_deleted_slot_value(
        self: _FieldValuesHost, value: AbstractValue, context: str
    ) -> None:
        if value.const_value is DELETED_CONST:
            raise TypeFlowError(f"{context} has been deleted")

    def _lookup_value_field_path(
        self: _FieldValuesHost,
        receiver_value: AbstractValue,
        field_path: tuple[str, ...],
        env: TypeEnv,
    ) -> AbstractValue | None:
        field_storage_type = (
            # Cross-responsibility host contract.
            self._field_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_value_field = (
            # Cross-responsibility host contract.
            self._lookup_value_field  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if not field_path:
            return receiver_value
        current = receiver_value
        for field_name in field_path:
            storage_type = field_storage_type(current, field_name)
            field_value = lookup_value_field(current, field_name, env, storage_type)
            if field_value is None:
                field_value = AbstractValue.from_type_set(
                    TypeSet.from_iterable(annotation_members(storage_type)),
                    storage_type=storage_type,
                    origin=f"field {field_name}",
                )
            current = field_value
        return current

    def _contained_field_storage_type(
        self: _FieldValuesHost,
        receiver_value: AbstractValue,
        field_name: str,
        *,
        fallback_storage: str | None = None,
    ) -> str:
        contained_object_owner_value = (
            # Cross-responsibility host contract.
            self._contained_object_owner_value  # pyright: ignore[reportPrivateUsage]
        )
        field_storage_type = (
            # Cross-responsibility host contract.
            self._field_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        owner = contained_object_owner_value(receiver_value)
        if owner is None:
            return fallback_storage or "unknown"
        try:
            return field_storage_type(owner, field_name)
        except TypeFlowError:
            return fallback_storage or "unknown"

    def _contained_object_owner_value(
        self: _FieldValuesHost, receiver_value: AbstractValue
    ) -> AbstractValue | None:
        single_container_element_storage = (
            # Cross-responsibility host contract.
            self._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
        )
        dict_receiver_key_value_types = (
            # Cross-responsibility host contract.
            self._dict_receiver_key_value_types  # pyright: ignore[reportPrivateUsage]
        )
        if receiver_value.type_set.is_top or receiver_value.type_set.is_bottom:
            return None
        members: list[TypeKey] = []
        for typ in receiver_value.type_set.members:
            if (
                typ.kind
                in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY, TypeKind.SET}
                and typ.args
            ):
                storage = single_container_element_storage(
                    receiver_value, typ.kind
                ) or str(typ.args[0])
                members.extend(type_members_from_storage_type(storage))
            elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                _, value_type = dict_receiver_key_value_types(receiver_value, typ)
                members.extend(type_members_from_storage_type(value_type))
            elif typ.kind == TypeKind.TUPLE:
                members.extend(typ.args)
        if not members:
            return None
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(members),
            storage_type=TypeSet.from_iterable(members).to_storage_type(),
            object_ids=receiver_value.contained_object_ids,
            origin="contained field owner",
        )

    def _lookup_contained_value_field(
        self: _FieldValuesHost,
        receiver_value: AbstractValue,
        field_name: str,
        env: TypeEnv,
        storage_type: str,
    ) -> AbstractValue | None:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if not receiver_value.contained_object_ids:
            return None
        possible_facts = env.possible_field_facts()
        result = AbstractValue.bottom()
        missing = False
        for object_id in sorted(receiver_value.contained_object_ids):
            key = (object_id, field_name)
            value = possible_facts.get(key)
            if value is None:
                missing = True
                continue
            result = result.join(value, max_members=self.max_variant_members)
            if key not in env.field_facts:
                missing = True
        if result.type_set.is_bottom:
            return None
        if missing:
            fallback = AbstractValue.from_type_set(
                TypeSet.from_iterable(annotation_members(storage_type)),
                storage_type=storage_type,
                origin=f"contained field {field_name}",
            )
            result = result.join(fallback, max_members=self.max_variant_members)
        return result

    def _possible_value_field(
        self: _FieldValuesHost,
        receiver_value: AbstractValue,
        field_name: str,
        env: TypeEnv,
    ) -> AbstractValue | None:
        if not receiver_value.object_ids:
            return None
        result = AbstractValue.bottom()
        for object_id in sorted(receiver_value.object_ids):
            value = env.possible_field_facts().get((object_id, field_name))
            if value is None:
                continue
            result = result.join(value, max_members=self.max_variant_members)
        if result.type_set.is_bottom:
            return None
        return result

    def _infer_method_call(
        self: _FieldValuesHost, expr: MethodCall, env: TypeEnv
    ) -> AbstractValue:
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
        method_call_surface_receiver = (
            # Cross-responsibility host contract.
            self._method_call_surface_receiver  # pyright: ignore[reportPrivateUsage]
        )
        infer_method_call_named = (
            # Cross-responsibility host contract.
            self._infer_method_call_named  # pyright: ignore[reportPrivateUsage]
        )
        infer_method_call_with_values = (
            # Cross-responsibility host contract.
            self._infer_method_call_with_values  # pyright: ignore[reportPrivateUsage]
        )
        has_cref_receiver = (
            # Cross-responsibility host contract.
            self._has_cref_receiver  # pyright: ignore[reportPrivateUsage]
        )
        receiver_value = self.infer_expr(expr.receiver, env)
        args, arg_exprs = infer_call_args_and_exprs(expr.args, env)
        kwargs = tuple(
            (name, self.infer_expr(value, env)) for name, value in expr.kwargs
        )
        kwarg_exprs = tuple(expr.kwargs)
        kwargs = (*kwargs, *infer_kwarg_unpacks(expr.kwarg_unpacks, env))
        kwarg_exprs = (*kwarg_exprs, *kwarg_unpack_exprs(expr.kwarg_unpacks, env))
        if receiver_value.type_set.is_top:
            return AbstractValue.unknown(origin=f"method {expr.method_name}")
        call_receiver = method_call_surface_receiver(
            receiver_value, env, expr.method_name
        )
        if kwargs:
            return infer_method_call_named(
                expr,
                call_receiver,
                args,
                kwargs,
                env,
                tuple(arg_exprs),
                kwarg_exprs,
                readonly_receiver=has_cref_receiver(receiver_value),
                call_site=f"method:{id(expr)}",
            )
        return infer_method_call_with_values(
            expr,
            call_receiver,
            args,
            env,
            tuple(arg_exprs),
            readonly_receiver=has_cref_receiver(receiver_value),
            call_site=f"method:{id(expr)}",
        )
