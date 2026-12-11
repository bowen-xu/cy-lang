"""TypeFlow control-flow graph solving responsibilities."""

from __future__ import annotations

__all__ = ["ControlFlowAnalysis"]

from collections import deque
from collections.abc import Callable
from typing import Protocol

from typeflow.cfg import ControlFlowGraph, Edge
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.engine_helpers import escape_subject
from typeflow.engine_model import (
    BlockResult,
    TypeFlowError,
)
from typeflow.engine_result_join import (
    join_escape_site_contexts,
    join_return_site_envs,
    join_return_site_values,
)
from typeflow.model import (
    Assign,
    Del,
    Escape,
    ExceptionBind,
    Expr,
    ExprStmt,
    FieldAssign,
    ForIterableNonEmpty,
    ForIterBinding,
    GlobalDecl,
    If,
    IndexAssign,
    MatchBind,
    MatchNonExhaustive,
    MatchPattern,
    MatchUnbind,
    NonlocalDecl,
    Pass,
    RefAssign,
    Return,
    Stmt,
    TupleAssign,
    VarDecl,
    While,
)


class _ControlFlowHost(Protocol):
    """Collaboration contract for statement transfer, iterative effects, and narrowing required by CFG solving."""

    max_variant_members: int
    max_loop_iterations: int
    diagnostics: list[str]

    _infer_return_expr_for_statement: Callable[
        [Expr, TypeEnv], tuple[AbstractValue, TypeEnv]
    ]
    _infer_raise_value_for_statement: Callable[[Expr, TypeEnv], TypeEnv]
    _infer_expr_for_statement: Callable[[Expr, TypeEnv], tuple[AbstractValue, TypeEnv]]
    _refine_condition_for_statement: Callable[[Expr, TypeEnv], tuple[TypeEnv, TypeEnv]]
    _is_stop_iteration_expr: Callable[[Expr], bool]
    _record_stop_iteration_raise: Callable[[], None]
    _widen_env: Callable[[TypeEnv], TypeEnv]
    _widening_changes_user_visible_env: Callable[[TypeEnv, TypeEnv], bool]

    _transfer_stmt: Callable[[Stmt, TypeEnv], BlockResult]
    _transfer_linear_stmt: Callable[[Stmt, TypeEnv], TypeEnv]
    _transfer_edge: Callable[[Edge, TypeEnv], TypeEnv]
    _transfer_exception_edge: Callable[[Edge, TypeEnv], TypeEnv]
    _transfer_if: Callable[[If, TypeEnv], BlockResult]
    _transfer_while: Callable[[While, TypeEnv], BlockResult]
    _analyze_cfg: Callable[[ControlFlowGraph, TypeEnv], BlockResult]

    _declare: Callable[[VarDecl, TypeEnv], TypeEnv]
    _assign: Callable[[str, Expr, TypeEnv], TypeEnv]
    _assign_tuple: Callable[[TupleAssign, TypeEnv], TypeEnv]
    _assign_field: Callable[[FieldAssign, TypeEnv], TypeEnv]
    _assign_index: Callable[[IndexAssign, TypeEnv], TypeEnv]
    _assign_ref: Callable[[RefAssign, TypeEnv], TypeEnv]
    _delete: Callable[[Del, TypeEnv], TypeEnv]
    _escape: Callable[[Escape, TypeEnv], TypeEnv]
    _escape_with_value: Callable[[Escape, TypeEnv], tuple[AbstractValue, TypeEnv]]
    _declare_global: Callable[[GlobalDecl, TypeEnv], TypeEnv]
    _declare_nonlocal: Callable[[NonlocalDecl, TypeEnv], TypeEnv]
    _expr_stmt: Callable[[ExprStmt, TypeEnv], TypeEnv]
    _bind_exception: Callable[[ExceptionBind, TypeEnv], TypeEnv]
    _bind_for_iter: Callable[[ForIterBinding, TypeEnv], TypeEnv]
    _bind_match_pattern: Callable[[Expr, MatchPattern, TypeEnv], TypeEnv]
    _match_non_exhaustive: Callable[[MatchNonExhaustive, TypeEnv], TypeEnv]

    _static_iterable_len: Callable[[AbstractValue], int | None]
    _static_iterable_prefix_entries: Callable[
        [AbstractValue], tuple[AbstractValue, ...] | None
    ]
    _can_assign_static_iterator_expr: Callable[[Expr], bool]
    _can_rewrite_static_iterator_cursor: Callable[[AbstractValue], bool]
    _exhaust_static_iterator_expr: Callable[[Expr, AbstractValue, TypeEnv], TypeEnv]

    _stop_iteration_edge_may_raise_stop_iteration: Callable[..., bool]
    _apply_stop_iteration_edge_prefix_effects: Callable[..., TypeEnv]
    _for_iteration_may_stop: Callable[[AbstractValue, TypeEnv], bool]
    _apply_for_iteration_repeat_success_effects: Callable[
        [Expr, AbstractValue, TypeEnv], TypeEnv
    ]
    _apply_for_iteration_repeat_stop_effects: Callable[
        [Expr, AbstractValue, TypeEnv], TypeEnv
    ]
    _apply_for_iteration_success_effects: Callable[
        [Expr, AbstractValue, TypeEnv], TypeEnv
    ]
    _apply_for_iteration_stop_effects: Callable[[Expr, AbstractValue, TypeEnv], TypeEnv]
    _explicit_iterator_protocol_value: Callable[[AbstractValue], AbstractValue | None]
    _iterator_next_may_raise_stop_iteration: Callable[
        [AbstractValue, TypeEnv | None], bool
    ]
    _lazy_iterator_next_may_raise_stop_iteration: Callable[
        [AbstractValue, TypeEnv | None], bool
    ]
    _apply_iterator_next_effects: Callable[..., TypeEnv]
    _apply_lazy_iterator_next_effects: Callable[..., TypeEnv]
    _apply_lazy_iterator_remaining_success_effects: Callable[
        [Expr, AbstractValue, TypeEnv], TypeEnv
    ]
    _apply_lazy_iterator_current_success_effects: Callable[
        [Expr, AbstractValue, TypeEnv], TypeEnv
    ]
    _apply_lazy_iterator_after_first_stop_effects: Callable[
        [Expr, AbstractValue, TypeEnv], TypeEnv
    ]
    _apply_lazy_iterator_current_stop_effects: Callable[
        [Expr, AbstractValue, TypeEnv], TypeEnv
    ]


class ControlFlowAnalysis:
    """Implements statement blocks, CFG edges, and iterative control-flow analysis."""

    def _analyze_block(
        self: _ControlFlowHost, statements: list[Stmt], env: TypeEnv
    ) -> BlockResult:
        infer_return_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_return_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        transfer_stmt = (
            # Cross-responsibility host contract.
            self._transfer_stmt  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        returns = AbstractValue.bottom()
        effect_env = TypeEnv.unreachable()
        return_sites: dict[int, AbstractValue] = {}
        return_site_envs: dict[int, TypeEnv] = {}
        escape_sites: dict[int, tuple[str, AbstractValue, TypeEnv]] = {}
        for stmt in statements:
            if not current.reachable:
                break
            if isinstance(stmt, Return):
                if stmt.value is None:
                    value = AbstractValue.of_type("NoneType", origin="return")
                else:
                    value, current = infer_return_expr_for_statement(
                        stmt.value, current
                    )
                returns = returns.join(value, max_members=self.max_variant_members)
                return_sites[id(stmt)] = return_sites.get(
                    id(stmt), AbstractValue.bottom()
                ).join(
                    value,
                    max_members=self.max_variant_members,
                )
                return_site_envs[id(stmt)] = return_site_envs.get(
                    id(stmt), TypeEnv.unreachable()
                ).join(
                    current,
                    max_members=self.max_variant_members,
                )
                effect_env = effect_env.join(
                    current, max_members=self.max_variant_members
                )
                current = TypeEnv.unreachable()
                break
            stmt_result = transfer_stmt(stmt, current)
            current = stmt_result.env
            returns = returns.join(
                stmt_result.returns, max_members=self.max_variant_members
            )
            effect_env = effect_env.join(
                stmt_result.effect_env, max_members=self.max_variant_members
            )
            return_sites = join_return_site_values(
                return_sites,
                stmt_result.return_sites,
                max_members=self.max_variant_members,
            )
            return_site_envs = join_return_site_envs(
                return_site_envs,
                stmt_result.return_site_envs,
                max_members=self.max_variant_members,
            )
            escape_sites = join_escape_site_contexts(
                escape_sites,
                stmt_result.escape_sites,
                max_members=self.max_variant_members,
            )
        if current.reachable:
            effect_env = effect_env.join(current, max_members=self.max_variant_members)
        return BlockResult(
            env=current,
            returns=returns,
            effect_env=effect_env,
            return_sites=return_sites,
            return_site_envs=return_site_envs,
            escape_sites=escape_sites,
        )

    def _transfer_stmt(self: _ControlFlowHost, stmt: Stmt, env: TypeEnv) -> BlockResult:
        declare = (
            # Cross-responsibility host contract.
            self._declare  # pyright: ignore[reportPrivateUsage]
        )
        assign = (
            # Cross-responsibility host contract.
            self._assign  # pyright: ignore[reportPrivateUsage]
        )
        assign_tuple = (
            # Cross-responsibility host contract.
            self._assign_tuple  # pyright: ignore[reportPrivateUsage]
        )
        transfer_linear_stmt = (
            # Cross-responsibility host contract.
            self._transfer_linear_stmt  # pyright: ignore[reportPrivateUsage]
        )
        escape_with_value = (
            # Cross-responsibility host contract.
            self._escape_with_value  # pyright: ignore[reportPrivateUsage]
        )
        delete = (
            # Cross-responsibility host contract.
            self._delete  # pyright: ignore[reportPrivateUsage]
        )
        declare_global = (
            # Cross-responsibility host contract.
            self._declare_global  # pyright: ignore[reportPrivateUsage]
        )
        declare_nonlocal = (
            # Cross-responsibility host contract.
            self._declare_nonlocal  # pyright: ignore[reportPrivateUsage]
        )
        transfer_if = (
            # Cross-responsibility host contract.
            self._transfer_if  # pyright: ignore[reportPrivateUsage]
        )
        transfer_while = (
            # Cross-responsibility host contract.
            self._transfer_while  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(stmt, Pass):
            return BlockResult(env)
        if isinstance(stmt, VarDecl):
            return BlockResult(declare(stmt, env))
        if isinstance(stmt, Assign):
            return BlockResult(assign(stmt.name, stmt.value, env))
        if isinstance(stmt, TupleAssign):
            return BlockResult(assign_tuple(stmt, env))
        if isinstance(stmt, (FieldAssign, IndexAssign, RefAssign, ExprStmt)):
            return BlockResult(transfer_linear_stmt(stmt, env))
        if isinstance(stmt, Escape):
            value, current = escape_with_value(stmt, env)
            return BlockResult(
                current,
                escape_sites={id(stmt): (escape_subject(stmt), value, current)},
            )
        if isinstance(stmt, Del):
            return BlockResult(delete(stmt, env))
        if isinstance(stmt, GlobalDecl):
            return BlockResult(declare_global(stmt, env))
        if isinstance(stmt, NonlocalDecl):
            return BlockResult(declare_nonlocal(stmt, env))
        if isinstance(stmt, If):
            return transfer_if(stmt, env)
        if isinstance(stmt, While):
            return transfer_while(stmt, env)
        raise TypeFlowError(f"unsupported statement: {stmt!r}")

    def _transfer_linear_stmt(
        self: _ControlFlowHost, stmt: Stmt, env: TypeEnv
    ) -> TypeEnv:
        declare = (
            # Cross-responsibility host contract.
            self._declare  # pyright: ignore[reportPrivateUsage]
        )
        assign = (
            # Cross-responsibility host contract.
            self._assign  # pyright: ignore[reportPrivateUsage]
        )
        assign_tuple = (
            # Cross-responsibility host contract.
            self._assign_tuple  # pyright: ignore[reportPrivateUsage]
        )
        assign_field = (
            # Cross-responsibility host contract.
            self._assign_field  # pyright: ignore[reportPrivateUsage]
        )
        assign_index = (
            # Cross-responsibility host contract.
            self._assign_index  # pyright: ignore[reportPrivateUsage]
        )
        assign_ref = (
            # Cross-responsibility host contract.
            self._assign_ref  # pyright: ignore[reportPrivateUsage]
        )
        delete = (
            # Cross-responsibility host contract.
            self._delete  # pyright: ignore[reportPrivateUsage]
        )
        escape = (
            # Cross-responsibility host contract.
            self._escape  # pyright: ignore[reportPrivateUsage]
        )
        declare_global = (
            # Cross-responsibility host contract.
            self._declare_global  # pyright: ignore[reportPrivateUsage]
        )
        declare_nonlocal = (
            # Cross-responsibility host contract.
            self._declare_nonlocal  # pyright: ignore[reportPrivateUsage]
        )
        expr_stmt = (
            # Cross-concern host contract.
            self._expr_stmt  # pyright: ignore[reportPrivateUsage]
        )
        bind_exception = (
            # Cross-concern host contract.
            self._bind_exception  # pyright: ignore[reportPrivateUsage]
        )
        bind_for_iter = (
            # Cross-concern host contract.
            self._bind_for_iter  # pyright: ignore[reportPrivateUsage]
        )
        bind_match_pattern = (
            # Cross-concern host contract.
            self._bind_match_pattern  # pyright: ignore[reportPrivateUsage]
        )
        match_non_exhaustive = (
            # Cross-concern host contract.
            self._match_non_exhaustive  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(stmt, Pass):
            return env
        if isinstance(stmt, VarDecl):
            return declare(stmt, env)
        if isinstance(stmt, Assign):
            return assign(stmt.name, stmt.value, env)
        if isinstance(stmt, TupleAssign):
            return assign_tuple(stmt, env)
        if isinstance(stmt, FieldAssign):
            return assign_field(stmt, env)
        if isinstance(stmt, IndexAssign):
            return assign_index(stmt, env)
        if isinstance(stmt, RefAssign):
            return assign_ref(stmt, env)
        if isinstance(stmt, Del):
            return delete(stmt, env)
        if isinstance(stmt, Escape):
            return escape(stmt, env)
        if isinstance(stmt, GlobalDecl):
            return declare_global(stmt, env)
        if isinstance(stmt, NonlocalDecl):
            return declare_nonlocal(stmt, env)
        if isinstance(stmt, ExprStmt):
            return expr_stmt(stmt, env)
        if isinstance(stmt, ExceptionBind):
            return bind_exception(stmt, env)
        if isinstance(stmt, ForIterBinding):
            return bind_for_iter(stmt, env)
        if isinstance(stmt, MatchBind):
            return bind_match_pattern(stmt.subject, stmt.pattern, env)
        if isinstance(stmt, MatchUnbind):
            return env.without_bindings(stmt.names)
        if isinstance(stmt, MatchNonExhaustive):
            return match_non_exhaustive(stmt, env)
        raise TypeFlowError(f"unsupported linear CFG statement: {stmt!r}")

    def _analyze_cfg(
        self: _ControlFlowHost, cfg: ControlFlowGraph, initial_env: TypeEnv
    ) -> BlockResult:
        escape_with_value = (
            # Cross-concern host contract.
            self._escape_with_value  # pyright: ignore[reportPrivateUsage]
        )
        transfer_linear_stmt = (
            # Cross-concern host contract.
            self._transfer_linear_stmt  # pyright: ignore[reportPrivateUsage]
        )
        is_stop_iteration_expr = (
            # Cross-concern host contract.
            self._is_stop_iteration_expr  # pyright: ignore[reportPrivateUsage]
        )
        infer_raise_value_for_statement = (
            # Cross-concern host contract.
            self._infer_raise_value_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_return_expr_for_statement = (
            # Cross-concern host contract.
            self._infer_return_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        record_stop_iteration_raise = (
            # Cross-concern host contract.
            self._record_stop_iteration_raise  # pyright: ignore[reportPrivateUsage]
        )
        widen_env = (
            # Cross-concern host contract.
            self._widen_env  # pyright: ignore[reportPrivateUsage]
        )
        widening_changes_user_visible_env = (
            # Cross-concern host contract.
            self._widening_changes_user_visible_env  # pyright: ignore[reportPrivateUsage]
        )
        transfer_edge = (
            # Cross-concern host contract.
            self._transfer_edge  # pyright: ignore[reportPrivateUsage]
        )
        in_envs = {block_id: TypeEnv.unreachable() for block_id in cfg.blocks}
        out_envs = {block_id: TypeEnv.unreachable() for block_id in cfg.blocks}
        return_values = {block_id: AbstractValue.bottom() for block_id in cfg.blocks}
        return_site_values: dict[int, AbstractValue] = {}
        return_site_envs: dict[int, TypeEnv] = {}
        escape_site_contexts: dict[int, tuple[str, AbstractValue, TypeEnv]] = {}
        effect_envs = {block_id: TypeEnv.unreachable() for block_id in cfg.blocks}
        in_envs[cfg.entry] = initial_env
        worklist: deque[int] = deque([cfg.entry])
        iterations: dict[int, int] = {}

        while worklist:
            block_id = worklist.popleft()
            block = cfg.blocks[block_id]
            iterations[block_id] = iterations.get(block_id, 0) + 1
            env = in_envs[block_id]
            if not env.reachable:
                continue

            for stmt in block.statements:
                if isinstance(stmt, Escape):
                    value, env = escape_with_value(stmt, env)
                    escape_site_contexts[id(stmt)] = (
                        escape_subject(stmt),
                        value,
                        env,
                    )
                else:
                    env = transfer_linear_stmt(stmt, env)
                if not env.reachable:
                    break

            if (
                env.reachable
                and block.raise_value is not None
                and not is_stop_iteration_expr(block.raise_value)
            ):
                env = infer_raise_value_for_statement(block.raise_value, env)

            if block.returns:
                if block.return_value is None:
                    value = AbstractValue.of_type("NoneType", origin="return")
                else:
                    value, env = infer_return_expr_for_statement(
                        block.return_value, env
                    )
                return_values[block_id] = return_values[block_id].join(
                    value,
                    max_members=self.max_variant_members,
                )
                if block.return_stmt is not None:
                    site_key = id(block.return_stmt)
                    return_site_values[site_key] = return_site_values.get(
                        site_key,
                        AbstractValue.bottom(),
                    ).join(value, max_members=self.max_variant_members)
                    return_site_envs[site_key] = return_site_envs.get(
                        site_key, TypeEnv.unreachable()
                    ).join(
                        env,
                        max_members=self.max_variant_members,
                    )
                effect_envs[block_id] = effect_envs[block_id].join(
                    env, max_members=self.max_variant_members
                )
                out_new = TypeEnv.unreachable()
            elif block.raises:
                if block.raise_value is not None and is_stop_iteration_expr(
                    block.raise_value
                ):
                    record_stop_iteration_raise()
                effect_envs[block_id] = effect_envs[block_id].join(
                    env, max_members=self.max_variant_members
                )
                out_new = TypeEnv.unreachable()
            else:
                out_new = env

            if iterations[block_id] > self.max_loop_iterations:
                widened = widen_env(out_new)
                if widening_changes_user_visible_env(out_new, widened):
                    message = f"CFG block {block_id} reached widening limit"
                    if message not in self.diagnostics:
                        self.diagnostics.append(message)
                out_new = widened

            if out_new == out_envs[block_id]:
                continue
            out_envs[block_id] = out_new

            for edge in cfg.successors(block_id):
                edge_env = transfer_edge(edge, out_new)
                joined = in_envs[edge.target].join(
                    edge_env, max_members=self.max_variant_members
                )
                if joined != in_envs[edge.target]:
                    in_envs[edge.target] = joined
                    worklist.append(edge.target)

        returns = AbstractValue.bottom()
        for value in return_values.values():
            returns = returns.join(value, max_members=self.max_variant_members)
        effect_env = in_envs[cfg.exit]
        for env in effect_envs.values():
            effect_env = effect_env.join(env, max_members=self.max_variant_members)
        return BlockResult(
            env=in_envs[cfg.exit],
            returns=returns,
            effect_env=effect_env,
            return_sites=return_site_values,
            return_site_envs=return_site_envs,
            escape_sites=escape_site_contexts,
        )

    def _transfer_edge(self: _ControlFlowHost, edge: Edge, env: TypeEnv) -> TypeEnv:
        stop_iteration_edge_may_raise_stop_iteration = (
            # Cross-concern host contract.
            self._stop_iteration_edge_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_stop_iteration_edge_prefix_effects = (
            # Cross-concern host contract.
            self._apply_stop_iteration_edge_prefix_effects  # pyright: ignore[reportPrivateUsage]
        )
        transfer_exception_edge = (
            # Cross-concern host contract.
            self._transfer_exception_edge  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-concern host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_len = (
            # Cross-concern host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_entries = (
            # Cross-concern host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        can_assign_static_iterator_expr = (
            # Cross-concern host contract.
            self._can_assign_static_iterator_expr  # pyright: ignore[reportPrivateUsage]
        )
        can_rewrite_static_iterator_cursor = (
            # Cross-concern host contract.
            self._can_rewrite_static_iterator_cursor  # pyright: ignore[reportPrivateUsage]
        )
        apply_for_iteration_repeat_success_effects = (
            # Cross-concern host contract.
            self._apply_for_iteration_repeat_success_effects  # pyright: ignore[reportPrivateUsage]
        )
        for_iteration_may_stop = (
            # Cross-concern host contract.
            self._for_iteration_may_stop  # pyright: ignore[reportPrivateUsage]
        )
        apply_for_iteration_repeat_stop_effects = (
            # Cross-concern host contract.
            self._apply_for_iteration_repeat_stop_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_for_iteration_success_effects = (
            # Cross-concern host contract.
            self._apply_for_iteration_success_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_for_iteration_stop_effects = (
            # Cross-concern host contract.
            self._apply_for_iteration_stop_effects  # pyright: ignore[reportPrivateUsage]
        )
        refine_condition_for_statement = (
            # Cross-concern host contract.
            self._refine_condition_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        stop_iteration_expr = edge.stop_iteration_expr
        stop_iteration_condition = edge.stop_iteration_condition
        if (
            stop_iteration_expr is not None
            and not stop_iteration_edge_may_raise_stop_iteration(
                stop_iteration_expr,
                env,
                condition=stop_iteration_condition,
            )
        ):
            return TypeEnv.unreachable()
        if stop_iteration_expr is not None:
            env = apply_stop_iteration_edge_prefix_effects(
                stop_iteration_expr,
                env,
                condition=stop_iteration_condition,
            )
            if not env.reachable:
                return env
        env = transfer_exception_edge(edge, env)
        if not env.reachable:
            return env
        condition = edge.condition
        truthy = edge.truthy
        if condition is None:
            return env
        if isinstance(condition, ForIterableNonEmpty):
            iterable_value, effect_env = infer_expr_for_statement(
                condition.iterable, env
            )
            length = static_iterable_len(iterable_value)
            nonempty = None if length is None else length > 0
            if nonempty is None:
                prefix_entries = static_iterable_prefix_entries(iterable_value)
                if prefix_entries:
                    nonempty = True
            if condition.after_first:
                cursor_nonempty = (
                    nonempty
                    if can_assign_static_iterator_expr(condition.iterable)
                    and can_rewrite_static_iterator_cursor(iterable_value)
                    else None
                )
                if truthy is True:
                    if cursor_nonempty is False:
                        return TypeEnv.unreachable()
                    return apply_for_iteration_repeat_success_effects(
                        condition.iterable, iterable_value, effect_env
                    )
                if cursor_nonempty is True and not for_iteration_may_stop(
                    iterable_value, effect_env
                ):
                    return TypeEnv.unreachable()
                return apply_for_iteration_repeat_stop_effects(
                    condition.iterable, iterable_value, effect_env
                )
            if nonempty is True:
                if truthy is True:
                    return apply_for_iteration_success_effects(
                        condition.iterable, iterable_value, effect_env
                    )
                if for_iteration_may_stop(iterable_value, effect_env):
                    return apply_for_iteration_stop_effects(
                        condition.iterable, iterable_value, effect_env
                    )
                return TypeEnv.unreachable()
            if nonempty is False:
                return TypeEnv.unreachable() if truthy is True else effect_env
            if truthy is True:
                return apply_for_iteration_success_effects(
                    condition.iterable, iterable_value, effect_env
                )
            return apply_for_iteration_stop_effects(
                condition.iterable, iterable_value, effect_env
            )
        true_env, false_env = refine_condition_for_statement(condition, env)
        return true_env if truthy is True else false_env

    def _for_iteration_may_stop(
        self: _ControlFlowHost, iterable_value: AbstractValue, env: TypeEnv
    ) -> bool:
        lazy_iterator_next_may_raise_stop_iteration = (
            # Cross-concern host contract.
            self._lazy_iterator_next_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        explicit_iterator_protocol_value = (
            # Cross-concern host contract.
            self._explicit_iterator_protocol_value  # pyright: ignore[reportPrivateUsage]
        )
        iterator_next_may_raise_stop_iteration = (
            # Cross-concern host contract.
            self._iterator_next_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        if iterable_value.lazy_iterator_effects:
            return lazy_iterator_next_may_raise_stop_iteration(iterable_value, env)
        iterator = explicit_iterator_protocol_value(iterable_value)
        return iterator is not None and iterator_next_may_raise_stop_iteration(
            iterator, env
        )

    def _apply_for_iteration_repeat_success_effects(
        self: _ControlFlowHost,
        iterable_expr: Expr,
        iterable_value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        apply_lazy_iterator_current_success_effects = (
            # Cross-concern host contract.
            self._apply_lazy_iterator_current_success_effects  # pyright: ignore[reportPrivateUsage]
        )
        can_assign_static_iterator_expr = (
            # Cross-concern host contract.
            self._can_assign_static_iterator_expr  # pyright: ignore[reportPrivateUsage]
        )
        apply_lazy_iterator_remaining_success_effects = (
            # Cross-concern host contract.
            self._apply_lazy_iterator_remaining_success_effects  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        if iterable_value.lazy_iterator_effects:
            current = (
                apply_lazy_iterator_current_success_effects(
                    iterable_expr, iterable_value, current
                )
                if can_assign_static_iterator_expr(iterable_expr)
                else apply_lazy_iterator_remaining_success_effects(
                    iterable_expr, iterable_value, current
                )
            )
        return current

    def _apply_for_iteration_repeat_stop_effects(
        self: _ControlFlowHost,
        iterable_expr: Expr,
        iterable_value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        apply_lazy_iterator_current_stop_effects = (
            # Cross-concern host contract.
            self._apply_lazy_iterator_current_stop_effects  # pyright: ignore[reportPrivateUsage]
        )
        can_assign_static_iterator_expr = (
            # Cross-concern host contract.
            self._can_assign_static_iterator_expr  # pyright: ignore[reportPrivateUsage]
        )
        apply_lazy_iterator_after_first_stop_effects = (
            # Cross-concern host contract.
            self._apply_lazy_iterator_after_first_stop_effects  # pyright: ignore[reportPrivateUsage]
        )
        exhaust_static_iterator_expr = (
            # Cross-concern host contract.
            self._exhaust_static_iterator_expr  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        if iterable_value.lazy_iterator_effects:
            current = (
                apply_lazy_iterator_current_stop_effects(
                    iterable_expr, iterable_value, current
                )
                if can_assign_static_iterator_expr(iterable_expr)
                else apply_lazy_iterator_after_first_stop_effects(
                    iterable_expr, iterable_value, current
                )
            )
        return exhaust_static_iterator_expr(iterable_expr, iterable_value, current)

    def _apply_for_iteration_success_effects(
        self: _ControlFlowHost,
        iterable_expr: Expr,
        iterable_value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        apply_lazy_iterator_next_effects = (
            # Cross-concern host contract.
            self._apply_lazy_iterator_next_effects  # pyright: ignore[reportPrivateUsage]
        )
        explicit_iterator_protocol_value = (
            # Cross-concern host contract.
            self._explicit_iterator_protocol_value  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterator_next_effects = (
            # Cross-responsibility host contract.
            self._apply_iterator_next_effects  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        if iterable_value.lazy_iterator_effects:
            current = apply_lazy_iterator_next_effects(
                iterable_expr, iterable_value, current
            )
            return current
        iterator = explicit_iterator_protocol_value(iterable_value)
        if iterator is None:
            return current
        return apply_iterator_next_effects(iterable_expr, iterator, current)

    def _apply_for_iteration_stop_effects(
        self: _ControlFlowHost,
        iterable_expr: Expr,
        iterable_value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        lazy_iterator_next_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._lazy_iterator_next_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        exhaust_static_iterator_expr = (
            # Cross-responsibility host contract.
            self._exhaust_static_iterator_expr  # pyright: ignore[reportPrivateUsage]
        )
        apply_lazy_iterator_next_effects = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_next_effects  # pyright: ignore[reportPrivateUsage]
        )
        can_rewrite_static_iterator_cursor = (
            # Cross-responsibility host contract.
            self._can_rewrite_static_iterator_cursor  # pyright: ignore[reportPrivateUsage]
        )
        explicit_iterator_protocol_value = (
            # Cross-responsibility host contract.
            self._explicit_iterator_protocol_value  # pyright: ignore[reportPrivateUsage]
        )
        iterator_next_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._iterator_next_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterator_next_effects = (
            # Cross-responsibility host contract.
            self._apply_iterator_next_effects  # pyright: ignore[reportPrivateUsage]
        )
        if iterable_value.lazy_iterator_effects:
            if not lazy_iterator_next_may_raise_stop_iteration(iterable_value, env):
                return exhaust_static_iterator_expr(iterable_expr, iterable_value, env)
            current = apply_lazy_iterator_next_effects(
                iterable_expr,
                iterable_value,
                env,
                stop_iteration_only=True,
            )
            return exhaust_static_iterator_expr(iterable_expr, iterable_value, current)
        if can_rewrite_static_iterator_cursor(iterable_value):
            return exhaust_static_iterator_expr(iterable_expr, iterable_value, env)
        iterator = explicit_iterator_protocol_value(iterable_value)
        if iterator is None:
            return env
        if not iterator_next_may_raise_stop_iteration(iterator, env):
            return env
        return apply_iterator_next_effects(
            iterable_expr, iterator, env, stop_iteration_only=True
        )
