"""Expected-type inference responsibility for TypeFlow pattern subjects."""

from __future__ import annotations

__all__ = ["ExpectedPatternAnalysis"]

from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    Expr,
    IsInstance,
    MatchPattern,
    TypeIs,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _ExpectedPatternHost(Protocol):
    """Minimal host collaboration contract required for pattern expectation analysis."""

    def _resolve_annotation(self, annotation: str | None) -> str | None: ...

    def _annotation_members(self, annotation: str) -> tuple[TypeKey, ...]: ...

    def _expand_target_type_set(self, target: TypeSet) -> TypeSet: ...

    def _static_expected_binding_value_for_expr(
        self, expr: Expr, env: TypeEnv
    ) -> AbstractValue | None: ...

    def _type_object_target_type_set(
        self,
        type_arg: AbstractValue,
        call_name: str,
        *,
        allow_container: bool = False,
    ) -> TypeSet | None: ...

    def _validate_vref_annotation(self, annotation: str) -> None: ...

    def _literal_pattern_subject_expected_annotation(
        self, literal_expr: Expr, env: TypeEnv
    ) -> str | None: ...

    def _tuple_pattern_subject_expected_annotation(
        self, elements: tuple[MatchPattern, ...], env: TypeEnv
    ) -> str | None: ...

    def _match_pattern_subject_expected_annotation(
        self, pattern: MatchPattern, env: TypeEnv
    ) -> str | None: ...

    def _class_pattern_subject_expected_annotation(
        self, pattern: MatchPattern
    ) -> str | None: ...


class ExpectedPatternAnalysis:
    """Infer expected types for pattern, container, and dereference subjects."""

    def _match_pattern_subject_expected_annotation(
        self: _ExpectedPatternHost, pattern: MatchPattern, env: TypeEnv
    ) -> str | None:
        # Cross-responsibility host contract.
        resolve_annotation = self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        literal_expected = self._literal_pattern_subject_expected_annotation  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        tuple_expected = self._tuple_pattern_subject_expected_annotation  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        class_expected = self._class_pattern_subject_expected_annotation  # pyright: ignore[reportPrivateUsage]
        if pattern.kind == "wildcard":
            return "unknown"
        if pattern.kind == "type":
            return (
                resolve_annotation(pattern.type_name)
                if pattern.type_name is not None
                else None
            )
        if pattern.kind == "literal":
            if pattern.literal is None:
                return None
            return literal_expected(pattern.literal, env)
        if pattern.kind == "tuple":
            return tuple_expected(pattern.elements, env)
        if pattern.kind == "class":
            return class_expected(pattern)
        return None

    def _class_pattern_subject_expected_annotation(
        self: _ExpectedPatternHost, pattern: MatchPattern
    ) -> str | None:
        # Cross-responsibility host contract.
        resolve_annotation = self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        if pattern.kind != "class" or pattern.type_name is None:
            return None
        return resolve_annotation(pattern.type_name)

    def _isinstance_subject_expected_annotation(
        self: _ExpectedPatternHost, expr: IsInstance
    ) -> str | None:
        # Cross-responsibility host contract.
        annotation_members = self._annotation_members  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        expand_target_type_set = self._expand_target_type_set  # pyright: ignore[reportPrivateUsage]
        try:
            target = TypeSet.from_iterable(annotation_members(expr.type_name))
            target = expand_target_type_set(target)
        except (TypeFlowError, ValueError):
            return None
        return None if target.is_top or target.is_bottom else target.to_storage_type()

    def _isinstance_subject_expected_annotation_from_expr(
        self: _ExpectedPatternHost, type_expr: Expr, env: TypeEnv
    ) -> str | None:
        # Cross-responsibility host contract.
        static_expected_value = self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        type_object_target_type_set = self._type_object_target_type_set  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        expand_target_type_set = self._expand_target_type_set  # pyright: ignore[reportPrivateUsage]
        type_value = static_expected_value(type_expr, env)
        if type_value is None:
            return None
        try:
            target = type_object_target_type_set(
                type_value, "isinstance", allow_container=True
            )
        except TypeFlowError:
            return None
        if target is None or target.is_top or target.is_bottom:
            return None
        target = expand_target_type_set(target)
        return None if target.is_top or target.is_bottom else target.to_storage_type()

    def _issubclass_subject_expected_annotation_from_expr(
        self: _ExpectedPatternHost, type_expr: Expr, env: TypeEnv
    ) -> str | None:
        # Cross-responsibility host contract.
        static_expected_value = self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        type_object_target_type_set = self._type_object_target_type_set  # pyright: ignore[reportPrivateUsage]
        type_value = static_expected_value(type_expr, env)
        if type_value is None:
            return None
        try:
            target = type_object_target_type_set(
                type_value, "issubclass", allow_container=True
            )
        except TypeFlowError:
            return None
        if target is None or target.is_top or target.is_bottom:
            return None
        type_objects = TypeSet.from_iterable(
            TypeKey(TypeKind.TYPE_OBJECT, args=(member,)) for member in target.members
        )
        return (
            None
            if type_objects.is_top or type_objects.is_bottom
            else type_objects.to_storage_type()
        )

    def _type_is_subject_expected_annotation(
        self: _ExpectedPatternHost, expr: TypeIs
    ) -> str | None:
        # Cross-responsibility host contract.
        annotation_members = self._annotation_members  # pyright: ignore[reportPrivateUsage]
        try:
            target = TypeSet.from_iterable(annotation_members(expr.type_name))
        except (TypeFlowError, ValueError):
            return None
        return None if target.is_top or target.is_bottom else target.to_storage_type()

    def _expected_tuple_element_annotations(
        self, expected: str, arity: int
    ) -> tuple[str, ...] | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            candidates = expected_type.args
        else:
            candidates = (expected_type,)
        if not candidates:
            return None
        tuple_candidates = [
            candidate
            for candidate in candidates
            if candidate.kind == TypeKind.TUPLE and len(candidate.args) == arity
        ]
        if len(tuple_candidates) != len(candidates):
            return None
        return tuple(
            TypeSet.from_iterable(
                candidate.args[index] for candidate in tuple_candidates
            ).to_storage_type()
            for index in range(arity)
        )

    def _expected_container_element_annotation(
        self,
        expected: str,
        kinds: set[TypeKind],
    ) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            candidates = expected_type.args
        else:
            candidates = (expected_type,)
        if not candidates:
            return None
        element_types = [
            candidate.args[0]
            for candidate in candidates
            if candidate.kind in kinds and len(candidate.args) == 1
        ]
        if len(element_types) != len(candidates):
            return None
        return TypeSet.from_iterable(element_types).to_storage_type()

    def _expected_dict_entry_annotations(self, expected: str) -> tuple[str, str] | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            candidates = expected_type.args
        else:
            candidates = (expected_type,)
        if not candidates:
            return None
        dict_candidates = [
            candidate
            for candidate in candidates
            if candidate.kind == TypeKind.DICT and len(candidate.args) == 2
        ]
        if len(dict_candidates) != len(candidates):
            return None
        key_type = TypeSet.from_iterable(
            candidate.args[0] for candidate in dict_candidates
        ).to_storage_type()
        value_type = TypeSet.from_iterable(
            candidate.args[1] for candidate in dict_candidates
        ).to_storage_type()
        return key_type, value_type

    def _deref_ref_expected_annotation(
        self: _ExpectedPatternHost, expected: str
    ) -> str:
        # Cross-responsibility host contract.
        validate_vref_annotation = self._validate_vref_annotation  # pyright: ignore[reportPrivateUsage]
        members = [f"ref[{expected}]", f"cref[{expected}]", f"uref[{expected}]"]
        vref = f"vref[{expected}]"
        try:
            validate_vref_annotation(vref)
        except TypeFlowError:
            return f"variant[{', '.join(members)}]"
        else:
            members.append(vref)
        return f"variant[{', '.join(members)}]"
