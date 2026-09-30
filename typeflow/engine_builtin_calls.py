"""TypeFlow fixed builtin and constructor call responsibilities."""

from __future__ import annotations

__all__ = ["BuiltinCalls"]

from collections.abc import Callable, Iterable
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import (
    FLOAT_PRIMITIVES,
    INTEGER_LIKE_PRIMITIVES,
    INTEGER_PRIMITIVES,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.model import (
    Call,
    DictLiteral,
    Expr,
    LambdaExpr,
    LocalFunctionExpr,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)

_ExpectedAnnotations = tuple[
    tuple[str | None, ...] | None, dict[str, str | None] | None
] | None


class _BuiltinCallsHost(Protocol):
    """builtin 与 constructor expected-type 推导所需的最小宿主协作契约。"""

    _qualified_class_name: Callable[..., str]
    _lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]]
    _type_set_assignable_to: Callable[..., bool]
    _narrow_args_for_params: Callable[..., list[AbstractValue] | None]
    _annotation_contains_generic: Callable[..., bool]
    _resolve_annotation: Callable[..., str | None]
    _annotation_members: Callable[..., tuple[TypeKey, ...]]
    _direct_primitive_constructor_type: Callable[..., TypeKey | None]
    _expected_accepts_type: Callable[..., bool]
    _projected_positional_arg_exprs: Callable[..., tuple[Expr, ...] | None]
    _projected_call_kwargs: Callable[..., tuple[tuple[str, Expr], ...] | None]
    _call_layout_expected_annotations_from_param_map: Callable[..., _ExpectedAnnotations]
    _class_defs: Callable[..., tuple[ClassDef, ...]]
    _is_soft_interface_class: Callable[..., bool]
    _str_argument_expected_annotation: Callable[..., str | None]
    _expected_accepts_bool: Callable[..., bool]
    _static_expected_binding_value_for_expr: Callable[..., AbstractValue | None]
    _iterable_source_expected_annotation: Callable[..., str]
    _expected_dict_entry_annotations: Callable[..., tuple[str, str] | None]
    _container_constructor_source_expected_annotation: Callable[..., str | None]
    _numeric_primitive_expected_candidates: Callable[..., tuple[TypeKey, ...]]
    _bool_overload_class_expected_candidates: Callable[..., tuple[TypeKey, ...]]
    _type_candidates_expected_annotation: Callable[..., str | None]
    _integer_primitive_expected_candidates: Callable[..., tuple[TypeKey, ...]]

    _class_has_str_method: Callable[..., bool]
    _method_return_annotation_accepts_expected: Callable[..., bool]
    _direct_primitive_constructor_call_expected_annotations: Callable[..., object]
    _direct_primitive_constructor_arg_expected_annotation: Callable[..., str | None]
    _type_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _type_call_subject_expected_annotation: Callable[..., str | None]
    _fixed_builtin_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _print_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _hasattr_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _fixed_builtin_param_expected_annotations: Callable[..., _ExpectedAnnotations]
    _callable_param_expected_annotations_from_expr: Callable[..., tuple[str, ...] | None]
    _callable_expected_annotation: Callable[..., str]
    _dict_call_expected_annotations: Callable[..., _ExpectedAnnotations]
    _dict_constructor_source_expected_annotation: Callable[..., str]
    _container_constructor_call_expected_annotations: Callable[..., _ExpectedAnnotations]


class BuiltinCalls:
    """推导 primitive、type、print、dict 和 container constructor calls。"""

    def _class_has_str_method(self: _BuiltinCallsHost, class_def: ClassDef) -> bool:
        receiver = AbstractValue.of_type(
            self._qualified_class_name(class_def),
            origin=f"{class_def.name} str receiver",
        )
        for method in self._lookup_methods(class_def, "__str__"):
            if method.return_annotation is None or not self._type_set_assignable_to(
                TypeSet.of(method.return_annotation), "str"
            ):
                continue
            if self._narrow_args_for_params(method, [receiver]) is not None:
                return True
        return False

    def _method_return_annotation_accepts_expected(
        self: _BuiltinCallsHost, method: FunctionDef, expected_return: str
    ) -> bool:
        if method.return_annotation is None:
            return False
        if method.type_params and self._annotation_contains_generic(
            method.return_annotation, set(method.type_params)
        ):
            return False
        try:
            resolved = self._resolve_annotation(method.return_annotation)
        except TypeFlowError as exc:
            if "cannot use type 'Self." in str(exc):
                return False
            raise
        if resolved is None:
            return False
        try:
            return self._type_set_assignable_to(
                TypeSet.from_iterable(self._annotation_members(resolved)),
                expected_return,
            )
        except (TypeFlowError, ValueError):
            return False

    def _direct_primitive_constructor_call_expected_annotations(
        self: _BuiltinCallsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        typ = self._direct_primitive_constructor_type(expr.name)
        if typ is None or not self._expected_accepts_type(expected_return, str(typ)):
            return None
        value_expected = self._direct_primitive_constructor_arg_expected_annotation(typ)
        if value_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if not projected_args and not projected_kwargs:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("value",),
            projected_args,
            projected_kwargs,
            {"value": value_expected},
        )

    def _direct_primitive_constructor_arg_expected_annotation(
        self: _BuiltinCallsHost, typ: TypeKey
    ) -> str | None:
        if typ == parse_type("bool"):
            candidates = [
                *self._numeric_primitive_expected_candidates(),
                *self._bool_overload_class_expected_candidates(),
            ]
            return self._type_candidates_expected_annotation(candidates)
        if typ in INTEGER_PRIMITIVES or typ in FLOAT_PRIMITIVES:
            return self._type_candidates_expected_annotation(
                self._numeric_primitive_expected_candidates()
            )
        return None

    def _bool_overload_class_expected_candidates(
        self: _BuiltinCallsHost,
    ) -> tuple[TypeKey, ...]:
        candidates: list[TypeKey] = []
        for class_def in self._class_defs():
            if self._is_soft_interface_class(class_def):
                continue
            methods = self._lookup_methods(class_def, "__bool__")
            if not methods:
                continue
            if not any(
                self._method_return_annotation_accepts_expected(method, "bool")
                for method in methods
            ):
                continue
            candidates.append(parse_type(self._qualified_class_name(class_def)))
        return tuple(candidates)

    def _type_call_expected_annotations(
        self: _BuiltinCallsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        subject_expected = self._type_call_subject_expected_annotation(expected_return)
        if subject_expected is None:
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        return self._call_layout_expected_annotations_from_param_map(
            ("obj",),
            projected_args,
            projected_kwargs,
            {"obj": subject_expected},
        )

    def _type_call_subject_expected_annotation(
        self: _BuiltinCallsHost, expected_return: str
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
        subject_candidates: list[TypeKey] = []
        for candidate in candidates:
            if candidate.kind != TypeKind.TYPE_OBJECT or not candidate.args:
                return None
            subject_candidates.extend(type_members_from_storage_type(candidate.args[0]))
        return TypeSet.from_iterable(subject_candidates).to_storage_type()

    def _numeric_primitive_expected_candidates(
        self: _BuiltinCallsHost,
    ) -> tuple[TypeKey, ...]:
        return tuple(sorted((*INTEGER_LIKE_PRIMITIVES, *FLOAT_PRIMITIVES)))

    def _integer_primitive_expected_candidates(
        self: _BuiltinCallsHost,
    ) -> tuple[TypeKey, ...]:
        return tuple(sorted(INTEGER_PRIMITIVES))

    def _type_candidates_expected_annotation(
        self: _BuiltinCallsHost, candidates: Iterable[TypeKey]
    ) -> str | None:
        candidates = tuple(candidates)
        if not candidates:
            return None
        return TypeSet.from_iterable(candidates).to_storage_type()

    def _fixed_builtin_call_expected_annotations(
        self: _BuiltinCallsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if expr.name == "range":
            if not self._expected_accepts_type(expected_return, "range"):
                return None
            return self._fixed_builtin_param_expected_annotations(
                expr,
                ("start", "stop", "step"),
                {"start": "int64", "stop": "int64", "step": "int64"},
                required_count=1,
            )
        if expr.name == "slice":
            if not self._expected_accepts_type(expected_return, "slice"):
                return None
            bound = "variant[int64, NoneType]"
            return self._fixed_builtin_param_expected_annotations(
                expr,
                ("start", "stop", "step"),
                {"start": bound, "stop": bound, "step": bound},
                required_count=1,
            )
        if expr.name == "ord":
            if not self._expected_accepts_type(expected_return, "int64"):
                return None
            return self._fixed_builtin_param_expected_annotations(
                expr,
                ("value",),
                {"value": "str"},
                required_count=1,
            )
        if expr.name == "chr":
            if not self._expected_accepts_type(expected_return, "str"):
                return None
            return self._fixed_builtin_param_expected_annotations(
                expr,
                ("value",),
                {"value": "int64"},
                required_count=1,
            )
        return None

    def _print_call_expected_annotations(
        self: _BuiltinCallsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if not self._expected_accepts_type(expected_return, "NoneType"):
            return None
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        value_expected = self._str_argument_expected_annotation()
        keyword_expected = {
            name: "variant[str, NoneType]" if name in {"sep", "end"} else None
            for name, _ in projected_kwargs
        }
        positional_expected = tuple(value_expected for _ in projected_args)
        if not any(expected is not None for expected in positional_expected) and not any(
            expected is not None for expected in keyword_expected.values()
        ):
            return None
        return positional_expected, keyword_expected

    def _hasattr_call_expected_annotations(
        self: _BuiltinCallsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        if not self._expected_accepts_bool(expected_return):
            return None
        return self._fixed_builtin_param_expected_annotations(
            expr,
            ("obj", "name"),
            {"obj": None, "name": "str"},
            required_count=2,
        )

    def _fixed_builtin_param_expected_annotations(
        self: _BuiltinCallsHost,
        expr: Call,
        param_names: tuple[str, ...],
        param_expected: dict[str, str | None],
        *,
        required_count: int,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        layout = self._call_layout_expected_annotations_from_param_map(
            param_names,
            projected_args,
            projected_kwargs,
            param_expected,
        )
        if layout is None:
            return None
        positional_expected, keyword_expected = layout
        if len(projected_args) + len(projected_kwargs) < required_count:
            return None
        return positional_expected, keyword_expected

    def _callable_param_expected_annotations_from_expr(
        self: _BuiltinCallsHost,
        expr: Expr,
        env: TypeEnv,
        arity: int,
    ) -> tuple[str, ...] | None:
        if isinstance(expr, (LambdaExpr, LocalFunctionExpr)):
            params = expr.params
        else:
            value = self._static_expected_binding_value_for_expr(expr, env)
            if value is None or value.storage_type is None:
                return None
            try:
                typ = parse_type(value.storage_type)
            except ValueError:
                return None
            if typ.kind != TypeKind.CALLABLE or len(typ.args) != arity + 1:
                return None
            return tuple(str(arg) for arg in typ.args[:-1])
        if len(params) != arity:
            return None
        return tuple(param.annotation or "unknown" for param in params)

    def _callable_expected_annotation(
        self: _BuiltinCallsHost, params: tuple[str, ...], return_annotation: str
    ) -> str:
        return f"callable[[{', '.join(params)}], {return_annotation}]"

    def _dict_call_expected_annotations(
        self: _BuiltinCallsHost,
        expr: Call,
        env: TypeEnv,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        if len(projected_args) > 1:
            return None
        dict_expected = self._expected_dict_entry_annotations(expected_return)
        if dict_expected is None:
            return None
        key_expected, value_expected = dict_expected
        try:
            if not self._type_set_assignable_to(TypeSet.of("str"), key_expected):
                return None
        except (TypeFlowError, ValueError):
            return None
        source_expected = (
            self._dict_constructor_source_expected_annotation(
                projected_args[0], env, key_expected, value_expected
            )
            if projected_args
            else None
        )
        positional_expected = tuple(source_expected for _ in projected_args)
        keyword_expected: dict[str, str | None] = {}
        for name, value in projected_kwargs:
            is_source_keyword = (
                name == "source" and not projected_args and len(projected_kwargs) == 1
            )
            keyword_expected[name] = (
                self._dict_constructor_source_expected_annotation(
                    value, env, key_expected, value_expected
                )
                if is_source_keyword
                else value_expected
            )
        if not positional_expected and not any(
            expected is not None for expected in keyword_expected.values()
        ):
            return None
        return positional_expected, keyword_expected

    def _dict_constructor_source_expected_annotation(
        self: _BuiltinCallsHost,
        source_expr: Expr,
        env: TypeEnv,
        key_expected: str,
        value_expected: str,
    ) -> str:
        if isinstance(source_expr, DictLiteral):
            return f"dict[{key_expected}, {value_expected}]"
        source_value = self._static_expected_binding_value_for_expr(source_expr, env)
        if source_value is not None:
            source_storage = source_value.storage_type or source_value.type_set.to_storage_type()
            try:
                source_type = parse_type(source_storage)
            except ValueError:
                source_type = None
            if (
                source_type is not None
                and source_type.kind == TypeKind.DICT
                and len(source_type.args) == 2
            ):
                return f"dict[{key_expected}, {value_expected}]"
        pair_expected = f"tuple[{key_expected}, {value_expected}]"
        return self._iterable_source_expected_annotation(source_expr, pair_expected)

    def _container_constructor_call_expected_annotations(
        self: _BuiltinCallsHost,
        expr: Call,
        expected_return: str,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None:
        projected_args = self._projected_positional_arg_exprs(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if projected_args is None or projected_kwargs is None:
            return None
        keyword_map = {name: value for name, value in projected_kwargs}
        if any(name != "value" for name in keyword_map):
            return None
        if len(projected_args) > 1 or ("value" in keyword_map and projected_args):
            return None
        source_expr: Expr | None = projected_args[0] if projected_args else keyword_map.get("value")
        if source_expr is None:
            return None
        source_expected = self._container_constructor_source_expected_annotation(
            expr.name,
            expected_return,
            source_expr,
        )
        if source_expected is None:
            return None
        positional_expected: tuple[str | None, ...] = tuple(
            source_expected for _ in projected_args
        )
        keyword_expected: dict[str, str | None] = {
            name: source_expected for name in keyword_map
        }
        return positional_expected, keyword_expected
