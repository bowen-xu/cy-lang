"""TypeFlow literal, pattern, and hashability responsibilities."""

from __future__ import annotations

__all__ = ["LiteralPatternAnalysis"]

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol, cast

from typeflow.classes import ClassDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_helpers import (
    is_static_dict_key,
    join_static_set_entries,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.match_pattern_analysis import match_pattern_has_binding
from typeflow.model import (
    ArrayLiteral,
    DictLiteral,
    Expr,
    FieldAccess,
    IndexAccess,
    ListLiteral,
    Literal,
    MatchPattern,
    SetLiteral,
    TupleLiteral,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _LiteralPatternHost(Protocol):
    """Minimal host collaboration contract required for literal/pattern analysis."""

    max_variant_members: int

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        """Infer abstract expression values needed for literal/pattern analysis."""

        ...

    def _tuple_pattern_bound_elements(
        self, type_set: TypeSet, elements: tuple[MatchPattern, ...]
    ) -> tuple[tuple[int, MatchPattern], ...]: ...

    def _class_pattern_fields_for_value(
        self, type_set: TypeSet, pattern: MatchPattern
    ) -> tuple[tuple[str, MatchPattern], ...]: ...

    def _narrow_type_set_to_annotation(
        self, actual: TypeSet, expected: str
    ) -> TypeSet: ...

    def _literal_pattern_matching_type_set(
        self, subject: TypeSet, literal: AbstractValue
    ) -> TypeSet: ...

    def _class_pattern_matching_type_set(
        self, type_set: TypeSet, pattern: MatchPattern
    ) -> TypeSet: ...

    def _tuple_pattern_matching_type_set(
        self, type_set: TypeSet, elements: tuple[MatchPattern, ...]
    ) -> TypeSet: ...

    def _tuple_runtime_const(self, receiver: AbstractValue) -> object: ...

    def _static_tuple_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _tuple_pattern_rest_indices(
        self, tuple_len: int, elements: tuple[MatchPattern, ...]
    ) -> tuple[int, ...] | None: ...

    def _container_site_id(self, expr: Expr, prefix: str) -> str: ...

    def _resolve_annotation(self, annotation: str | None) -> str | None: ...

    def _check_assignable(self, expected: str, actual: AbstractValue) -> None: ...

    def _primitive_zero_const(self, typ: TypeKey) -> object: ...

    def _tuple_const_from_values(self, values: Iterable[AbstractValue]) -> object: ...

    def _check_type_key_class_bounds(self, typ: TypeKey) -> None: ...

    def _lookup_class_by_name(
        self, name: str, module: str | None = None
    ) -> ClassDef | None: ...

    def _lookup_methods(
        self, class_def: ClassDef, method_name: str
    ) -> tuple[FunctionDef, ...]: ...

    def _type_set_assignable_to(self, actual: TypeSet, expected: str) -> bool: ...

    def _narrow_args_for_params(
        self,
        function: FunctionDef,
        args: list[AbstractValue],
        *,
        allow_owned_to_ref: bool = False,
    ) -> list[AbstractValue] | None: ...

    def _type_may_carry_local_ref_target(self, typ: TypeKey) -> bool: ...
    def _bind_match_pattern(
        self, subject: Expr, pattern: MatchPattern, env: TypeEnv
    ) -> TypeEnv: ...
    def _match_bound_value(
        self, value: AbstractValue, pattern: MatchPattern
    ) -> AbstractValue: ...
    def _tuple_rest_bound_value(
        self,
        subject_value: AbstractValue,
        elements: tuple[MatchPattern, ...],
        rest_pattern: MatchPattern,
    ) -> AbstractValue: ...
    def _infer_list_literal(self, expr: ListLiteral, env: TypeEnv) -> AbstractValue: ...
    def _list_literal_from_values(
        self,
        expr: ListLiteral,
        element_values: list[AbstractValue],
        env: TypeEnv | None = None,
    ) -> AbstractValue: ...
    def _infer_array_literal(
        self, expr: ArrayLiteral, env: TypeEnv
    ) -> AbstractValue: ...
    def _array_literal_from_values(
        self,
        expr: ArrayLiteral,
        element_values: tuple[AbstractValue, ...],
        env: TypeEnv | None = None,
    ) -> AbstractValue: ...
    def _static_default_initialized_array_value(
        self, element_type: str
    ) -> AbstractValue | None: ...
    def _infer_set_literal(self, expr: SetLiteral, env: TypeEnv) -> AbstractValue: ...
    def _set_literal_from_values(
        self,
        expr: SetLiteral,
        element_values: list[AbstractValue],
        env: TypeEnv | None = None,
    ) -> AbstractValue: ...
    def _infer_tuple_literal(
        self, expr: TupleLiteral, env: TypeEnv
    ) -> AbstractValue: ...
    def _tuple_literal_from_values(
        self, element_values: list[AbstractValue], env: TypeEnv | None = None
    ) -> AbstractValue: ...
    def _infer_dict_literal(self, expr: DictLiteral, env: TypeEnv) -> AbstractValue: ...
    def _dict_literal_from_values(
        self,
        expr: DictLiteral,
        entries: list[tuple[AbstractValue, AbstractValue]],
        env: TypeEnv | None = None,
    ) -> AbstractValue: ...
    def _check_hashable_value(self, value: AbstractValue, context: str) -> None: ...
    def _check_hashable_type_set(self, type_set: TypeSet, context: str) -> None: ...
    def _check_hashable_type(self, typ: TypeKey, context: str) -> None: ...
    def _check_storage_hashability(self, storage: str | None) -> None: ...
    def _storage_hashability_errors_for_type(self, typ: TypeKey) -> list[str]: ...
    def _hashability_errors_for_type(self, typ: TypeKey, context: str) -> list[str]: ...
    def _class_has_hash_method(self, class_def: ClassDef) -> bool: ...
    def _class_has_eq_method(self, class_def: ClassDef) -> bool: ...
    def _values_local_ref_targets(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...
    def _values_contained_object_ids(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...
    def _dict_view_local_ref_targets(
        self, name: str, entries: Iterable[tuple[object, AbstractValue]]
    ) -> frozenset[str]: ...


class LiteralPatternAnalysis:
    """Handle pattern bindings, literal construction, and container hashability."""

    def _type_may_carry_local_ref_target(
        self: _LiteralPatternHost, typ: TypeKey
    ) -> bool:
        if typ.kind == TypeKind.PRIMITIVE:
            return False
        if typ.kind in {TypeKind.TYPE_OBJECT, TypeKind.NEVER}:
            return False
        return typ.kind != TypeKind.DICT_KEYS

    def _bind_match_pattern(
        self: _LiteralPatternHost, subject: Expr, pattern: MatchPattern, env: TypeEnv
    ) -> TypeEnv:
        match_bound_value = (
            # Cross-responsibility host contract.
            self._match_bound_value  # pyright: ignore[reportPrivateUsage]
        )
        tuple_rest_bound_value = (
            # Cross-responsibility host contract.
            self._tuple_rest_bound_value  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_bound_elements = (
            # Cross-responsibility host contract.
            self._tuple_pattern_bound_elements  # pyright: ignore[reportPrivateUsage]
        )
        bind_match_pattern = (
            # Cross-responsibility host contract.
            self._bind_match_pattern  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_fields_for_value = (
            # Cross-responsibility host contract.
            self._class_pattern_fields_for_value  # pyright: ignore[reportPrivateUsage]
        )
        value = self.infer_expr(subject, env)
        current = env
        if pattern.bind_name is not None:
            bound_value = match_bound_value(value, pattern)
            current = current.assign(pattern.bind_name, bound_value, initialized=True)
        if pattern.kind == "tuple":
            for element in pattern.elements:
                if element.kind == "rest" and element.bind_name is not None:
                    current = current.assign(
                        element.bind_name,
                        tuple_rest_bound_value(value, pattern.elements, element),
                        initialized=True,
                    )
            for index, element in tuple_pattern_bound_elements(
                value.type_set, pattern.elements
            ):
                if match_pattern_has_binding(element):
                    current = bind_match_pattern(
                        IndexAccess(subject, Literal(index)), element, current
                    )
        elif pattern.kind == "class":
            for field_name, field_pattern in class_pattern_fields_for_value(
                value.type_set, pattern
            ):
                if match_pattern_has_binding(field_pattern):
                    current = bind_match_pattern(
                        FieldAccess(subject, field_name), field_pattern, current
                    )
        return current

    def _match_bound_value(
        self: _LiteralPatternHost, value: AbstractValue, pattern: MatchPattern
    ) -> AbstractValue:
        narrow_type_set_to_annotation = (
            # Cross-responsibility host contract.
            self._narrow_type_set_to_annotation  # pyright: ignore[reportPrivateUsage]
        )
        literal_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._literal_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._class_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._tuple_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        if pattern.kind == "type" and pattern.type_name is not None:
            narrowed = narrow_type_set_to_annotation(value.type_set, pattern.type_name)
            if not narrowed.is_bottom:
                return value.with_type_set(
                    narrowed, origin=f"match bind {pattern.bind_name}"
                )
        if pattern.kind == "literal" and pattern.literal is not None:
            literal = self.infer_expr(pattern.literal, TypeEnv())
            if not literal_pattern_matching_type_set(value.type_set, literal).is_bottom:
                return literal
        if pattern.kind == "class":
            narrowed = class_pattern_matching_type_set(value.type_set, pattern)
            if not narrowed.is_bottom:
                return value.with_type_set(
                    narrowed, origin=f"match bind {pattern.bind_name}"
                )
        if pattern.kind == "tuple":
            narrowed = tuple_pattern_matching_type_set(value.type_set, pattern.elements)
            if not narrowed.is_bottom:
                return value.with_type_set(
                    narrowed, origin=f"match bind {pattern.bind_name}"
                )
        if pattern.kind == "rest":
            return value
        return value

    def _tuple_rest_bound_value(
        self: _LiteralPatternHost,
        subject_value: AbstractValue,
        elements: tuple[MatchPattern, ...],
        rest_pattern: MatchPattern,
    ) -> AbstractValue:
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        static_tuple_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_rest_indices = (
            # Cross-responsibility host contract.
            self._tuple_pattern_rest_indices  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        type_may_carry_local_ref_target = (
            # Cross-responsibility host contract.
            self._type_may_carry_local_ref_target  # pyright: ignore[reportPrivateUsage]
        )
        if subject_value.type_set.is_top:
            return AbstractValue.unknown(
                origin=f"match rest bind {rest_pattern.bind_name}"
            )
        result = TypeSet.bottom()
        const_items: list[object] = []
        local_ref_targets: set[str] = set()
        contained_object_ids: set[str] = set()
        runtime_const = tuple_runtime_const(subject_value)
        const_known = runtime_const is not UNKNOWN_CONST
        static_items = static_tuple_entries(subject_value)
        for typ in subject_value.type_set.members:
            if typ.kind != TypeKind.TUPLE:
                continue
            indices = tuple_pattern_rest_indices(len(typ.args), elements)
            if indices is None:
                continue
            rest_element_types = tuple(typ.args[index] for index in indices)
            rest_type = TypeKey(TypeKind.TUPLE, args=rest_element_types)
            result = result.join(
                TypeSet.of(rest_type), max_members=self.max_variant_members
            )
            if static_items is not None and len(static_items) == len(typ.args):
                rest_values = tuple(static_items[index] for index in indices)
                local_ref_targets.update(values_local_ref_targets(rest_values))
                contained_object_ids.update(values_contained_object_ids(rest_values))
            elif any(
                type_may_carry_local_ref_target(element_type)
                for element_type in rest_element_types
            ):
                local_ref_targets.update(subject_value.local_ref_targets)
                contained_object_ids.update(
                    subject_value.object_ids | subject_value.contained_object_ids
                )
            if const_known and isinstance(runtime_const, tuple):
                typed_runtime_const = cast(tuple[object, ...], runtime_const)
                const_items.extend(typed_runtime_const[index] for index in indices)
        value = AbstractValue.from_type_set(
            result,
            local_ref_targets=local_ref_targets,
            contained_object_ids=contained_object_ids,
            origin=f"match rest bind {rest_pattern.bind_name}",
        )
        if const_known and not result.is_top and result.is_singleton:
            value = replace(value, const_value=tuple(const_items))
        return value

    def _infer_list_literal(
        self: _LiteralPatternHost, expr: ListLiteral, env: TypeEnv
    ) -> AbstractValue:
        list_literal_from_values = (
            # Cross-responsibility host contract.
            self._list_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        return list_literal_from_values(
            expr, [self.infer_expr(element, env) for element in expr.elements], env=env
        )

    def _list_literal_from_values(
        self: _LiteralPatternHost,
        expr: ListLiteral,
        element_values: list[AbstractValue],
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        container_site_id = (
            # Cross-responsibility host contract.
            self._container_site_id  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        element_set = TypeSet.bottom()
        for element_value in element_values:
            element_set = element_set.join(
                element_value.type_set, max_members=self.max_variant_members
            )
        element_storage = (
            "unknown"
            if element_set.is_bottom or element_set.is_top
            else element_set.to_storage_type()
        )
        return AbstractValue.of_type(
            f"list[{element_storage}]",
            object_ids=(container_site_id(expr, "list"),),
            local_ref_targets=values_local_ref_targets(element_values, env),
            contained_object_ids=values_contained_object_ids(element_values, env),
            const_value=tuple(element_values),
            origin="list literal",
        )

    def _infer_array_literal(
        self: _LiteralPatternHost, expr: ArrayLiteral, env: TypeEnv
    ) -> AbstractValue:
        array_literal_from_values = (
            # Cross-responsibility host contract.
            self._array_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        element_values = tuple(
            self.infer_expr(element, env) for element in expr.elements
        )
        return array_literal_from_values(expr, element_values, env=env)

    def _array_literal_from_values(
        self: _LiteralPatternHost,
        expr: ArrayLiteral,
        element_values: tuple[AbstractValue, ...],
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        static_default_initialized_array_value = (
            # Cross-responsibility host contract.
            self._static_default_initialized_array_value  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        element_type = resolve_annotation(expr.element_type)
        if element_type is None:
            raise TypeFlowError("array element type must be explicit")
        for value in element_values:
            check_assignable(element_type, value)
        size = expr.size
        if size in {None, "..."}:
            if expr.default_initialized and size == "...":
                raise TypeFlowError(
                    "default-initialized array requires a concrete size"
                )
            size = len(element_values)
        if not isinstance(size, int):
            raise TypeFlowError(
                "array size must be a compile-time integer or inferred from elements"
            )
        if element_values and size != len(element_values):
            raise TypeFlowError(
                f"array initializer length {len(element_values)} does not match size {size}"
            )
        const_value: object = element_values if element_values else UNKNOWN_CONST
        if expr.default_initialized and not element_values:
            default_value = static_default_initialized_array_value(element_type)
            if default_value is not None:
                const_value = tuple(
                    default_value.with_type_set(
                        default_value.type_set, origin="array default item"
                    )
                    for _ in range(size)
                )
        return AbstractValue.of_type(
            f"array[{element_type}, {size}]",
            local_ref_targets=values_local_ref_targets(element_values, env),
            contained_object_ids=values_contained_object_ids(element_values, env),
            const_value=const_value,
            origin="array literal",
        )

    def _static_default_initialized_array_value(
        self: _LiteralPatternHost, element_type: str
    ) -> AbstractValue | None:
        primitive_zero_const = (
            # Cross-responsibility host contract.
            self._primitive_zero_const  # pyright: ignore[reportPrivateUsage]
        )
        typ = parse_type(element_type)
        const_value = primitive_zero_const(typ)
        if const_value is UNKNOWN_CONST:
            return None
        return AbstractValue.of_type(
            element_type, const_value=const_value, origin="array default item"
        )

    def _infer_set_literal(
        self: _LiteralPatternHost, expr: SetLiteral, env: TypeEnv
    ) -> AbstractValue:
        set_literal_from_values = (
            # Cross-responsibility host contract.
            self._set_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        return set_literal_from_values(
            expr, [self.infer_expr(element, env) for element in expr.elements], env=env
        )

    def _set_literal_from_values(
        self: _LiteralPatternHost,
        expr: SetLiteral,
        element_values: list[AbstractValue],
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        check_hashable_value = (
            # Cross-responsibility host contract.
            self._check_hashable_value  # pyright: ignore[reportPrivateUsage]
        )
        container_site_id = (
            # Cross-responsibility host contract.
            self._container_site_id  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        element_set = TypeSet.bottom()
        for element_value in element_values:
            check_hashable_value(element_value, "set element")
            element_set = element_set.join(
                element_value.type_set, max_members=self.max_variant_members
            )
        element_storage = (
            "unknown"
            if element_set.is_bottom or element_set.is_top
            else element_set.to_storage_type()
        )
        static_entries = join_static_set_entries((), tuple(element_values))
        return AbstractValue.of_type(
            f"set[{element_storage}]",
            object_ids=(container_site_id(expr, "set"),),
            local_ref_targets=values_local_ref_targets(element_values, env),
            contained_object_ids=values_contained_object_ids(element_values, env),
            const_value=static_entries,
            origin="set literal",
        )

    def _infer_tuple_literal(
        self: _LiteralPatternHost, expr: TupleLiteral, env: TypeEnv
    ) -> AbstractValue:
        tuple_literal_from_values = (
            # Cross-responsibility host contract.
            self._tuple_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        return tuple_literal_from_values(
            [self.infer_expr(element, env) for element in expr.elements], env=env
        )

    def _tuple_literal_from_values(
        self: _LiteralPatternHost,
        element_values: list[AbstractValue],
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        tuple_const_from_values = (
            # Cross-responsibility host contract.
            self._tuple_const_from_values  # pyright: ignore[reportPrivateUsage]
        )
        element_types = tuple(
            value.type_set.to_storage_type() for value in element_values
        )
        return AbstractValue.of_type(
            f"tuple[{', '.join(element_types)}]",
            local_ref_targets=values_local_ref_targets(element_values, env),
            contained_object_ids=values_contained_object_ids(element_values, env),
            const_value=tuple_const_from_values(element_values),
            origin="tuple literal",
        )

    def _infer_dict_literal(
        self: _LiteralPatternHost, expr: DictLiteral, env: TypeEnv
    ) -> AbstractValue:
        dict_literal_from_values = (
            # Cross-responsibility host contract.
            self._dict_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        return dict_literal_from_values(
            expr,
            [
                (self.infer_expr(key, env), self.infer_expr(value, env))
                for key, value in expr.entries
            ],
            env=env,
        )

    def _dict_literal_from_values(
        self: _LiteralPatternHost,
        expr: DictLiteral,
        entries: list[tuple[AbstractValue, AbstractValue]],
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        check_hashable_value = (
            # Cross-responsibility host contract.
            self._check_hashable_value  # pyright: ignore[reportPrivateUsage]
        )
        container_site_id = (
            # Cross-responsibility host contract.
            self._container_site_id  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        key_set = TypeSet.bottom()
        value_set = TypeSet.bottom()
        const_entries: list[tuple[object, AbstractValue]] = []
        const_is_static_map = True
        for key_value, item_value in entries:
            check_hashable_value(key_value, "dict key")
            key_set = key_set.join(
                key_value.type_set, max_members=self.max_variant_members
            )
            value_set = value_set.join(
                item_value.type_set, max_members=self.max_variant_members
            )
            if is_static_dict_key(key_value.const_value):
                const_entries.append((key_value.const_value, item_value))
            else:
                const_is_static_map = False
        key_storage = (
            "unknown"
            if key_set.is_bottom or key_set.is_top
            else key_set.to_storage_type()
        )
        value_storage = (
            "unknown"
            if value_set.is_bottom or value_set.is_top
            else value_set.to_storage_type()
        )
        const_value = tuple(const_entries) if const_is_static_map else UNKNOWN_CONST
        return AbstractValue.of_type(
            f"dict[{key_storage}, {value_storage}]",
            object_ids=(container_site_id(expr, "dict"),),
            local_ref_targets=values_local_ref_targets(
                [value for pair in entries for value in pair],
                env,
            ),
            contained_object_ids=values_contained_object_ids(
                [value for pair in entries for value in pair],
                env,
            ),
            const_value=const_value,
            origin="dict literal",
        )

    def _check_hashable_value(
        self: _LiteralPatternHost, value: AbstractValue, context: str
    ) -> None:
        hashability_errors_for_type = (
            # Cross-responsibility host contract.
            self._hashability_errors_for_type  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_top:
            return
        invalid: list[str] = []
        for typ in value.type_set.members:
            invalid.extend(hashability_errors_for_type(typ, context))
        if invalid:
            raise TypeFlowError("; ".join(dict.fromkeys(invalid)))

    def _check_hashable_type_set(
        self: _LiteralPatternHost, type_set: TypeSet, context: str
    ) -> None:
        hashability_errors_for_type = (
            # Cross-responsibility host contract.
            self._hashability_errors_for_type  # pyright: ignore[reportPrivateUsage]
        )
        if type_set.is_top:
            return
        invalid: list[str] = []
        for typ in type_set.members:
            invalid.extend(hashability_errors_for_type(typ, context))
        if invalid:
            raise TypeFlowError("; ".join(dict.fromkeys(invalid)))

    def _check_hashable_type(
        self: _LiteralPatternHost, typ: TypeKey, context: str
    ) -> None:
        hashability_errors_for_type = (
            # Cross-responsibility host contract.
            self._hashability_errors_for_type  # pyright: ignore[reportPrivateUsage]
        )
        invalid = hashability_errors_for_type(typ, context)
        if invalid:
            raise TypeFlowError("; ".join(dict.fromkeys(invalid)))

    def _check_storage_hashability(
        self: _LiteralPatternHost, storage: str | None
    ) -> None:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        check_type_key_class_bounds = (
            # Cross-responsibility host contract.
            self._check_type_key_class_bounds  # pyright: ignore[reportPrivateUsage]
        )
        storage_hashability_errors_for_type = (
            # Cross-responsibility host contract.
            self._storage_hashability_errors_for_type  # pyright: ignore[reportPrivateUsage]
        )
        if storage is None:
            return
        resolved = resolve_annotation(storage)
        if resolved is None:
            return
        typ = parse_type(resolved)
        check_type_key_class_bounds(typ)
        invalid = storage_hashability_errors_for_type(typ)
        if invalid:
            raise TypeFlowError("; ".join(dict.fromkeys(invalid)))

    def _storage_hashability_errors_for_type(
        self: _LiteralPatternHost, typ: TypeKey
    ) -> list[str]:
        storage_hashability_errors_for_type = (
            # Cross-responsibility host contract.
            self._storage_hashability_errors_for_type  # pyright: ignore[reportPrivateUsage]
        )
        hashability_errors_for_type = (
            # Cross-responsibility host contract.
            self._hashability_errors_for_type  # pyright: ignore[reportPrivateUsage]
        )
        if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            nested_errors: list[str] = []
            for member in typ.args:
                nested_errors.extend(storage_hashability_errors_for_type(member))
            return nested_errors
        if typ.kind == TypeKind.DICT and len(typ.args) == 2:
            return hashability_errors_for_type(
                typ.args[0], "dict key"
            ) + storage_hashability_errors_for_type(typ.args[1])
        if typ.kind == TypeKind.SET and typ.args:
            return hashability_errors_for_type(typ.args[0], "set element")
        if typ.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.TUPLE,
            TypeKind.ARRAY,
            TypeKind.REF,
            TypeKind.CREF,
            TypeKind.VREF,
        }:
            errors: list[str] = []
            for member in typ.args:
                errors.extend(storage_hashability_errors_for_type(member))
            return errors
        return []

    def _hashability_errors_for_type(
        self: _LiteralPatternHost, typ: TypeKey, context: str
    ) -> list[str]:
        hashability_errors_for_type = (
            # Cross-responsibility host contract.
            self._hashability_errors_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_has_hash_method = (
            # Cross-responsibility host contract.
            self._class_has_hash_method  # pyright: ignore[reportPrivateUsage]
        )
        class_has_eq_method = (
            # Cross-responsibility host contract.
            self._class_has_eq_method  # pyright: ignore[reportPrivateUsage]
        )
        if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            errors: list[str] = []
            for member in typ.args:
                errors.extend(hashability_errors_for_type(member, context))
            return errors
        if typ.kind == TypeKind.CALLABLE:
            return [f"{context} cannot be runtime callable"]
        if typ.kind != TypeKind.CLASS:
            return []
        class_def = lookup_class_by_name(str(typ))
        if class_def is None:
            return []
        missing: list[str] = []
        if not class_has_hash_method(class_def):
            missing.append("__hash__(self) -> int64")
        if not class_has_eq_method(class_def):
            missing.append(f"__eq__(self, other: cref[{class_def.name}]) -> bool")
        if missing:
            return [
                f"class {class_def.name} used as {context} must define "
                + " and ".join(missing)
            ]
        return []

    def _class_has_hash_method(self: _LiteralPatternHost, class_def: ClassDef) -> bool:
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        narrow_args_for_params = (
            # Cross-responsibility host contract.
            self._narrow_args_for_params  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        receiver = AbstractValue.of_type(
            class_def.name, origin=f"{class_def.name} hash receiver"
        )
        for method in lookup_methods(class_def, "__hash__"):
            if method.return_annotation is None or not type_set_assignable_to(
                TypeSet.of(method.return_annotation), "int64"
            ):
                continue
            if narrow_args_for_params(method, [receiver]) is not None:
                return True
        return False

    def _class_has_eq_method(self: _LiteralPatternHost, class_def: ClassDef) -> bool:
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        narrow_args_for_params = (
            # Cross-responsibility host contract.
            self._narrow_args_for_params  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        receiver = AbstractValue.of_type(
            class_def.name, origin=f"{class_def.name} eq receiver"
        )
        other = AbstractValue.of_type(
            f"cref[{class_def.name}]", origin=f"{class_def.name} eq other"
        )
        for method in lookup_methods(class_def, "__eq__"):
            if method.return_annotation is None or not type_set_assignable_to(
                TypeSet.of(method.return_annotation), "bool"
            ):
                continue
            if narrow_args_for_params(method, [receiver, other]) is not None:
                return True
        return False

    def _values_local_ref_targets(
        self: _LiteralPatternHost,
        values: Iterable[AbstractValue],
        env: TypeEnv | None = None,
    ) -> frozenset[str]:
        if env is None:
            return frozenset(
                target for value in values for target in value.local_ref_targets
            )
        return frozenset(
            target for value in values for target in env.value_local_ref_targets(value)
        )

    def _values_contained_object_ids(
        self: _LiteralPatternHost,
        values: Iterable[AbstractValue],
        env: TypeEnv | None = None,
    ) -> frozenset[str]:
        if env is None:
            return frozenset(
                object_id
                for value in values
                for object_id in (value.object_ids | value.contained_object_ids)
            )
        return frozenset(
            object_id
            for value in values
            for object_id in env.value_contained_object_ids(value)
        )

    def _dict_view_local_ref_targets(
        self: _LiteralPatternHost,
        name: str,
        entries: Iterable[tuple[object, AbstractValue]],
    ) -> frozenset[str]:
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        if name == "keys":
            return frozenset()
        return values_local_ref_targets(value for _, value in entries)
