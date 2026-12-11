"""TypeFlow generic function specialization responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, TypeVar, cast

__all__ = ["FunctionSpecialization"]

from dataclasses import (
    fields as dataclass_fields,
)
from dataclasses import (
    is_dataclass,
    replace,
)

from typeflow.domain import (
    AbstractValue,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import (
    FunctionDef,
    FunctionParam,
)
from typeflow.type_key_analysis import type_key_contains_named_generic
from typeflow.types import (
    TypeAliasResolver,
    TypeKey,
    TypeKind,
    parse_type,
)

_WriteKey = TypeVar("_WriteKey")


class _FunctionSpecializationHost(Protocol):
    """Minimal host collaboration contract required for generic function specialization."""

    type_resolver: TypeAliasResolver
    current_module: str | None
    _resolve_import_alias_type: Callable[[TypeKey], TypeKey]
    _check_hashable_type: Callable[[TypeKey, str], None]
    _annotation_members: Callable[[str], tuple[TypeKey, ...]]
    _type_assignable_to: Callable[[TypeKey, TypeKey], bool]
    _bind_generic_annotation: Callable[..., bool]
    _substitute_annotation: Callable[[str | None, dict[str, str]], str | None]
    _type_set_assignable_to: Callable[[TypeSet, str], bool]

    def _effective_param_annotation(
        self, param: FunctionParam, arg: AbstractValue
    ) -> str | None: ...

    def _coerce_empty_unknown_dict_to_declared_storage(
        self, annotation: str, arg: AbstractValue
    ) -> AbstractValue | None: ...

    def _coerce_ref_param_upcast(
        self, arg: AbstractValue, expected: str
    ) -> AbstractValue | None: ...

    def _ref_type_param_upcastable(
        self, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool: ...

    def _specialize_function(
        self, function: FunctionDef, args: list[AbstractValue]
    ) -> FunctionDef: ...

    def _specialize_function_in_current_module(
        self, function: FunctionDef, args: list[AbstractValue]
    ) -> FunctionDef: ...

    def _generic_storage_bindings_with_defaults(
        self, function: FunctionDef, bindings: dict[str, TypeSet]
    ) -> dict[str, str]: ...

    def _check_generic_default_bounds(
        self, function: FunctionDef, storage_bindings: dict[str, str]
    ) -> None: ...

    def _substitute_declared_field_write_annotations(
        self, writes: dict[tuple[int, str], str], bindings: dict[str, str]
    ) -> dict[tuple[int, str], str]: ...

    def _substitute_declared_global_write_annotations(
        self, writes: dict[str, str], bindings: dict[str, str]
    ) -> dict[str, str]: ...

    def _substitute_declared_index_write_annotations(
        self, writes: dict[tuple[int, object], str], bindings: dict[str, str]
    ) -> dict[tuple[int, object], str]: ...

    def _substitute_declared_write_annotations(
        self, writes: dict[_WriteKey, str], bindings: dict[str, str]
    ) -> dict[_WriteKey, str]: ...

    def _substitute_declared_return_field_specs(
        self, writes: dict[str, object], bindings: dict[str, str]
    ) -> dict[str, object]: ...

    def _substitute_declared_return_field_spec(
        self, spec: object, bindings: dict[str, str]
    ) -> object: ...

    def _substitute_ir_type_annotations(
        self, value: object, bindings: dict[str, str]
    ) -> object: ...

    def _annotation_contains_generic(
        self, annotation: str, type_params: set[str]
    ) -> bool: ...

    def _build_specialized_function(
        self, function: FunctionDef, storage_bindings: dict[str, str]
    ) -> FunctionDef: ...


class FunctionSpecialization:
    """Bind generic parameters and generate a specialized function with declaration metadata."""

    current_module: str | None = None

    def _effective_param_annotation(
        self: _FunctionSpecializationHost, param: FunctionParam, arg: AbstractValue
    ) -> str | None:
        if param.annotation is None:
            return None
        if param.is_args:
            try:
                pattern = parse_type(param.annotation)
            except ValueError:
                pattern = None
            if pattern is not None and pattern.kind == TypeKind.TUPLE:
                return param.annotation
            entries: tuple[object, ...] = (
                cast(tuple[object, ...], arg.const_value)
                if isinstance(arg.const_value, tuple)
                else ()
            )
            return "tuple[" + ", ".join(param.annotation for _ in entries) + "]"
        if param.is_kwargs:
            try:
                pattern = parse_type(param.annotation)
            except ValueError:
                pattern = None
            if pattern is not None and pattern.kind == TypeKind.DICT:
                return param.annotation
            return f"dict[str, {param.annotation}]"
        return param.annotation

    def _coerce_empty_unknown_dict_to_declared_storage(
        self: _FunctionSpecializationHost,
        annotation: str,
        arg: AbstractValue,
    ) -> AbstractValue | None:
        resolve_import_alias_type = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_type  # pyright: ignore[reportPrivateUsage]
        )
        check_hashable_type = (
            # Cross-responsibility host contract.
            self._check_hashable_type  # pyright: ignore[reportPrivateUsage]
        )
        if arg.const_value != ():
            return None
        if (
            arg.type_set.is_top
            or arg.type_set.is_bottom
            or len(arg.type_set.members) != 1
        ):
            return None
        actual = next(iter(arg.type_set.members))
        if actual.kind != TypeKind.DICT or len(actual.args) != 2:
            return None
        if actual.args != (parse_type("unknown"), parse_type("unknown")):
            return None
        try:
            target = resolve_import_alias_type(
                self.type_resolver.resolve(annotation, module=self.current_module)
            )
        except (TypeFlowError, ValueError):
            return None
        if target.kind != TypeKind.DICT or len(target.args) != 2:
            return None
        check_hashable_type(target.args[0], "dict key")
        return replace(
            AbstractValue.from_type_set(
                TypeSet.of(target),
                storage_type=str(target),
                object_ids=arg.object_ids,
                contained_object_ids=arg.contained_object_ids,
                ref_targets=arg.ref_targets,
                borrow_targets=arg.borrow_targets,
                lvalue_targets=arg.lvalue_targets,
                local_ref_targets=arg.local_ref_targets,
                param_ref_targets=arg.param_ref_targets,
                callable_ids=arg.callable_ids,
                origin="empty dict context",
            ),
            const_value=(),
        )

    def _coerce_ref_param_upcast(
        self: _FunctionSpecializationHost, arg: AbstractValue, expected: str
    ) -> AbstractValue | None:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        ref_type_param_upcastable = (
            # Cross-responsibility host contract.
            self._ref_type_param_upcastable  # pyright: ignore[reportPrivateUsage]
        )
        expected_members = annotation_members(expected)
        if len(expected_members) != 1:
            return None
        expected_type = expected_members[0]
        if (
            expected_type.kind not in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF}
            or not expected_type.args
        ):
            return None
        if arg.type_set.is_top or arg.type_set.is_bottom:
            return None
        if not all(
            ref_type_param_upcastable(member, expected_type)
            for member in arg.type_set.members
        ):
            return None
        coerced = AbstractValue.from_type_set(
            TypeSet.of(expected_type),
            storage_type=expected,
            object_ids=arg.object_ids,
            contained_object_ids=arg.contained_object_ids,
            ref_targets=arg.ref_targets,
            borrow_targets=arg.borrow_targets,
            lvalue_targets=arg.lvalue_targets,
            local_ref_targets=arg.local_ref_targets,
            param_ref_targets=arg.param_ref_targets,
            callable_ids=arg.callable_ids,
            origin=f"ref param upcast {expected}",
        )
        return replace(coerced, const_value=arg.const_value)

    def _ref_type_param_upcastable(
        self: _FunctionSpecializationHost,
        actual_type: TypeKey,
        expected_type: TypeKey,
    ) -> bool:
        if (
            actual_type.kind != expected_type.kind
            or not actual_type.args
            or not expected_type.args
        ):
            return False
        actual_inner = actual_type.args[0]
        expected_inner = expected_type.args[0]
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        return type_assignable_to(actual_inner, expected_inner)

    def _specialize_function(
        self: _FunctionSpecializationHost,
        function: FunctionDef,
        args: list[AbstractValue],
    ) -> FunctionDef:
        specialize_function_in_current_module = (
            # Cross-responsibility host contract.
            self._specialize_function_in_current_module  # pyright: ignore[reportPrivateUsage]
        )
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            return specialize_function_in_current_module(function, args)
        finally:
            self.current_module = previous_module

    def _build_specialized_function(
        self: _FunctionSpecializationHost,
        function: FunctionDef,
        storage_bindings: dict[str, str],
    ) -> FunctionDef:
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        substitute_ir_type_annotations = (
            # Cross-responsibility host contract.
            self._substitute_ir_type_annotations  # pyright: ignore[reportPrivateUsage]
        )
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
        params = tuple(
            replace(
                param,
                annotation=substitute_annotation(param.annotation, storage_bindings),
            )
            for param in function.params
        )
        return_annotation = substitute_annotation(
            function.return_annotation, storage_bindings
        )
        body = tuple(
            substitute_ir_type_annotations(stmt, storage_bindings)
            for stmt in function.body
        )
        return replace(
            function,
            params=params,
            body=body,
            return_annotation=return_annotation,
            type_params=(),
            generic_bindings=storage_bindings,
            declared_param_field_writes=substitute_declared_field_write_annotations(
                function.declared_param_field_writes, storage_bindings
            ),
            declared_maybe_param_field_writes=substitute_declared_field_write_annotations(
                function.declared_maybe_param_field_writes, storage_bindings
            ),
            declared_param_index_writes=substitute_declared_index_write_annotations(
                function.declared_param_index_writes, storage_bindings
            ),
            declared_maybe_param_index_writes=substitute_declared_index_write_annotations(
                function.declared_maybe_param_index_writes, storage_bindings
            ),
            declared_param_field_index_writes=substitute_declared_write_annotations(
                function.declared_param_field_index_writes, storage_bindings
            ),
            declared_maybe_param_field_index_writes=substitute_declared_write_annotations(
                function.declared_maybe_param_field_index_writes, storage_bindings
            ),
            declared_param_index_field_writes=substitute_declared_write_annotations(
                function.declared_param_index_field_writes, storage_bindings
            ),
            declared_maybe_param_index_field_writes=substitute_declared_write_annotations(
                function.declared_maybe_param_index_field_writes, storage_bindings
            ),
            declared_param_field_index_field_writes=substitute_declared_write_annotations(
                function.declared_param_field_index_field_writes, storage_bindings
            ),
            declared_maybe_param_field_index_field_writes=substitute_declared_write_annotations(
                function.declared_maybe_param_field_index_field_writes, storage_bindings
            ),
            declared_param_contained_field_writes=substitute_declared_field_write_annotations(
                function.declared_param_contained_field_writes, storage_bindings
            ),
            declared_maybe_param_contained_field_writes=substitute_declared_field_write_annotations(
                function.declared_maybe_param_contained_field_writes, storage_bindings
            ),
            declared_return_field_writes=substitute_declared_return_field_specs(
                function.declared_return_field_writes, storage_bindings
            ),
            declared_maybe_return_field_writes=substitute_declared_return_field_specs(
                function.declared_maybe_return_field_writes, storage_bindings
            ),
            declared_global_writes=substitute_declared_global_write_annotations(
                function.declared_global_writes, storage_bindings
            ),
            declared_maybe_global_writes=substitute_declared_global_write_annotations(
                function.declared_maybe_global_writes, storage_bindings
            ),
        )

    def _specialize_function_in_current_module(
        self: _FunctionSpecializationHost,
        function: FunctionDef,
        args: list[AbstractValue],
    ) -> FunctionDef:
        effective_param_annotation = (
            # Cross-responsibility host contract.
            self._effective_param_annotation  # pyright: ignore[reportPrivateUsage]
        )
        resolve_import_alias_type = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_type  # pyright: ignore[reportPrivateUsage]
        )
        bind_generic_annotation = (
            # Cross-responsibility host contract.
            self._bind_generic_annotation  # pyright: ignore[reportPrivateUsage]
        )
        generic_storage_bindings_with_defaults = (
            # Cross-responsibility host contract.
            self._generic_storage_bindings_with_defaults  # pyright: ignore[reportPrivateUsage]
        )
        check_generic_default_bounds = (
            # Cross-responsibility host contract.
            self._check_generic_default_bounds  # pyright: ignore[reportPrivateUsage]
        )
        if not function.type_params:
            return function
        type_params = set(function.type_params)
        bindings: dict[str, TypeSet] = {}
        for param, arg in zip(function.params, args, strict=True):
            param_annotation = effective_param_annotation(param, arg)
            if param_annotation is None:
                continue
            pattern = resolve_import_alias_type(
                self.type_resolver.resolve(param_annotation, module=self.current_module)
            )
            _ = bind_generic_annotation(pattern, arg.type_set, type_params, bindings)
        storage_bindings = generic_storage_bindings_with_defaults(function, bindings)
        if not storage_bindings:
            return function
        check_generic_default_bounds(function, storage_bindings)
        build_specialized_function = (
            # Narrow-responsibility collaborator
            self._build_specialized_function  # pyright: ignore[reportPrivateUsage]
        )
        return build_specialized_function(function, storage_bindings)

    def _generic_storage_bindings_with_defaults(
        self: _FunctionSpecializationHost,
        function: FunctionDef,
        bindings: dict[str, TypeSet],
    ) -> dict[str, str]:
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        storage_bindings = {
            name: binding.to_storage_type() for name, binding in bindings.items()
        }
        for name in function.type_params:
            if name in storage_bindings:
                continue
            default = function.type_param_defaults.get(name)
            if default is None:
                continue
            storage_bindings[name] = (
                substitute_annotation(default, storage_bindings) or default
            )
        return storage_bindings

    def _check_generic_default_bounds(
        self: _FunctionSpecializationHost,
        function: FunctionDef,
        storage_bindings: dict[str, str],
    ) -> None:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        for generic_name, bound in function.type_param_bounds.items():
            binding = storage_bindings.get(generic_name)
            if binding is None:
                continue
            binding_set = TypeSet.from_iterable(annotation_members(binding))
            if not type_set_assignable_to(binding_set, bound):
                raise TypeFlowError(
                    f"generic default {generic_name}={binding} does not satisfy bound {bound}"
                )

    def _substitute_declared_field_write_annotations(
        self: _FunctionSpecializationHost,
        writes: dict[tuple[int, str], str],
        bindings: dict[str, str],
    ) -> dict[tuple[int, str], str]:
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        return {
            key: substitute_annotation(annotation, bindings) or annotation
            for key, annotation in writes.items()
        }

    def _substitute_declared_global_write_annotations(
        self: _FunctionSpecializationHost,
        writes: dict[str, str],
        bindings: dict[str, str],
    ) -> dict[str, str]:
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        return {
            name: substitute_annotation(annotation, bindings) or annotation
            for name, annotation in writes.items()
        }

    def _substitute_declared_index_write_annotations(
        self: _FunctionSpecializationHost,
        writes: dict[tuple[int, object], str],
        bindings: dict[str, str],
    ) -> dict[tuple[int, object], str]:
        substitute_declared_write_annotations = (
            # Cross-responsibility host contract.
            self._substitute_declared_write_annotations  # pyright: ignore[reportPrivateUsage]
        )
        return substitute_declared_write_annotations(writes, bindings)

    def _substitute_declared_write_annotations(
        self: _FunctionSpecializationHost,
        writes: dict[object, str],
        bindings: dict[str, str],
    ) -> dict[object, str]:
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        return {
            key: substitute_annotation(annotation, bindings) or annotation
            for key, annotation in writes.items()
        }

    def _substitute_declared_return_field_specs(
        self: _FunctionSpecializationHost,
        writes: dict[str, object],
        bindings: dict[str, str],
    ) -> dict[str, object]:
        substitute_declared_return_field_spec = (
            # Cross-responsibility host contract.
            self._substitute_declared_return_field_spec  # pyright: ignore[reportPrivateUsage]
        )
        return {
            field_name: substitute_declared_return_field_spec(spec, bindings)
            for field_name, spec in writes.items()
        }

    def _substitute_declared_return_field_spec(
        self: _FunctionSpecializationHost, spec: object, bindings: dict[str, str]
    ) -> object:
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        substitute_declared_return_field_specs = (
            # Cross-responsibility host contract.
            self._substitute_declared_return_field_specs  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(spec, str):
            return substitute_annotation(spec, bindings) or spec
        if not isinstance(spec, dict):
            return spec
        result = cast(dict[str, object], spec).copy()
        for key in ("annotation", "type"):
            value = result.get(key)
            if isinstance(value, str):
                result[key] = substitute_annotation(value, bindings) or value
        for key in ("fields", "field_writes", "return_field_writes"):
            nested = result.get(key)
            if isinstance(nested, dict):
                result[key] = substitute_declared_return_field_specs(
                    cast(dict[str, object], nested), bindings
                )
        return result

    def _substitute_ir_type_annotations(
        self: _FunctionSpecializationHost, value: object, bindings: dict[str, str]
    ) -> object:
        substitute_ir_type_annotations = (
            # Cross-responsibility host contract.
            self._substitute_ir_type_annotations  # pyright: ignore[reportPrivateUsage]
        )
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        type_fields = {
            "annotation",
            "binding_annotation",
            "class_name",
            "element_type",
            "return_annotation",
            "target_type",
            "type_name",
            "variant_type",
        }
        if isinstance(value, str):
            return value
        if isinstance(value, tuple):
            return tuple(
                substitute_ir_type_annotations(item, bindings)
                for item in cast(tuple[object, ...], value)
            )
        if isinstance(value, list):
            return [
                substitute_ir_type_annotations(item, bindings)
                for item in cast(list[object], value)
            ]
        if not is_dataclass(value):
            return value
        updates: dict[str, object] = {}
        for item in dataclass_fields(value):
            current = cast(object, getattr(value, item.name))
            if item.name in type_fields and isinstance(current, str):
                updates[item.name] = substitute_annotation(current, bindings) or current
            else:
                updated = substitute_ir_type_annotations(current, bindings)
                if updated is not current:
                    updates[item.name] = updated
        if updates:
            # Upstream contract already narrowed
            return cast(object, replace(value, **updates))  # pyright: ignore[reportArgumentType]
        return value

    def _annotation_contains_generic(
        self: _FunctionSpecializationHost, annotation: str, type_params: set[str]
    ) -> bool:
        resolve_import_alias_type = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_type  # pyright: ignore[reportPrivateUsage]
        )
        resolved = self.type_resolver.resolve(annotation, module=self.current_module)
        type_key = resolve_import_alias_type(resolved)
        return bool(type_key_contains_named_generic(type_key, type_params))
