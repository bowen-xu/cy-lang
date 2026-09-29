"""TypeFlow call-effect and user-call responsibilities."""

from __future__ import annotations

__all__ = ["CallEffectAnalysis"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import (
    EffectSet,
    FunctionDef,
)
from typeflow.lvalue_analysis import lvalue_expression_root_name
from typeflow.model import (
    Deref,
    Expr,
    FieldAccess,
    IndexAccess,
    Literal,
    Name,
)
from typeflow.type_key_analysis import (
    type_key_contains_named_generic_in_invariant_position,
)
from typeflow.types import TypeAliasResolver, TypeKey, TypeKind


class _CallEffectAnalysisHost(Protocol):
    """声明 call effects 与 user-call candidate 分析所需的最小宿主协作面。"""

    max_variant_members: int
    current_module: str | None
    type_resolver: TypeAliasResolver
    functions: dict[str, list[FunctionDef]]
    _lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]]
    _lambda_captures: dict[str, frozenset[str]]
    _effect_stack: list[object]
    _effect_escape_site_contexts: dict[int, tuple[str, AbstractValue, TypeEnv]]
    _record_param_mutation: Callable[..., None]
    _record_param_consume: Callable[..., None]
    _mark_param_child_delete_fact: Callable[..., TypeEnv]
    _mark_region_deleted: Callable[..., TypeEnv]
    _record_param_escape: Callable[..., None]
    _escape_value: Callable[..., TypeEnv]
    _updated_container_local_ref_targets: Callable[..., frozenset[str]]
    _assign_lvalue_expr_value: Callable[..., TypeEnv]
    _clear_static_container_facts: Callable[..., TypeEnv]
    _is_writable_typed_ref_value: Callable[..., bool]
    _writable_ref_value_type_set: Callable[..., TypeSet | None]
    _check_assignable: Callable[..., None]
    _assign_ref_lvalue_target: Callable[..., TypeEnv]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr, ...] | None]
    _infer_function_candidate: Callable[..., AbstractValue]
    _narrow_or_bind_args_for_params: Callable[..., list[AbstractValue] | None]
    _effective_param_annotation: Callable[..., str | None]
    _annotation_contains_generic: Callable[..., bool]
    _resolve_import_alias_type: Callable[..., TypeKey]
    _generic_actual_members: Callable[..., tuple[TypeKey, ...]]
    _bind_generic_member: Callable[..., bool]

    _apply_effect_set: Callable[..., TypeEnv]
    _record_effect_escape_site: Callable[..., None]
    _effect_escape_subject: Callable[..., str]
    _invalidate_mutated_argument_value: Callable[..., TypeEnv]
    _apply_ref_argument_mutation: Callable[..., TypeEnv]
    _consume_argument: Callable[..., TypeEnv]
    _live_callable_capture_borrowers_for: Callable[..., frozenset[str]]
    _callable_captures_binding: Callable[..., bool]
    _infer_user_call: Callable[..., AbstractValue]
    _infer_user_call_named: Callable[..., AbstractValue]
    _function_call_narrowed_candidates: Callable[..., tuple[list[AbstractValue], ...]]
    _generic_invariant_variant_branch_args: Callable[..., tuple[list[AbstractValue], ...]]
    _generic_invariant_variant_arg_candidates: Callable[..., tuple[AbstractValue, ...] | None]


class CallEffectAnalysis:
    """分析调用 effects、参数消费和 user-call candidates。"""

    def _apply_effect_set(
        self: _CallEffectAnalysisHost,
        effects: EffectSet,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        current = env
        for index in sorted(effects.mutates_params):
            if index >= len(args):
                continue
            root_name = lvalue_expression_root_name(arg_exprs[index])
            if root_name is not None:
                self._record_param_mutation(root_name)
            current = self._apply_ref_argument_mutation(args[index], current)
            current = self._invalidate_mutated_argument_value(
                arg_exprs[index], args[index], current
            )
        for index in sorted(effects.consumes_params):
            if index >= len(args):
                continue
            arg_expr = arg_exprs[index]
            if isinstance(arg_expr, Name):
                self._record_param_consume(arg_expr.name)
                current = self._consume_argument(arg_expr.name, current)
        for index in sorted(effects.deletes_params):
            if index >= len(args):
                continue
            current = self._mark_param_child_delete_fact(arg_exprs[index], current)
            current = self._mark_region_deleted(args[index], current)
        for index in sorted(effects.escapes_params):
            if index >= len(args):
                continue
            arg_expr = arg_exprs[index]
            if isinstance(arg_expr, Name):
                self._record_param_escape(arg_expr.name)
                current = current.mark_value_escaped(arg_expr.name)
            else:
                root_name = lvalue_expression_root_name(arg_exprs[index])
                if root_name is not None:
                    self._record_param_escape(root_name)
            current = self._escape_value(args[index], current)
            self._record_effect_escape_site(arg_exprs[index], args[index], current)
        return current

    def _record_effect_escape_site(
        self: _CallEffectAnalysisHost,
        arg_expr: Expr,
        value: AbstractValue,
        env: TypeEnv,
    ) -> None:
        if self._effect_stack:
            return
        site_id = id(arg_expr)
        subject = self._effect_escape_subject(arg_expr)
        existing = self._effect_escape_site_contexts.get(site_id)
        if existing is None:
            self._effect_escape_site_contexts[site_id] = (subject, value, env)
            return
        existing_subject, existing_value, existing_env = existing
        self._effect_escape_site_contexts[site_id] = (
            existing_subject,
            existing_value.join(value, max_members=self.max_variant_members),
            existing_env.join(env, max_members=self.max_variant_members),
        )

    def _effect_escape_subject(
        self: _CallEffectAnalysisHost, arg_expr: Expr
    ) -> str:
        if isinstance(arg_expr, Name):
            return arg_expr.name
        if isinstance(arg_expr, FieldAccess):
            return f"{self._effect_escape_subject(arg_expr.receiver)}.{arg_expr.field_name}"
        if isinstance(arg_expr, IndexAccess):
            if isinstance(arg_expr.index, Literal):
                return f"{self._effect_escape_subject(arg_expr.receiver)}[{arg_expr.index.value!r}]"
            return f"{self._effect_escape_subject(arg_expr.receiver)}[]"
        if isinstance(arg_expr, Deref):
            return f"*{self._effect_escape_subject(arg_expr.ref)}"
        return "escape"

    def _invalidate_mutated_argument_value(
        self: _CallEffectAnalysisHost,
        arg_expr: Expr,
        arg: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        updated = replace(
            arg,
            const_value=UNKNOWN_CONST,
            local_ref_targets=self._updated_container_local_ref_targets(arg, UNKNOWN_CONST, env),
        )
        current = env
        if isinstance(arg_expr, (Name, FieldAccess, IndexAccess, Deref)):
            try:
                current = self._assign_lvalue_expr_value(arg_expr, updated, current)
            except TypeFlowError:
                current = env
        current = self._clear_static_container_facts(arg_expr, arg, current)
        return current.invalidate_value_fields(arg, preserve_possible=True)

    def _apply_ref_argument_mutation(
        self: _CallEffectAnalysisHost, arg: AbstractValue, env: TypeEnv
    ) -> TypeEnv:
        if not self._is_writable_typed_ref_value(arg):
            return env
        item_set = self._writable_ref_value_type_set(arg)
        if item_set is None or item_set.is_bottom:
            return env
        value = AbstractValue.from_type_set(item_set, origin="mutated ref parameter")
        current = env
        for target in sorted(arg.ref_targets):
            existing = current.lookup(target)
            if existing is not None and existing.declared_type is not None:
                self._check_assignable(existing.declared_type, value)
            current = current.assign(
                target,
                value,
                declared_type=existing.declared_type if existing else None,
                storage_type=existing.storage_type
                if existing
                else value.type_set.to_storage_type(),
                initialized=True,
            )
        for target in sorted(arg.lvalue_targets, key=repr):
            current = self._assign_ref_lvalue_target(
                target, value, current, preserve_existing_possible=True
            )
        return current

    def _consume_argument(self: _CallEffectAnalysisHost, name: str, env: TypeEnv) -> TypeEnv:
        binding = env.lookup(name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{name}' is not definitely initialized")
        if binding.deleted:
            raise TypeFlowError(f"ref variable {name} has already been deleted")
        if binding.moved:
            raise TypeFlowError(f"binding '{name}' has been moved")
        if not binding.value.object_ids:
            raise TypeFlowError(f"consume requires heap-owned binding '{name}'")
        borrowers = env.live_ref_borrowers_for(name)
        if borrowers:
            raise TypeFlowError(
                f"cannot consume binding '{name}' while borrowed by {', '.join(sorted(borrowers))}"
            )
        callable_borrowers = self._live_callable_capture_borrowers_for(name, env)
        if callable_borrowers:
            raise TypeFlowError(
                f"cannot consume binding '{name}' while captured "
                f"by {', '.join(sorted(callable_borrowers))}"
            )
        unique_ids = env.unique_owned_object_ids(name)
        if binding.value.object_ids - unique_ids:
            raise TypeFlowError(f"cannot consume non-unique or escaped binding '{name}'")
        return env.mark_moved(name)

    def _live_callable_capture_borrowers_for(
        self: _CallEffectAnalysisHost, name: str, env: TypeEnv
    ) -> frozenset[str]:
        source = env.lookup(name)
        if source is None or not source.initialized or source.deleted or source.moved:
            return frozenset()
        source_object_ids = source.value.object_ids
        borrowers: set[str] = set()
        for borrower, binding in env.bindings.items():
            if borrower == name or not binding.initialized or binding.deleted or binding.moved:
                continue
            for callable_id in binding.value.callable_ids:
                if self._callable_captures_binding(
                    callable_id, name, source_object_ids, visited=frozenset()
                ):
                    borrowers.add(borrower)
                    break
        return frozenset(borrowers)

    def _callable_captures_binding(
        self: _CallEffectAnalysisHost,
        callable_id: str,
        name: str,
        source_object_ids: frozenset[str],
        *,
        visited: frozenset[str],
    ) -> bool:
        if callable_id in visited:
            return False
        lambda_def = self._lambda_defs.get(callable_id)
        if lambda_def is None:
            return False
        _, captured_env = lambda_def
        captures = self._lambda_captures.get(callable_id, frozenset())
        if name in captures:
            return True
        next_visited = frozenset((*visited, callable_id))
        for capture_name in captures:
            captured = captured_env.lookup(capture_name)
            if captured is None or not captured.initialized or captured.deleted or captured.moved:
                continue
            if name in captured.value.ref_targets:
                return True
            if source_object_ids and captured.value.object_ids & source_object_ids:
                return True
            for nested_callable_id in captured.value.callable_ids:
                if self._callable_captures_binding(
                    nested_callable_id, name, source_object_ids, visited=next_visited
                ):
                    return True
        return False

    def _infer_user_call(
        self: _CallEffectAnalysisHost,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        candidates = []
        for function in self.functions[name]:
            ordered = self._complete_call_args(function.params, args, (), env)
            if ordered is None:
                continue
            for narrowed_args in self._function_call_narrowed_candidates(
                function, ordered, None, None
            ):
                candidates.append((function, narrowed_args))
        if not candidates:
            arg_types = ", ".join(arg.type_set.to_storage_type() for arg in args)
            arities = sorted({len(function.params) for function in self.functions[name]})
            raise TypeFlowError(
                f"no overload of function '{name}' accepts argument type(s): {arg_types}; "
                f"arity candidates: {arities}"
            )
        result = AbstractValue.bottom()
        for function, narrowed_args in candidates:
            result = result.join(
                self._infer_function_candidate(
                    function, narrowed_args, env=env, materialization_site=call_site
                ),
                max_members=self.max_variant_members,
            )
        return result

    def _infer_user_call_named(
        self: _CallEffectAnalysisHost,
        name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        call_site: str | None = None,
    ) -> AbstractValue:
        candidates = []
        for function in self.functions[name]:
            ordered = self._complete_call_args(function.params, args, kwargs, env)
            ordered_exprs = (
                self._complete_call_exprs(function.params, positional_exprs, kwarg_exprs)
                if positional_exprs is not None
                else None
            )
            if ordered is None:
                continue
            for narrowed_args in self._function_call_narrowed_candidates(
                function, ordered, ordered_exprs, env
            ):
                candidates.append((function, narrowed_args))
        if not candidates:
            arg_types = ", ".join(
                [arg.type_set.to_storage_type() for arg in args]
                + [f"{name}={arg.type_set.to_storage_type()}" for name, arg in kwargs]
            )
            arities = sorted({len(function.params) for function in self.functions[name]})
            raise TypeFlowError(
                f"no overload of function '{name}' accepts argument type(s): {arg_types}; "
                f"arity candidates: {arities}"
            )
        result = AbstractValue.bottom()
        for function, narrowed_args in candidates:
            result = result.join(
                self._infer_function_candidate(
                    function, narrowed_args, env=env, materialization_site=call_site
                ),
                max_members=self.max_variant_members,
            )
        return result

    def _function_call_narrowed_candidates(
        self: _CallEffectAnalysisHost,
        function: FunctionDef,
        ordered: list[AbstractValue],
        ordered_exprs: tuple[Expr | None, ...] | None,
        env: TypeEnv | None,
    ) -> tuple[list[AbstractValue], ...]:
        branch_arg_lists = self._generic_invariant_variant_branch_args(function, ordered)
        if branch_arg_lists:
            narrowed: list[list[AbstractValue]] = []
            for branch_args in branch_arg_lists:
                branch_narrowed = self._narrow_or_bind_args_for_params(
                    function, branch_args, ordered_exprs, env
                )
                if branch_narrowed is not None:
                    narrowed.append(branch_narrowed)
            return tuple(narrowed)
        single_narrowed = self._narrow_or_bind_args_for_params(
            function, ordered, ordered_exprs, env
        )
        if single_narrowed is None:
            return ()
        return (single_narrowed,)

    def _generic_invariant_variant_branch_args(
        self: _CallEffectAnalysisHost,
        function: FunctionDef,
        ordered: list[AbstractValue],
    ) -> tuple[list[AbstractValue], ...]:
        if not function.type_params or len(function.params) != len(ordered):
            return ()
        type_params = set(function.type_params)
        previous_module = self.current_module
        if function.module is not None:
            object.__setattr__(self, "current_module", function.module)
        try:
            candidate_sets: list[tuple[AbstractValue, ...]] = []
            saw_branch = False
            for param, arg in zip(function.params, ordered, strict=True):
                param_annotation = self._effective_param_annotation(param, arg)
                candidates = self._generic_invariant_variant_arg_candidates(
                    param_annotation,
                    arg,
                    type_params,
                )
                if candidates is None:
                    candidate_sets.append((arg,))
                    continue
                candidate_sets.append(candidates)
                saw_branch = saw_branch or len(candidates) > 1
            if not saw_branch:
                return ()
            branch_count = 1
            for candidates in candidate_sets:
                branch_count *= len(candidates)
                if branch_count > self.max_variant_members:
                    return ()
            branches: list[list[AbstractValue]] = [[]]
            for candidates in candidate_sets:
                branches = [[*prefix, candidate] for prefix in branches for candidate in candidates]
            return tuple(branch for branch in branches)
        except (TypeFlowError, ValueError):
            return ()
        finally:
            object.__setattr__(self, "current_module", previous_module)

    def _generic_invariant_variant_arg_candidates(
        self: _CallEffectAnalysisHost,
        param_annotation: str | None,
        arg: AbstractValue,
        type_params: set[str],
    ) -> tuple[AbstractValue, ...] | None:
        if param_annotation is None or arg.type_set.is_top or arg.type_set.is_bottom:
            return None
        if not self._annotation_contains_generic(param_annotation, type_params):
            return None
        pattern = self._resolve_import_alias_type(
            self.type_resolver.resolve(param_annotation, module=self.current_module)
        )
        if not type_key_contains_named_generic_in_invariant_position(
            pattern,
            type_params,
            {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.DICT,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.REF,
                TypeKind.UREF,
            },
        ):
            return None
        actual_members = self._generic_actual_members(arg.type_set)
        if len(actual_members) <= 1:
            return None
        candidates: list[AbstractValue] = []
        for member in actual_members:
            if not self._bind_generic_member(
                pattern, member, type_params, {}, invariant_context=False
            ):
                return None
            candidates.append(
                replace(
                    arg.with_type_set(TypeSet.of(member), origin="generic variant branch"),
                    storage_type=str(member),
                )
            )
        return tuple(candidates)
