"""TypeFlow unary and dunder-backed membership responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

__all__ = ["UnaryMembership"]

from typeflow.classes import ClassDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import INTEGER_LIKE_PRIMITIVES
from typeflow.engine_helpers import (
    unary_operator_method_name,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.model import Expr
from typeflow.policy import TypeFlowPolicy
from typeflow.types import (
    TypeKey,
    TypeKind,
)


class _UnaryMembershipHost(Protocol):
    """Minimal host collaboration contract required for unary/membership effect analysis."""

    policy: TypeFlowPolicy
    max_variant_members: int
    _summaries: dict[FunctionKey, FunctionSummary]

    _apply_unknown_external_call_effects: Callable[..., TypeEnv]
    _binop_candidate_types: Callable[[TypeKey], tuple[TypeKey, ...]]
    _primitive_supports_unary_operator: Callable[[TypeKey, str], bool]
    _read_cref_value: Callable[..., AbstractValue]
    _primitive_is_numeric: Callable[[TypeKey], bool]
    _operator_methods_may_raise_stop_iteration: Callable[..., bool]
    _dispatch_classes_for_type: Callable[[TypeKey], tuple[ClassDef, ...]]
    _lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]]
    _narrow_args_for_params: Callable[..., list[AbstractValue] | None]
    _specialize_function: Callable[..., FunctionDef]
    _record_generic_specialization: Callable[..., None]
    _method_specialization_owner: Callable[..., str]
    _function_may_raise_stop_iteration: Callable[[FunctionDef], bool]
    _method_key: Callable[..., FunctionKey]
    _solve_method_summary: Callable[..., AbstractValue]
    _apply_summary_effects: Callable[..., TypeEnv]
    _membership_item_type_set: Callable[..., TypeSet | None]
    _check_hashable_value: Callable[[AbstractValue, str], None]
    _static_membership_result: Callable[..., bool | None]
    _type_sets_may_overlap: Callable[[TypeSet, TypeSet], bool]
    _type_object_target_type_set_if_known: Callable[[AbstractValue], TypeSet | None]

    def _apply_class_operator_method_effects(
        self,
        method_names: tuple[str | None, ...],
        receiver_expr: Expr,
        receiver: AbstractValue,
        argument_expr: Expr | None,
        argument: AbstractValue | None,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv | None: ...

    def _dunder_backed_builtin_method_name(self, name: str) -> str | None: ...

    def _dunder_backed_builtin_needs_method(self, name: str, typ: TypeKey) -> bool: ...

    def _membership_hash_context(self, container_type: TypeKey) -> str | None: ...


class UnaryMembership:
    """Handle unary, dunder-backed builtin, and membership operator effects."""

    def _apply_unaryop_effects(
        self: _UnaryMembershipHost,
        op: str,
        operand_expr: Expr,
        operand: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if op == "not":
            return env
        apply_unknown = (
            # Cross-responsibility host contract.
            self._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        primitive_supports = (
            # Cross-responsibility host contract.
            self._primitive_supports_unary_operator  # pyright: ignore[reportPrivateUsage]
        )
        apply_class_operator = (
            # Cross-responsibility host contract.
            self._apply_class_operator_method_effects  # pyright: ignore[reportPrivateUsage]
        )
        if operand.type_set.is_top:
            if stop_iteration_only or self.policy.unknown_external_calls != "allow":
                return env
            return apply_unknown((operand_expr,), [operand], env)
        current = TypeEnv.unreachable()
        matched = False
        for member in operand.type_set.members:
            for operand_type in candidate_types(member):
                if op in {"+", "-"} and primitive_supports(operand_type, op):
                    if not stop_iteration_only:
                        current = current.join(
                            env, max_members=self.max_variant_members
                        )
                        matched = True
                    continue
                if op == "~" and operand_type in INTEGER_LIKE_PRIMITIVES:
                    if not stop_iteration_only:
                        current = current.join(
                            env, max_members=self.max_variant_members
                        )
                        matched = True
                    continue
                branch = apply_class_operator(
                    (unary_operator_method_name(op),),
                    operand_expr,
                    operand.with_type_set(
                        TypeSet.of(operand_type), origin=f"unary {op} receiver"
                    ),
                    None,
                    None,
                    env,
                    call_site=call_site,
                    stop_iteration_only=stop_iteration_only,
                )
                if branch is not None:
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else env

    def _apply_dunder_backed_builtin_call_effects(
        self: _UnaryMembershipHost,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        method_name_for_builtin = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_method_name  # pyright: ignore[reportPrivateUsage]
        )
        read_cref = (
            # Cross-responsibility host contract.
            self._read_cref_value  # pyright: ignore[reportPrivateUsage]
        )
        apply_unknown = (
            # Cross-responsibility host contract.
            self._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        needs_method = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_needs_method  # pyright: ignore[reportPrivateUsage]
        )
        apply_class_operator = (
            # Cross-responsibility host contract.
            self._apply_class_operator_method_effects  # pyright: ignore[reportPrivateUsage]
        )
        method_name = method_name_for_builtin(name)
        if method_name is None or len(args) != 1 or not arg_exprs:
            return env
        value = read_cref(args[0], env)
        if value.type_set.is_top:
            if stop_iteration_only or self.policy.unknown_external_calls != "allow":
                return env
            return apply_unknown((arg_exprs[0],), [value], env)
        current = TypeEnv.unreachable()
        matched = False
        for member in value.type_set.members:
            for operand_type in candidate_types(member):
                if not needs_method(name, operand_type):
                    if not stop_iteration_only:
                        current = current.join(
                            env, max_members=self.max_variant_members
                        )
                        matched = True
                    continue
                branch = apply_class_operator(
                    (method_name,),
                    arg_exprs[0],
                    value.with_type_set(
                        TypeSet.of(operand_type), origin=f"{name} receiver"
                    ),
                    None,
                    None,
                    env,
                    call_site=call_site,
                    stop_iteration_only=stop_iteration_only,
                )
                if branch is not None:
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else env

    def _dunder_backed_builtin_method_name(
        self: _UnaryMembershipHost, name: str
    ) -> str | None:
        return {
            "abs": "__abs__",
            "bool": "__bool__",
            "str": "__str__",
            "hash": "__hash__",
            "repr": "__repr__",
            "ascii": "__repr__",
        }.get(name)

    def _dunder_backed_builtin_needs_method(
        self: _UnaryMembershipHost, name: str, typ: TypeKey
    ) -> bool:
        primitive_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        if name == "abs":
            return not primitive_numeric(typ)
        if name == "bool":
            return not primitive_numeric(typ)
        if name == "str":
            return typ.kind != TypeKind.PRIMITIVE
        if name == "hash":
            return typ.kind == TypeKind.CLASS
        if name in {"repr", "ascii"}:
            return typ.kind == TypeKind.CLASS
        return False

    def _dunder_backed_builtin_value_may_raise_stop_iteration(
        self: _UnaryMembershipHost,
        name: str,
        value: AbstractValue,
        _env: TypeEnv | None,
    ) -> bool:
        method_name_for_builtin = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_method_name  # pyright: ignore[reportPrivateUsage]
        )
        candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        needs_method = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_needs_method  # pyright: ignore[reportPrivateUsage]
        )
        may_raise_stop = (
            # Cross-responsibility host contract.
            self._operator_methods_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        method_name = method_name_for_builtin(name)
        if method_name is None or value.type_set.is_top:
            return False
        for member in value.type_set.members:
            for operand_type in candidate_types(member):
                if not needs_method(name, operand_type):
                    continue
                if may_raise_stop(
                    (method_name,),
                    value.with_type_set(
                        TypeSet.of(operand_type), origin=f"{name} receiver"
                    ),
                    None,
                ):
                    return True
        return False

    def _apply_class_operator_method_effects(
        self: _UnaryMembershipHost,
        method_names: tuple[str | None, ...],
        receiver_expr: Expr,
        receiver: AbstractValue,
        argument_expr: Expr | None,
        argument: AbstractValue | None,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv | None:
        actual_method_names = tuple(name for name in method_names if name is not None)
        if not actual_method_names:
            return None
        args = [receiver] if argument is None else [receiver, argument]
        arg_exprs = (
            (receiver_expr,)
            if argument_expr is None
            else (receiver_expr, argument_expr)
        )
        current = TypeEnv.unreachable()
        matched = False
        receiver_type = (
            next(iter(receiver.type_set.members), None)
            if receiver.type_set.is_singleton
            else None
        )
        if receiver_type is None:
            return None
        dispatch_classes = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        narrow_args = (
            # Cross-responsibility host contract.
            self._narrow_args_for_params  # pyright: ignore[reportPrivateUsage]
        )
        specialize = (
            # Cross-responsibility host contract.
            self._specialize_function  # pyright: ignore[reportPrivateUsage]
        )
        record_specialization = (
            # Cross-responsibility host contract.
            self._record_generic_specialization  # pyright: ignore[reportPrivateUsage]
        )
        specialization_owner = (
            # Cross-responsibility host contract.
            self._method_specialization_owner  # pyright: ignore[reportPrivateUsage]
        )
        may_raise_stop = (
            # Cross-responsibility host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        method_key = (
            # Cross-responsibility host contract.
            self._method_key  # pyright: ignore[reportPrivateUsage]
        )
        solve_summary = (
            # Cross-responsibility host contract.
            self._solve_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        apply_summary = (
            # Cross-responsibility host contract.
            self._apply_summary_effects  # pyright: ignore[reportPrivateUsage]
        )
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        for class_def in dispatch_classes(receiver_type):
            for method_name in actual_method_names:
                methods = lookup_methods(class_def, method_name)
                if not methods:
                    continue
                for method in methods:
                    narrowed = narrow_args(method, args, allow_owned_to_ref=True)
                    if narrowed is None:
                        continue
                    specialized = specialize(method, narrowed)
                    record_specialization(
                        method,
                        specialized,
                        narrowed,
                        owner_name=specialization_owner(class_def, method),
                    )
                    if stop_iteration_only and not may_raise_stop(specialized):
                        continue
                    key = method_key(class_def, specialized, narrowed)
                    summary = summaries.get(key)
                    if summary is None:
                        _ = solve_summary(
                            class_def, specialized, narrowed[0], narrowed[1:]
                        )
                        summary = summaries.get(key)
                    if summary is None:
                        continue
                    branch = apply_summary(
                        summary,
                        arg_exprs,
                        list(narrowed),
                        env,
                        materialization_site=call_site,
                    )
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else None

    def _infer_membership_op(
        self: _UnaryMembershipHost,
        op: str,
        item: AbstractValue,
        container: AbstractValue,
    ) -> AbstractValue:
        if item.type_set.is_top or container.type_set.is_top:
            return AbstractValue.unknown(origin=f"membership {op}")
        membership_items = (
            # Cross-responsibility host contract.
            self._membership_item_type_set  # pyright: ignore[reportPrivateUsage]
        )
        membership_hash_context = (
            # Cross-responsibility host contract.
            self._membership_hash_context  # pyright: ignore[reportPrivateUsage]
        )
        check_hashable = (
            # Cross-responsibility host contract.
            self._check_hashable_value  # pyright: ignore[reportPrivateUsage]
        )
        static_membership = (
            # Cross-responsibility host contract.
            self._static_membership_result  # pyright: ignore[reportPrivateUsage]
        )
        types_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        type_object_target = (
            # Cross-responsibility host contract.
            self._type_object_target_type_set_if_known  # pyright: ignore[reportPrivateUsage]
        )
        invalid: list[str] = []
        const_results: list[bool] = []
        for container_type in sorted(container.type_set.members):
            expected = membership_items(container, container_type)
            if expected is None:
                invalid.append(f"{container_type} is not a membership container")
                continue
            if expected.is_bottom:
                hash_context = membership_hash_context(container_type)
                if hash_context is not None:
                    check_hashable(item, hash_context)
                const_result = static_membership(item, container, container_type)
                if const_result is not None:
                    const_results.append(
                        const_result if op == "in" else not const_result
                    )
                    continue
                invalid.append(f"{container_type} has no comparable membership element")
                continue
            if types_overlap(item.type_set, expected):
                hash_context = membership_hash_context(container_type)
                if hash_context is not None:
                    check_hashable(item, hash_context)
                const_result = static_membership(item, container, container_type)
                if const_result is not None:
                    const_results.append(
                        const_result if op == "in" else not const_result
                    )
                continue
            if (
                type_object_target(item) is not None
                and type_object_target(AbstractValue.from_type_set(expected))
                is not None
            ):
                const_results.append(op != "in")
                continue
            if item.const_value is UNKNOWN_CONST:
                hash_context = membership_hash_context(container_type)
                if hash_context is not None:
                    check_hashable(item, hash_context)
                const_result = static_membership(item, container, container_type)
                if const_result is not None:
                    const_results.append(
                        const_result if op == "in" else not const_result
                    )
                    continue
            invalid.append(f"{item.type_set.to_storage_type()} {op} {container_type}")
        if invalid:
            raise TypeFlowError(
                f"operator '{op}' is not valid for membership: {', '.join(invalid)}"
            )
        if (
            const_results
            and len(const_results) == len(container.type_set.members)
            and len(set(const_results)) == 1
        ):
            return AbstractValue.of_type(
                "bool", const_value=const_results[0], origin=f"membership {op}"
            )
        return AbstractValue.of_type("bool", origin=f"membership {op}")

    def _membership_hash_context(
        self: _UnaryMembershipHost, container_type: TypeKey
    ) -> str | None:
        if container_type.kind == TypeKind.SET:
            return "set element"
        if container_type.kind in {TypeKind.DICT, TypeKind.DICT_KEYS}:
            return "dict key"
        return None
