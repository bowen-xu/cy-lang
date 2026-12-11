"""TypeFlow numeric and allocation builtin call responsibilities."""

from __future__ import annotations

__all__ = ["NumericBuiltins"]

from collections.abc import Callable, Iterable
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeSet,
)
from typeflow.functions import FunctionDef
from typeflow.model import Call, Expr
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _NumericBuiltinsHost(Protocol):
    """Host contract required for expected-type inference of numeric/allocation builtins."""

    _class_defs: Callable[[], tuple[ClassDef, ...]]
    _projected_positional_arg_exprs: Callable[
        [tuple[Expr, ...]], tuple[Expr, ...] | None
    ]
    _projected_call_kwargs: Callable[
        [tuple[tuple[str, Expr], ...], tuple[Expr, ...]],
        tuple[tuple[str, Expr], ...] | None,
    ]
    _call_layout_expected_annotations_from_param_map: Callable[
        ..., tuple[tuple[str | None, ...], dict[str, str | None]] | None
    ]
    _numeric_primitive_expected_candidates: Callable[[], tuple[TypeKey, ...]]
    _integer_primitive_expected_candidates: Callable[[], tuple[TypeKey, ...]]
    _type_candidates_expected_annotation: Callable[[Iterable[TypeKey]], str | None]
    _expected_accepts_type: Callable[[str, str], bool]
    _round_result_type: Callable[..., str]
    _pow_mod_result_type: Callable[[TypeKey, TypeKey, TypeKey], str | None]
    _modulo_result_type: Callable[[TypeKey, TypeKey], str | None]
    _binop_result_type: Callable[[str, TypeKey, TypeKey], str | None]
    _expected_tuple_element_annotations: Callable[[str, int], tuple[str, ...] | None]
    _alloc_type_arg_expected_annotation: Callable[[str], str | None]
    _abs_argument_expected_annotation: Callable[[str], str | None]
    _abs_overload_class_expected_candidates: Callable[[str], tuple[TypeKey, ...]]
    _hash_argument_expected_annotation: Callable[[], str | None]
    _len_argument_expected_annotation: Callable[[], str | None]
    _str_argument_expected_annotation: Callable[[], str | None]
    _lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]]
    _method_return_annotation_accepts_expected: Callable[[FunctionDef, str], bool]
    _is_soft_interface_class: Callable[[ClassDef], bool]
    _qualified_class_name: Callable[[ClassDef], str]
    _class_has_eq_method: Callable[[ClassDef], bool]
    _class_has_hash_method: Callable[[ClassDef], bool]
    _class_has_len_method: Callable[[ClassDef], bool]
    _class_has_str_method: Callable[[ClassDef], bool]
    _narrow_args_for_params: Callable[..., list[AbstractValue] | None]
    _type_set_assignable_to: Callable[..., bool]

    _round_call_expected_annotations: Callable[..., object]
    _round_number_expected_annotation: Callable[..., str | None]
    _pow_call_expected_annotations: Callable[..., object]
    _pow_mod_operand_expected_annotations: Callable[..., tuple[str, str, str] | None]
    _divmod_call_expected_annotations: Callable[..., object]
    _divmod_operand_expected_annotations: Callable[..., tuple[str | None, str | None]]
    _alloc_call_expected_annotations: Callable[..., object]
    _dealloc_call_expected_annotations: Callable[..., object]
    _abs_call_expected_annotations: Callable[..., object]
    _hash_call_expected_annotations: Callable[..., object]
    _len_call_expected_annotations: Callable[..., object]
    _str_call_expected_annotations: Callable[..., object]


class NumericBuiltins:
    """Infer arguments for builtins such as round/pow/abs/hash/len/alloc."""

    def _round_call_expected_annotations(
        self: _NumericBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        round_number_expected_annotation = (
            # Cross-responsibility host contract.
            self._round_number_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations_from_param_map = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if len(keyword_map) != len(projected_kwargs) or any(
            name not in {"number", "ndigits"} for name in keyword_map
        ):
            return None
        if len(projected_args) > 2:
            return None
        if "number" in keyword_map and projected_args:
            return None
        if "ndigits" in keyword_map and len(projected_args) >= 2:
            return None
        if not projected_args and "number" not in keyword_map:
            return None
        has_ndigits = len(projected_args) == 2 or "ndigits" in keyword_map
        number_expected = round_number_expected_annotation(
            expected_return, has_ndigits=has_ndigits
        )
        if number_expected is None:
            return None
        return call_layout_expected_annotations_from_param_map(
            ("number", "ndigits"),
            projected_args,
            projected_kwargs,
            {"number": number_expected, "ndigits": "int64" if has_ndigits else None},
        )

    def _round_number_expected_annotation(
        self: _NumericBuiltinsHost, expected_return: str, *, has_ndigits: bool
    ) -> str | None:
        numeric_primitive_expected_candidates = (
            # Cross-responsibility host contract.
            self._numeric_primitive_expected_candidates  # pyright: ignore[reportPrivateUsage]
        )
        expected_accepts_type = (
            # Cross-responsibility host contract.
            self._expected_accepts_type  # pyright: ignore[reportPrivateUsage]
        )
        round_result_type = (
            # Cross-responsibility host contract.
            self._round_result_type  # pyright: ignore[reportPrivateUsage]
        )
        type_candidates_expected_annotation = (
            # Cross-responsibility host contract.
            self._type_candidates_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        candidates = [
            typ
            for typ in numeric_primitive_expected_candidates()
            if expected_accepts_type(
                expected_return,
                round_result_type(typ, has_ndigits=has_ndigits),
            )
        ]
        return type_candidates_expected_annotation(candidates)

    def _pow_call_expected_annotations(
        self: _NumericBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        pow_mod_operand_expected_annotations = (
            # Cross-responsibility host contract.
            self._pow_mod_operand_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations_from_param_map = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) + len(projected_kwargs) != 3:
            return None
        operand_expected = pow_mod_operand_expected_annotations(expected_return)
        if operand_expected is None:
            return None
        base_expected, exp_expected, mod_expected = operand_expected
        return call_layout_expected_annotations_from_param_map(
            ("base", "exp", "mod"),
            projected_args,
            projected_kwargs,
            {"base": base_expected, "exp": exp_expected, "mod": mod_expected},
        )

    def _pow_mod_operand_expected_annotations(
        self: _NumericBuiltinsHost, expected_return: str
    ) -> tuple[str, str, str] | None:
        integer_primitive_expected_candidates = (
            # Cross-responsibility host contract.
            self._integer_primitive_expected_candidates  # pyright: ignore[reportPrivateUsage]
        )
        type_candidates_expected_annotation = (
            # Cross-responsibility host contract.
            self._type_candidates_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        pow_mod_result_type = (
            # Cross-responsibility host contract.
            self._pow_mod_result_type  # pyright: ignore[reportPrivateUsage]
        )
        expected_accepts_type = (
            # Cross-responsibility host contract.
            self._expected_accepts_type  # pyright: ignore[reportPrivateUsage]
        )
        integer_types = integer_primitive_expected_candidates()
        exp_expected = type_candidates_expected_annotation(integer_types)
        base_candidates: set[TypeKey] = set()
        mod_candidates: set[TypeKey] = set()
        exp_type = parse_type("int64")
        for base_type in integer_types:
            for mod_type in integer_types:
                result_type = pow_mod_result_type(base_type, exp_type, mod_type)
                if result_type is None or not expected_accepts_type(
                    expected_return, result_type
                ):
                    continue
                base_candidates.add(base_type)
                mod_candidates.add(mod_type)
        base_expected = type_candidates_expected_annotation(base_candidates)
        mod_expected = type_candidates_expected_annotation(mod_candidates)
        if base_expected is None or exp_expected is None or mod_expected is None:
            return None
        return base_expected, exp_expected, mod_expected

    def _divmod_call_expected_annotations(
        self: _NumericBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        expected_tuple_element_annotations = (
            # Cross-responsibility host contract.
            self._expected_tuple_element_annotations  # pyright: ignore[reportPrivateUsage]
        )
        divmod_operand_expected_annotations = (
            # Cross-responsibility host contract.
            self._divmod_operand_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations_from_param_map = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) + len(projected_kwargs) != 2:
            return None
        tuple_expected = expected_tuple_element_annotations(expected_return, 2)
        if tuple_expected is None:
            return None
        left_expected, right_expected = divmod_operand_expected_annotations(
            *tuple_expected
        )
        if left_expected is None or right_expected is None:
            return None
        return call_layout_expected_annotations_from_param_map(
            ("x", "y"),
            projected_args,
            projected_kwargs,
            {"x": left_expected, "y": right_expected},
        )

    def _divmod_operand_expected_annotations(
        self: _NumericBuiltinsHost,
        quotient_expected: str,
        remainder_expected: str,
    ) -> tuple[str | None, str | None]:
        integer_primitive_expected_candidates = (
            # Cross-responsibility host contract.
            self._integer_primitive_expected_candidates  # pyright: ignore[reportPrivateUsage]
        )
        binop_result_type = (
            # Cross-responsibility host contract.
            self._binop_result_type  # pyright: ignore[reportPrivateUsage]
        )
        modulo_result_type = (
            # Cross-responsibility host contract.
            self._modulo_result_type  # pyright: ignore[reportPrivateUsage]
        )
        expected_accepts_type = (
            # Cross-responsibility host contract.
            self._expected_accepts_type  # pyright: ignore[reportPrivateUsage]
        )
        type_candidates_expected_annotation = (
            # Cross-responsibility host contract.
            self._type_candidates_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        left_candidates: set[TypeKey] = set()
        right_candidates: set[TypeKey] = set()
        integer_types = integer_primitive_expected_candidates()
        for left_type in integer_types:
            for right_type in integer_types:
                quotient_type = binop_result_type("//", left_type, right_type)
                remainder_type = modulo_result_type(left_type, right_type)
                if quotient_type is None or remainder_type is None:
                    continue
                if not expected_accepts_type(quotient_expected, quotient_type):
                    continue
                if not expected_accepts_type(remainder_expected, remainder_type):
                    continue
                left_candidates.add(left_type)
                right_candidates.add(right_type)
        return (
            type_candidates_expected_annotation(left_candidates),
            type_candidates_expected_annotation(right_candidates),
        )

    def _alloc_call_expected_annotations(
        self: _NumericBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        alloc_type_arg_expected_annotation = (
            # Cross-responsibility host contract.
            self._alloc_type_arg_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations_from_param_map = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        type_expected = alloc_type_arg_expected_annotation(expected_return)
        if type_expected is None:
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return call_layout_expected_annotations_from_param_map(
            ("type", "count"),
            projected_args,
            projected_kwargs,
            {"type": type_expected, "count": "int64"},
        )

    def _alloc_type_arg_expected_annotation(
        self: _NumericBuiltinsHost, expected_return: str
    ) -> str | None:
        try:
            expected_type = parse_type(expected_return)
        except ValueError:
            return None
        candidates = (
            expected_type.args
            if expected_type.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
            else (expected_type,)
        )
        if not candidates:
            return None
        type_object_candidates: list[TypeKey] = []
        for candidate in candidates:
            if candidate.kind != TypeKind.REF or not candidate.args:
                return None
            type_object_candidates.append(
                TypeKey(TypeKind.TYPE_OBJECT, args=(candidate.args[0],))
            )
        return TypeSet.from_iterable(type_object_candidates).to_storage_type()

    def _dealloc_call_expected_annotations(
        self: _NumericBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_accepts_type = (
            # Cross-responsibility host contract.
            self._expected_accepts_type  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations_from_param_map = (
            # Cross-concern host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_type(expected_return, "NoneType"):
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return call_layout_expected_annotations_from_param_map(
            ("ptr",),
            projected_args,
            projected_kwargs,
            {"ptr": "variant[ref[unknown], uref]"},
        )

    def _abs_call_expected_annotations(
        self: _NumericBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        abs_argument_expected_annotation = (
            # Cross-concern host contract.
            self._abs_argument_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-concern host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-concern host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations_from_param_map = (
            # Cross-concern host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        arg_expected = abs_argument_expected_annotation(expected_return)
        if arg_expected is None:
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return call_layout_expected_annotations_from_param_map(
            ("obj",),
            projected_args,
            projected_kwargs,
            {"obj": arg_expected},
        )

    def _abs_argument_expected_annotation(
        self: _NumericBuiltinsHost, expected_return: str
    ) -> str | None:
        numeric_primitive_expected_candidates = (
            # Cross-concern host contract.
            self._numeric_primitive_expected_candidates  # pyright: ignore[reportPrivateUsage]
        )
        expected_accepts_type = (
            # Cross-concern host contract.
            self._expected_accepts_type  # pyright: ignore[reportPrivateUsage]
        )
        abs_overload_class_expected_candidates = (
            # Cross-concern host contract.
            self._abs_overload_class_expected_candidates  # pyright: ignore[reportPrivateUsage]
        )
        type_candidates_expected_annotation = (
            # Cross-concern host contract.
            self._type_candidates_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        candidates: list[TypeKey] = [
            typ
            for typ in numeric_primitive_expected_candidates()
            if expected_accepts_type(expected_return, str(typ))
        ]
        candidates.extend(abs_overload_class_expected_candidates(expected_return))
        return type_candidates_expected_annotation(candidates)

    def _abs_overload_class_expected_candidates(
        self: _NumericBuiltinsHost, expected_return: str
    ) -> tuple[TypeKey, ...]:
        # Cross-concern host contract.
        class_defs = self._class_defs  # pyright: ignore[reportPrivateUsage]
        is_soft_interface_class = (
            # Cross-concern host contract.
            self._is_soft_interface_class  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-concern host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        method_return_annotation_accepts_expected = (
            # Cross-concern host contract.
            self._method_return_annotation_accepts_expected  # pyright: ignore[reportPrivateUsage]
        )
        qualified_class_name = (
            # Cross-concern host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        candidates: list[TypeKey] = []
        for class_def in class_defs():
            if is_soft_interface_class(class_def):
                continue
            methods = lookup_methods(class_def, "__abs__")
            if not methods:
                continue
            if not any(
                method_return_annotation_accepts_expected(method, expected_return)
                for method in methods
            ):
                continue
            candidates.append(parse_type(qualified_class_name(class_def)))
        return tuple(candidates)

    def _hash_call_expected_annotations(
        self: _NumericBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_accepts_type = (
            # Cross-concern host contract.
            self._expected_accepts_type  # pyright: ignore[reportPrivateUsage]
        )
        hash_argument_expected_annotation = (
            # Cross-concern host contract.
            self._hash_argument_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-concern host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-concern host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations_from_param_map = (
            # Cross-concern host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_type(expected_return, "int64"):
            return None
        arg_expected = hash_argument_expected_annotation()
        if arg_expected is None:
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return call_layout_expected_annotations_from_param_map(
            ("obj",),
            projected_args,
            projected_kwargs,
            {"obj": arg_expected},
        )

    def _hash_argument_expected_annotation(self: _NumericBuiltinsHost) -> str | None:
        numeric_primitive_expected_candidates = (
            # Cross-concern host contract.
            self._numeric_primitive_expected_candidates  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-concern host contract.
        class_defs = self._class_defs  # pyright: ignore[reportPrivateUsage]
        is_soft_interface_class = (
            # Cross-concern host contract.
            self._is_soft_interface_class  # pyright: ignore[reportPrivateUsage]
        )
        class_has_hash_method = (
            # Cross-concern host contract.
            self._class_has_hash_method  # pyright: ignore[reportPrivateUsage]
        )
        class_has_eq_method = (
            # Cross-concern host contract.
            self._class_has_eq_method  # pyright: ignore[reportPrivateUsage]
        )
        qualified_class_name = (
            # Cross-concern host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        type_candidates_expected_annotation = (
            # Cross-concern host contract.
            self._type_candidates_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        candidates: list[TypeKey] = [
            *numeric_primitive_expected_candidates(),
            parse_type("str"),
            parse_type("NoneType"),
        ]
        for class_def in class_defs():
            if is_soft_interface_class(class_def):
                continue
            if not class_has_hash_method(class_def) or not class_has_eq_method(
                class_def
            ):
                continue
            candidates.append(parse_type(qualified_class_name(class_def)))
        return type_candidates_expected_annotation(candidates)

    def _len_call_expected_annotations(
        self: _NumericBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_accepts_type = (
            # Cross-concern host contract.
            self._expected_accepts_type  # pyright: ignore[reportPrivateUsage]
        )
        len_argument_expected_annotation = (
            # Cross-concern host contract.
            self._len_argument_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-concern host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-concern host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations_from_param_map = (
            # Cross-concern host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_type(expected_return, "int64"):
            return None
        obj_expected = len_argument_expected_annotation()
        if obj_expected is None:
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return call_layout_expected_annotations_from_param_map(
            ("obj",),
            projected_args,
            projected_kwargs,
            {"obj": obj_expected},
        )

    def _len_argument_expected_annotation(self: _NumericBuiltinsHost) -> str | None:
        # Cross-concern host contract.
        class_defs = self._class_defs  # pyright: ignore[reportPrivateUsage]
        is_soft_interface_class = (
            # Cross-concern host contract.
            self._is_soft_interface_class  # pyright: ignore[reportPrivateUsage]
        )
        class_has_len_method = (
            # Cross-concern host contract.
            self._class_has_len_method  # pyright: ignore[reportPrivateUsage]
        )
        qualified_class_name = (
            # Cross-concern host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        type_candidates_expected_annotation = (
            # Cross-concern host contract.
            self._type_candidates_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        candidates: list[TypeKey] = [
            parse_type("array[unknown]"),
            parse_type("dict[unknown, unknown]"),
            parse_type("dict_items[unknown, unknown]"),
            parse_type("dict_keys[unknown]"),
            parse_type("dict_values[unknown]"),
            parse_type("ilist[unknown]"),
            parse_type("iter[unknown]"),
            parse_type("list[unknown]"),
            parse_type("range"),
            parse_type("set[unknown]"),
            parse_type("str"),
        ]
        for class_def in class_defs():
            if is_soft_interface_class(class_def):
                continue
            if not class_has_len_method(class_def):
                continue
            candidates.append(parse_type(qualified_class_name(class_def)))
        return type_candidates_expected_annotation(candidates)

    def _class_has_len_method(self: _NumericBuiltinsHost, class_def: ClassDef) -> bool:
        qualified_class_name = (
            # Cross-concern host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-concern host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-concern host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        narrow_args_for_params = (
            # Cross-concern host contract.
            self._narrow_args_for_params  # pyright: ignore[reportPrivateUsage]
        )
        receiver = AbstractValue.of_type(
            qualified_class_name(class_def),
            origin=f"{class_def.name} len receiver",
        )
        for method in lookup_methods(class_def, "__len__"):
            if method.return_annotation is None or not type_set_assignable_to(
                TypeSet.of(method.return_annotation), "int64"
            ):
                continue
            if narrow_args_for_params(method, [receiver]) is not None:
                return True
        return False

    def _str_call_expected_annotations(
        self: _NumericBuiltinsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        expected_accepts_type = (
            # Cross-responsibility host contract.
            self._expected_accepts_type  # pyright: ignore[reportPrivateUsage]
        )
        str_argument_expected_annotation = (
            # Cross-responsibility host contract.
            self._str_argument_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        projected_positional_arg_exprs = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_exprs  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations_from_param_map = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations_from_param_map  # pyright: ignore[reportPrivateUsage]
        )
        if not expected_accepts_type(expected_return, "str"):
            return None
        value_expected = str_argument_expected_annotation()
        if value_expected is None:
            return None
        projected_args = projected_positional_arg_exprs(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if not projected_args and not projected_kwargs:
            return None
        return call_layout_expected_annotations_from_param_map(
            ("value",),
            projected_args,
            projected_kwargs,
            {"value": value_expected},
        )

    def _str_argument_expected_annotation(self: _NumericBuiltinsHost) -> str | None:
        numeric_primitive_expected_candidates = (
            # Cross-responsibility host contract.
            self._numeric_primitive_expected_candidates  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-responsibility host contract.
        class_defs = self._class_defs  # pyright: ignore[reportPrivateUsage]
        is_soft_interface_class = (
            # Cross-responsibility host contract.
            self._is_soft_interface_class  # pyright: ignore[reportPrivateUsage]
        )
        class_has_str_method = (
            # Cross-responsibility host contract.
            self._class_has_str_method  # pyright: ignore[reportPrivateUsage]
        )
        qualified_class_name = (
            # Cross-responsibility host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        type_candidates_expected_annotation = (
            # Cross-responsibility host contract.
            self._type_candidates_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        candidates: list[TypeKey] = [
            *numeric_primitive_expected_candidates(),
            parse_type("NoneType"),
            parse_type("str"),
        ]
        for class_def in class_defs():
            if is_soft_interface_class(class_def):
                continue
            if not class_has_str_method(class_def):
                continue
            candidates.append(parse_type(qualified_class_name(class_def)))
        return type_candidates_expected_annotation(candidates)
