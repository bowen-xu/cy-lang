"""TypeFlow condition and loop refinement responsibilities."""

from __future__ import annotations

__all__ = ["ConditionFlow"]

from collections.abc import Callable
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import (
    BlockResult,
    TypeFlowError,
)
from typeflow.engine_result_join import (
    join_escape_site_contexts,
    join_return_site_envs,
    join_return_site_values,
)
from typeflow.functions import (
    FunctionDef,
    FunctionKey,
    FunctionSummary,
    SummaryStatus,
)
from typeflow.model import (
    BinOp,
    BoolLiteral,
    Call,
    ClassPatternMatch,
    Deref,
    Expr,
    FieldAccess,
    HasAttr,
    If,
    IndexAccess,
    IsInstance,
    Literal,
    LiteralPatternMatch,
    MethodCall,
    Name,
    TuplePatternMatch,
    TypeIs,
    UnaryOp,
    While,
)


class _ConditionFlowHost(Protocol):
    """Collaboration contract for summary, refinement, and CFG required by conditional and loop analysis."""

    max_variant_members: int
    max_loop_iterations: int
    diagnostics: list[str]
    _summaries: dict[FunctionKey, FunctionSummary]
    _active_summaries: set[FunctionKey]
    _seeded_summary_keys: set[FunctionKey]

    infer_expr: Callable[[Expr, TypeEnv], AbstractValue]
    _specialize_function: Callable[[FunctionDef, list[AbstractValue]], FunctionDef]
    _record_generic_specialization: Callable[..., None]
    _materialize_summary_return_for_call: Callable[..., AbstractValue]
    _solve_function_summary: Callable[..., AbstractValue]
    _arg_storage_signature: Callable[[list[AbstractValue]], tuple[str, ...]]
    _qualified_class_name: Callable[[ClassDef], str]
    _narrow_or_bind_args_for_params: Callable[..., list[AbstractValue] | None]
    _generic_invariant_variant_branch_args: Callable[
        [FunctionDef, list[AbstractValue]], tuple[list[AbstractValue], ...]
    ]
    _method_key: Callable[[ClassDef, FunctionDef, list[AbstractValue]], FunctionKey]
    _method_specialization_owner: Callable[[ClassDef, FunctionDef], str]
    _prepare_method_call: Callable[
        ..., tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None
    ]

    _infer_expr_for_statement: Callable[[Expr, TypeEnv], tuple[AbstractValue, TypeEnv]]
    _check_bool_like: Callable[[AbstractValue, str], None]
    _refine_condition_after_statement: Callable[
        [Expr, AbstractValue, TypeEnv], tuple[TypeEnv, TypeEnv]
    ]
    _analyze_block: Callable[..., BlockResult]
    _widen_env: Callable[[TypeEnv], TypeEnv]
    _refine_condition: Callable[[Expr, TypeEnv], tuple[TypeEnv, TypeEnv]]

    _refine_bool_call_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_bool_subject_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_contains_method_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_equality_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_hasattr_call_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_hasattr_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_identity_none_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_isinstance_call_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_isinstance_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_issubclass_call_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_literal_pattern_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_membership_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_class_pattern_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_tuple_pattern_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_type_is_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_type_object_identity_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_typeof_contains_method_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_typeof_identity_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_typeof_membership_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _infer_class_pattern_match: Callable[[ClassPatternMatch, TypeEnv], AbstractValue]
    _infer_literal_pattern_match: Callable[
        [LiteralPatternMatch, TypeEnv], AbstractValue
    ]
    _infer_tuple_pattern_match: Callable[[TuplePatternMatch, TypeEnv], AbstractValue]
    _isinstance_refined_type_sets: Callable[..., tuple[TypeSet, TypeSet]]
    _isinstance_target_type_set: Callable[[AbstractValue], TypeSet | None]
    _refine_binding: Callable[..., TypeEnv]
    _refine_deref_isinstance_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_field_access_isinstance_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_index_access_isinstance_condition: Callable[
        ..., tuple[TypeEnv, TypeEnv] | None
    ]
    _refine_callable_call_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _index_access_with_values: Callable[..., AbstractValue]
    _index_refinement_receiver: Callable[..., tuple[Expr | None, AbstractValue | None]]
    _refine_static_index_access_env: Callable[..., TypeEnv]
    _refine_condition_short_circuit: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_condition_after_value: Callable[..., tuple[TypeEnv, TypeEnv]]
    _refine_pattern_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]
    _refine_call_condition: Callable[..., tuple[TypeEnv, TypeEnv] | None]


class ConditionFlow:
    """Handle if/while control flow, method preparation, and conditional refinement."""

    def _solve_prepared_method_summary(
        self: _ConditionFlowHost,
        class_def: ClassDef,
        method: FunctionDef,
        call_args: list[AbstractValue],
    ) -> AbstractValue:
        specialize_function = (
            # Cross-responsibility host contract.
            self._specialize_function  # pyright: ignore[reportPrivateUsage]
        )
        record_generic_specialization = (
            # Cross-responsibility host contract.
            self._record_generic_specialization  # pyright: ignore[reportPrivateUsage]
        )
        method_specialization_owner = (
            # Cross-responsibility host contract.
            self._method_specialization_owner  # pyright: ignore[reportPrivateUsage]
        )
        method_key = (
            # Cross-responsibility host contract.
            self._method_key  # pyright: ignore[reportPrivateUsage]
        )
        materialize_summary_return_for_call = (
            # Cross-responsibility host contract.
            self._materialize_summary_return_for_call  # pyright: ignore[reportPrivateUsage]
        )
        solve_function_summary = (
            # Cross-responsibility host contract.
            self._solve_function_summary  # pyright: ignore[reportPrivateUsage]
        )
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        active_summaries = (
            # Cross-responsibility host contract.
            self._active_summaries  # pyright: ignore[reportPrivateUsage]
        )
        seeded_summary_keys = (
            # Cross-responsibility host contract.
            self._seeded_summary_keys  # pyright: ignore[reportPrivateUsage]
        )
        specialized = specialize_function(method, call_args)
        record_generic_specialization(
            method,
            specialized,
            call_args,
            owner_name=method_specialization_owner(class_def, method),
        )
        key = method_key(class_def, specialized, call_args)
        summary = summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            summaries[key] = summary
        if key in active_summaries:
            return materialize_summary_return_for_call(summary, key, call_args)
        if key in seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return materialize_summary_return_for_call(summary, key, call_args)
        value = solve_function_summary(specialized, key, call_args)
        return materialize_summary_return_for_call(
            summary, key, call_args, fallback_value=value
        )

    def _method_expects_receiver(self: _ConditionFlowHost, method: FunctionDef) -> bool:
        return bool(method.params and method.params[0].name == "self")

    def _method_key(
        self: _ConditionFlowHost,
        class_def: ClassDef,
        method: FunctionDef,
        args: list[AbstractValue],
    ) -> FunctionKey:
        arg_storage_signature = (
            # Cross-responsibility host contract.
            self._arg_storage_signature  # pyright: ignore[reportPrivateUsage]
        )
        return FunctionKey(
            name=f"{class_def.name}.{method.name}",
            arg_storage_types=arg_storage_signature(args),
            module=method.module,
            param_signature=tuple(param.annotation for param in method.params),
        )

    def _method_specialization_owner(
        self: _ConditionFlowHost, class_def: ClassDef, method: FunctionDef
    ) -> str:
        qualified_class_name = (
            # Cross-responsibility host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        return f"{qualified_class_name(class_def)}.{method.name}"

    def _prepare_method_call(
        self: _ConditionFlowHost,
        method: FunctionDef,
        receiver: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        env: TypeEnv | None = None,
        *,
        class_def: ClassDef | None = None,
    ) -> tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None:
        narrow_or_bind_args_for_params = (
            # Cross-responsibility host contract.
            self._narrow_or_bind_args_for_params  # pyright: ignore[reportPrivateUsage]
        )
        specialize_function = (
            # Cross-responsibility host contract.
            self._specialize_function  # pyright: ignore[reportPrivateUsage]
        )
        record_generic_specialization = (
            # Cross-responsibility host contract.
            self._record_generic_specialization  # pyright: ignore[reportPrivateUsage]
        )
        method_specialization_owner = (
            # Cross-responsibility host contract.
            self._method_specialization_owner  # pyright: ignore[reportPrivateUsage]
        )
        call_args = [receiver, *args]
        call_exprs: tuple[Expr | None, ...] | None = None
        if arg_exprs is not None:
            call_exprs = (None, *arg_exprs)
        narrowed = narrow_or_bind_args_for_params(method, call_args, call_exprs, env)
        if narrowed is None:
            return None
        specialized = specialize_function(method, narrowed)
        record_generic_specialization(
            method,
            specialized,
            narrowed,
            owner_name=method_specialization_owner(class_def, method)
            if class_def is not None
            else None,
        )
        return specialized, narrowed[0], narrowed[1:]

    def _prepare_method_call_candidates(
        self: _ConditionFlowHost,
        method: FunctionDef,
        receiver: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        env: TypeEnv | None = None,
        *,
        class_def: ClassDef | None = None,
    ) -> tuple[tuple[FunctionDef, AbstractValue, list[AbstractValue]], ...]:
        generic_invariant_variant_branch_args = (
            # Cross-responsibility host contract.
            self._generic_invariant_variant_branch_args  # pyright: ignore[reportPrivateUsage]
        )
        prepare_method_call = (
            # Cross-responsibility host contract.
            self._prepare_method_call  # pyright: ignore[reportPrivateUsage]
        )
        call_args = [receiver, *args]
        branch_arg_lists = generic_invariant_variant_branch_args(method, call_args)
        if not branch_arg_lists:
            prepared = prepare_method_call(
                method, receiver, args, arg_exprs, env, class_def=class_def
            )
            return (prepared,) if prepared is not None else ()
        prepared_candidates: list[
            tuple[FunctionDef, AbstractValue, list[AbstractValue]]
        ] = []
        for branch_args in branch_arg_lists:
            if not branch_args:
                continue
            prepared = prepare_method_call(
                method,
                branch_args[0],
                branch_args[1:],
                arg_exprs,
                env,
                class_def=class_def,
            )
            if prepared is not None:
                prepared_candidates.append(prepared)
        return tuple(prepared_candidates)

    def _transfer_if(self: _ConditionFlowHost, stmt: If, env: TypeEnv) -> BlockResult:
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        check_bool_like = (
            # Cross-responsibility host contract.
            self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        )
        refine_condition_after_statement = (
            # Cross-responsibility host contract.
            self._refine_condition_after_statement  # pyright: ignore[reportPrivateUsage]
        )
        analyze_block = (
            # Cross-responsibility host contract.
            self._analyze_block  # pyright: ignore[reportPrivateUsage]
        )
        cond_value, condition_env = infer_expr_for_statement(stmt.condition, env)
        check_bool_like(cond_value, "if condition")
        true_env, false_env = refine_condition_after_statement(
            stmt.condition, cond_value, condition_env
        )
        if cond_value.const_value is True:
            return analyze_block(stmt.then_body, true_env)
        if cond_value.const_value is False:
            return analyze_block(stmt.else_body, false_env)
        then_result = analyze_block(stmt.then_body, true_env)
        else_result = analyze_block(stmt.else_body, false_env)
        return then_result.join(else_result, max_members=self.max_variant_members)

    def _transfer_while(
        self: _ConditionFlowHost, stmt: While, env: TypeEnv
    ) -> BlockResult:
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        check_bool_like = (
            # Cross-responsibility host contract.
            self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        )
        refine_condition_after_statement = (
            # Cross-responsibility host contract.
            self._refine_condition_after_statement  # pyright: ignore[reportPrivateUsage]
        )
        analyze_block = (
            # Cross-responsibility host contract.
            self._analyze_block  # pyright: ignore[reportPrivateUsage]
        )
        widen_env = (
            # Cross-responsibility host contract.
            self._widen_env  # pyright: ignore[reportPrivateUsage]
        )
        header = env
        returns = AbstractValue.bottom()
        exit_env = TypeEnv.unreachable()
        effect_env = TypeEnv.unreachable()
        return_sites: dict[int, AbstractValue] = {}
        return_site_envs: dict[int, TypeEnv] = {}
        escape_sites: dict[int, tuple[str, AbstractValue, TypeEnv]] = {}
        for _ in range(self.max_loop_iterations):
            cond_value, condition_env = infer_expr_for_statement(stmt.condition, header)
            check_bool_like(cond_value, "while condition")
            true_env, false_env = refine_condition_after_statement(
                stmt.condition, cond_value, condition_env
            )
            if cond_value.const_value is True:
                false_env = TypeEnv.unreachable()
            exit_env = exit_env.join(false_env, max_members=self.max_variant_members)
            if not true_env.reachable:
                return BlockResult(
                    env=exit_env,
                    returns=returns,
                    effect_env=effect_env,
                    return_sites=return_sites,
                    return_site_envs=return_site_envs,
                    escape_sites=escape_sites,
                )
            body_result = analyze_block(stmt.body, true_env)
            returns = returns.join(
                body_result.returns, max_members=self.max_variant_members
            )
            effect_env = effect_env.join(
                body_result.effect_env, max_members=self.max_variant_members
            )
            return_sites = join_return_site_values(
                return_sites,
                body_result.return_sites,
                max_members=self.max_variant_members,
            )
            return_site_envs = join_return_site_envs(
                return_site_envs,
                body_result.return_site_envs,
                max_members=self.max_variant_members,
            )
            escape_sites = join_escape_site_contexts(
                escape_sites,
                body_result.escape_sites,
                max_members=self.max_variant_members,
            )
            next_header = header.join(
                body_result.env, max_members=self.max_variant_members
            )
            if next_header == header:
                return BlockResult(
                    env=exit_env,
                    returns=returns,
                    effect_env=effect_env,
                    return_sites=return_sites,
                    return_site_envs=return_site_envs,
                    escape_sites=escape_sites,
                )
            header = next_header
        widened = widen_env(header)
        cond_value, condition_env = infer_expr_for_statement(stmt.condition, widened)
        check_bool_like(cond_value, "while condition")
        _, false_env = refine_condition_after_statement(
            stmt.condition, cond_value, condition_env
        )
        self.diagnostics.append("loop typeflow reached widening limit")
        return BlockResult(
            env=exit_env.join(false_env, max_members=self.max_variant_members),
            returns=returns,
            effect_env=effect_env,
            return_sites=return_sites,
            return_site_envs=return_site_envs,
            escape_sites=escape_sites,
        )

    def _refine_condition_short_circuit(
        self: _ConditionFlowHost, expr: Expr, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        refine_condition = (
            # Cross-responsibility host contract.
            self._refine_condition  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, BoolLiteral):
            return (
                (env, TypeEnv.unreachable())
                if expr.value
                else (TypeEnv.unreachable(), env)
            )
        if isinstance(expr, Literal) and isinstance(expr.value, bool):
            return (
                (env, TypeEnv.unreachable())
                if expr.value
                else (TypeEnv.unreachable(), env)
            )
        if isinstance(expr, BinOp) and expr.op == "and":
            left_true, left_false = refine_condition(expr.left, env)
            right_true, right_false = refine_condition(expr.right, left_true)
            return right_true, left_false.join(
                right_false, max_members=self.max_variant_members
            )
        if isinstance(expr, BinOp) and expr.op == "or":
            left_true, left_false = refine_condition(expr.left, env)
            right_true, right_false = refine_condition(expr.right, left_false)
            return left_true.join(
                right_true, max_members=self.max_variant_members
            ), right_false
        if isinstance(expr, UnaryOp) and expr.op == "not":
            operand_true, operand_false = refine_condition(expr.operand, env)
            return operand_false, operand_true
        return None

    def _refine_condition(
        self: _ConditionFlowHost, expr: Expr, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv]:
        refine_condition_short_circuit = (
            # Narrow-responsibility collaborator
            self._refine_condition_short_circuit  # pyright: ignore[reportPrivateUsage]
        )
        refine_condition_after_value = (
            # Narrow-responsibility collaborator
            self._refine_condition_after_value  # pyright: ignore[reportPrivateUsage]
        )
        if not env.reachable:
            return env, env
        refined_short_circuit = refine_condition_short_circuit(expr, env)
        if refined_short_circuit is not None:
            return refined_short_circuit
        value = self.infer_expr(expr, env)
        return refine_condition_after_value(expr, env, value)

    def _refine_pattern_condition(
        self: _ConditionFlowHost,
        expr: Expr,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        infer_literal_pattern_match = (
            # Cross-responsibility host contract.
            self._infer_literal_pattern_match  # pyright: ignore[reportPrivateUsage]
        )
        refine_literal_pattern_condition = (
            # Cross-responsibility host contract.
            self._refine_literal_pattern_condition  # pyright: ignore[reportPrivateUsage]
        )
        infer_tuple_pattern_match = (
            # Cross-responsibility host contract.
            self._infer_tuple_pattern_match  # pyright: ignore[reportPrivateUsage]
        )
        refine_tuple_pattern_condition = (
            # Cross-responsibility host contract.
            self._refine_tuple_pattern_condition  # pyright: ignore[reportPrivateUsage]
        )
        infer_class_pattern_match = (
            # Cross-responsibility host contract.
            self._infer_class_pattern_match  # pyright: ignore[reportPrivateUsage]
        )
        refine_class_pattern_condition = (
            # Cross-responsibility host contract.
            self._refine_class_pattern_condition  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, LiteralPatternMatch):
            value = infer_literal_pattern_match(expr, env)
            refine = refine_literal_pattern_condition
        elif isinstance(expr, TuplePatternMatch):
            value = infer_tuple_pattern_match(expr, env)
            refine = refine_tuple_pattern_condition
        elif isinstance(expr, ClassPatternMatch):
            value = infer_class_pattern_match(expr, env)
            refine = refine_class_pattern_condition
        else:
            return None
        if value.const_value is True:
            return env, TypeEnv.unreachable()
        if value.const_value is False:
            return TypeEnv.unreachable(), env
        return refine(expr, env)

    def _refine_call_condition(
        self: _ConditionFlowHost,
        expr: Expr,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        refine_isinstance_call_condition = (
            # Cross-responsibility host contract.
            self._refine_isinstance_call_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_hasattr_call_condition = (
            # Cross-responsibility host contract.
            self._refine_hasattr_call_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_callable_call_condition = (
            # Cross-responsibility host contract.
            self._refine_callable_call_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_bool_call_condition = (
            # Cross-responsibility host contract.
            self._refine_bool_call_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_issubclass_call_condition = (
            # Cross-responsibility host contract.
            self._refine_issubclass_call_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_isinstance_condition = (
            # Cross-responsibility host contract.
            self._refine_isinstance_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_type_is_condition = (
            # Cross-responsibility host contract.
            self._refine_type_is_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_hasattr_condition = (
            # Cross-responsibility host contract.
            self._refine_hasattr_condition  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, Call):
            refiners = {
                "isinstance": refine_isinstance_call_condition,
                "hasattr": refine_hasattr_call_condition,
                "callable": refine_callable_call_condition,
                "bool": refine_bool_call_condition,
                "issubclass": refine_issubclass_call_condition,
            }
            refine = refiners.get(expr.name)
            if refine is not None:
                return refine(expr, env)
        if isinstance(expr, IsInstance):
            return refine_isinstance_condition(expr, env)
        if isinstance(expr, TypeIs):
            return refine_type_is_condition(expr, env)
        if isinstance(expr, HasAttr):
            return refine_hasattr_condition(expr.expr, expr.attr_name, env)
        return None

    def _refine_condition_after_value(
        self: _ConditionFlowHost, expr: Expr, env: TypeEnv, value: AbstractValue
    ) -> tuple[TypeEnv, TypeEnv]:
        refine_typeof_identity_condition = (
            # Cross-responsibility host contract.
            self._refine_typeof_identity_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_type_object_identity_condition = (
            # Cross-responsibility host contract.
            self._refine_type_object_identity_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_identity_none_condition = (
            # Cross-responsibility host contract.
            self._refine_identity_none_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_bool_subject_condition = (
            # Cross-responsibility host contract.
            self._refine_bool_subject_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_equality_condition = (
            # Cross-responsibility host contract.
            self._refine_equality_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_membership_condition = (
            # Cross-responsibility host contract.
            self._refine_membership_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_typeof_membership_condition = (
            # Cross-responsibility host contract.
            self._refine_typeof_membership_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_contains_method_condition = (
            # Cross-responsibility host contract.
            self._refine_contains_method_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_typeof_contains_method_condition = (
            # Cross-responsibility host contract.
            self._refine_typeof_contains_method_condition  # pyright: ignore[reportPrivateUsage]
        )
        if value.const_value is True:
            return env, TypeEnv.unreachable()
        if value.const_value is False:
            return TypeEnv.unreachable(), env
        if isinstance(expr, BinOp) and expr.op in {"is", "is not"}:
            refined_typeof = refine_typeof_identity_condition(expr, env)
            if refined_typeof is not None:
                return refined_typeof
            refined_type_object = refine_type_object_identity_condition(expr, env)
            if refined_type_object is not None:
                return refined_type_object
            refined = refine_identity_none_condition(expr, env)
            if refined is not None:
                return refined
        refined_bool = refine_bool_subject_condition(expr, env)
        if refined_bool is not None:
            return refined_bool
        if isinstance(expr, BinOp) and expr.op in {"==", "!="}:
            if value.const_value is True:
                return env, TypeEnv.unreachable()
            if value.const_value is False:
                return TypeEnv.unreachable(), env
            refined = refine_equality_condition(expr, env)
            if refined is not None:
                return refined
        if isinstance(expr, BinOp) and expr.op in {"in", "not in"}:
            refined = refine_membership_condition(expr, env)
            if refined is not None:
                return refined
            refined_typeof = refine_typeof_membership_condition(expr, env)
            if refined_typeof is not None:
                return refined_typeof
        if isinstance(expr, MethodCall) and expr.method_name == "contains":
            refined = refine_contains_method_condition(expr, env)
            if refined is not None:
                return refined
            refined_typeof = refine_typeof_contains_method_condition(expr, env)
            if refined_typeof is not None:
                return refined_typeof
        # Narrow-responsibility collaborator
        refined_pattern = self._refine_pattern_condition(expr, env)  # pyright: ignore[reportPrivateUsage]
        if refined_pattern is not None:
            return refined_pattern
        # Narrow-responsibility collaborator
        refined_call = self._refine_call_condition(expr, env)  # pyright: ignore[reportPrivateUsage]
        if refined_call is not None:
            return refined_call
        return env, env

    def _refine_isinstance_call_condition(
        self: _ConditionFlowHost, expr: Call, env: TypeEnv
    ) -> tuple[TypeEnv, TypeEnv] | None:
        isinstance_target_type_set = (
            # Cross-responsibility host contract.
            self._isinstance_target_type_set  # pyright: ignore[reportPrivateUsage]
        )
        refine_deref_isinstance_condition = (
            # Cross-responsibility host contract.
            self._refine_deref_isinstance_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_field_access_isinstance_condition = (
            # Cross-responsibility host contract.
            self._refine_field_access_isinstance_condition  # pyright: ignore[reportPrivateUsage]
        )
        refine_index_access_isinstance_condition = (
            # Cross-responsibility host contract.
            self._refine_index_access_isinstance_condition  # pyright: ignore[reportPrivateUsage]
        )
        isinstance_refined_type_sets = (
            # Cross-responsibility host contract.
            self._isinstance_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_binding = (
            # Cross-responsibility host contract.
            self._refine_binding  # pyright: ignore[reportPrivateUsage]
        )
        if expr.kwargs or expr.kwarg_unpacks or len(expr.args) != 2:
            return None
        subject, type_expr = expr.args
        type_arg = self.infer_expr(type_expr, env)
        target = isinstance_target_type_set(type_arg)
        if target is None:
            return env, env
        if isinstance(subject, Deref):
            return refine_deref_isinstance_condition(subject, target, env)
        if isinstance(subject, FieldAccess):
            return refine_field_access_isinstance_condition(subject, target, env)
        if isinstance(subject, IndexAccess):
            return refine_index_access_isinstance_condition(subject, target, env)
        if not isinstance(subject, Name):
            return None
        binding = env.lookup(subject.name)
        if binding is None or not binding.initialized:
            raise TypeFlowError(f"name '{subject.name}' is not definitely initialized")
        true_set, false_set = isinstance_refined_type_sets(binding.value, target, env)
        true_env = refine_binding(
            env, binding, true_set, f"isinstance true {target.to_storage_type()}"
        )
        false_env = refine_binding(
            env, binding, false_set, f"isinstance false {target.to_storage_type()}"
        )
        return true_env, false_env

    def _refine_index_access_isinstance_condition(
        self: _ConditionFlowHost,
        expr: IndexAccess,
        target: TypeSet,
        env: TypeEnv,
    ) -> tuple[TypeEnv, TypeEnv] | None:
        index_refinement_receiver = (
            # Cross-responsibility host contract.
            self._index_refinement_receiver  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        isinstance_refined_type_sets = (
            # Cross-responsibility host contract.
            self._isinstance_refined_type_sets  # pyright: ignore[reportPrivateUsage]
        )
        refine_static_index_access_env = (
            # Cross-responsibility host contract.
            self._refine_static_index_access_env  # pyright: ignore[reportPrivateUsage]
        )
        receiver_expr, receiver = index_refinement_receiver(expr.receiver, env)
        if receiver_expr is None or receiver is None:
            return None
        index = self.infer_expr(expr.index, env)
        current = index_access_with_values(expr, receiver, index)
        true_set, false_set = isinstance_refined_type_sets(current, target, env)
        true_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            true_set,
            env,
            "isinstance index true",
        )
        false_env = refine_static_index_access_env(
            receiver_expr,
            receiver,
            index,
            current,
            false_set,
            env,
            "isinstance index false",
        )
        return true_env, false_env
