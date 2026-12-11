"""TypeFlow generic expected-type binding responsibilities."""

from __future__ import annotations

__all__ = ["GenericExpectedTypes"]

from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
    literal_type,
)
from typeflow.engine_constants import DYNAMIC_KWARGS_NAME
from typeflow.engine_model import TypeFlowError
from typeflow.functions import (
    FunctionDef,
    FunctionParam,
)
from typeflow.model import (
    ArrayLiteral,
    BinOp,
    BoolLiteral,
    ConditionalExpr,
    DictLiteral,
    Expr,
    FieldAccess,
    HasAttr,
    IndexAccess,
    IsInstance,
    ListLiteral,
    Literal,
    Name,
    SetLiteral,
    SliceExpr,
    TupleLiteral,
    TypeIs,
    TypeLiteral,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VariantCons,
)
from typeflow.types import (
    TypeAliasResolver,
    TypeKey,
    TypeKind,
    parse_type,
)


class _GenericExpectedTypesHost(Protocol):
    """Minimal host collaboration contract required for generic expected-type binding."""

    current_module: str | None = None
    max_variant_members: int
    type_resolver: TypeAliasResolver

    def _function_param_expected_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _annotation_contains_generic(self, *args: object, **kwargs: object) -> bool: ...

    def _resolve_import_alias_type(self, typ: TypeKey) -> TypeKey: ...

    def _annotation_members(self, annotation: str) -> tuple[TypeKey, ...]: ...

    def _bind_generic_annotation(self, *args: object, **kwargs: object) -> bool: ...

    def _effective_param_annotation(
        self, *args: object, **kwargs: object
    ) -> str | None: ...

    def _resolve_annotation(self, annotation: str | None) -> str | None: ...

    def _check_type_visible(self, *args: object, **kwargs: object) -> None: ...

    def _closed_type_literal_name(self, name: str) -> str: ...

    def _type_of_value(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_isinstance_expr(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_type_is_expr(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _has_attr_value(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _field_access_with_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _index_access_with_values(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_binop(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_unaryop(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _refine_condition(
        self, expr: Expr, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv]: ...

    def _tuple_literal_from_values(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _array_literal_from_values(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _list_literal_from_values(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _set_literal_from_values(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _dict_literal_from_values(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _static_expected_binding_value_for_collection_literal(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _static_expected_binding_value_for_conditional(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _check_int_index(self, *args: object, **kwargs: object) -> None: ...

    def _slice_has_constant_bounds(self, expr: SliceExpr) -> bool: ...

    def _infer_variant_cons(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_unsafe_cast(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _binop_candidate_types(self, typ: TypeKey) -> tuple[TypeKey, ...]: ...

    def _generic_expected_bindings_from_static_args(
        self, *args: object, **kwargs: object
    ) -> dict[str, TypeSet]: ...

    def _bind_expected_generics_from_return_annotation(
        self, *args: object, **kwargs: object
    ) -> None: ...

    def _bind_expected_generic_from_static_expr(
        self, *args: object, **kwargs: object
    ) -> None: ...

    def _static_expected_binding_value_for_expr(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _static_expected_binding_value_for_boolop(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _static_expected_binding_value_has_operator_overload_risk(
        self: _GenericExpectedTypesHost, value: AbstractValue
    ) -> bool: ...

    def _static_expected_binding_is_bool_value(
        self, value: AbstractValue | None
    ) -> bool: ...

    def _static_expected_binding_value_for_atom(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _static_expected_binding_value_for_predicate(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _static_expected_binding_value_for_access(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _static_expected_binding_value_for_operator(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _static_expected_binding_value_for_special(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...


class GenericExpectedTypes:
    """Bind generic expected annotations from the return value and static parameters."""

    def _call_layout_expected_annotations(
        self: _GenericExpectedTypesHost,
        function: FunctionDef,
        params: tuple[FunctionParam, ...],
        positional_count: int,
        kwargs: tuple[tuple[str, Expr], ...],
        *,
        args: tuple[Expr, ...] = (),
        env: TypeEnv | None = None,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...], dict[str, str | None]] | None:
        function_param_expected_annotation = (
            # Cross-responsibility host contract.
            self._function_param_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        generic_expected_bindings_from_static_args = (
            # Cross-responsibility host contract.
            self._generic_expected_bindings_from_static_args  # pyright: ignore[reportPrivateUsage]
        )
        bind_expected_generics_from_return_annotation = (
            # Cross-responsibility host contract.
            self._bind_expected_generics_from_return_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if any(param.is_args or param.is_kwargs for param in params):
            return None
        if positional_count > len(params):
            return None
        supplied = {param.name for param in params[:positional_count]}
        name_to_param = {param.name: param for param in params}
        keyword_expected: dict[str, str | None] = {}
        for name, _ in kwargs:
            if name == DYNAMIC_KWARGS_NAME or name in supplied:
                return None
            param = name_to_param.get(name)
            if param is None:
                return None
            supplied.add(name)
            keyword_expected[name] = function_param_expected_annotation(function, param)
        for param in params:
            if param.name not in supplied and param.default is None:
                return None
        generic_bindings = generic_expected_bindings_from_static_args(
            function, params, args, kwargs, env
        )
        bind_expected_generics_from_return_annotation(
            function, expected_return, generic_bindings
        )
        positional_expected = tuple(
            function_param_expected_annotation(function, param, generic_bindings)
            for param in params[:positional_count]
        )
        keyword_expected = {
            name: function_param_expected_annotation(
                function, name_to_param[name], generic_bindings
            )
            for name in keyword_expected
        }
        return positional_expected, keyword_expected

    def _bind_expected_generics_from_return_annotation(
        self: _GenericExpectedTypesHost,
        function: FunctionDef,
        expected_return: str | None,
        bindings: dict[str, TypeSet],
    ) -> None:
        annotation_contains_generic = (
            # Cross-responsibility host contract.
            self._annotation_contains_generic  # pyright: ignore[reportPrivateUsage]
        )
        resolve_import_alias_type = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_type  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        bind_generic_annotation = (
            # Cross-responsibility host contract.
            self._bind_generic_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if (
            expected_return is None
            or not function.type_params
            or function.return_annotation is None
        ):
            return
        type_params = set(function.type_params)
        previous_module = self.current_module
        if function.module is not None:
            object.__setattr__(self, "current_module", function.module)
        try:
            if not annotation_contains_generic(function.return_annotation, type_params):
                return
            pattern = resolve_import_alias_type(
                self.type_resolver.resolve(
                    function.return_annotation, module=self.current_module
                )
            )
            expected_members = TypeSet.from_iterable(
                annotation_members(expected_return)
            )
            _ = bind_generic_annotation(
                pattern, expected_members, type_params, bindings
            )
        except (TypeFlowError, ValueError):
            return
        finally:
            object.__setattr__(self, "current_module", previous_module)

    def _generic_expected_bindings_from_static_args(
        self: _GenericExpectedTypesHost,
        function: FunctionDef,
        params: tuple[FunctionParam, ...],
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        env: TypeEnv | None,
    ) -> dict[str, TypeSet]:
        bind_expected_generic_from_static_expr = (
            # Cross-responsibility host contract.
            self._bind_expected_generic_from_static_expr  # pyright: ignore[reportPrivateUsage]
        )
        if env is None or not function.type_params:
            return {}
        type_params = set(function.type_params)
        bindings: dict[str, TypeSet] = {}
        previous_module = self.current_module
        if function.module is not None:
            object.__setattr__(self, "current_module", function.module)
        try:
            for param, arg_expr in zip(params, args, strict=False):
                bind_expected_generic_from_static_expr(
                    function, param, arg_expr, env, type_params, bindings
                )
            name_to_param = {param.name: param for param in params}
            for name, value_expr in kwargs:
                param = name_to_param.get(name)
                if param is not None:
                    bind_expected_generic_from_static_expr(
                        function, param, value_expr, env, type_params, bindings
                    )
        finally:
            object.__setattr__(self, "current_module", previous_module)
        return bindings

    def _bind_expected_generic_from_static_expr(
        self: _GenericExpectedTypesHost,
        _function: FunctionDef,
        param: FunctionParam,
        expr: Expr,
        env: TypeEnv,
        type_params: set[str],
        bindings: dict[str, TypeSet],
    ) -> None:
        effective_param_annotation = (
            # Cross-responsibility host contract.
            self._effective_param_annotation  # pyright: ignore[reportPrivateUsage]
        )
        annotation_contains_generic = (
            # Cross-responsibility host contract.
            self._annotation_contains_generic  # pyright: ignore[reportPrivateUsage]
        )
        static_expected_binding_value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        resolve_import_alias_type = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_type  # pyright: ignore[reportPrivateUsage]
        )
        bind_generic_annotation = (
            # Cross-responsibility host contract.
            self._bind_generic_annotation  # pyright: ignore[reportPrivateUsage]
        )
        param_annotation = effective_param_annotation(param, AbstractValue.unknown())
        if param_annotation is None:
            return
        try:
            if not annotation_contains_generic(param_annotation, type_params):
                return
            value = static_expected_binding_value_for_expr(expr, env)
            if value is None:
                return
            pattern = resolve_import_alias_type(
                self.type_resolver.resolve(param_annotation, module=self.current_module)
            )
            _ = bind_generic_annotation(pattern, value.type_set, type_params, bindings)
        except (TypeFlowError, ValueError):
            return

    def _static_expected_binding_value_for_expr(
        self: _GenericExpectedTypesHost, expr: Expr, env: TypeEnv
    ) -> AbstractValue | None:
        for resolver in (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_atom,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_predicate,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_access,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_operator,  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_special,  # pyright: ignore[reportPrivateUsage]
        ):
            value = resolver(expr, env)
            if value is not None:
                return value
        return None

    def _static_expected_binding_value_for_atom(
        self: _GenericExpectedTypesHost, expr: Expr, env: TypeEnv
    ) -> AbstractValue | None:
        """Resolve literals, type literals, and initialized names."""
        if isinstance(expr, BoolLiteral):
            return AbstractValue.of_type(
                "bool", const_value=expr.value, origin=str(expr)
            )
        if isinstance(expr, Literal):
            return AbstractValue.of_type(
                literal_type(expr.value), const_value=expr.value, origin=str(expr)
            )
        if isinstance(expr, TypeLiteral):
            # Cross-responsibility host contract.
            resolved = self._resolve_annotation(expr.type_name)  # pyright: ignore[reportPrivateUsage]
            if resolved is None:
                return None
            # Cross-responsibility host contract.
            self._check_type_visible(parse_type(resolved))  # pyright: ignore[reportPrivateUsage]
            # Cross-responsibility host contract.
            resolved = self._closed_type_literal_name(resolved)  # pyright: ignore[reportPrivateUsage]
            return AbstractValue.of_type(
                f"type[{resolved}]",
                const_value=resolved,
                origin=f"type literal {resolved}",
            )
        if not isinstance(expr, Name):
            return None
        binding = env.lookup(expr.name)
        if (
            binding is None
            or not binding.initialized
            or binding.deleted
            or binding.moved
        ):
            return None
        return binding.value

    def _static_expected_binding_value_for_predicate(
        self: _GenericExpectedTypesHost, expr: Expr, env: TypeEnv
    ) -> AbstractValue | None:
        """Resolve type-of, type predicates, and attribute existence predicates."""
        value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, TypeOf):
            value = value_for_expr(expr.expr, env)
            if value is None:
                return None
            try:
                # Cross-responsibility host contract.
                return self._type_of_value(value, env)  # pyright: ignore[reportPrivateUsage]
            except TypeFlowError:
                return None
        if isinstance(expr, IsInstance):
            value = value_for_expr(expr.expr, env)
            if value is None:
                return None
            try:
                # Cross-responsibility host contract.
                return self._infer_isinstance_expr(expr, value, env)  # pyright: ignore[reportPrivateUsage]
            except TypeFlowError:
                return None
        if isinstance(expr, TypeIs):
            value = value_for_expr(expr.expr, env)
            if value is None:
                return None
            try:
                # Cross-responsibility host contract.
                return self._infer_type_is_expr(expr, value, env)  # pyright: ignore[reportPrivateUsage]
            except TypeFlowError:
                return None
        if isinstance(expr, HasAttr):
            value = value_for_expr(expr.expr, env)
            if value is None:
                return None
            try:
                # Cross-responsibility host contract.
                return self._has_attr_value(value, expr.attr_name)  # pyright: ignore[reportPrivateUsage]
            except TypeFlowError:
                return None
        return None

    def _static_expected_binding_value_for_access(
        self: _GenericExpectedTypesHost, expr: Expr, env: TypeEnv
    ) -> AbstractValue | None:
        """Resolve field access and index access."""
        value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, FieldAccess):
            receiver = value_for_expr(expr.receiver, env)
            if receiver is None:
                return None
            try:
                # Cross-responsibility host contract.
                return self._field_access_with_value(expr, receiver, env)  # pyright: ignore[reportPrivateUsage]
            except TypeFlowError:
                return None
        if isinstance(expr, IndexAccess):
            receiver = value_for_expr(expr.receiver, env)
            index = value_for_expr(expr.index, env)
            if receiver is None or index is None:
                return None
            try:
                # Cross-responsibility host contract.
                return self._index_access_with_values(expr, receiver, index, env)  # pyright: ignore[reportPrivateUsage]
            except TypeFlowError:
                return None
        return None

    def _static_expected_binding_value_for_operator(
        self: _GenericExpectedTypesHost, expr: Expr, env: TypeEnv
    ) -> AbstractValue | None:
        """Resolve static values for boolean, binary, and unary operations."""
        value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, BinOp):
            if expr.op in {"and", "or"}:
                # Cross-responsibility host contract.
                return self._static_expected_binding_value_for_boolop(expr, env)  # pyright: ignore[reportPrivateUsage]
            left = value_for_expr(expr.left, env)
            right = value_for_expr(expr.right, env)
            if left is None or right is None:
                return None
            # Cross-responsibility host contract.
            if self._static_expected_binding_value_has_operator_overload_risk(  # pyright: ignore[reportPrivateUsage]
                left
                # Cross-responsibility host contract.
            ) or self._static_expected_binding_value_has_operator_overload_risk(right):  # pyright: ignore[reportPrivateUsage]
                return None
            try:
                # Cross-responsibility host contract.
                return self._infer_binop(  # pyright: ignore[reportPrivateUsage]
                    expr.op, left, right, site_key=f"static-expected-binop:{id(expr)}"
                )
            except TypeFlowError:
                return None
        if not isinstance(expr, UnaryOp):
            return None
        operand = value_for_expr(expr.operand, env)
        # Cross-responsibility host contract.
        if (
            operand is None
            or self._static_expected_binding_value_has_operator_overload_risk(  # pyright: ignore[reportPrivateUsage]  # Cross-responsibility contract
                operand
            )
        ):
            return None
        try:
            # Cross-responsibility host contract.
            return self._infer_unaryop(expr.op, operand)  # pyright: ignore[reportPrivateUsage]
        except TypeFlowError:
            return None

    def _static_expected_binding_value_for_special(
        self: _GenericExpectedTypesHost, expr: Expr, env: TypeEnv
    ) -> AbstractValue | None:
        """Resolve conditionals, collections, slices, variant construction, and unsafe cast."""
        value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, ConditionalExpr):
            # Cross-responsibility host contract.
            return self._static_expected_binding_value_for_conditional(expr, env)  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        value = self._static_expected_binding_value_for_collection_literal(expr, env)  # pyright: ignore[reportPrivateUsage]
        if value is not None:
            return value
        if isinstance(expr, SliceExpr):
            for part_name, part in (
                ("start", expr.start),
                ("stop", expr.stop),
                ("step", expr.step),
            ):
                if part is None:
                    continue
                part_value = value_for_expr(part, env)
                if part_value is None:
                    return None
                try:
                    # Cross-responsibility host contract.
                    self._check_int_index(part_value, f"slice {part_name}")  # pyright: ignore[reportPrivateUsage]
                except TypeFlowError:
                    return None
            return AbstractValue.of_type(
                "slice",
                # Cross-responsibility host contract.
                const_value=expr
                if (
                    self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]  # Cross-responsibility contract
                )(expr)
                else UNKNOWN_CONST,
                origin="slice",
            )
        if isinstance(expr, VariantCons):
            value = value_for_expr(expr.value, env)
            if value is None:
                return None
            try:
                # Cross-responsibility host contract.
                return self._infer_variant_cons(expr, value)  # pyright: ignore[reportPrivateUsage]
            except TypeFlowError:
                return None
        if isinstance(expr, UnsafeCast):
            value = value_for_expr(expr.value, env)
            if value is None:
                return None
            try:
                # Cross-responsibility host contract.
                return self._infer_unsafe_cast(expr, value)  # pyright: ignore[reportPrivateUsage]
            except TypeFlowError:
                return None
        return None

    def _static_expected_binding_value_for_conditional(
        self: _GenericExpectedTypesHost,
        expr: ConditionalExpr,
        env: TypeEnv,
    ) -> AbstractValue | None:
        """Resolve conditional expression branches for static generic binding."""
        static_expected_binding_value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        static_expected_binding_is_bool_value = (
            # Cross-responsibility host contract.
            self._static_expected_binding_is_bool_value  # pyright: ignore[reportPrivateUsage]
        )
        refine_condition = (
            # Cross-responsibility host contract.
            self._refine_condition  # pyright: ignore[reportPrivateUsage]
        )
        condition = static_expected_binding_value_for_expr(expr.condition, env)
        if condition is None or not static_expected_binding_is_bool_value(condition):
            return None
        if condition.const_value is True:
            true_env, _ = refine_condition(expr.condition, env)
            return static_expected_binding_value_for_expr(expr.true_expr, true_env)
        if condition.const_value is False:
            _, false_env = refine_condition(expr.condition, env)
            return static_expected_binding_value_for_expr(expr.false_expr, false_env)
        true_env, false_env = refine_condition(expr.condition, env)
        true_value = static_expected_binding_value_for_expr(expr.true_expr, true_env)
        false_value = static_expected_binding_value_for_expr(expr.false_expr, false_env)
        if true_value is None or false_value is None:
            return None
        return true_value.join(false_value, max_members=self.max_variant_members)

    def _static_expected_binding_value_for_collection_literal(
        self: _GenericExpectedTypesHost, expr: Expr, env: TypeEnv
    ) -> AbstractValue | None:
        """Materialize collection literals required for static generic binding."""
        static_expected_binding_value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        tuple_literal_from_values = (
            # Cross-responsibility host contract.
            self._tuple_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        array_literal_from_values = (
            # Cross-responsibility host contract.
            self._array_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        list_literal_from_values = (
            # Cross-responsibility host contract.
            self._list_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        set_literal_from_values = (
            # Cross-responsibility host contract.
            self._set_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        dict_literal_from_values = (
            # Cross-responsibility host contract.
            self._dict_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, TupleLiteral):
            values = tuple(
                static_expected_binding_value_for_expr(element, env)
                for element in expr.elements
            )
            if any(value is None for value in values):
                return None
            return tuple_literal_from_values(
                [value for value in values if value is not None], env=env
            )
        if isinstance(expr, (ArrayLiteral, ListLiteral, SetLiteral)):
            values = tuple(
                static_expected_binding_value_for_expr(element, env)
                for element in expr.elements
            )
            if any(value is None for value in values):
                return None
            concrete_values = [value for value in values if value is not None]
            if isinstance(expr, ArrayLiteral):
                try:
                    return array_literal_from_values(
                        expr, tuple(concrete_values), env=env
                    )
                except TypeFlowError:
                    return None
            if isinstance(expr, ListLiteral):
                return list_literal_from_values(expr, concrete_values, env=env)
            return set_literal_from_values(expr, concrete_values, env=env)
        if not isinstance(expr, DictLiteral):
            return None
        entries: list[tuple[AbstractValue, AbstractValue]] = []
        for key_expr, value_expr in expr.entries:
            key = static_expected_binding_value_for_expr(key_expr, env)
            value = static_expected_binding_value_for_expr(value_expr, env)
            if key is None or value is None:
                return None
            entries.append((key, value))
        return dict_literal_from_values(expr, entries, env=env)

    def _static_expected_binding_value_has_operator_overload_risk(
        self: _GenericExpectedTypesHost, value: AbstractValue
    ) -> bool:
        binop_candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        return any(
            candidate.kind == TypeKind.CLASS
            for member in value.type_set.members
            for candidate in binop_candidate_types(member)
        )

    def _static_expected_binding_is_bool_value(
        self: _GenericExpectedTypesHost, value: AbstractValue | None
    ) -> bool:
        if value is None or value.type_set != TypeSet.of(parse_type("bool")):
            return False
        return value.const_value is UNKNOWN_CONST or isinstance(value.const_value, bool)

    def _static_expected_binding_value_for_boolop(
        self: _GenericExpectedTypesHost, expr: BinOp, env: TypeEnv
    ) -> AbstractValue | None:
        static_expected_binding_value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        static_expected_binding_is_bool_value = (
            # Cross-responsibility host contract.
            self._static_expected_binding_is_bool_value  # pyright: ignore[reportPrivateUsage]
        )
        left = static_expected_binding_value_for_expr(expr.left, env)
        if not static_expected_binding_is_bool_value(left):
            return None
        assert left is not None
        if expr.op == "and":
            if left.const_value is False:
                return AbstractValue.of_type(
                    "bool", const_value=False, origin="static expected and"
                )
            if left.const_value is True:
                right = static_expected_binding_value_for_expr(expr.right, env)
                return right if static_expected_binding_is_bool_value(right) else None
            right = static_expected_binding_value_for_expr(expr.right, env)
            if not static_expected_binding_is_bool_value(right):
                return None
            const_value = (
                False
                if right is not None and right.const_value is False
                else UNKNOWN_CONST
            )
            return AbstractValue.of_type(
                "bool", const_value=const_value, origin="static expected and"
            )
        if expr.op == "or":
            if left.const_value is True:
                return AbstractValue.of_type(
                    "bool", const_value=True, origin="static expected or"
                )
            if left.const_value is False:
                right = static_expected_binding_value_for_expr(expr.right, env)
                return right if static_expected_binding_is_bool_value(right) else None
            right = static_expected_binding_value_for_expr(expr.right, env)
            if not static_expected_binding_is_bool_value(right):
                return None
            const_value = (
                True
                if right is not None and right.const_value is True
                else UNKNOWN_CONST
            )
            return AbstractValue.of_type(
                "bool", const_value=const_value, origin="static expected or"
            )
        return None
