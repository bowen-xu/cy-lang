"""TypeFlow generic function specialization responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, TypeVar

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
    """generic function specialization 所需的最小宿主协作契约。"""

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


class FunctionSpecialization:
    """绑定泛型参数并生成带声明 metadata 的特化函数。"""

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
            entries = arg.const_value if isinstance(arg.const_value, tuple) else ()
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
            target = self._resolve_import_alias_type(
                self.type_resolver.resolve(annotation, module=self.current_module)
            )
        except (TypeFlowError, ValueError):
            return None
        if target.kind != TypeKind.DICT or len(target.args) != 2:
            return None
        self._check_hashable_type(target.args[0], "dict key")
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
        expected_members = self._annotation_members(expected)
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
            self._ref_type_param_upcastable(member, expected_type)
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
        return self._type_assignable_to(actual_inner, expected_inner)

    def _specialize_function(
        self: _FunctionSpecializationHost,
        function: FunctionDef,
        args: list[AbstractValue],
    ) -> FunctionDef:
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
        try:
            return self._specialize_function_in_current_module(function, args)
        finally:
            self.current_module = previous_module

    def _specialize_function_in_current_module(
        self: _FunctionSpecializationHost,
        function: FunctionDef,
        args: list[AbstractValue],
    ) -> FunctionDef:
        if not function.type_params:
            return function
        type_params = set(function.type_params)
        bindings: dict[str, TypeSet] = {}
        for param, arg in zip(function.params, args, strict=True):
            param_annotation = self._effective_param_annotation(param, arg)
            if param_annotation is None:
                continue
            pattern = self._resolve_import_alias_type(
                self.type_resolver.resolve(param_annotation, module=self.current_module)
            )
            self._bind_generic_annotation(pattern, arg.type_set, type_params, bindings)
        storage_bindings = self._generic_storage_bindings_with_defaults(
            function, bindings
        )
        if not storage_bindings:
            return function
        self._check_generic_default_bounds(function, storage_bindings)
        params = tuple(
            replace(
                param,
                annotation=self._substitute_annotation(
                    param.annotation, storage_bindings
                ),
            )
            for param in function.params
        )
        return_annotation = self._substitute_annotation(
            function.return_annotation, storage_bindings
        )
        body = tuple(
            self._substitute_ir_type_annotations(stmt, storage_bindings)
            for stmt in function.body
        )
        return replace(
            function,
            params=params,
            body=body,
            return_annotation=return_annotation,
            type_params=(),
            generic_bindings=storage_bindings,
            declared_param_field_writes=self._substitute_declared_field_write_annotations(
                function.declared_param_field_writes,
                storage_bindings,
            ),
            declared_maybe_param_field_writes=self._substitute_declared_field_write_annotations(
                function.declared_maybe_param_field_writes,
                storage_bindings,
            ),
            declared_param_index_writes=self._substitute_declared_index_write_annotations(
                function.declared_param_index_writes,
                storage_bindings,
            ),
            declared_maybe_param_index_writes=self._substitute_declared_index_write_annotations(
                function.declared_maybe_param_index_writes,
                storage_bindings,
            ),
            declared_param_field_index_writes=self._substitute_declared_write_annotations(
                function.declared_param_field_index_writes,
                storage_bindings,
            ),
            declared_maybe_param_field_index_writes=self._substitute_declared_write_annotations(
                function.declared_maybe_param_field_index_writes,
                storage_bindings,
            ),
            declared_param_index_field_writes=self._substitute_declared_write_annotations(
                function.declared_param_index_field_writes,
                storage_bindings,
            ),
            declared_maybe_param_index_field_writes=self._substitute_declared_write_annotations(
                function.declared_maybe_param_index_field_writes,
                storage_bindings,
            ),
            declared_param_field_index_field_writes=self._substitute_declared_write_annotations(
                function.declared_param_field_index_field_writes,
                storage_bindings,
            ),
            declared_maybe_param_field_index_field_writes=(
                self._substitute_declared_write_annotations(
                    function.declared_maybe_param_field_index_field_writes,
                    storage_bindings,
                )
            ),
            declared_param_contained_field_writes=self._substitute_declared_field_write_annotations(
                function.declared_param_contained_field_writes,
                storage_bindings,
            ),
            declared_maybe_param_contained_field_writes=(
                self._substitute_declared_field_write_annotations(
                    function.declared_maybe_param_contained_field_writes,
                    storage_bindings,
                )
            ),
            declared_return_field_writes=self._substitute_declared_return_field_specs(
                function.declared_return_field_writes,
                storage_bindings,
            ),
            declared_maybe_return_field_writes=self._substitute_declared_return_field_specs(
                function.declared_maybe_return_field_writes,
                storage_bindings,
            ),
            declared_global_writes=self._substitute_declared_global_write_annotations(
                function.declared_global_writes,
                storage_bindings,
            ),
            declared_maybe_global_writes=self._substitute_declared_global_write_annotations(
                function.declared_maybe_global_writes,
                storage_bindings,
            ),
        )

    def _generic_storage_bindings_with_defaults(
        self: _FunctionSpecializationHost,
        function: FunctionDef,
        bindings: dict[str, TypeSet],
    ) -> dict[str, str]:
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
                self._substitute_annotation(default, storage_bindings) or default
            )
        return storage_bindings

    def _check_generic_default_bounds(
        self: _FunctionSpecializationHost,
        function: FunctionDef,
        storage_bindings: dict[str, str],
    ) -> None:
        for generic_name, bound in function.type_param_bounds.items():
            binding = storage_bindings.get(generic_name)
            if binding is None:
                continue
            binding_set = TypeSet.from_iterable(self._annotation_members(binding))
            if not self._type_set_assignable_to(binding_set, bound):
                raise TypeFlowError(
                    f"generic default {generic_name}={binding} does not satisfy bound {bound}"
                )

    def _substitute_declared_field_write_annotations(
        self: _FunctionSpecializationHost,
        writes: dict[tuple[int, str], str],
        bindings: dict[str, str],
    ) -> dict[tuple[int, str], str]:
        return {
            key: self._substitute_annotation(annotation, bindings) or annotation
            for key, annotation in writes.items()
        }

    def _substitute_declared_global_write_annotations(
        self: _FunctionSpecializationHost,
        writes: dict[str, str],
        bindings: dict[str, str],
    ) -> dict[str, str]:
        return {
            name: self._substitute_annotation(annotation, bindings) or annotation
            for name, annotation in writes.items()
        }

    def _substitute_declared_index_write_annotations(
        self: _FunctionSpecializationHost,
        writes: dict[tuple[int, object], str],
        bindings: dict[str, str],
    ) -> dict[tuple[int, object], str]:
        return self._substitute_declared_write_annotations(writes, bindings)

    def _substitute_declared_write_annotations(
        self: _FunctionSpecializationHost,
        writes: dict[object, str],
        bindings: dict[str, str],
    ) -> dict[object, str]:
        return {
            key: self._substitute_annotation(annotation, bindings) or annotation
            for key, annotation in writes.items()
        }

    def _substitute_declared_return_field_specs(
        self: _FunctionSpecializationHost,
        writes: dict[str, object],
        bindings: dict[str, str],
    ) -> dict[str, object]:
        return {
            field_name: self._substitute_declared_return_field_spec(spec, bindings)
            for field_name, spec in writes.items()
        }

    def _substitute_declared_return_field_spec(
        self: _FunctionSpecializationHost, spec: object, bindings: dict[str, str]
    ) -> object:
        if isinstance(spec, str):
            return self._substitute_annotation(spec, bindings) or spec
        if not isinstance(spec, dict):
            return spec
        result = dict(spec)
        for key in ("annotation", "type"):
            value = result.get(key)
            if isinstance(value, str):
                result[key] = self._substitute_annotation(value, bindings) or value
        for key in ("fields", "field_writes", "return_field_writes"):
            nested = result.get(key)
            if isinstance(nested, dict):
                result[key] = self._substitute_declared_return_field_specs(
                    nested, bindings
                )
        return result

    def _substitute_ir_type_annotations(
        self: _FunctionSpecializationHost, value: object, bindings: dict[str, str]
    ) -> object:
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
                self._substitute_ir_type_annotations(item, bindings) for item in value
            )
        if isinstance(value, list):
            return [
                self._substitute_ir_type_annotations(item, bindings) for item in value
            ]
        if not is_dataclass(value):
            return value
        updates: dict[str, object] = {}
        for item in dataclass_fields(value):
            current = getattr(value, item.name)
            if item.name in type_fields and isinstance(current, str):
                updates[item.name] = (
                    self._substitute_annotation(current, bindings) or current
                )
            else:
                updated = self._substitute_ir_type_annotations(current, bindings)
                if updated is not current:
                    updates[item.name] = updated
        # pyright: ignore[reportArgumentType] - dataclasses.is_dataclass 已在运行时完成判定，
        # 但递归 object 类型无法向静态分析器保留具体 dataclass 实例类型。
        # pyright: ignore[reportArgumentType] — metadata 字段由上游 specialization contract 收窄。
        return replace(value, **updates) if updates else value

    def _annotation_contains_generic(
        self: _FunctionSpecializationHost, annotation: str, type_params: set[str]
    ) -> bool:
        return type_key_contains_named_generic(
            self._resolve_import_alias_type(
                self.type_resolver.resolve(annotation, module=self.current_module)
            ),
            type_params,
        )
