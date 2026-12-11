"""Expected-type inference responsibility for TypeFlow predicate and comparison expressions."""

from __future__ import annotations

__all__ = ["ExpectedPredicateAnalysis"]

from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import STR_PREDICATE_METHODS
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    BinOp,
    Call,
    ClassPatternMatch,
    Expr,
    IsInstance,
    LiteralPatternMatch,
    MatchPattern,
    TuplePatternMatch,
    TypeIs,
    TypeOf,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _ExpectedPredicateHost(Protocol):
    """Minimal host collaboration contract required for predicate expectation inference."""

    def _static_expected_binding_value_for_expr(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _expected_container_element_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _expected_tuple_element_annotations(
        self, *args: object, **kwargs: object
    ) -> tuple[str, ...] | None: ...

    def _binop_operand_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _infer_expr_for_statement_with_expected(
        self, *args: object, **kwargs: object
    ) -> tuple[AbstractValue, TypeEnv]: ...

    def _infer_expr_for_statement(
        self, *args: object, **kwargs: object
    ) -> tuple[AbstractValue, TypeEnv]: ...

    def _read_cref_value(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _read_ref_like_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_binop(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _apply_binop_effects(self, *args: object, **kwargs: object) -> TypeEnv: ...

    def _literal_pattern_match_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _isinstance_subject_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _infer_isinstance_expr(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _type_is_subject_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _infer_type_is_expr(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _type_of_value(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _type_object_target_type_set(
        self, *args: object, **kwargs: object
    ) -> TypeSet | None: ...

    def _infer_match_pattern_literals_for_statement(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _tuple_pattern_match_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _class_pattern_subject_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _class_pattern_match_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _type_set_assignable_to(self, *args: object, **kwargs: object) -> bool: ...

    def _match_pattern_subject_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _pop_dict_key_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _expected_accepts_bool(self, expected: str) -> bool: ...

    def _expected_accepts_type(self, expected: str, typ: str) -> bool: ...

    def _literal_pattern_subject_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _tuple_pattern_subject_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _typeof_subject_expr(self, expr: Expr) -> Expr | None: ...

    def _typeof_comparison_subject_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...


class ExpectedPredicateAnalysis:
    """Infer expected types for predicates, comparisons, and pattern matching."""

    def _pop_receiver_expected_annotation(
        self: _ExpectedPredicateHost,
        expected: str,
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
    ) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        keyword_names = tuple(name for name, _ in projected_kwargs)
        if len(set(keyword_names)) != len(keyword_names):
            return None
        if not projected_args and not projected_kwargs:
            return TypeSet.from_iterable(
                (
                    TypeKey(TypeKind.LIST, args=(expected_type,)),
                    TypeKey(TypeKind.SET, args=(expected_type,)),
                )
            ).to_storage_type()
        if not projected_args and keyword_names == ("index",):
            return str(TypeKey(TypeKind.LIST, args=(expected_type,)))
        if any(name not in {"key", "default"} for name in keyword_names):
            return None
        if (
            len(projected_args) == 2
            or keyword_names
            or (len(projected_args) == 1 and "default" in keyword_names)
        ):
            pop_dict_key_expected_annotation = (
                # Cross-responsibility host contract.
                self._pop_dict_key_expected_annotation  # pyright: ignore[reportPrivateUsage]
            )
            key_expected = pop_dict_key_expected_annotation(
                projected_args, projected_kwargs, env
            )
            if key_expected is None:
                return None
            return str(
                TypeKey(TypeKind.DICT, args=(parse_type(key_expected), expected_type))
            )
        return None

    def _pop_dict_key_expected_annotation(
        self: _ExpectedPredicateHost,
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
    ) -> str | None:
        key_expr: Expr | None = projected_args[0] if projected_args else None
        for name, value in projected_kwargs:
            if name == "key":
                if key_expr is not None:
                    return None
                key_expr = value
        if key_expr is None:
            return None
        static_expected_binding_value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        key_value = static_expected_binding_value_for_expr(key_expr, env)
        if (
            key_value is None
            or key_value.type_set.is_top
            or key_value.type_set.is_bottom
        ):
            return None
        return key_value.type_set.to_storage_type()

    def _dict_value_method_receiver_expected_annotation(
        self: _ExpectedPredicateHost,
        expected: str,
        projected_args: tuple[Expr, ...],
        projected_kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
    ) -> str | None:
        try:
            expected_type = parse_type(expected)
        except ValueError:
            return None
        keyword_names = tuple(name for name, _ in projected_kwargs)
        if len(set(keyword_names)) != len(keyword_names):
            return None
        if len(projected_args) > 2 or any(
            name not in {"key", "default"} for name in keyword_names
        ):
            return None
        supplied_default = len(projected_args) >= 2 or any(
            name == "default" for name in keyword_names
        )
        if not supplied_default:
            return None
        pop_dict_key_expected_annotation = (
            # Cross-responsibility host contract.
            self._pop_dict_key_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        key_expected = pop_dict_key_expected_annotation(
            projected_args, projected_kwargs, env
        )
        if key_expected is None:
            return None
        return str(
            TypeKey(TypeKind.DICT, args=(parse_type(key_expected), expected_type))
        )

    def _str_method_receiver_expected_annotation(
        self: _ExpectedPredicateHost, method_name: str, expected: str
    ) -> str | None:
        expected_accepts_bool = (
            # Cross-responsibility host contract.
            self._expected_accepts_bool  # pyright: ignore[reportPrivateUsage]
        )
        expected_accepts_type = (
            # Cross-responsibility host contract.
            self._expected_accepts_type  # pyright: ignore[reportPrivateUsage]
        )
        expected_container_element_annotation = (
            # Cross-responsibility host contract.
            self._expected_container_element_annotation  # pyright: ignore[reportPrivateUsage]
        )
        expected_tuple_element_annotations = (
            # Cross-responsibility host contract.
            self._expected_tuple_element_annotations  # pyright: ignore[reportPrivateUsage]
        )
        if method_name in {
            "startswith",
            "endswith",
            *STR_PREDICATE_METHODS,
        }:
            return "str" if expected_accepts_bool(expected) else None
        if method_name in {
            "lower",
            "upper",
            "casefold",
            "capitalize",
            "title",
            "swapcase",
            "replace",
            "center",
            "ljust",
            "rjust",
            "zfill",
            "expandtabs",
            "strip",
            "lstrip",
            "rstrip",
            "removeprefix",
            "removesuffix",
            "byte_slice",
        }:
            return "str" if expected_accepts_type(expected, "str") else None
        if method_name in {"split", "rsplit", "splitlines"}:
            element = expected_container_element_annotation(expected, {TypeKind.LIST})
            return "str" if element == "str" else None
        if method_name in {"partition", "rpartition"}:
            elements = expected_tuple_element_annotations(expected, 3)
            return "str" if elements == ("str", "str", "str") else None
        if method_name == "byte_at":
            return "str" if expected_accepts_type(expected, "uint8") else None
        if method_name in {
            "find",
            "rfind",
            "rindex",
            "codepoint_at",
            "codepoint_len",
            "grapheme_len",
        }:
            return "str" if expected_accepts_type(expected, "int64") else None
        return None

    def _has_any_call_expected_annotation(
        self: _ExpectedPredicateHost,
        positional_expected: tuple[str | None, ...] | None,
        keyword_expected: dict[str, str | None] | None,
    ) -> bool:
        return any(
            expected is not None for expected in positional_expected or ()
        ) or any(expected is not None for expected in (keyword_expected or {}).values())

    def _infer_binop_for_statement_with_expected(
        self: _ExpectedPredicateHost,
        expr: BinOp,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        if expr.op in {"and", "or"}:
            return None
        static_expected_binding_value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        binop_operand_expected_annotation = (
            # Cross-responsibility host contract.
            self._binop_operand_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        read_cref_value = (
            # Cross-responsibility host contract.
            self._read_cref_value  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_binop = (
            # Cross-responsibility host contract.
            self._infer_binop  # pyright: ignore[reportPrivateUsage]
        )
        apply_binop_effects = (
            # Cross-responsibility host contract.
            self._apply_binop_effects  # pyright: ignore[reportPrivateUsage]
        )
        left_expected: str | None = None
        right_static = static_expected_binding_value_for_expr(expr.right, env)
        if right_static is not None:
            left_expected = binop_operand_expected_annotation(
                expr.op, expected, right_static, known_side="right"
            )
        if left_expected is not None:
            left, current = infer_expr_for_statement_with_expected(
                expr.left, env, left_expected
            )
        else:
            left, current = infer_expr_for_statement(expr.left, env)
        left = read_cref_value(left, current)
        right_expected = binop_operand_expected_annotation(
            expr.op, expected, left, known_side="left"
        )
        if right_expected is not None:
            right, current = infer_expr_for_statement_with_expected(
                expr.right, current, right_expected
            )
        else:
            right, current = infer_expr_for_statement(expr.right, current)
        right = read_cref_value(right, current)
        if expr.op in {"in", "not in"}:
            right = read_ref_like_value(right, current)
        value = infer_binop(expr.op, left, right, site_key=f"binop:{id(expr)}")
        current = apply_binop_effects(
            expr.op,
            expr.left,
            left,
            expr.right,
            right,
            current,
            call_site=f"binop:{id(expr)}",
        )
        return value, current

    def _infer_literal_pattern_match_for_statement_with_expected(
        self: _ExpectedPredicateHost,
        expr: LiteralPatternMatch,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        expected_accepts_bool = (
            # Cross-responsibility host contract.
            self._expected_accepts_bool  # pyright: ignore[reportPrivateUsage]
        )
        literal_pattern_subject_expected_annotation = (
            # Cross-responsibility host contract.
            self._literal_pattern_subject_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        literal_pattern_match_value = (
            # Cross-responsibility host contract.
            self._literal_pattern_match_value  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_bool(expected):
            return None
        subject_expected = literal_pattern_subject_expected_annotation(
            expr.literal, env
        )
        if subject_expected is None:
            return None
        subject, current = infer_expr_for_statement_with_expected(
            expr.subject, env, subject_expected
        )
        literal, current = infer_expr_for_statement(expr.literal, current)
        return literal_pattern_match_value(subject, literal), current

    def _infer_isinstance_for_statement_with_expected(
        self: _ExpectedPredicateHost,
        expr: IsInstance,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        expected_accepts_bool = (
            # Cross-responsibility host contract.
            self._expected_accepts_bool  # pyright: ignore[reportPrivateUsage]
        )
        isinstance_subject_expected_annotation = (
            # Cross-responsibility host contract.
            self._isinstance_subject_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_isinstance_expr = (
            # Cross-responsibility host contract.
            self._infer_isinstance_expr  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_bool(expected):
            return None
        subject_expected = isinstance_subject_expected_annotation(expr)
        if subject_expected is None:
            return None
        subject, current = infer_expr_for_statement_with_expected(
            expr.expr, env, subject_expected
        )
        return infer_isinstance_expr(expr, subject, current), current

    def _infer_type_is_for_statement_with_expected(
        self: _ExpectedPredicateHost,
        expr: TypeIs,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        expected_accepts_bool = (
            # Cross-responsibility host contract.
            self._expected_accepts_bool  # pyright: ignore[reportPrivateUsage]
        )
        type_is_subject_expected_annotation = (
            # Cross-responsibility host contract.
            self._type_is_subject_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_type_is_expr = (
            # Cross-responsibility host contract.
            self._infer_type_is_expr  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_bool(expected):
            return None
        subject_expected = type_is_subject_expected_annotation(expr)
        if subject_expected is None:
            return None
        subject, current = infer_expr_for_statement_with_expected(
            expr.expr, env, subject_expected
        )
        return infer_type_is_expr(expr, subject, current), current

    def _infer_typeof_comparison_for_statement_with_expected(
        self: _ExpectedPredicateHost,
        expr: BinOp,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        expected_accepts_bool = (
            # Cross-responsibility host contract.
            self._expected_accepts_bool  # pyright: ignore[reportPrivateUsage]
        )
        typeof_subject_expr = (
            # Cross-responsibility host contract.
            self._typeof_subject_expr  # pyright: ignore[reportPrivateUsage]
        )
        typeof_comparison_subject_expected_annotation = (
            # Cross-responsibility host contract.
            self._typeof_comparison_subject_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        type_of_value = (
            # Cross-responsibility host contract.
            self._type_of_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_binop = (
            # Cross-responsibility host contract.
            self._infer_binop  # pyright: ignore[reportPrivateUsage]
        )
        apply_binop_effects = (
            # Cross-responsibility host contract.
            self._apply_binop_effects  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_bool(expected):
            return None
        if expr.op not in {"==", "!=", "is", "is not", "in", "not in"}:
            return None
        if expr.op in {"in", "not in"}:
            subject = typeof_subject_expr(expr.left)
            target_expr = expr.right
            reverse = False
        else:
            subject = typeof_subject_expr(expr.left)
            target_expr = expr.right
            reverse = False
            if subject is None:
                subject = typeof_subject_expr(expr.right)
                target_expr = expr.left
                reverse = True
        if subject is None:
            return None
        subject_expected = typeof_comparison_subject_expected_annotation(
            target_expr, env
        )
        if subject_expected is None:
            return None
        subject_value, current = infer_expr_for_statement_with_expected(
            subject, env, subject_expected
        )
        type_value = type_of_value(subject_value, current)
        other_value, current = infer_expr_for_statement(target_expr, current)
        left, right = (
            (other_value, type_value) if reverse else (type_value, other_value)
        )
        value = infer_binop(expr.op, left, right, site_key=f"binop:{id(expr)}")
        current = apply_binop_effects(
            expr.op,
            expr.left,
            left,
            expr.right,
            right,
            current,
            call_site=f"binop:{id(expr)}",
        )
        return value, current

    def _typeof_subject_expr(self: _ExpectedPredicateHost, expr: Expr) -> Expr | None:
        if isinstance(expr, TypeOf):
            return expr.expr
        if (
            isinstance(expr, Call)
            and expr.name == "type"
            and len(expr.args) == 1
            and not expr.kwargs
            and not expr.kwarg_unpacks
        ):
            return expr.args[0]
        return None

    def _typeof_comparison_subject_expected_annotation(
        self: _ExpectedPredicateHost, type_expr: Expr, env: TypeEnv
    ) -> str | None:
        static_expected_binding_value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        type_object_target_type_set = (
            # Cross-responsibility host contract.
            self._type_object_target_type_set  # pyright: ignore[reportPrivateUsage]
        )
        type_value = static_expected_binding_value_for_expr(type_expr, env)
        if type_value is None:
            return None
        try:
            target = type_object_target_type_set(
                type_value, "type comparison", allow_container=True
            )
        except TypeFlowError:
            return None
        if target is None or target.is_top or target.is_bottom:
            return None
        return target.to_storage_type()

    def _infer_tuple_pattern_match_for_statement_with_expected(
        self: _ExpectedPredicateHost,
        expr: TuplePatternMatch,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        expected_accepts_bool = (
            # Cross-responsibility host contract.
            self._expected_accepts_bool  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_subject_expected_annotation = (
            # Cross-responsibility host contract.
            self._tuple_pattern_subject_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_match_pattern_literals_for_statement = (
            # Cross-responsibility host contract.
            self._infer_match_pattern_literals_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_match_value = (
            # Cross-responsibility host contract.
            self._tuple_pattern_match_value  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_bool(expected):
            return None
        subject_expected = tuple_pattern_subject_expected_annotation(expr.elements, env)
        if subject_expected is None:
            return None
        subject, current = infer_expr_for_statement_with_expected(
            expr.subject, env, subject_expected
        )
        current = infer_match_pattern_literals_for_statement(expr.elements, current)
        return tuple_pattern_match_value(subject, expr.elements), current

    def _infer_class_pattern_match_for_statement_with_expected(
        self: _ExpectedPredicateHost,
        expr: ClassPatternMatch,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        expected_accepts_bool = (
            # Cross-responsibility host contract.
            self._expected_accepts_bool  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_subject_expected_annotation = (
            # Cross-responsibility host contract.
            self._class_pattern_subject_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_match_pattern_literals_for_statement = (
            # Cross-responsibility host contract.
            self._infer_match_pattern_literals_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_match_value = (
            # Cross-responsibility host contract.
            self._class_pattern_match_value  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_bool(expected):
            return None
        subject_expected = class_pattern_subject_expected_annotation(expr.pattern)
        if subject_expected is None:
            return None
        subject, current = infer_expr_for_statement_with_expected(
            expr.subject, env, subject_expected
        )
        current = infer_match_pattern_literals_for_statement((expr.pattern,), current)
        return class_pattern_match_value(
            expr.subject, subject, expr.pattern, current
        ), current

    def _expected_accepts_bool(self: _ExpectedPredicateHost, expected: str) -> bool:
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        try:
            return type_set_assignable_to(TypeSet.of("bool"), expected)
        except (TypeFlowError, ValueError):
            return False

    def _expected_accepts_type(
        self: _ExpectedPredicateHost, expected: str, typ: str
    ) -> bool:
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        try:
            return type_set_assignable_to(TypeSet.of(typ), expected)
        except (TypeFlowError, ValueError):
            return False

    def _literal_pattern_subject_expected_annotation(
        self: _ExpectedPredicateHost, literal_expr: Expr, env: TypeEnv
    ) -> str | None:
        static_expected_binding_value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        literal = static_expected_binding_value_for_expr(literal_expr, env)
        if literal is None or literal.type_set.is_top or literal.type_set.is_bottom:
            return None
        return literal.type_set.to_storage_type()

    def _tuple_pattern_subject_expected_annotation(
        self: _ExpectedPredicateHost,
        elements: tuple[MatchPattern, ...],
        env: TypeEnv,
    ) -> str | None:
        if any(element.kind == "rest" for element in elements):
            return None
        match_pattern_subject_expected_annotation = (
            # Cross-responsibility host contract.
            self._match_pattern_subject_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        element_annotations: list[str] = []
        for element in elements:
            annotation = match_pattern_subject_expected_annotation(element, env)
            if annotation is None:
                return None
            element_annotations.append(annotation)
        return f"tuple[{', '.join(element_annotations)}]"
