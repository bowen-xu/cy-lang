"""TypeFlow statement transfer and exception edge analysis responsibility."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Protocol

__all__ = ["StatementTransferAnalysis"]

from typeflow.cfg import Edge
from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    BindingFact,
    TypeEnv,
    TypeSet,
)
from typeflow.model import (
    Expr,
    Invoke,
    Name,
    NewObject,
    VarDecl,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _StatementTransferHost(Protocol):
    """Minimal host contract required for statement transfer and exception edge analysis."""

    max_variant_members: int
    _initializing_module_globals: bool
    _return_annotation_stack: list[str | None]
    _refine_binding: Callable[..., TypeEnv]
    _resolve_annotation: Callable[[str | None], str | None]
    _is_ref_like_type: Callable[[TypeKey], bool]
    _static_exception_types: Callable[[Expr], Iterable[TypeKey] | None]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _annotation_members: Callable[[str], tuple[TypeKey, ...]]
    _type_assignable_to: Callable[[TypeKey, TypeKey], bool]
    _check_storage_hashability: Callable[[str | None], None]
    _assign_value_to_name: Callable[..., TypeEnv]
    _explicit_expr_storage_type: Callable[..., str | None]
    _check_assignable: Callable[..., None]
    _coerce_value_for_declared_storage: Callable[..., AbstractValue]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_expr_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]
    _invoke_expected_annotations: Callable[
        ...,
        tuple[tuple[str | None, ...] | None, dict[str, str | None] | None],
    ]
    _infer_call_parts_for_statement: Callable[
        ...,
        tuple[
            list[AbstractValue],
            tuple[Expr, ...],
            tuple[tuple[str, AbstractValue], ...],
            tuple[tuple[str, Expr], ...],
            TypeEnv,
        ],
    ]
    _type_object_constructor_expr_for_expected_value: Callable[
        [str, AbstractValue, str], NewObject | None
    ]
    _type_object_value_name: Callable[[AbstractValue], str]
    _infer_new_object_with_values: Callable[..., AbstractValue]
    _apply_constructor_effects: Callable[..., TypeEnv]
    _infer_invoke_with_values: Callable[..., AbstractValue]
    _infer_ambiguous_invoke_deref: Callable[
        [Invoke, AbstractValue, TypeEnv], AbstractValue | None
    ]
    _apply_invoke_effects: Callable[..., TypeEnv]

    def _transfer_exception_edge(self, edge: Edge, env: TypeEnv) -> TypeEnv: ...

    def _refine_exception_value_for_handler(
        self, value: Expr, type_set: TypeSet, env: TypeEnv
    ) -> TypeEnv: ...

    def _refine_exception_value_for_unhandled(
        self, value: Expr, handlers: tuple[str | None, ...], env: TypeEnv
    ) -> TypeEnv: ...

    def _bind_exception_value_from_edge(
        self, edge: Edge, value: Expr, env: TypeEnv
    ) -> TypeEnv: ...

    def _exception_payload_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _exception_value_type_set(
        self, value: Expr, env: TypeEnv
    ) -> TypeSet | None: ...

    def _exception_surface_type_set(self, type_set: TypeSet) -> TypeSet: ...

    def _exception_surface_members_from_types(
        self, types: Iterable[TypeKey]
    ) -> tuple[TypeKey, ...]: ...

    def _exception_surface_members_from_type(
        self, typ: TypeKey
    ) -> tuple[TypeKey, ...]: ...

    def _exception_type_set_matches_handler(
        self, possible: TypeSet, handler_type: str
    ) -> bool: ...

    def _exception_type_set_for_handler_edge(
        self, *args: object, **kwargs: object
    ) -> TypeSet: ...

    def _exception_type_set_may_be_unhandled(
        self, possible: TypeSet, handlers: tuple[str | None, ...]
    ) -> bool: ...

    def _unhandled_exception_type_set(
        self, possible: TypeSet, handlers: tuple[str | None, ...]
    ) -> TypeSet: ...

    def _exception_type_matches_any_handler(
        self, raised_type: TypeKey, handlers: tuple[str | None, ...]
    ) -> bool: ...

    def _declare(self, stmt: VarDecl, env: TypeEnv) -> TypeEnv: ...

    def _infer_decl_initializer_for_statement(
        self, initializer: Expr, env: TypeEnv, annotation: str | None
    ) -> tuple[AbstractValue, TypeEnv]: ...

    def _infer_invoke_for_statement(
        self, *args: object, **kwargs: object
    ) -> tuple[AbstractValue, TypeEnv]: ...

    def _infer_return_expr_for_statement(
        self, expr: Expr, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]: ...

    def _current_return_annotation(self) -> str | None: ...


class StatementTransferAnalysis:
    """Implements statement transfer for declarations, returns, and exception control edges."""

    def _transfer_exception_edge(
        self: _StatementTransferHost, edge: Edge, env: TypeEnv
    ) -> TypeEnv:
        exception_value_type_set = (
            # Cross-responsibility host contract.
            self._exception_value_type_set  # pyright: ignore[reportPrivateUsage]
        )
        exception_type_set_for_handler_edge = (
            # Cross-responsibility host contract.
            self._exception_type_set_for_handler_edge  # pyright: ignore[reportPrivateUsage]
        )
        refine_exception_value_for_handler = (
            # Cross-responsibility host contract.
            self._refine_exception_value_for_handler  # pyright: ignore[reportPrivateUsage]
        )
        bind_exception_value_from_edge = (
            # Cross-responsibility host contract.
            self._bind_exception_value_from_edge  # pyright: ignore[reportPrivateUsage]
        )
        refine_exception_value_for_unhandled = (
            # Cross-responsibility host contract.
            self._refine_exception_value_for_unhandled  # pyright: ignore[reportPrivateUsage]
        )
        exception_type_set_may_be_unhandled = (
            # Cross-responsibility host contract.
            self._exception_type_set_may_be_unhandled  # pyright: ignore[reportPrivateUsage]
        )
        exception_value = edge.exception_value
        if exception_value is None:
            return env
        possible = exception_value_type_set(exception_value, env)
        if possible is None or possible.is_top:
            return env
        handler_type = edge.exception_handler_type
        if handler_type is not None:
            handler_possible = exception_type_set_for_handler_edge(
                possible,
                handler_type,
                edge.exception_prior_handlers,
            )
            if handler_possible.is_bottom:
                return TypeEnv.unreachable()
            env = refine_exception_value_for_handler(
                exception_value, handler_possible, env
            )
            return bind_exception_value_from_edge(edge, exception_value, env)
        if edge.exception_bind_name is not None:
            return bind_exception_value_from_edge(edge, exception_value, env)
        handlers = edge.exception_unhandled_handlers
        if handlers is not None:
            if not exception_type_set_may_be_unhandled(possible, handlers):
                return TypeEnv.unreachable()
            return refine_exception_value_for_unhandled(exception_value, handlers, env)
        return env

    def _refine_exception_value_for_handler(
        self: _StatementTransferHost, value: Expr, type_set: TypeSet, env: TypeEnv
    ) -> TypeEnv:
        refine_binding = (
            # Cross-responsibility host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(value, Name):
            return env
        binding = env.lookup(value.name)
        if binding is None or not binding.initialized:
            return env
        return refine_binding(env, binding, type_set, "except handler")

    def _refine_exception_value_for_unhandled(
        self: _StatementTransferHost,
        value: Expr,
        handlers: tuple[str | None, ...],
        env: TypeEnv,
    ) -> TypeEnv:
        unhandled_exception_type_set = (
            # Cross-responsibility host contract.
            self._unhandled_exception_type_set  # pyright: ignore[reportPrivateUsage]
        )
        refine_binding = (
            # Cross-responsibility host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(value, Name):
            return env
        binding = env.lookup(value.name)
        if binding is None or not binding.initialized:
            return env
        remaining = unhandled_exception_type_set(binding.value.type_set, handlers)
        return refine_binding(env, binding, remaining, "unhandled exception")

    def _bind_exception_value_from_edge(
        self: _StatementTransferHost, edge: Edge, value: Expr, env: TypeEnv
    ) -> TypeEnv:
        exception_payload_value = (
            # Cross-responsibility host contract.
            self._exception_payload_value  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        bind_name = edge.exception_bind_name
        if bind_name is None:
            return env
        handler_type = edge.exception_handler_type
        binding_annotation = edge.exception_bind_annotation
        payload = exception_payload_value(value, env, handler_type, binding_annotation)
        annotation = resolve_annotation(binding_annotation) or resolve_annotation(
            handler_type
        )
        return env.assign(
            bind_name,
            payload,
            declared_type=annotation,
            storage_type=annotation or payload.type_set.to_storage_type(),
            initialized=True,
        )

    def _exception_payload_value(
        self: _StatementTransferHost,
        value: Expr,
        env: TypeEnv,
        handler_type: str | None,
        binding_annotation: str | None = None,
    ) -> AbstractValue:
        exception_value_type_set = (
            # Cross-responsibility host contract.
            self._exception_value_type_set  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        possible = exception_value_type_set(value, env)
        annotation = resolve_annotation(binding_annotation)
        if annotation is not None:
            annotation_type = parse_type(annotation)
            if is_ref_like_type(annotation_type):
                return AbstractValue.of_type(
                    annotation, origin=f"except {binding_annotation}"
                )
            if possible is not None and not possible.is_top:
                return AbstractValue.from_type_set(
                    possible,
                    storage_type=annotation,
                    origin=f"except {binding_annotation}",
                )
            return AbstractValue.of_type(
                annotation, origin=f"except {binding_annotation}"
            )
        if handler_type is not None:
            annotation = resolve_annotation(handler_type)
            if annotation is not None:
                return AbstractValue.of_type(
                    annotation, origin=f"except {handler_type}"
                )
        if isinstance(value, Name):
            binding = env.lookup(value.name)
            if binding is not None and binding.initialized:
                return binding.value
        if possible is not None and not possible.is_top:
            return AbstractValue.from_type_set(possible, origin="except payload")
        return AbstractValue.unknown(origin="except payload")

    def _exception_value_type_set(
        self: _StatementTransferHost, value: Expr, env: TypeEnv
    ) -> TypeSet | None:
        static_exception_types = (
            # Cross-responsibility host contract.
            self._static_exception_types  # pyright: ignore[reportPrivateUsage]
        )
        exception_surface_type_set = (
            # Cross-responsibility host contract.
            self._exception_surface_type_set  # pyright: ignore[reportPrivateUsage]
        )
        static_types = static_exception_types(value)
        if static_types is not None:
            return TypeSet.from_iterable(static_types)
        if isinstance(value, Name):
            binding = env.lookup(value.name)
            if binding is not None and binding.initialized:
                return exception_surface_type_set(binding.value.type_set)
        return None

    def _exception_surface_type_set(
        self: _StatementTransferHost, type_set: TypeSet
    ) -> TypeSet:
        exception_surface_members_from_type = (
            # Cross-responsibility host contract.
            self._exception_surface_members_from_type  # pyright: ignore[reportPrivateUsage]
        )
        if type_set.is_top or type_set.is_bottom:
            return type_set
        result = TypeSet.bottom()
        for typ in type_set.members:
            result = result.join(
                TypeSet.from_iterable(exception_surface_members_from_type(typ)),
                max_members=self.max_variant_members,
            )
        return result

    def _exception_surface_members_from_types(
        self: _StatementTransferHost, types: Iterable[TypeKey]
    ) -> tuple[TypeKey, ...]:
        exception_surface_members_from_type = (
            # Cross-responsibility host contract.
            self._exception_surface_members_from_type  # pyright: ignore[reportPrivateUsage]
        )
        result: list[TypeKey] = []
        for typ in types:
            for member in exception_surface_members_from_type(typ):
                if member not in result:
                    result.append(member)
        return tuple(result)

    def _exception_surface_members_from_type(
        self: _StatementTransferHost, typ: TypeKey
    ) -> tuple[TypeKey, ...]:
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        if is_ref_like_type(typ) and typ.args:
            return tuple(type_members_from_storage_type(typ.args[0]))
        if typ.kind == TypeKind.TYPE_OBJECT and typ.args:
            members = type_members_from_storage_type(typ.args[0])
            exception_members = tuple(
                member
                for member in members
                if member.kind == TypeKind.CLASS
                and lookup_class_by_name(str(member)) is not None
            )
            return exception_members or (typ,)
        return (typ,)

    def _exception_type_set_matches_handler(
        self: _StatementTransferHost, possible: TypeSet, handler_type: str
    ) -> bool:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        if possible.is_bottom:
            return False
        if possible.is_top:
            return True
        expected_members = annotation_members(handler_type)
        return any(
            type_assignable_to(raised_type, expected)
            for raised_type in possible.members
            for expected in expected_members
        )

    def _exception_type_set_for_handler_edge(
        self: _StatementTransferHost,
        possible: TypeSet,
        handler_type: str,
        prior_handlers: tuple[str | None, ...],
    ) -> TypeSet:
        exception_type_matches_any_handler = (
            # Cross-responsibility host contract.
            self._exception_type_matches_any_handler  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        if possible.is_bottom:
            return TypeSet.bottom()
        if possible.is_top:
            return (
                TypeSet.bottom()
                if any(handler is None for handler in prior_handlers)
                else possible
            )
        return TypeSet.from_iterable(
            raised_type
            for raised_type in possible.members
            if not exception_type_matches_any_handler(raised_type, prior_handlers)
            and any(
                type_assignable_to(raised_type, expected)
                for expected in annotation_members(handler_type)
            )
        )

    def _exception_type_set_may_be_unhandled(
        self: _StatementTransferHost,
        possible: TypeSet,
        handlers: tuple[str | None, ...],
    ) -> bool:
        exception_type_matches_any_handler = (
            # Cross-responsibility host contract.
            self._exception_type_matches_any_handler  # pyright: ignore[reportPrivateUsage]
        )
        if possible.is_bottom:
            return False
        if possible.is_top:
            return True
        for raised_type in possible.members:
            if not exception_type_matches_any_handler(raised_type, handlers):
                return True
        return False

    def _unhandled_exception_type_set(
        self: _StatementTransferHost,
        possible: TypeSet,
        handlers: tuple[str | None, ...],
    ) -> TypeSet:
        exception_type_matches_any_handler = (
            # Cross-responsibility host contract.
            self._exception_type_matches_any_handler  # pyright: ignore[reportPrivateUsage]
        )
        if possible.is_bottom or possible.is_top:
            return possible
        return TypeSet.from_iterable(
            raised_type
            for raised_type in possible.members
            if not exception_type_matches_any_handler(raised_type, handlers)
        )

    def _exception_type_matches_any_handler(
        self: _StatementTransferHost,
        raised_type: TypeKey,
        handlers: tuple[str | None, ...],
    ) -> bool:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        for handler_type in handlers:
            if handler_type is None:
                return True
            for expected in annotation_members(handler_type):
                if type_assignable_to(raised_type, expected):
                    return True
        return False

    def _declare(self: _StatementTransferHost, stmt: VarDecl, env: TypeEnv) -> TypeEnv:
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        check_storage_hashability = (
            # Cross-responsibility host contract.
            self._check_storage_hashability  # pyright: ignore[reportPrivateUsage]
        )
        infer_decl_initializer_for_statement = (
            # Cross-responsibility host contract.
            self._infer_decl_initializer_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_to_name = (
            # Cross-responsibility host contract.
            self._assign_value_to_name  # pyright: ignore[reportPrivateUsage]
        )
        explicit_expr_storage_type = (
            # Cross-responsibility host contract.
            self._explicit_expr_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        check_assignable = (
            # Cross-responsibility host contract.
            self._check_assignable  # pyright: ignore[reportPrivateUsage]
        )
        coerce_value_for_declared_storage = (
            # Cross-responsibility host contract.
            self._coerce_value_for_declared_storage  # pyright: ignore[reportPrivateUsage]
        )
        initializing_module_globals = (
            # Cross-responsibility host contract.
            self._initializing_module_globals  # pyright: ignore[reportPrivateUsage]
        )
        if stmt.initializer is None:
            annotation = resolve_annotation(stmt.annotation)
            check_storage_hashability(annotation)
            if initializing_module_globals and annotation is not None:
                return env.assign(
                    stmt.name,
                    AbstractValue.of_type(
                        annotation, origin=f"module global {stmt.name}"
                    ),
                    declared_type=annotation,
                    storage_type=annotation,
                    initialized=True,
                    scope="global",
                )
            value = AbstractValue.bottom()
            binding = BindingFact(
                name=stmt.name,
                declared_type=annotation,
                storage_type=annotation,
                value=value,
                initialized=False,
                scope="global" if initializing_module_globals else "local",
            )
            return env.with_binding(binding)
        annotation = resolve_annotation(stmt.annotation)
        value, env = infer_decl_initializer_for_statement(
            stmt.initializer, env, annotation
        )
        existing = env.lookup(stmt.name)
        if annotation is None and existing is not None and existing.initialized:
            return assign_value_to_name(
                stmt.name,
                value,
                env,
                storage_hint=explicit_expr_storage_type(stmt.initializer, value),
            )
        if annotation is not None:
            check_assignable(annotation, value)
            value = coerce_value_for_declared_storage(annotation, value)
            storage_type = annotation
        else:
            storage_type = (
                explicit_expr_storage_type(stmt.initializer, value)
                or value.type_set.to_storage_type()
            )
        return env.assign(
            stmt.name,
            value,
            declared_type=annotation,
            storage_type=storage_type,
            initialized=True,
            scope="global" if initializing_module_globals else "local",
        )

    def _infer_decl_initializer_for_statement(
        self: _StatementTransferHost,
        initializer: Expr,
        env: TypeEnv,
        annotation: str | None,
    ) -> tuple[AbstractValue, TypeEnv]:
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        if annotation is None:
            return infer_expr_for_statement(initializer, env)
        return infer_expr_for_statement_with_expected(initializer, env, annotation)

    def _infer_invoke_for_statement(
        self: _StatementTransferHost,
        expr: Invoke,
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[AbstractValue, TypeEnv]:
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        invoke_expected_annotations = (
            # Cross-responsibility host contract.
            self._invoke_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_parts_for_statement = (
            # Cross-responsibility host contract.
            self._infer_call_parts_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        type_object_constructor_expr_for_expected_value = (
            # Cross-responsibility host contract.
            self._type_object_constructor_expr_for_expected_value  # pyright: ignore[reportPrivateUsage]
        )
        type_object_value_name = (
            # Cross-responsibility host contract.
            self._type_object_value_name  # pyright: ignore[reportPrivateUsage]
        )
        infer_new_object_with_values = (
            # Cross-responsibility host contract.
            self._infer_new_object_with_values  # pyright: ignore[reportPrivateUsage]
        )
        apply_constructor_effects = (
            # Cross-responsibility host contract.
            self._apply_constructor_effects  # pyright: ignore[reportPrivateUsage]
        )
        infer_invoke_with_values = (
            # Cross-responsibility host contract.
            self._infer_invoke_with_values  # pyright: ignore[reportPrivateUsage]
        )
        apply_invoke_effects = (
            # Cross-responsibility host contract.
            self._apply_invoke_effects  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        callable_value, current = infer_expr_for_statement(expr.callable_expr, current)
        dereferenced = self._infer_ambiguous_invoke_deref(expr, callable_value, current)  # pyright: ignore[reportPrivateUsage]  # Narrow type-flow host contract
        if dereferenced is not None:
            return dereferenced, current
        positional_expected, keyword_expected = invoke_expected_annotations(
            callable_value,
            expr,
            current,
            expected_return=expected_return,
        )
        args, arg_exprs, kwargs, kwarg_exprs, current = infer_call_parts_for_statement(
            expr.args,
            expr.kwargs,
            expr.kwarg_unpacks,
            current,
            positional_expected=positional_expected,
            keyword_expected=keyword_expected,
        )
        if expected_return is not None:
            constructor_expr = type_object_constructor_expr_for_expected_value(
                type_object_value_name(callable_value),
                callable_value,
                expected_return,
            )
            if constructor_expr is not None:
                call_site = f"invoke:{id(expr)}"
                value = infer_new_object_with_values(
                    constructor_expr,
                    args,
                    kwargs,
                    current,
                    arg_exprs,
                    kwarg_exprs,
                    allocation_site_key=(
                        "type-object-invoke",
                        call_site,
                        constructor_expr.class_name,
                    ),
                )
                current = apply_constructor_effects(
                    constructor_expr,
                    value,
                    arg_exprs,
                    kwarg_exprs,
                    args,
                    kwargs,
                    current,
                )
                return value, current
        value = infer_invoke_with_values(
            callable_value,
            args,
            arg_exprs,
            current,
            kwargs,
            kwarg_exprs,
            call_site=f"invoke:{id(expr)}",
            expected_return=expected_return,
        )
        return value, apply_invoke_effects(
            callable_value,
            arg_exprs,
            args,
            current,
            kwargs,
            kwarg_exprs,
            call_site=f"invoke:{id(expr)}",
        )

    def _infer_return_expr_for_statement(
        self: _StatementTransferHost, expr: Expr, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        current_return_annotation = (
            # Cross-responsibility host contract.
            self._current_return_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        expected_return = current_return_annotation()
        if expected_return is not None:
            return infer_expr_for_statement_with_expected(expr, env, expected_return)
        return infer_expr_for_statement(expr, env)

    def _current_return_annotation(self: _StatementTransferHost) -> str | None:
        return_annotation_stack = (
            # Cross-responsibility host contract.
            self._return_annotation_stack  # pyright: ignore[reportPrivateUsage]
        )
        return return_annotation_stack[-1] if return_annotation_stack else None
