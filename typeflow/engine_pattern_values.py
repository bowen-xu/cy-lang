"""TypeFlow pattern-match value responsibilities."""

from __future__ import annotations

__all__ = ["PatternValues"]

from typing import Protocol, cast

from typeflow.classes import ClassDef, FieldDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
    literal_type,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    ClassPatternMatch,
    Expr,
    FieldAccess,
    MatchPattern,
    TuplePatternMatch,
)
from typeflow.types import (
    TypeAliasResolver,
    TypeKey,
    TypeKind,
    parse_type,
)


class _PatternValuesHost(Protocol):
    """Minimal host collaboration contract required by tuple/class pattern value analysis."""

    max_variant_members: int
    type_resolver: TypeAliasResolver
    current_module: str | None

    def _type_assignable_to_any(
        self, actual_type: TypeKey, expected_members: tuple[TypeKey, ...]
    ) -> bool: ...

    def _type_set_assignable_to(self, actual: TypeSet, expected: str) -> bool: ...

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        """Infer expression values for pattern value analysis."""

        ...

    def _runtime_storage_candidate_members(
        self, type_set: TypeSet
    ) -> tuple[TypeKey, ...]: ...

    def _tuple_runtime_const(self, receiver: AbstractValue) -> object: ...

    def _narrow_type_set_to_annotation(
        self, actual: TypeSet, expected: str
    ) -> TypeSet: ...

    def _resolve_import_alias_type(self, typ: TypeKey) -> TypeKey: ...

    def _type_assignable_to(
        self, actual_type: TypeKey, expected_type: TypeKey
    ) -> bool: ...

    def _lookup_class_by_name(
        self, name: str, module: str | None = None
    ) -> ClassDef | None: ...

    def _class_mro(
        self, class_def: ClassDef, stack: tuple[str, ...] = ()
    ) -> tuple[ClassDef, ...]: ...

    def _field_access_with_value(
        self, expr: FieldAccess, receiver_value: AbstractValue, env: TypeEnv
    ) -> AbstractValue: ...

    def _lookup_field(
        self, class_def: ClassDef | None, field_name: str
    ) -> FieldDef | None: ...

    def _annotation_members(self, annotation: str) -> tuple[TypeKey, ...]: ...

    def _pattern_is_type_total(self, pattern: MatchPattern) -> bool: ...

    def _literal_pattern_matching_type_set(
        self, subject: TypeSet, literal: AbstractValue
    ) -> TypeSet: ...

    def _tuple_pattern_match_value(
        self, value: AbstractValue, elements: tuple[MatchPattern, ...]
    ) -> AbstractValue: ...

    def _tuple_pattern_matching_type_set(
        self, type_set: TypeSet, elements: tuple[MatchPattern, ...]
    ) -> TypeSet: ...

    def _tuple_type_matches_pattern(
        self, typ: TypeKey, elements: tuple[MatchPattern, ...]
    ) -> bool: ...

    def _tuple_element_type_matches_pattern(
        self, typ: TypeKey, pattern: MatchPattern
    ) -> bool: ...

    def _tuple_pattern_slots(
        self, tuple_len: int, elements: tuple[MatchPattern, ...]
    ) -> tuple[tuple[int, MatchPattern], ...] | None: ...

    def _tuple_pattern_matches_const(
        self, value: object, elements: tuple[MatchPattern, ...]
    ) -> bool | None: ...

    def _tuple_const_item_matches_pattern(
        self, value: object, pattern: MatchPattern
    ) -> bool | None: ...

    def _class_pattern_match_value(
        self, subject: Expr, value: AbstractValue, pattern: MatchPattern, env: TypeEnv
    ) -> AbstractValue: ...

    def _class_pattern_matching_type_set(
        self, type_set: TypeSet, pattern: MatchPattern
    ) -> TypeSet: ...

    def _type_matches_class_pattern(
        self, typ: TypeKey, pattern: MatchPattern
    ) -> bool: ...

    def _class_pattern_surface_type(self, typ: TypeKey) -> TypeKey | None: ...

    def _class_pattern_fields(
        self, surface: TypeKey, pattern: MatchPattern
    ) -> tuple[tuple[str, MatchPattern], ...]: ...

    def _class_pattern_positional_fields(
        self, surface: TypeKey, pattern: MatchPattern
    ) -> tuple[str, ...]: ...

    def _class_field_pattern_may_match(
        self, surface: TypeKey, field_name: str, pattern: MatchPattern
    ) -> bool: ...

    def _class_pattern_known_match(
        self, subject: Expr, value: AbstractValue, pattern: MatchPattern, env: TypeEnv
    ) -> bool | None: ...

    def _class_pattern_fields_for_value(
        self, type_set: TypeSet, pattern: MatchPattern
    ) -> tuple[tuple[str, MatchPattern], ...]: ...

    def _class_pattern_field_value(
        self, subject: Expr, value: AbstractValue, field_name: str, env: TypeEnv
    ) -> AbstractValue | None: ...

    def _static_class_field_value(
        self, type_set: TypeSet, field_name: str
    ) -> AbstractValue | None: ...

    def _pattern_may_match_value(
        self, value: AbstractValue, pattern: MatchPattern
    ) -> bool: ...

    def _pattern_known_match_value(
        self, value: AbstractValue, pattern: MatchPattern, env: TypeEnv
    ) -> bool | None: ...


class PatternValues:
    """Infer tuple/class pattern matching values and field bindings."""

    def _literal_pattern_matching_type_set(
        self: _PatternValuesHost, subject: TypeSet, literal: AbstractValue
    ) -> TypeSet:
        type_assignable_to_any = (
            # Cross-responsibility host contract.
            self._type_assignable_to_any  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        if subject.is_bottom or literal.type_set.is_bottom:
            return TypeSet.bottom()
        if subject.is_top or literal.type_set.is_top:
            return subject
        return TypeSet.from_iterable(
            member
            for member in subject.members
            if type_assignable_to_any(member, tuple(literal.type_set.members))
            or type_set_assignable_to(literal.type_set, str(member))
        )

    def _literal_pattern_excludes_whole_type_on_false(
        self: _PatternValuesHost, literal: AbstractValue, matching: TypeSet
    ) -> bool:
        if matching.is_bottom or matching.is_top:
            return False
        if literal.type_set == TypeSet.of("NoneType"):
            return matching.members == frozenset({parse_type("NoneType")})
        return False

    def _infer_tuple_pattern_match(
        self: _PatternValuesHost, expr: TuplePatternMatch, env: TypeEnv
    ) -> AbstractValue:
        tuple_pattern_match_value = (
            # Cross-responsibility host contract.
            self._tuple_pattern_match_value  # pyright: ignore[reportPrivateUsage]
        )
        value = self.infer_expr(expr.subject, env)
        return tuple_pattern_match_value(value, expr.elements)

    def _tuple_pattern_match_value(
        self: _PatternValuesHost,
        value: AbstractValue,
        elements: tuple[MatchPattern, ...],
    ) -> AbstractValue:
        runtime_storage_candidate_members = (
            # Cross-responsibility host contract.
            self._runtime_storage_candidate_members  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._tuple_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_matches_const = (
            # Cross-responsibility host contract.
            self._tuple_pattern_matches_const  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin="tuple match")
        candidates = TypeSet.from_iterable(
            runtime_storage_candidate_members(value.type_set)
        )
        matching = tuple_pattern_matching_type_set(candidates, elements)
        if matching.is_bottom:
            return AbstractValue.of_type(
                "bool", const_value=False, origin="tuple match"
            )
        if matching == candidates:
            runtime_const = tuple_runtime_const(value)
            if runtime_const is not UNKNOWN_CONST:
                const_result = tuple_pattern_matches_const(runtime_const, elements)
                if const_result is not None:
                    return AbstractValue.of_type(
                        "bool", const_value=const_result, origin="tuple match"
                    )
            return AbstractValue.of_type("bool", origin="tuple match")
        return AbstractValue.of_type("bool", origin="tuple match")

    def _tuple_pattern_matching_type_set(
        self: _PatternValuesHost, type_set: TypeSet, elements: tuple[MatchPattern, ...]
    ) -> TypeSet:
        tuple_type_matches_pattern = (
            # Cross-responsibility host contract.
            self._tuple_type_matches_pattern  # pyright: ignore[reportPrivateUsage]
        )
        if type_set.is_bottom:
            return TypeSet.bottom()
        if type_set.is_top:
            return TypeSet.top()
        return TypeSet.from_iterable(
            member
            for member in type_set.members
            if tuple_type_matches_pattern(member, elements)
        )

    def _tuple_type_matches_pattern(
        self: _PatternValuesHost, typ: TypeKey, elements: tuple[MatchPattern, ...]
    ) -> bool:
        tuple_pattern_slots = (
            # Cross-responsibility host contract.
            self._tuple_pattern_slots  # pyright: ignore[reportPrivateUsage]
        )
        tuple_element_type_matches_pattern = (
            # Cross-responsibility host contract.
            self._tuple_element_type_matches_pattern  # pyright: ignore[reportPrivateUsage]
        )
        if typ.kind != TypeKind.TUPLE:
            return False
        slots = tuple_pattern_slots(len(typ.args), elements)
        if slots is None:
            return False
        return all(
            tuple_element_type_matches_pattern(typ.args[index], pattern)
            for index, pattern in slots
        )

    def _tuple_element_type_matches_pattern(
        self: _PatternValuesHost, typ: TypeKey, pattern: MatchPattern
    ) -> bool:
        narrow_type_set_to_annotation = (
            # Cross-responsibility host contract.
            self._narrow_type_set_to_annotation  # pyright: ignore[reportPrivateUsage]
        )
        literal_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._literal_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        tuple_type_matches_pattern = (
            # Cross-responsibility host contract.
            self._tuple_type_matches_pattern  # pyright: ignore[reportPrivateUsage]
        )
        if pattern.kind == "wildcard":
            return True
        if pattern.kind == "type":
            if pattern.type_name is None:
                return False
            return not narrow_type_set_to_annotation(
                TypeSet.of(typ), pattern.type_name
            ).is_bottom
        if pattern.kind == "literal":
            if pattern.literal is None:
                return False
            literal_value = self.infer_expr(pattern.literal, TypeEnv())
            return not literal_pattern_matching_type_set(
                TypeSet.of(typ), literal_value
            ).is_bottom
        if pattern.kind == "tuple":
            return tuple_type_matches_pattern(typ, pattern.elements)
        return False

    def _tuple_pattern_matches_const(
        self: _PatternValuesHost, value: object, elements: tuple[MatchPattern, ...]
    ) -> bool | None:
        tuple_pattern_slots = (
            # Cross-responsibility host contract.
            self._tuple_pattern_slots  # pyright: ignore[reportPrivateUsage]
        )
        tuple_const_item_matches_pattern = (
            # Cross-responsibility host contract.
            self._tuple_const_item_matches_pattern  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(value, tuple):
            return False
        tuple_value = cast(tuple[object, ...], value)
        slots = tuple_pattern_slots(len(tuple_value), elements)
        if slots is None:
            return False
        for index, pattern in slots:
            matched = tuple_const_item_matches_pattern(tuple_value[index], pattern)
            if matched is None:
                return None
            if not matched:
                return False
        return True

    def _tuple_pattern_slots(
        self: _PatternValuesHost, tuple_len: int, elements: tuple[MatchPattern, ...]
    ) -> tuple[tuple[int, MatchPattern], ...] | None:
        rest_indices = [
            index for index, element in enumerate(elements) if element.kind == "rest"
        ]
        if len(rest_indices) > 1:
            return None
        if not rest_indices:
            if tuple_len != len(elements):
                return None
            return tuple((index, element) for index, element in enumerate(elements))

        rest_index = rest_indices[0]
        prefix = elements[:rest_index]
        suffix = elements[rest_index + 1 :]
        if tuple_len < len(prefix) + len(suffix):
            return None
        slots: list[tuple[int, MatchPattern]] = []
        slots.extend((index, element) for index, element in enumerate(prefix))
        suffix_start = tuple_len - len(suffix)
        slots.extend(
            (suffix_start + index, element) for index, element in enumerate(suffix)
        )
        return tuple(slots)

    def _tuple_pattern_rest_indices(
        self: _PatternValuesHost, tuple_len: int, elements: tuple[MatchPattern, ...]
    ) -> tuple[int, ...] | None:
        rest_indices = [
            index for index, element in enumerate(elements) if element.kind == "rest"
        ]
        if len(rest_indices) != 1:
            return ()
        rest_index = rest_indices[0]
        prefix_len = rest_index
        suffix_len = len(elements) - rest_index - 1
        if tuple_len < prefix_len + suffix_len:
            return None
        return tuple(range(prefix_len, tuple_len - suffix_len))

    def _tuple_pattern_bound_elements(
        self: _PatternValuesHost, type_set: TypeSet, elements: tuple[MatchPattern, ...]
    ) -> tuple[tuple[int, MatchPattern], ...]:
        tuple_pattern_slots = (
            # Cross-responsibility host contract.
            self._tuple_pattern_slots  # pyright: ignore[reportPrivateUsage]
        )
        if type_set.is_top or type_set.is_bottom:
            return tuple(
                (index, pattern)
                for index, pattern in enumerate(elements)
                if pattern.kind != "rest"
            )
        slots: list[tuple[int, MatchPattern]] = []
        for typ in type_set.members:
            if typ.kind != TypeKind.TUPLE:
                continue
            mapped = tuple_pattern_slots(len(typ.args), elements)
            if mapped is not None:
                slots.extend(mapped)
        deduped: dict[tuple[int, int], tuple[int, MatchPattern]] = {}
        for index, pattern in slots:
            deduped[(index, id(pattern))] = (index, pattern)
        return tuple(deduped.values())

    def _tuple_const_item_matches_pattern(
        self: _PatternValuesHost, value: object, pattern: MatchPattern
    ) -> bool | None:
        tuple_pattern_matches_const = (
            # Cross-responsibility host contract.
            self._tuple_pattern_matches_const  # pyright: ignore[reportPrivateUsage]
        )
        narrow_type_set_to_annotation = (
            # Cross-responsibility host contract.
            self._narrow_type_set_to_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if pattern.kind == "wildcard":
            return True
        if pattern.kind == "literal":
            if pattern.literal is None:
                return False
            literal_value = self.infer_expr(pattern.literal, TypeEnv())
            return (
                None
                if literal_value.const_value is UNKNOWN_CONST
                else value == literal_value.const_value
            )
        if pattern.kind == "tuple":
            return tuple_pattern_matches_const(value, pattern.elements)
        if pattern.kind == "type":
            if pattern.type_name is None:
                return False
            value_type = TypeSet.of(literal_type(value))
            return not narrow_type_set_to_annotation(
                value_type, pattern.type_name
            ).is_bottom
        return False

    def _infer_class_pattern_match(
        self: _PatternValuesHost, expr: ClassPatternMatch, env: TypeEnv
    ) -> AbstractValue:
        class_pattern_match_value = (
            # Cross-responsibility host contract.
            self._class_pattern_match_value  # pyright: ignore[reportPrivateUsage]
        )
        value = self.infer_expr(expr.subject, env)
        return class_pattern_match_value(expr.subject, value, expr.pattern, env)

    def _class_pattern_match_value(
        self: _PatternValuesHost,
        subject: Expr,
        value: AbstractValue,
        pattern: MatchPattern,
        env: TypeEnv,
    ) -> AbstractValue:
        runtime_storage_candidate_members = (
            # Cross-responsibility host contract.
            self._runtime_storage_candidate_members  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._class_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_known_match = (
            # Cross-responsibility host contract.
            self._class_pattern_known_match  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        if value.type_set.is_top:
            return AbstractValue.of_type("bool", origin="class match")
        candidates = TypeSet.from_iterable(
            runtime_storage_candidate_members(value.type_set)
        )
        matching = class_pattern_matching_type_set(candidates, pattern)
        if matching.is_bottom:
            return AbstractValue.of_type(
                "bool", const_value=False, origin="class match"
            )
        if matching == candidates:
            known = class_pattern_known_match(subject, value, pattern, env)
            if known is not None:
                return AbstractValue.of_type(
                    "bool", const_value=known, origin="class match"
                )
        return AbstractValue.of_type("bool", origin="class match")

    def _class_pattern_matching_type_set(
        self: _PatternValuesHost, type_set: TypeSet, pattern: MatchPattern
    ) -> TypeSet:
        type_matches_class_pattern = (
            # Cross-responsibility host contract.
            self._type_matches_class_pattern  # pyright: ignore[reportPrivateUsage]
        )
        if pattern.kind != "class" or pattern.type_name is None:
            return TypeSet.bottom()
        if type_set.is_bottom:
            return TypeSet.bottom()
        if type_set.is_top:
            return TypeSet.top()
        return TypeSet.from_iterable(
            member
            for member in type_set.members
            if type_matches_class_pattern(member, pattern)
        )

    def _type_matches_class_pattern(
        self: _PatternValuesHost, typ: TypeKey, pattern: MatchPattern
    ) -> bool:
        class_pattern_surface_type = (
            # Cross-responsibility host contract.
            self._class_pattern_surface_type  # pyright: ignore[reportPrivateUsage]
        )
        resolve_import_alias_type = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_type  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        class_field_pattern_may_match = (
            # Cross-responsibility host contract.
            self._class_field_pattern_may_match  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_fields = (
            # Cross-responsibility host contract.
            self._class_pattern_fields  # pyright: ignore[reportPrivateUsage]
        )
        surface = class_pattern_surface_type(typ)
        if surface is None or pattern.type_name is None:
            return False
        target = resolve_import_alias_type(
            self.type_resolver.resolve(pattern.type_name, module=self.current_module)
        )
        if not type_assignable_to(surface, target):
            return False
        return all(
            class_field_pattern_may_match(surface, field_name, field_pattern)
            for field_name, field_pattern in class_pattern_fields(surface, pattern)
        )

    def _class_pattern_surface_type(
        self: _PatternValuesHost, typ: TypeKey
    ) -> TypeKey | None:
        if typ.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF} and typ.args:
            return typ.args[0]
        return typ

    def _class_pattern_fields(
        self: _PatternValuesHost, surface: TypeKey, pattern: MatchPattern
    ) -> tuple[tuple[str, MatchPattern], ...]:
        class_pattern_positional_fields = (
            # Cross-responsibility host contract.
            self._class_pattern_positional_fields  # pyright: ignore[reportPrivateUsage]
        )
        field_patterns = list(pattern.fields)
        if pattern.elements:
            positional = class_pattern_positional_fields(surface, pattern)
            if len(pattern.elements) > len(positional):
                return tuple(field_patterns) + tuple(
                    (f"__missing_positional_{index}", element)
                    for index, element in enumerate(pattern.elements)
                )
            field_patterns.extend(zip(positional, pattern.elements, strict=False))
        return tuple(field_patterns)

    def _class_pattern_positional_fields(
        self: _PatternValuesHost, surface: TypeKey, pattern: MatchPattern
    ) -> tuple[str, ...]:
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_mro = (
            # Cross-responsibility host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        class_name = pattern.type_name or str(surface)
        class_def = lookup_class_by_name(class_name) or lookup_class_by_name(
            str(surface)
        )
        if class_def is None:
            return ()
        fields: list[str] = []
        seen: set[str] = set()
        for current in reversed(class_mro(class_def)):
            for field_def in current.fields:
                if field_def.name not in seen:
                    fields.append(field_def.name)
                    seen.add(field_def.name)
        return tuple(fields)

    def _class_field_pattern_may_match(
        self: _PatternValuesHost,
        surface: TypeKey,
        field_name: str,
        pattern: MatchPattern,
    ) -> bool:
        static_class_field_value = (
            # Cross-responsibility host contract.
            self._static_class_field_value  # pyright: ignore[reportPrivateUsage]
        )
        pattern_may_match_value = (
            # Cross-responsibility host contract.
            self._pattern_may_match_value  # pyright: ignore[reportPrivateUsage]
        )
        field_value = static_class_field_value(TypeSet.of(surface), field_name)
        if field_value is None:
            return False
        return pattern_may_match_value(field_value, pattern)

    def _class_pattern_known_match(
        self: _PatternValuesHost,
        subject: Expr,
        value: AbstractValue,
        pattern: MatchPattern,
        env: TypeEnv,
    ) -> bool | None:
        class_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._class_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_fields_for_value = (
            # Cross-responsibility host contract.
            self._class_pattern_fields_for_value  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_field_value = (
            # Cross-responsibility host contract.
            self._class_pattern_field_value  # pyright: ignore[reportPrivateUsage]
        )
        pattern_known_match_value = (
            # Cross-responsibility host contract.
            self._pattern_known_match_value  # pyright: ignore[reportPrivateUsage]
        )
        matching = class_pattern_matching_type_set(value.type_set, pattern)
        if matching.is_bottom:
            return False
        if matching != value.type_set:
            return None
        for field_name, field_pattern in class_pattern_fields_for_value(
            value.type_set, pattern
        ):
            field_value = class_pattern_field_value(subject, value, field_name, env)
            if field_value is None:
                return False
            matched = pattern_known_match_value(field_value, field_pattern, env)
            if matched is False:
                return False
            if matched is None:
                return None
        return True

    def _class_pattern_fields_for_value(
        self: _PatternValuesHost, type_set: TypeSet, pattern: MatchPattern
    ) -> tuple[tuple[str, MatchPattern], ...]:
        class_pattern_surface_type = (
            # Cross-responsibility host contract.
            self._class_pattern_surface_type  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_positional_fields = (
            # Cross-responsibility host contract.
            self._class_pattern_positional_fields  # pyright: ignore[reportPrivateUsage]
        )
        if type_set.is_top or type_set.is_bottom:
            return pattern.fields
        fields: list[tuple[str, MatchPattern]] = list(pattern.fields)
        if pattern.elements:
            field_names: tuple[str, ...] = ()
            for member in type_set.members:
                surface = class_pattern_surface_type(member)
                if surface is None:
                    continue
                candidate = class_pattern_positional_fields(surface, pattern)
                if not field_names or len(candidate) < len(field_names):
                    field_names = candidate
            fields.extend(zip(field_names, pattern.elements, strict=False))
        return tuple(fields)

    def _class_pattern_field_value(
        self: _PatternValuesHost,
        subject: Expr,
        value: AbstractValue,
        field_name: str,
        env: TypeEnv,
    ) -> AbstractValue | None:
        field_access_with_value = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        try:
            return field_access_with_value(FieldAccess(subject, field_name), value, env)
        except TypeFlowError:
            return None

    def _static_class_field_value(
        self: _PatternValuesHost, type_set: TypeSet, field_name: str
    ) -> AbstractValue | None:
        class_pattern_surface_type = (
            # Cross-responsibility host contract.
            self._class_pattern_surface_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_field = (
            # Cross-responsibility host contract.
            self._lookup_field  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if type_set.is_bottom:
            return AbstractValue.bottom()
        if type_set.is_top:
            return AbstractValue.unknown(origin=f"field {field_name}")
        result = TypeSet.bottom()
        for typ in type_set.members:
            surface = class_pattern_surface_type(typ)
            class_def = (
                lookup_class_by_name(str(surface)) if surface is not None else None
            )
            field_def = (
                lookup_field(class_def, field_name) if class_def is not None else None
            )
            if field_def is None:
                return None
            result = result.join(
                TypeSet.from_iterable(annotation_members(field_def.annotation)),
                max_members=self.max_variant_members,
            )
        return AbstractValue.from_type_set(result, origin=f"field {field_name}")

    def _pattern_may_match_value(
        self: _PatternValuesHost, value: AbstractValue, pattern: MatchPattern
    ) -> bool:
        pattern_known_match_value = (
            # Cross-responsibility host contract.
            self._pattern_known_match_value  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._tuple_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._class_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        matched = pattern_known_match_value(value, pattern, TypeEnv())
        if matched is not None:
            return matched
        if pattern.kind == "tuple":
            return not tuple_pattern_matching_type_set(
                value.type_set, pattern.elements
            ).is_bottom
        if pattern.kind == "class":
            return not class_pattern_matching_type_set(
                value.type_set, pattern
            ).is_bottom
        return True

    def _pattern_known_match_value(
        self: _PatternValuesHost,
        value: AbstractValue,
        pattern: MatchPattern,
        env: TypeEnv,
    ) -> bool | None:
        narrow_type_set_to_annotation = (
            # Cross-responsibility host contract.
            self._narrow_type_set_to_annotation  # pyright: ignore[reportPrivateUsage]
        )
        literal_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._literal_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._tuple_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_matches_const = (
            # Cross-responsibility host contract.
            self._tuple_pattern_matches_const  # pyright: ignore[reportPrivateUsage]
        )
        pattern_is_type_total = (
            # Cross-responsibility host contract.
            self._pattern_is_type_total  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_matching_type_set = (
            # Cross-responsibility host contract.
            self._class_pattern_matching_type_set  # pyright: ignore[reportPrivateUsage]
        )
        if pattern.kind == "wildcard":
            return True
        if pattern.kind == "type":
            if pattern.type_name is None:
                return False
            narrowed = narrow_type_set_to_annotation(value.type_set, pattern.type_name)
            if narrowed.is_bottom:
                return False
            return True if narrowed == value.type_set else None
        if pattern.kind == "literal":
            if pattern.literal is None:
                return False
            literal_value = self.infer_expr(pattern.literal, env)
            if (
                value.const_value is not UNKNOWN_CONST
                and literal_value.const_value is not UNKNOWN_CONST
            ):
                return value.const_value == literal_value.const_value
            return (
                False
                if literal_pattern_matching_type_set(
                    value.type_set, literal_value
                ).is_bottom
                else None
            )
        if pattern.kind == "tuple":
            matching = tuple_pattern_matching_type_set(value.type_set, pattern.elements)
            if matching.is_bottom:
                return False
            runtime_const = tuple_runtime_const(value)
            if runtime_const is not UNKNOWN_CONST:
                return tuple_pattern_matches_const(runtime_const, pattern.elements)
            return (
                True
                if matching == value.type_set and pattern_is_type_total(pattern)
                else None
            )
        if pattern.kind == "class":
            matching = class_pattern_matching_type_set(value.type_set, pattern)
            if matching.is_bottom:
                return False
            if matching != value.type_set:
                return None
            return True if pattern_is_type_total(pattern) else None
        return False
