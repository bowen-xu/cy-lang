"""TypeFlow callable generic and index-access responsibilities."""

from __future__ import annotations

__all__ = ["CallableAndIndex"]

from dataclasses import replace
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import EffectSet
from typeflow.lvalue_analysis import is_potential_lvalue_expression
from typeflow.model import (
    Expr,
    IndexAccess,
    RefOf,
    SliceExpr,
)
from typeflow.type_key_analysis import type_key_contains
from typeflow.types import (
    TypeAliasResolver,
    TypeKey,
    TypeKind,
    parse_type,
)


class _CallableAndIndexHost(Protocol):
    """Minimal host collaboration contract required for callable generic/index analysis."""

    max_variant_members: int
    classes: dict[str, object]
    interfaces: dict[str, object]
    type_resolver: TypeAliasResolver
    current_module: str | None

    def _infer_ref_of(self, expr: RefOf, env: TypeEnv) -> AbstractValue: ...

    def _resolve_import_alias_type(self, typ: TypeKey) -> TypeKey: ...

    def _callable_generic_name(self, typ: TypeKey) -> str | None: ...

    def _resolve_callable_signature_type(self, typ: TypeKey) -> TypeKey: ...

    def _substitute_callable_type_key(
        self, typ: TypeKey, bindings: dict[str, str]
    ) -> TypeKey: ...

    def _generic_actual_members(self, actual: TypeSet) -> tuple[TypeKey, ...]: ...

    def _bind_callable_generic_member(
        self,
        pattern: TypeKey,
        actual: TypeKey,
        bindings: dict[str, TypeSet],
        *,
        invariant_context: bool,
        invariant_bindings: set[str] | None = None,
    ) -> bool: ...

    def _type_assignable_to(
        self,
        actual_type: TypeKey,
        expected_type: TypeKey,
        *,
        allow_storage_container_variance: bool = False,
    ) -> bool: ...

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        """Infer expression values for callable/index analysis."""

        ...

    def _check_int_index(self, index: AbstractValue, context: str) -> None: ...

    def _slice_has_constant_bounds(self, expr: SliceExpr) -> bool: ...

    def _index_access_with_values(
        self,
        expr: IndexAccess,
        receiver: AbstractValue,
        index: AbstractValue,
        env: TypeEnv | None = None,
    ) -> AbstractValue: ...

    def _reject_deallocated_region_value(
        self, value: AbstractValue, env: TypeEnv | None, context: str
    ) -> AbstractValue: ...


class CallableAndIndex:
    """Bind callable generics and infer index/slice access."""

    def _autobind_cref_type_arg(
        self: _CallableAndIndexHost,
        param_type: TypeKey,
        arg: AbstractValue,
        arg_expr: Expr | None,
        env: TypeEnv | None,
    ) -> AbstractValue | None:
        callable_generic_name = (
            # Cross-responsibility host contract.
            self._callable_generic_name  # pyright: ignore[reportPrivateUsage]
        )
        infer_ref_of = (
            # Cross-responsibility host contract.
            self._infer_ref_of  # pyright: ignore[reportPrivateUsage]
        )
        if env is None or arg_expr is None or arg.type_set.is_top:
            return None
        if param_type.kind != TypeKind.CREF or not param_type.args:
            return None
        if not is_potential_lvalue_expression(arg_expr):
            return None
        target_type = (
            None
            if type_key_contains(
                param_type.args[0],
                lambda item: callable_generic_name(item) is not None,
            )
            else str(param_type.args[0])
        )
        try:
            bound = infer_ref_of(
                RefOf(arg_expr, kind="cref", target_type=target_type), env
            )
            return replace(bound, ref_targets=frozenset())
        except TypeFlowError as exc:
            message = str(exc)
            if (
                "cannot assign" in message
                or "reference target" in message
                or "indexed reference target is not addressable" in message
            ):
                return None
            raise

    def _callable_effects(self, typ: TypeKey) -> EffectSet:
        if typ.kind != TypeKind.CALLABLE or not typ.name:
            return EffectSet.empty()
        mutates: set[int] = set()
        escapes: set[int] = set()
        consumes: set[int] = set()
        deletes: set[int] = set()
        raises_stop_iteration = False
        for item in typ.name.split(";"):
            if not item or "=" not in item:
                continue
            key, raw_values = item.split("=", 1)
            if key == "raises":
                raises_stop_iteration = (
                    raises_stop_iteration or raw_values == "StopIteration"
                )
                continue
            target = (
                mutates
                if key == "mutates"
                else escapes
                if key == "escapes"
                else consumes
                if key == "consumes"
                else deletes
                if key == "deletes"
                else None
            )
            if target is None:
                continue
            for raw_value in raw_values.split("|"):
                if raw_value:
                    target.add(int(raw_value))
        return EffectSet(
            mutates_params=frozenset(mutates),
            escapes_params=frozenset(escapes),
            consumes_params=frozenset(consumes),
            deletes_params=frozenset(deletes),
            raises_stop_iteration=raises_stop_iteration,
        )

    def _callable_signature_members(
        self: _CallableAndIndexHost, callable_value: AbstractValue
    ) -> tuple[TypeKey, ...]:
        resolve_callable_signature_type = (
            # Cross-responsibility host contract.
            self._resolve_callable_signature_type  # pyright: ignore[reportPrivateUsage]
        )
        members: list[TypeKey] = []
        for typ in callable_value.type_set.members:
            if typ.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                candidates = typ.args
            else:
                candidates = (typ,)
            for candidate in candidates:
                resolved = resolve_callable_signature_type(candidate)
                if resolved.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
                    members.extend(resolved.args)
                else:
                    members.append(resolved)
        return tuple(members)

    def _resolve_callable_signature_type(
        self: _CallableAndIndexHost, typ: TypeKey
    ) -> TypeKey:
        resolve_import_alias_type = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_type  # pyright: ignore[reportPrivateUsage]
        )
        aliased = resolve_import_alias_type(typ)
        resolved = self.type_resolver.resolve(aliased, module=self.current_module)
        resolved = resolve_import_alias_type(resolved)
        return self.type_resolver.resolve(resolved, module=self.current_module)

    def _callable_generic_name(self: _CallableAndIndexHost, typ: TypeKey) -> str | None:
        if typ.kind != TypeKind.CLASS or not typ.name:
            return None
        if typ.name in self.classes or typ.name in self.interfaces:
            return None
        return typ.name if typ.name[:1].isupper() and "." not in typ.name else None

    def _bind_callable_generic_annotation(
        self: _CallableAndIndexHost,
        pattern: TypeKey,
        actual: TypeSet,
        bindings: dict[str, TypeSet],
        invariant_bindings: set[str] | None = None,
    ) -> bool:
        generic_actual_members = (
            # Cross-responsibility host contract.
            self._generic_actual_members  # pyright: ignore[reportPrivateUsage]
        )
        bind_callable_generic_member = (
            # Cross-responsibility host contract.
            self._bind_callable_generic_member  # pyright: ignore[reportPrivateUsage]
        )
        if actual.is_bottom or actual.is_top:
            return True
        merged = dict(bindings)
        merged_invariant_bindings: set[str] = set(invariant_bindings or ())
        for actual_member in generic_actual_members(actual):
            trial = dict(bindings)
            trial_invariant_bindings = set(invariant_bindings or ())
            if not bind_callable_generic_member(
                pattern,
                actual_member,
                trial,
                invariant_context=False,
                invariant_bindings=trial_invariant_bindings,
            ):
                return False
            for name, value in trial.items():
                merged[name] = (
                    merged[name].join(value, max_members=self.max_variant_members)
                    if name in merged
                    else value
                )
            merged_invariant_bindings.update(trial_invariant_bindings)
        bindings.update(merged)
        if invariant_bindings is not None:
            invariant_bindings.update(merged_invariant_bindings)
        return True

    def _bind_callable_generic_member(
        self: _CallableAndIndexHost,
        pattern: TypeKey,
        actual: TypeKey,
        bindings: dict[str, TypeSet],
        *,
        invariant_context: bool,
        invariant_bindings: set[str] | None = None,
    ) -> bool:
        callable_generic_name = (
            # Cross-responsibility host contract.
            self._callable_generic_name  # pyright: ignore[reportPrivateUsage]
        )
        bind_callable_generic_member = (
            # Cross-responsibility host contract.
            self._bind_callable_generic_member  # pyright: ignore[reportPrivateUsage]
        )
        type_assignable_to = (
            # Cross-responsibility host contract.
            self._type_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        generic_name = callable_generic_name(pattern)
        if generic_name is not None:
            value = TypeSet.of(actual)
            if (
                (
                    invariant_context
                    or (
                        invariant_bindings is not None
                        and generic_name in invariant_bindings
                    )
                )
                and generic_name in bindings
                and bindings[generic_name] != value
            ):
                return False
            if invariant_context and invariant_bindings is not None:
                invariant_bindings.add(generic_name)
            bindings[generic_name] = (
                bindings[generic_name].join(value, max_members=self.max_variant_members)
                if generic_name in bindings
                else value
            )
            return True
        if pattern.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}:
            for option in pattern.args:
                trial = dict(bindings)
                trial_invariant_bindings = set(invariant_bindings or ())
                if bind_callable_generic_member(
                    option,
                    actual,
                    trial,
                    invariant_context=invariant_context,
                    invariant_bindings=trial_invariant_bindings,
                ):
                    bindings.update(trial)
                    if invariant_bindings is not None:
                        invariant_bindings.update(trial_invariant_bindings)
                    return True
            return False
        if pattern.args:
            if pattern.kind != actual.kind or len(pattern.args) != len(actual.args):
                return False
            nested_invariant = invariant_context or pattern.kind in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.DICT,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.REF,
                TypeKind.UREF,
            }
            for pattern_arg, actual_arg in zip(pattern.args, actual.args, strict=True):
                if not bind_callable_generic_member(
                    pattern_arg,
                    actual_arg,
                    bindings,
                    invariant_context=nested_invariant,
                    invariant_bindings=invariant_bindings,
                ):
                    return False
            return True
        return type_assignable_to(actual, pattern)

    def _substitute_callable_type_key(
        self: _CallableAndIndexHost, typ: TypeKey, bindings: dict[str, str]
    ) -> TypeKey:
        callable_generic_name = (
            # Cross-responsibility host contract.
            self._callable_generic_name  # pyright: ignore[reportPrivateUsage]
        )
        substitute_callable_type_key = (
            # Cross-responsibility host contract.
            self._substitute_callable_type_key  # pyright: ignore[reportPrivateUsage]
        )
        generic_name = callable_generic_name(typ)
        if generic_name is not None:
            return (
                parse_type(bindings[generic_name])
                if generic_name in bindings
                else parse_type("unknown")
            )
        if not typ.args:
            return typ
        return TypeKey(
            typ.kind,
            name=typ.name,
            args=tuple(substitute_callable_type_key(arg, bindings) for arg in typ.args),
            module=typ.module,
        )

    def _infer_slice_expr(
        self: _CallableAndIndexHost, expr: SliceExpr, env: TypeEnv
    ) -> AbstractValue:
        check_int_index = (
            # Cross-responsibility host contract.
            self._check_int_index  # pyright: ignore[reportPrivateUsage]
        )
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        for part_name, part in (
            ("start", expr.start),
            ("stop", expr.stop),
            ("step", expr.step),
        ):
            if part is None:
                continue
            value = self.infer_expr(part, env)
            check_int_index(value, f"slice {part_name}")
        return AbstractValue.of_type(
            "slice",
            const_value=expr if slice_has_constant_bounds(expr) else UNKNOWN_CONST,
            origin="slice",
        )

    def _infer_index_access(
        self: _CallableAndIndexHost, expr: IndexAccess, env: TypeEnv
    ) -> AbstractValue:
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        reject_deallocated_region_value = (
            # Cross-responsibility host contract.
            self._reject_deallocated_region_value  # pyright: ignore[reportPrivateUsage]
        )
        receiver = self.infer_expr(expr.receiver, env)
        index = self.infer_expr(expr.index, env)
        value = index_access_with_values(expr, receiver, index, env)
        return reject_deallocated_region_value(value, env, "index access")
