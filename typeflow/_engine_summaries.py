"""函数摘要求解、效果应用与返回值物化。"""

from __future__ import annotations

from typeflow._engine_shared import (
    AbstractValue,
    BindingFact,
    Deref,
    DictLiteral,
    EffectSet,
    Expr,
    FieldAccess,
    FunctionDef,
    FunctionKey,
    FunctionParam,
    FunctionSummary,
    IndexAccess,
    Iterable,
    Literal,
    Name,
    Return,
    SummaryStatus,
    TupleLiteral,
    TypeEnv,
    TypeFlowError,
    TypeKey,
    TypeKind,
    TypeSet,
    UNKNOWN_CONST,
    _DYNAMIC_KWARGS_NAME,
    _EffectContext,
    _summary_param_contained_object_id,
    _summary_param_local_ref_id,
    _summary_param_object_id,
    _summary_return_object_id,
    replace,
)


class _SummaryMixin:
    """函数摘要求解、效果应用与返回值物化。"""

    def _apply_summary_effects(
        self,
        summary: FunctionSummary,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        materialization_site: str | None = None,
    ) -> TypeEnv:
        delete_lookup_env = env
        current = self._apply_effect_set(summary.effects, arg_exprs, args, env)
        for name, binding in summary.global_writes.items():
            existing = current.lookup(name)
            if existing is not None and existing.scope != "global":
                continue
            current = current.with_binding(
                self._materialize_summary_binding(
                    binding,
                    summary.key,
                    args,
                    env=current,
                    materialization_site=materialization_site,
                )
            )
        for name, binding in summary.maybe_global_writes.items():
            existing = current.lookup(name)
            if existing is not None and existing.scope != "global":
                continue
            materialized = self._materialize_summary_binding(
                binding,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            if existing is None:
                current = current.with_binding(materialized)
                continue
            joined_value = existing.value.join(materialized.value, max_members=self.max_variant_members)
            if existing.storage_type is not None and joined_value.storage_type != existing.storage_type:
                joined_value = replace(joined_value, storage_type=existing.storage_type)
            current = current.with_binding(
                replace(
                    existing,
                    value=joined_value,
                    initialized=existing.initialized or materialized.initialized,
                    version=max(existing.version, materialized.version),
                )
            )
        for name, binding in summary.captured_writes.items():
            existing = current.lookup(name)
            if existing is None:
                continue
            materialized = self._materialize_summary_binding(
                binding,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            current = current.with_binding(replace(materialized, scope=existing.scope))
        for index, field_path in sorted(summary.param_field_deletes):
            if index >= len(args):
                continue
            deleted_value = self._lookup_value_field_path(args[index], field_path, delete_lookup_env)
            if deleted_value is not None:
                current = self._assign_value_field_path(
                    args[index],
                    field_path,
                    self._deleted_slot_value(deleted_value),
                    current,
                )
                current = self._mark_region_deleted(deleted_value, current)
        for index, index_value in sorted(summary.param_index_deletes, key=repr):
            if index >= len(args):
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            deleted_value = self._existing_static_index_fact(
                args[index],
                index_fact,
            )
            if deleted_value is not None:
                receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(index)
                current = self._update_static_index_fact(
                    receiver_expr,
                    args[index],
                    index_fact,
                    self._deleted_slot_value(deleted_value),
                    current,
                )
                current = self._mark_region_deleted(deleted_value, current)
            elif self._summary_effect_index_is_unknown(index_fact):
                current = self._mark_possible_index_values_maybe_deleted(args[index], current)
        for index, field_path, index_value in sorted(summary.param_field_index_deletes, key=repr):
            if index >= len(args):
                continue
            container_value = self._lookup_value_field_path(args[index], field_path, delete_lookup_env)
            if container_value is None:
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            deleted_value = self._existing_static_index_fact(
                container_value,
                index_fact,
            )
            if deleted_value is not None:
                updated_container = self._indexed_receiver_value_after_assignment(
                    container_value,
                    index_fact,
                    self._deleted_slot_value(deleted_value),
                    current,
                )
                current = self._assign_value_field_path(args[index], field_path, updated_container, current)
                current = self._mark_region_deleted(deleted_value, current)
            elif self._summary_effect_index_is_unknown(index_fact):
                current = self._mark_possible_index_values_maybe_deleted(container_value, current)
        for index, index_value, field_path in sorted(summary.param_index_field_deletes, key=repr):
            if index >= len(args):
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            owner_value = self._existing_static_index_fact(
                args[index],
                index_fact,
            )
            if owner_value is None:
                if self._summary_effect_index_is_unknown(index_fact):
                    current = self._mark_possible_index_field_values_maybe_deleted(
                        args[index],
                        field_path,
                        current,
                        lookup_env=delete_lookup_env,
                    )
                continue
            deleted_value = self._lookup_value_field_path(owner_value, field_path, delete_lookup_env)
            if deleted_value is not None:
                current = self._assign_value_field_path(
                    owner_value,
                    field_path,
                    self._deleted_slot_value(deleted_value),
                    current,
                )
                current = self._mark_region_deleted(deleted_value, current)
        for index, container_path, index_value, field_path in sorted(summary.param_field_index_field_deletes, key=repr):
            if index >= len(args):
                continue
            container_value = self._lookup_value_field_path(args[index], container_path, delete_lookup_env)
            if container_value is None:
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            owner_value = self._existing_static_index_fact(
                container_value,
                index_fact,
            )
            if owner_value is None:
                if self._summary_effect_index_is_unknown(index_fact):
                    current = self._mark_possible_index_field_values_maybe_deleted(
                        container_value,
                        field_path,
                        current,
                        lookup_env=delete_lookup_env,
                    )
                continue
            deleted_value = self._lookup_value_field_path(owner_value, field_path, delete_lookup_env)
            if deleted_value is not None:
                current = self._assign_value_field_path(
                    owner_value,
                    field_path,
                    self._deleted_slot_value(deleted_value),
                    current,
                )
                current = self._mark_region_deleted(deleted_value, current)
        for index, field_path in sorted(summary.maybe_param_field_deletes):
            if index >= len(args):
                continue
            deleted_value = self._lookup_value_field_path(args[index], field_path, current)
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
        for index, index_value in sorted(summary.maybe_param_index_deletes, key=repr):
            if index >= len(args):
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            deleted_value = self._existing_static_index_fact(
                args[index],
                index_fact,
            )
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
            elif self._summary_effect_index_is_unknown(index_fact):
                current = self._mark_possible_index_values_maybe_deleted(args[index], current)
        for index, field_path, index_value in sorted(summary.maybe_param_field_index_deletes, key=repr):
            if index >= len(args):
                continue
            container_value = self._lookup_value_field_path(args[index], field_path, current)
            if container_value is None:
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            deleted_value = self._existing_static_index_fact(
                container_value,
                index_fact,
            )
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
            elif self._summary_effect_index_is_unknown(index_fact):
                current = self._mark_possible_index_values_maybe_deleted(container_value, current)
        for index, index_value, field_path in sorted(summary.maybe_param_index_field_deletes, key=repr):
            if index >= len(args):
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            owner_value = self._existing_static_index_fact(
                args[index],
                index_fact,
            )
            if owner_value is None:
                if self._summary_effect_index_is_unknown(index_fact):
                    current = self._mark_possible_index_field_values_maybe_deleted(
                        args[index],
                        field_path,
                        current,
                        lookup_env=delete_lookup_env,
                    )
                continue
            deleted_value = self._lookup_value_field_path(owner_value, field_path, current)
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
        for index, container_path, index_value, field_path in sorted(summary.maybe_param_field_index_field_deletes, key=repr):
            if index >= len(args):
                continue
            container_value = self._lookup_value_field_path(args[index], container_path, current)
            if container_value is None:
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            owner_value = self._existing_static_index_fact(
                container_value,
                index_fact,
            )
            if owner_value is None:
                if self._summary_effect_index_is_unknown(index_fact):
                    current = self._mark_possible_index_field_values_maybe_deleted(
                        container_value,
                        field_path,
                        current,
                        lookup_env=delete_lookup_env,
                    )
                continue
            deleted_value = self._lookup_value_field_path(owner_value, field_path, current)
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
        deleted_param_field_write_slots = {
            (index, field_path[0])
            for index, field_path in summary.param_field_deletes
            if field_path
        } | {
            (index, field_path[0])
            for index, field_path, _ in summary.param_field_index_deletes
            if field_path
        } | {
            (index, container_path[0])
            for index, container_path, _, _ in summary.param_field_index_field_deletes
            if container_path
        }
        deleted_param_index_write_slots = {
            (index, index_value)
            for index, index_value in summary.param_index_deletes
        } | {
            (index, index_value)
            for index, index_value, _ in summary.param_index_field_deletes
        }
        for (index, field_name), value in summary.param_field_writes.items():
            if index >= len(args):
                continue
            if (index, field_name) in deleted_param_field_write_slots:
                continue
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            current = current.with_value_field(args[index], field_name, materialized)
        for (index, field_name), value in summary.maybe_param_field_writes.items():
            if index >= len(args):
                continue
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            current = current.with_maybe_value_field(args[index], field_name, materialized)
        deleted_param_field_index_write_slots = {
            (index, field_path, index_value)
            for index, field_path, index_value in summary.param_field_index_deletes
        }
        for (index, field_path, index_value), value in summary.param_field_index_writes.items():
            if index >= len(args) or not field_path:
                continue
            if (index, field_path[0]) in deleted_param_field_write_slots:
                continue
            if (index, field_path, index_value) in deleted_param_field_index_write_slots:
                continue
            receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            container = self._lookup_value_field_path(receiver, field_path, delete_lookup_env)
            if container is None:
                continue
            container_expr = self._field_path_expr(receiver_expr, field_path)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_static_facts(container_expr, container, materialized, current)
                continue
            current = self._update_static_index_fact(
                container_expr,
                container,
                index_fact,
                materialized,
                current,
            )
        for (index, field_path, index_value), value in summary.maybe_param_field_index_writes.items():
            if index >= len(args) or not field_path:
                continue
            receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            container = self._lookup_value_field_path(receiver, field_path, delete_lookup_env)
            if container is None:
                continue
            container_expr = self._field_path_expr(receiver_expr, field_path)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_static_facts(container_expr, container, materialized, current)
                continue
            existing = self._existing_static_index_fact(container, index_fact)
            if existing is None:
                continue
            current = self._update_static_index_fact(
                container_expr,
                container,
                index_fact,
                existing.join(materialized, max_members=self.max_variant_members),
                current,
            )
        for (index, index_value, field_path), value in summary.param_index_field_writes.items():
            if index >= len(args) or not field_path:
                continue
            if (index, index_value) in deleted_param_index_write_slots:
                continue
            receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            current = self._restore_static_container_fact(receiver_expr, receiver, current)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_field_static_facts(
                    receiver,
                    field_path,
                    materialized,
                    current,
                    lookup_env=delete_lookup_env,
                )
                continue
            owner = self._existing_static_index_fact(receiver, index_fact)
            if owner is None:
                continue
            current = self._assign_value_field_path(owner, field_path, materialized, current)
        for (index, index_value, field_path), value in summary.maybe_param_index_field_writes.items():
            if index >= len(args) or not field_path:
                continue
            receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            current = self._restore_static_container_fact(receiver_expr, receiver, current)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_field_static_facts(
                    receiver,
                    field_path,
                    materialized,
                    current,
                    lookup_env=delete_lookup_env,
                )
                continue
            owner = self._existing_static_index_fact(receiver, index_fact)
            if owner is None:
                continue
            existing = self._lookup_value_field_path(owner, field_path, delete_lookup_env)
            if existing is None:
                continue
            current = self._assign_value_field_path(
                owner,
                field_path,
                existing.join(materialized, max_members=self.max_variant_members),
                current,
            )
        for (index, container_path, index_value, field_path), value in summary.param_field_index_field_writes.items():
            if index >= len(args) or not container_path or not field_path:
                continue
            if (index, container_path[0]) in deleted_param_field_write_slots:
                continue
            if (index, container_path, index_value) in deleted_param_field_index_write_slots:
                continue
            receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            container = self._lookup_value_field_path(receiver, container_path, delete_lookup_env)
            if container is None:
                continue
            container_expr = self._field_path_expr(receiver_expr, container_path)
            current = self._restore_static_container_fact(container_expr, container, current)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_field_static_facts(
                    container,
                    field_path,
                    materialized,
                    current,
                    lookup_env=delete_lookup_env,
                )
                continue
            owner = self._existing_static_index_fact(container, index_fact)
            if owner is None:
                continue
            current = self._assign_value_field_path(owner, field_path, materialized, current)
        for (index, container_path, index_value, field_path), value in summary.maybe_param_field_index_field_writes.items():
            if index >= len(args) or not container_path or not field_path:
                continue
            receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            container = self._lookup_value_field_path(receiver, container_path, delete_lookup_env)
            if container is None:
                continue
            container_expr = self._field_path_expr(receiver_expr, container_path)
            current = self._restore_static_container_fact(container_expr, container, current)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_field_static_facts(
                    container,
                    field_path,
                    materialized,
                    current,
                    lookup_env=delete_lookup_env,
                )
                continue
            owner = self._existing_static_index_fact(container, index_fact)
            if owner is None:
                continue
            existing = self._lookup_value_field_path(owner, field_path, delete_lookup_env)
            if existing is None:
                continue
            current = self._assign_value_field_path(
                owner,
                field_path,
                existing.join(materialized, max_members=self.max_variant_members),
                current,
            )
        for (index, index_value), value in summary.param_index_writes.items():
            if index >= len(args):
                continue
            if (index, index_value) in deleted_param_index_write_slots:
                continue
            receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_static_facts(receiver_expr, receiver, materialized, current)
                continue
            current = self._update_static_index_fact(
                receiver_expr,
                receiver,
                index_fact,
                materialized,
                current,
            )
        for (index, index_value), value in summary.maybe_param_index_writes.items():
            if index >= len(args):
                continue
            receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_static_facts(receiver_expr, receiver, materialized, current)
                continue
            existing = self._existing_static_index_fact(receiver, index_fact)
            if existing is None:
                continue
            current = self._update_static_index_fact(
                receiver_expr,
                receiver,
                index_fact,
                existing.join(materialized, max_members=self.max_variant_members),
                current,
            )
        for (index, field_name), value in summary.param_contained_field_writes.items():
            if index >= len(args):
                continue
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            contained = replace(
                AbstractValue.bottom(),
                object_ids=args[index].contained_object_ids,
            )
            current = current.with_value_field(contained, field_name, materialized)
        for (index, field_name), value in summary.maybe_param_contained_field_writes.items():
            if index >= len(args):
                continue
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            contained = replace(
                AbstractValue.bottom(),
                object_ids=args[index].contained_object_ids,
            )
            current = current.with_maybe_value_field(contained, field_name, materialized)
        for (object_id, field_name), value in summary.return_field_writes.items():
            materialized_object = self._materialize_summary_return(
                replace(AbstractValue.bottom(), object_ids=frozenset({object_id})),
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            materialized_value = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            current = current.with_value_field(materialized_object, field_name, materialized_value)
        for (object_id, field_name), value in summary.maybe_return_field_writes.items():
            materialized_object = self._materialize_summary_return(
                replace(AbstractValue.bottom(), object_ids=frozenset({object_id})),
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            materialized_value = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            current = current.with_maybe_value_field(materialized_object, field_name, materialized_value)
        for index in sorted(summary.param_deletes):
            if index >= len(args):
                continue
            current = self._mark_region_deleted(args[index], current)
        for index in sorted(summary.maybe_param_deletes):
            if index >= len(args):
                continue
            current = current.mark_object_ids_maybe_deleted(args[index].object_ids)
        return current

    def _apply_effect_set(
        self,
        effects: EffectSet,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        current = env
        for index in sorted(effects.mutates_params):
            if index >= len(args):
                continue
            root_name = self._lvalue_expr_root_name(arg_exprs[index])
            if root_name is not None:
                self._record_param_mutation(root_name)
            current = self._apply_ref_argument_mutation(args[index], current)
            current = self._invalidate_mutated_argument_value(arg_exprs[index], args[index], current)
        for index in sorted(effects.consumes_params):
            if index >= len(args):
                continue
            if isinstance(arg_exprs[index], Name):
                self._record_param_consume(arg_exprs[index].name)
                current = self._consume_argument(arg_exprs[index].name, current)
        for index in sorted(effects.deletes_params):
            if index >= len(args):
                continue
            current = self._mark_param_child_delete_fact(arg_exprs[index], current)
            current = self._mark_region_deleted(args[index], current)
        for index in sorted(effects.escapes_params):
            if index >= len(args):
                continue
            if isinstance(arg_exprs[index], Name):
                self._record_param_escape(arg_exprs[index].name)
                current = current.mark_value_escaped(arg_exprs[index].name)
            else:
                root_name = self._lvalue_expr_root_name(arg_exprs[index])
                if root_name is not None:
                    self._record_param_escape(root_name)
            current = self._escape_value(args[index], current)
            self._record_effect_escape_site(arg_exprs[index], args[index], current)
        return current

    def _record_effect_escape_site(self, arg_expr: Expr, value: AbstractValue, env: TypeEnv) -> None:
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

    def _effect_escape_subject(self, arg_expr: Expr) -> str:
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

    def _invalidate_mutated_argument_value(self, arg_expr: Expr, arg: AbstractValue, env: TypeEnv) -> TypeEnv:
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

    def _apply_ref_argument_mutation(self, arg: AbstractValue, env: TypeEnv) -> TypeEnv:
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
                storage_type=existing.storage_type if existing else value.type_set.to_storage_type(),
                initialized=True,
            )
        for target in sorted(arg.lvalue_targets, key=repr):
            current = self._assign_ref_lvalue_target(target, value, current, preserve_existing_possible=True)
        return current

    def _consume_argument(self, name: str, env: TypeEnv) -> TypeEnv:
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
            raise TypeFlowError(f"cannot consume binding '{name}' while borrowed by {', '.join(sorted(borrowers))}")
        callable_borrowers = self._live_callable_capture_borrowers_for(name, env)
        if callable_borrowers:
            raise TypeFlowError(f"cannot consume binding '{name}' while captured by {', '.join(sorted(callable_borrowers))}")
        unique_ids = env.unique_owned_object_ids(name)
        if binding.value.object_ids - unique_ids:
            raise TypeFlowError(f"cannot consume non-unique or escaped binding '{name}'")
        return env.mark_moved(name)

    def _live_callable_capture_borrowers_for(self, name: str, env: TypeEnv) -> frozenset[str]:
        source = env.lookup(name)
        if source is None or not source.initialized or source.deleted or source.moved:
            return frozenset()
        source_object_ids = source.value.object_ids
        borrowers: set[str] = set()
        for borrower, binding in env.bindings.items():
            if borrower == name or not binding.initialized or binding.deleted or binding.moved:
                continue
            for callable_id in binding.value.callable_ids:
                if self._callable_captures_binding(callable_id, name, source_object_ids, visited=frozenset()):
                    borrowers.add(borrower)
                    break
        return frozenset(borrowers)

    def _callable_captures_binding(
        self,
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
                if self._callable_captures_binding(nested_callable_id, name, source_object_ids, visited=next_visited):
                    return True
        return False

    def _infer_user_call(
        self,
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
            for narrowed_args in self._function_call_narrowed_candidates(function, ordered, None, None):
                candidates.append((function, narrowed_args))
        if not candidates:
            arg_types = ", ".join(arg.type_set.to_storage_type() for arg in args)
            arities = sorted({len(function.params) for function in self.functions[name]})
            raise TypeFlowError(
                f"no overload of function '{name}' accepts argument type(s): {arg_types}; arity candidates: {arities}"
            )
        result = AbstractValue.bottom()
        for function, narrowed_args in candidates:
            result = result.join(
                self._infer_function_candidate(function, narrowed_args, env=env, materialization_site=call_site),
                max_members=self.max_variant_members,
            )
        return result

    def _infer_user_call_named(
        self,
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
            for narrowed_args in self._function_call_narrowed_candidates(function, ordered, ordered_exprs, env):
                candidates.append((function, narrowed_args))
        if not candidates:
            arg_types = ", ".join(
                [arg.type_set.to_storage_type() for arg in args]
                + [f"{name}={arg.type_set.to_storage_type()}" for name, arg in kwargs]
            )
            arities = sorted({len(function.params) for function in self.functions[name]})
            raise TypeFlowError(
                f"no overload of function '{name}' accepts argument type(s): {arg_types}; arity candidates: {arities}"
            )
        result = AbstractValue.bottom()
        for function, narrowed_args in candidates:
            result = result.join(
                self._infer_function_candidate(function, narrowed_args, env=env, materialization_site=call_site),
                max_members=self.max_variant_members,
            )
        return result

    def _function_call_narrowed_candidates(
        self,
        function: FunctionDef,
        ordered: list[AbstractValue],
        ordered_exprs: tuple[Expr | None, ...] | None,
        env: TypeEnv | None,
    ) -> tuple[list[AbstractValue], ...]:
        branch_arg_lists = self._generic_invariant_variant_branch_args(function, ordered)
        if branch_arg_lists:
            narrowed: list[list[AbstractValue]] = []
            for branch_args in branch_arg_lists:
                branch_narrowed = self._narrow_or_bind_args_for_params(function, branch_args, ordered_exprs, env)
                if branch_narrowed is not None:
                    narrowed.append(branch_narrowed)
            return tuple(narrowed)
        narrowed = self._narrow_or_bind_args_for_params(function, ordered, ordered_exprs, env)
        return (narrowed,) if narrowed is not None else ()

    def _generic_invariant_variant_branch_args(
        self,
        function: FunctionDef,
        ordered: list[AbstractValue],
    ) -> tuple[list[AbstractValue], ...]:
        if not function.type_params or len(function.params) != len(ordered):
            return ()
        type_params = set(function.type_params)
        previous_module = self.current_module
        if function.module is not None:
            self.current_module = function.module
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
                branches = [(*prefix, candidate) for prefix in branches for candidate in candidates]
            return tuple([*branch] for branch in branches)
        except (TypeFlowError, ValueError):
            return ()
        finally:
            self.current_module = previous_module

    def _generic_invariant_variant_arg_candidates(
        self,
        param_annotation: str | None,
        arg: AbstractValue,
        type_params: set[str],
    ) -> tuple[AbstractValue, ...] | None:
        if param_annotation is None or arg.type_set.is_top or arg.type_set.is_bottom:
            return None
        if not self._annotation_contains_generic(param_annotation, type_params):
            return None
        pattern = self._resolve_import_alias_type(self.type_resolver.resolve(param_annotation, module=self.current_module))
        if not self._type_contains_generic_in_invariant_position(pattern, type_params):
            return None
        actual_members = self._generic_actual_members(arg.type_set)
        if len(actual_members) <= 1:
            return None
        candidates: list[AbstractValue] = []
        for member in actual_members:
            if not self._bind_generic_member(pattern, member, type_params, {}, invariant_context=False):
                return None
            candidates.append(
                replace(
                    arg.with_type_set(TypeSet.of(member), origin="generic variant branch"),
                    storage_type=str(member),
                )
            )
        return tuple(candidates)

    def _type_contains_generic_in_invariant_position(
        self,
        typ: TypeKey,
        type_params: set[str],
        *,
        invariant_context: bool = False,
    ) -> bool:
        if self._generic_name_for_type(typ, type_params) is not None:
            return invariant_context
        nested_invariant = invariant_context or typ.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.DICT,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.REF,
            TypeKind.UREF,
        }
        return any(
            self._type_contains_generic_in_invariant_position(arg, type_params, invariant_context=nested_invariant)
            for arg in typ.args
        )

    def _complete_call_args(
        self,
        params: tuple[FunctionParam, ...],
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> list[AbstractValue] | None:
        if any(param.is_args or param.is_kwargs for param in params):
            return self._complete_variadic_call_args(params, positional, kwargs, env)
        if len(positional) > len(params):
            return None
        dynamic_kwargs = tuple(arg for name, arg in kwargs if name == _DYNAMIC_KWARGS_NAME)
        named_kwargs = tuple((name, arg) for name, arg in kwargs if name != _DYNAMIC_KWARGS_NAME)
        if dynamic_kwargs and not params:
            return None
        if dynamic_kwargs:
            explicit_names = [params[index].name for index in range(len(positional))]
            explicit_names.extend(name for name, _ in named_kwargs)
            self._record_dynamic_kwargs_overlap(explicit_names)
            self._record_multiple_dynamic_kwargs(len(dynamic_kwargs))
        ordered: list[AbstractValue | None] = [None] * len(params)
        for index, arg in enumerate(positional):
            ordered[index] = arg
        name_to_index = {param.name: index for index, param in enumerate(params)}
        for name, arg in named_kwargs:
            index = name_to_index.get(name)
            if index is None or ordered[index] is not None:
                return None
            ordered[index] = arg
        if dynamic_kwargs:
            dynamic_value = self._join_dynamic_kwargs(dynamic_kwargs)
            for index, param in enumerate(params):
                if ordered[index] is not None:
                    continue
                if param.default is None:
                    ordered[index] = dynamic_value
                    continue
                default_value = self._default_param_value(param, env)
                ordered[index] = default_value.join(dynamic_value, max_members=self.max_variant_members)
            return [arg for arg in ordered if arg is not None]
        for index, param in enumerate(params):
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = self._default_param_value(param, env)
        return [arg for arg in ordered if arg is not None]

    def _complete_variadic_call_args(
        self,
        params: tuple[FunctionParam, ...],
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> list[AbstractValue] | None:
        args_index = next((index for index, param in enumerate(params) if param.is_args), None)
        kwargs_index = next((index for index, param in enumerate(params) if param.is_kwargs), None)
        if any(param.is_args for param in params[(args_index or 0) + 1 :]) or any(
            param.is_kwargs for param in params[(kwargs_index or 0) + 1 :]
        ):
            return None
        if args_index is not None and kwargs_index is not None and args_index > kwargs_index:
            return None

        dynamic_kwargs = tuple(arg for name, arg in kwargs if name == _DYNAMIC_KWARGS_NAME)
        named_kwargs = tuple((name, arg) for name, arg in kwargs if name != _DYNAMIC_KWARGS_NAME)
        fixed_params = tuple(param for param in params if not param.is_args and not param.is_kwargs)
        ordered: list[AbstractValue | None] = [None] * len(params)

        positional_limit = args_index if args_index is not None else len(fixed_params)
        if args_index is None and len(positional) > positional_limit:
            return None
        for index, arg in enumerate(positional[:positional_limit]):
            if index >= len(params) or params[index].is_kwargs:
                return None
            ordered[index] = arg

        if args_index is not None:
            rest = tuple(positional[positional_limit:])
            vararg_param = params[args_index]
            ordered[args_index] = self._variadic_args_value(vararg_param, rest)

        name_to_index = {param.name: index for index, param in enumerate(params) if not param.is_args and not param.is_kwargs}
        kwarg_entries: list[tuple[str, AbstractValue]] = []
        for name, arg in named_kwargs:
            index = name_to_index.get(name)
            if index is None:
                if kwargs_index is None:
                    return None
                kwarg_entries.append((name, arg))
                continue
            if ordered[index] is not None:
                return None
            ordered[index] = arg

        if dynamic_kwargs:
            if kwargs_index is None:
                explicit_names = [params[index].name for index, value in enumerate(ordered) if value is not None and not params[index].is_args]
                explicit_names.extend(name for name, _ in named_kwargs)
                self._record_dynamic_kwargs_overlap(explicit_names)
                self._record_multiple_dynamic_kwargs(len(dynamic_kwargs))
                dynamic_value = self._join_dynamic_kwargs(dynamic_kwargs)
                for index, param in enumerate(params):
                    if param.is_args or param.is_kwargs or ordered[index] is not None:
                        continue
                    if param.default is None:
                        ordered[index] = dynamic_value
                        continue
                    default_value = self._default_param_value(param, env)
                    ordered[index] = default_value.join(dynamic_value, max_members=self.max_variant_members)
            else:
                kwarg_entries.append((_DYNAMIC_KWARGS_NAME, self._join_dynamic_kwargs(dynamic_kwargs)))
                self._record_multiple_dynamic_kwargs(len(dynamic_kwargs))

        if kwargs_index is not None:
            ordered[kwargs_index] = self._variadic_kwargs_value(params[kwargs_index], tuple(kwarg_entries))
        elif kwarg_entries:
            return None

        for index, param in enumerate(params):
            if param.is_args or param.is_kwargs:
                continue
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = self._default_param_value(param, env)
        return [arg for arg in ordered if arg is not None]

    def _variadic_args_value(self, param: FunctionParam, values: tuple[AbstractValue, ...]) -> AbstractValue:
        annotation = param.annotation or self._variadic_args_annotation(values)
        if not annotation.startswith("tuple["):
            annotation = self._variadic_args_annotation(values)
        if not values:
            return AbstractValue.of_type(annotation, const_value=(), origin=f"*{param.name}")
        return AbstractValue.of_type(
            annotation,
            const_value=self._tuple_const_from_values(values),
            local_ref_targets=self._values_local_ref_targets(values),
            contained_object_ids=self._values_contained_object_ids(values),
            origin=f"*{param.name}",
        )

    def _variadic_args_annotation(self, values: tuple[AbstractValue, ...]) -> str:
        if not values:
            return "tuple[]"
        return "tuple[" + ", ".join(value.type_set.to_storage_type() for value in values) + "]"

    def _variadic_kwargs_value(self, param: FunctionParam, entries: tuple[tuple[str, AbstractValue], ...]) -> AbstractValue:
        if not entries and param.annotation is not None:
            annotation = param.annotation if param.annotation.startswith("dict[") else f"dict[str, {param.annotation}]"
        else:
            annotation = param.annotation if param.annotation is not None and param.annotation.startswith("dict[") else self._variadic_kwargs_annotation(entries)
        static_entries = tuple((name, value) for name, value in entries if name != _DYNAMIC_KWARGS_NAME)
        dynamic_entries = tuple(value for name, value in entries if name == _DYNAMIC_KWARGS_NAME)
        if dynamic_entries:
            value = AbstractValue.of_type(annotation, origin=f"**{param.name}")
            return replace(
                value,
                local_ref_targets=self._values_local_ref_targets(tuple(value for _, value in static_entries))
                | self._values_local_ref_targets(dynamic_entries),
                contained_object_ids=self._values_contained_object_ids(tuple(value for _, value in static_entries))
                | self._values_contained_object_ids(dynamic_entries),
            )
        return AbstractValue.of_type(
            annotation,
            const_value=static_entries,
            local_ref_targets=self._values_local_ref_targets(tuple(value for _, value in static_entries)),
            contained_object_ids=self._values_contained_object_ids(tuple(value for _, value in static_entries)),
            origin=f"**{param.name}",
        )

    def _variadic_kwargs_annotation(self, entries: tuple[tuple[str, AbstractValue], ...]) -> str:
        values = tuple(value for _, value in entries)
        if not values:
            return "dict[str, NoneType]"
        value_set = TypeSet.bottom()
        for value in values:
            value_set = value_set.join(value.type_set, max_members=self.max_variant_members)
        return f"dict[str, {value_set.to_storage_type()}]"

    def _join_dynamic_kwargs(self, dynamic_kwargs: tuple[AbstractValue, ...]) -> AbstractValue:
        result = AbstractValue.bottom()
        for value in dynamic_kwargs:
            result = result.join(value, max_members=self.max_variant_members)
        return result

    def _record_dynamic_kwargs_overlap(self, explicit_names: list[str]) -> None:
        if not explicit_names:
            return
        names = ", ".join(sorted(set(explicit_names)))
        message = f"dynamic **kwargs may overlap explicit argument(s): {names}"
        if message not in self.diagnostics:
            self.diagnostics.append(message)

    def _record_multiple_dynamic_kwargs(self, count: int) -> None:
        if count <= 1:
            return
        message = "multiple dynamic **kwargs may overlap; value types were joined conservatively"
        if message not in self.diagnostics:
            self.diagnostics.append(message)

    def _default_param_value(self, param: FunctionParam, env: TypeEnv) -> AbstractValue:
        if param.default is None:
            raise TypeFlowError(f"parameter '{param.name}' has no default value")
        default_value = self.infer_expr(param.default, env)
        if param.annotation is not None:
            narrowed = self._narrow_type_set_to_annotation(default_value.type_set, param.annotation)
            if narrowed.is_bottom:
                raise TypeFlowError(
                    f"default argument for parameter '{param.name}' cannot assign {default_value.type_set.to_storage_type()} to {param.annotation}"
                )
            default_value = default_value.with_type_set(narrowed, origin=f"default {param.name}")
        return default_value

    def _complete_call_exprs(
        self,
        params: tuple[FunctionParam, ...],
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> tuple[Expr, ...] | None:
        if any(param.is_args or param.is_kwargs for param in params):
            return self._complete_variadic_call_exprs(params, positional, kwargs)
        if len(positional) > len(params):
            return None
        dynamic_kwargs = tuple(expr for name, expr in kwargs if name == _DYNAMIC_KWARGS_NAME)
        named_kwargs = tuple((name, expr) for name, expr in kwargs if name != _DYNAMIC_KWARGS_NAME)
        if dynamic_kwargs and not params:
            return None
        ordered: list[Expr | None] = [None] * len(params)
        for index, expr in enumerate(positional):
            ordered[index] = expr
        name_to_index = {param.name: index for index, param in enumerate(params)}
        for name, expr in named_kwargs:
            index = name_to_index.get(name)
            if index is None or ordered[index] is not None:
                return None
            ordered[index] = expr
        if dynamic_kwargs:
            dynamic_expr = dynamic_kwargs[0]
            for index, expr in enumerate(ordered):
                if expr is None:
                    ordered[index] = dynamic_expr
            return tuple(expr for expr in ordered if expr is not None)
        for index, param in enumerate(params):
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = param.default
        return tuple(expr for expr in ordered if expr is not None)

    def _complete_variadic_call_exprs(
        self,
        params: tuple[FunctionParam, ...],
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> tuple[Expr, ...] | None:
        args_index = next((index for index, param in enumerate(params) if param.is_args), None)
        kwargs_index = next((index for index, param in enumerate(params) if param.is_kwargs), None)
        fixed_params = tuple(param for param in params if not param.is_args and not param.is_kwargs)
        positional_limit = args_index if args_index is not None else len(fixed_params)
        if args_index is None and len(positional) > positional_limit:
            return None
        ordered: list[Expr | None] = [None] * len(params)
        for index, expr in enumerate(positional[:positional_limit]):
            if index >= len(params) or params[index].is_kwargs:
                return None
            ordered[index] = expr
        if args_index is not None:
            ordered[args_index] = TupleLiteral(tuple(positional[positional_limit:]))
        dynamic_kwargs = tuple(expr for name, expr in kwargs if name == _DYNAMIC_KWARGS_NAME)
        named_kwargs = tuple((name, expr) for name, expr in kwargs if name != _DYNAMIC_KWARGS_NAME)
        name_to_index = {param.name: index for index, param in enumerate(params) if not param.is_args and not param.is_kwargs}
        kwarg_entries: list[tuple[Expr, Expr]] = []
        for name, expr in named_kwargs:
            index = name_to_index.get(name)
            if index is None:
                if kwargs_index is None:
                    return None
                kwarg_entries.append((Literal(name), expr))
                continue
            if ordered[index] is not None:
                return None
            ordered[index] = expr
        if dynamic_kwargs and kwargs_index is None:
            dynamic_expr = dynamic_kwargs[0]
            for index, expr in enumerate(ordered):
                if expr is None and not params[index].is_args and not params[index].is_kwargs:
                    ordered[index] = dynamic_expr
        elif dynamic_kwargs:
            kwarg_entries.extend((Literal(_DYNAMIC_KWARGS_NAME), expr) for expr in dynamic_kwargs)
        if kwargs_index is not None:
            ordered[kwargs_index] = DictLiteral(tuple(kwarg_entries))
        elif kwarg_entries:
            return None
        for index, param in enumerate(params):
            if param.is_args or param.is_kwargs:
                continue
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = param.default
        return tuple(expr for expr in ordered if expr is not None)

    def _infer_function_candidate(
        self,
        function: FunctionDef,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        original = function
        function = self._specialize_function(function, args)
        self._record_generic_specialization(original, function, args)
        key = self._function_key(function, args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        value = self._solve_function_summary(function, key, args)
        return self._materialize_summary_return_for_call(
            summary,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
            fallback_value=value,
        )

    def _solve_function_summary(
        self,
        function: FunctionDef,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        base_env: TypeEnv | None = None,
    ) -> AbstractValue:
        summary = self._summaries[key]
        previous_module = self.current_module
        try:
            if function.module is not None:
                self.current_module = function.module
            if function.external:
                return_value = self._external_function_return(function)
                summary.return_value = return_value
                summary.return_param = function.declared_return_param
                summary.return_param_contained = function.declared_return_param_contained
                summary.return_param_field = function.declared_return_param_field
                summary.return_param_field_path = function.declared_return_param_field_path
                summary.return_param_field_index = function.declared_return_param_field_index
                summary.return_param_field_index_param = function.declared_return_param_field_index_param
                summary.return_param_field_index_param_field = function.declared_return_param_field_index_param_field
                summary.return_param_field_index_field = function.declared_return_param_field_index_field
                summary.return_param_contained_field = function.declared_return_param_contained_field
                summary.return_param_index = function.declared_return_param_index
                summary.return_param_index_param = function.declared_return_param_index_param
                summary.return_param_index_param_field = function.declared_return_param_index_param_field
                summary.return_param_index_field = function.declared_return_param_index_field
                summary.return_deref_param = function.declared_return_deref_param
                summary.param_names = tuple(param.name for param in function.params)
                summary.effects = function.declared_effects or EffectSet.empty()
                summary.param_field_writes = self._declared_param_field_writes(function.declared_param_field_writes)
                summary.maybe_param_field_writes = self._declared_param_field_writes(
                    function.declared_maybe_param_field_writes
                )
                summary.param_index_writes = self._declared_param_index_writes(function.declared_param_index_writes)
                summary.maybe_param_index_writes = self._declared_param_index_writes(
                    function.declared_maybe_param_index_writes
                )
                summary.param_field_index_writes = self._declared_param_field_index_writes(
                    function.declared_param_field_index_writes
                )
                summary.maybe_param_field_index_writes = self._declared_param_field_index_writes(
                    function.declared_maybe_param_field_index_writes
                )
                summary.param_index_field_writes = self._declared_param_index_field_writes(
                    function.declared_param_index_field_writes
                )
                summary.maybe_param_index_field_writes = self._declared_param_index_field_writes(
                    function.declared_maybe_param_index_field_writes
                )
                summary.param_field_index_field_writes = self._declared_param_field_index_field_writes(
                    function.declared_param_field_index_field_writes
                )
                summary.maybe_param_field_index_field_writes = self._declared_param_field_index_field_writes(
                    function.declared_maybe_param_field_index_field_writes
                )
                summary.param_contained_field_writes = self._declared_param_field_writes(
                    function.declared_param_contained_field_writes
                )
                summary.maybe_param_contained_field_writes = self._declared_param_field_writes(
                    function.declared_maybe_param_contained_field_writes
                )
                summary.param_field_deletes = function.declared_param_field_deletes
                summary.param_index_deletes = function.declared_param_index_deletes
                summary.param_field_index_deletes = function.declared_param_field_index_deletes
                summary.param_index_field_deletes = function.declared_param_index_field_deletes
                summary.param_field_index_field_deletes = function.declared_param_field_index_field_deletes
                summary.maybe_param_deletes = function.declared_maybe_param_deletes
                summary.maybe_param_field_deletes = function.declared_maybe_param_field_deletes
                summary.maybe_param_index_deletes = function.declared_maybe_param_index_deletes
                summary.maybe_param_field_index_deletes = function.declared_maybe_param_field_index_deletes
                summary.maybe_param_index_field_deletes = function.declared_maybe_param_index_field_deletes
                summary.maybe_param_field_index_field_deletes = (
                    function.declared_maybe_param_field_index_field_deletes
                )
                summary.return_field_writes = self._declared_return_field_writes(
                    function.declared_return_field_writes,
                    root_annotation=function.return_annotation,
                )
                summary.maybe_return_field_writes = self._declared_return_field_writes(
                    function.declared_maybe_return_field_writes,
                    root_annotation=function.return_annotation,
                )
                summary.global_writes = self._declared_global_writes(function.declared_global_writes)
                summary.maybe_global_writes = self._declared_global_writes(function.declared_maybe_global_writes)
                summary.status = SummaryStatus.SOLVED
                summary.iterations = 1
                return summary.return_value
            previous = summary.return_value
            summary.return_param = function.declared_return_param
            summary.return_param_contained = function.declared_return_param_contained
            summary.return_param_field = function.declared_return_param_field or self._direct_return_param_field(function)
            summary.return_param_field_path = (
                function.declared_return_param_field_path
                or self._direct_return_param_field_path(function)
            )
            summary.return_param_field_index = self._direct_return_param_field_index(function)
            if function.declared_return_param_field_index is not None:
                summary.return_param_field_index = function.declared_return_param_field_index
            summary.return_param_field_index_param = (
                function.declared_return_param_field_index_param
                or self._direct_return_param_field_index_param(function)
            )
            summary.return_param_field_index_param_field = (
                function.declared_return_param_field_index_param_field
                or self._direct_return_param_field_index_param_field(function)
            )
            summary.return_param_field_index_field = (
                function.declared_return_param_field_index_field
                or self._direct_return_param_field_index_field(function)
            )
            summary.return_param_contained_field = function.declared_return_param_contained_field
            summary.return_param_index = (
                function.declared_return_param_index
                or self._direct_return_param_index(function)
            )
            summary.return_param_index_param = (
                function.declared_return_param_index_param
                or self._direct_return_param_index_param(function)
            )
            summary.return_param_index_param_field = (
                function.declared_return_param_index_param_field
                or self._direct_return_param_index_param_field(function)
            )
            summary.return_param_index_field = (
                function.declared_return_param_index_field
                or self._direct_return_param_index_field(function)
            )
            summary.return_deref_param = function.declared_return_deref_param
            if summary.return_deref_param is None:
                summary.return_deref_param = self._direct_return_deref_param(function)
            summary.param_names = tuple(param.name for param in function.params)
            previous_effects = summary.effects
            previous_global_writes = dict(summary.global_writes)
            previous_captured_writes = dict(summary.captured_writes)
            previous_param_field_writes = dict(summary.param_field_writes)
            previous_maybe_param_field_writes = dict(summary.maybe_param_field_writes)
            previous_param_index_writes = dict(summary.param_index_writes)
            previous_maybe_param_index_writes = dict(summary.maybe_param_index_writes)
            previous_param_field_index_writes = dict(summary.param_field_index_writes)
            previous_maybe_param_field_index_writes = dict(summary.maybe_param_field_index_writes)
            previous_param_index_field_writes = dict(summary.param_index_field_writes)
            previous_maybe_param_index_field_writes = dict(summary.maybe_param_index_field_writes)
            previous_param_field_index_field_writes = dict(summary.param_field_index_field_writes)
            previous_maybe_param_field_index_field_writes = dict(summary.maybe_param_field_index_field_writes)
            previous_maybe_param_contained_field_writes = dict(summary.maybe_param_contained_field_writes)
            previous_return_field_writes = dict(summary.return_field_writes)
            previous_maybe_return_field_writes = dict(summary.maybe_return_field_writes)
            previous_param_deletes = summary.param_deletes
            previous_maybe_param_deletes = summary.maybe_param_deletes
            previous_param_field_deletes = summary.param_field_deletes
            previous_param_index_deletes = summary.param_index_deletes
            previous_param_field_index_deletes = summary.param_field_index_deletes
            previous_param_index_field_deletes = summary.param_index_field_deletes
            previous_param_field_index_field_deletes = summary.param_field_index_field_deletes
            previous_maybe_param_field_deletes = summary.maybe_param_field_deletes
            previous_maybe_param_index_deletes = summary.maybe_param_index_deletes
            previous_maybe_param_field_index_deletes = summary.maybe_param_field_index_deletes
            previous_maybe_param_index_field_deletes = summary.maybe_param_index_field_deletes
            previous_maybe_param_field_index_field_deletes = summary.maybe_param_field_index_field_deletes
            resolved_return_annotation = self._resolve_annotation(function.return_annotation)
            for iteration in range(self.max_summary_iterations):
                summary.status = SummaryStatus.IN_PROGRESS
                summary.iterations = iteration + 1
                self._active_summaries.add(key)
                effect_context = _EffectContext(
                    {param.name: index for index, param in enumerate(function.params)}
                )
                self._effect_stack.append(effect_context)
                self._return_annotation_stack.append(resolved_return_annotation)
                try:
                    function_base_env = base_env or self._function_base_env(function)
                    env = function_base_env
                    for index, (param, arg) in enumerate(zip(function.params, args, strict=True)):
                        original_arg = arg
                        param_annotation = self._resolve_annotation(self._effective_param_annotation(param, arg))
                        if param_annotation is not None:
                            self._check_assignable(param_annotation, arg)
                            arg = self._coerce_value_for_declared_storage(param_annotation, arg)
                        object_placeholder_ids = (
                            frozenset({_summary_param_object_id(key, index)}) if arg.object_ids else frozenset()
                        )
                        contained_placeholder_ids = (
                            frozenset({_summary_param_contained_object_id(key, index)})
                            if arg.contained_object_ids
                            else frozenset()
                        )
                        const_source = original_arg if param.is_args or param.is_kwargs else arg
                        const_value = self._param_const_value(param, param_annotation, const_source)
                        param_ref_targets = (
                            frozenset({param.name})
                            if self._is_param_ref_boundary(param_annotation, arg)
                            else frozenset()
                        )
                        arg = replace(
                            arg,
                            const_value=const_value,
                            object_ids=object_placeholder_ids,
                            contained_object_ids=contained_placeholder_ids,
                            ref_targets=frozenset(),
                            borrow_targets=frozenset(),
                            lvalue_targets=frozenset(),
                            local_ref_targets=frozenset({_summary_param_local_ref_id(key, index)}),
                            param_ref_targets=param_ref_targets,
                        )
                        env = env.assign(
                            param.name,
                            arg,
                            declared_type=param_annotation,
                            storage_type=param_annotation or arg.storage_type or arg.type_set.to_storage_type(),
                            scope="local",
                        )
                    result = self._analyze_cfg(self._build_cfg(list(function.body)), env)
                finally:
                    self._return_annotation_stack.pop()
                    self._effect_stack.pop()
                    self._active_summaries.remove(key)
                return_value = result.returns
                return_annotation = resolved_return_annotation
                if return_annotation is not None:
                    if return_value.type_set.is_bottom:
                        return_value = AbstractValue.from_type_set(
                            TypeSet.from_iterable(self._annotation_members(return_annotation)),
                            storage_type=return_annotation,
                            origin=f"return {function.name}",
                        )
                    self._check_assignable(return_annotation, return_value)
                    return_value = self._coerce_value_for_declared_storage(return_annotation, return_value)
                current_global_writes = self._global_writes_from_result(function_base_env, result.effect_env)
                next_global_writes = self._join_global_writes(previous_global_writes, current_global_writes)
                current_captured_writes = self._captured_writes_from_result(function_base_env, result.effect_env)
                next_captured_writes = self._join_global_writes(previous_captured_writes, current_captured_writes)
                current_param_field_writes = self._param_field_writes_from_result(key, result.effect_env)
                next_param_field_writes = self._join_field_writes(
                    previous_param_field_writes,
                    current_param_field_writes,
                )
                current_maybe_param_field_writes = self._param_field_writes_from_result(
                    key,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_field_writes = self._join_field_writes(
                    previous_maybe_param_field_writes,
                    current_maybe_param_field_writes,
                )
                current_param_index_writes = self._param_index_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                )
                next_param_index_writes = self._join_index_writes(
                    previous_param_index_writes,
                    current_param_index_writes,
                )
                current_maybe_param_index_writes = self._param_index_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_index_writes = self._join_index_writes(
                    previous_maybe_param_index_writes,
                    current_maybe_param_index_writes,
                )
                current_param_field_index_writes = self._param_field_index_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                )
                next_param_field_index_writes = self._join_field_index_writes(
                    previous_param_field_index_writes,
                    current_param_field_index_writes,
                )
                current_maybe_param_field_index_writes = self._param_field_index_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_field_index_writes = self._join_field_index_writes(
                    previous_maybe_param_field_index_writes,
                    current_maybe_param_field_index_writes,
                )
                current_param_index_field_writes = self._param_index_field_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                )
                next_param_index_field_writes = self._join_index_field_writes(
                    previous_param_index_field_writes,
                    current_param_index_field_writes,
                )
                current_maybe_param_index_field_writes = self._param_index_field_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_index_field_writes = self._join_index_field_writes(
                    previous_maybe_param_index_field_writes,
                    current_maybe_param_index_field_writes,
                )
                current_param_field_index_field_writes = self._param_field_index_field_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                )
                next_param_field_index_field_writes = self._join_field_index_field_writes(
                    previous_param_field_index_field_writes,
                    current_param_field_index_field_writes,
                )
                current_maybe_param_field_index_field_writes = self._param_field_index_field_writes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_field_index_field_writes = self._join_field_index_field_writes(
                    previous_maybe_param_field_index_field_writes,
                    current_maybe_param_field_index_field_writes,
                )
                current_maybe_param_contained_field_writes = self._param_contained_field_writes_from_result(
                    key,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_contained_field_writes = self._join_field_writes(
                    previous_maybe_param_contained_field_writes,
                    current_maybe_param_contained_field_writes,
                )
                current_param_deletes = self._param_deletes_from_result(key, result.effect_env)
                next_param_deletes = previous_param_deletes | current_param_deletes
                current_maybe_param_deletes = self._param_deletes_from_result(
                    key,
                    result.effect_env,
                    include_maybe=True,
                )
                next_maybe_param_deletes = previous_maybe_param_deletes | current_maybe_param_deletes
                (
                    current_param_field_deletes,
                    current_param_index_deletes,
                    current_param_field_index_deletes,
                    current_param_index_field_deletes,
                    current_param_field_index_field_deletes,
                ) = self._param_child_deletes_from_result(effect_context.param_indices, result.effect_env)
                (
                    current_maybe_param_field_deletes,
                    current_maybe_param_index_deletes,
                    current_maybe_param_field_index_deletes,
                    current_maybe_param_index_field_deletes,
                    current_maybe_param_field_index_field_deletes,
                ) = self._param_child_deletes_from_result(
                    effect_context.param_indices,
                    result.effect_env,
                    include_maybe=True,
                )
                next_param_field_deletes = previous_param_field_deletes | current_param_field_deletes
                next_param_index_deletes = previous_param_index_deletes | current_param_index_deletes
                next_param_field_index_deletes = previous_param_field_index_deletes | current_param_field_index_deletes
                next_param_index_field_deletes = previous_param_index_field_deletes | current_param_index_field_deletes
                next_param_field_index_field_deletes = (
                    previous_param_field_index_field_deletes | current_param_field_index_field_deletes
                )
                next_maybe_param_field_deletes = (
                    previous_maybe_param_field_deletes | current_maybe_param_field_deletes
                )
                next_maybe_param_index_deletes = (
                    previous_maybe_param_index_deletes | current_maybe_param_index_deletes
                )
                next_maybe_param_field_index_deletes = (
                    previous_maybe_param_field_index_deletes | current_maybe_param_field_index_deletes
                )
                next_maybe_param_index_field_deletes = (
                    previous_maybe_param_index_field_deletes | current_maybe_param_index_field_deletes
                )
                next_maybe_param_field_index_field_deletes = (
                    previous_maybe_param_field_index_field_deletes | current_maybe_param_field_index_field_deletes
                )
                inferred_effects = effect_context.effects.join(EffectSet(deletes_params=current_param_deletes))
                summary_effects = inferred_effects
                if function.declared_effects is not None:
                    if not self._effect_subset(inferred_effects, function.declared_effects):
                        raise TypeFlowError(f"function '{function.name}' effects exceed declared effect contract")
                    summary_effects = function.declared_effects
                next_value = previous.join(return_value, max_members=self.max_variant_members)
                next_effects = previous_effects.join(summary_effects)
                current_return_field_writes = self._return_field_writes_from_result(
                    key,
                    return_value,
                    result.effect_env,
                    extra_roots=(
                        *current_param_field_writes.values(),
                        *current_param_index_writes.values(),
                        *current_param_field_index_writes.values(),
                        *current_param_index_field_writes.values(),
                        *current_param_field_index_field_writes.values(),
                        *(binding.value for binding in current_global_writes.values()),
                        *(binding.value for binding in current_captured_writes.values()),
                    ),
                )
                next_return_field_writes = self._join_return_field_writes(
                    previous_return_field_writes,
                    current_return_field_writes,
                )
                current_maybe_return_field_writes = self._return_field_writes_from_result(
                    key,
                    return_value,
                    result.effect_env,
                    extra_roots=(
                        *current_maybe_param_field_writes.values(),
                        *current_maybe_param_index_writes.values(),
                        *current_maybe_param_field_index_writes.values(),
                        *current_maybe_param_index_field_writes.values(),
                        *current_maybe_param_field_index_field_writes.values(),
                        *current_maybe_param_contained_field_writes.values(),
                        *(binding.value for binding in current_global_writes.values()),
                        *(binding.value for binding in current_captured_writes.values()),
                    ),
                    include_maybe=True,
                )
                next_maybe_return_field_writes = self._join_return_field_writes(
                    previous_maybe_return_field_writes,
                    current_maybe_return_field_writes,
                )
                if (
                    next_value == previous
                    and next_effects == previous_effects
                    and next_global_writes == previous_global_writes
                    and next_captured_writes == previous_captured_writes
                    and next_param_field_writes == previous_param_field_writes
                    and next_maybe_param_field_writes == previous_maybe_param_field_writes
                    and next_param_index_writes == previous_param_index_writes
                    and next_maybe_param_index_writes == previous_maybe_param_index_writes
                    and next_param_field_index_writes == previous_param_field_index_writes
                    and next_maybe_param_field_index_writes == previous_maybe_param_field_index_writes
                    and next_param_index_field_writes == previous_param_index_field_writes
                    and next_maybe_param_index_field_writes == previous_maybe_param_index_field_writes
                    and next_param_field_index_field_writes == previous_param_field_index_field_writes
                    and next_maybe_param_field_index_field_writes == previous_maybe_param_field_index_field_writes
                    and next_maybe_param_contained_field_writes == previous_maybe_param_contained_field_writes
                    and next_return_field_writes == previous_return_field_writes
                    and next_maybe_return_field_writes == previous_maybe_return_field_writes
                    and next_param_deletes == previous_param_deletes
                    and next_maybe_param_deletes == previous_maybe_param_deletes
                    and next_param_field_deletes == previous_param_field_deletes
                    and next_param_index_deletes == previous_param_index_deletes
                    and next_param_field_index_deletes == previous_param_field_index_deletes
                    and next_param_index_field_deletes == previous_param_index_field_deletes
                    and next_param_field_index_field_deletes == previous_param_field_index_field_deletes
                    and next_maybe_param_field_deletes == previous_maybe_param_field_deletes
                    and next_maybe_param_index_deletes == previous_maybe_param_index_deletes
                    and next_maybe_param_field_index_deletes == previous_maybe_param_field_index_deletes
                    and next_maybe_param_index_field_deletes == previous_maybe_param_index_field_deletes
                    and next_maybe_param_field_index_field_deletes == previous_maybe_param_field_index_field_deletes
                ):
                    summary.return_value = next_value
                    summary.effects = next_effects
                    summary.global_writes = next_global_writes
                    summary.captured_writes = next_captured_writes
                    summary.param_field_writes = next_param_field_writes
                    summary.maybe_param_field_writes = next_maybe_param_field_writes
                    summary.param_index_writes = next_param_index_writes
                    summary.maybe_param_index_writes = next_maybe_param_index_writes
                    summary.param_field_index_writes = next_param_field_index_writes
                    summary.maybe_param_field_index_writes = next_maybe_param_field_index_writes
                    summary.param_index_field_writes = next_param_index_field_writes
                    summary.maybe_param_index_field_writes = next_maybe_param_index_field_writes
                    summary.param_field_index_field_writes = next_param_field_index_field_writes
                    summary.maybe_param_field_index_field_writes = next_maybe_param_field_index_field_writes
                    summary.maybe_param_contained_field_writes = next_maybe_param_contained_field_writes
                    summary.return_field_writes = next_return_field_writes
                    summary.maybe_return_field_writes = next_maybe_return_field_writes
                    summary.param_deletes = next_param_deletes
                    summary.maybe_param_deletes = next_maybe_param_deletes
                    summary.param_field_deletes = next_param_field_deletes
                    summary.param_index_deletes = next_param_index_deletes
                    summary.param_field_index_deletes = next_param_field_index_deletes
                    summary.param_index_field_deletes = next_param_index_field_deletes
                    summary.param_field_index_field_deletes = next_param_field_index_field_deletes
                    summary.maybe_param_field_deletes = next_maybe_param_field_deletes
                    summary.maybe_param_index_deletes = next_maybe_param_index_deletes
                    summary.maybe_param_field_index_deletes = next_maybe_param_field_index_deletes
                    summary.maybe_param_index_field_deletes = next_maybe_param_index_field_deletes
                    summary.maybe_param_field_index_field_deletes = next_maybe_param_field_index_field_deletes
                    summary.status = SummaryStatus.SOLVED
                    return summary.return_value
                summary.return_value = next_value
                summary.effects = next_effects
                summary.global_writes = next_global_writes
                summary.captured_writes = next_captured_writes
                summary.param_field_writes = next_param_field_writes
                summary.maybe_param_field_writes = next_maybe_param_field_writes
                summary.param_index_writes = next_param_index_writes
                summary.maybe_param_index_writes = next_maybe_param_index_writes
                summary.param_field_index_writes = next_param_field_index_writes
                summary.maybe_param_field_index_writes = next_maybe_param_field_index_writes
                summary.param_index_field_writes = next_param_index_field_writes
                summary.maybe_param_index_field_writes = next_maybe_param_index_field_writes
                summary.param_field_index_field_writes = next_param_field_index_field_writes
                summary.maybe_param_field_index_field_writes = next_maybe_param_field_index_field_writes
                summary.maybe_param_contained_field_writes = next_maybe_param_contained_field_writes
                summary.return_field_writes = next_return_field_writes
                summary.maybe_return_field_writes = next_maybe_return_field_writes
                summary.param_deletes = next_param_deletes
                summary.maybe_param_deletes = next_maybe_param_deletes
                summary.param_field_deletes = next_param_field_deletes
                summary.param_index_deletes = next_param_index_deletes
                summary.param_field_index_deletes = next_param_field_index_deletes
                summary.param_index_field_deletes = next_param_index_field_deletes
                summary.param_field_index_field_deletes = next_param_field_index_field_deletes
                summary.maybe_param_field_deletes = next_maybe_param_field_deletes
                summary.maybe_param_index_deletes = next_maybe_param_index_deletes
                summary.maybe_param_field_index_deletes = next_maybe_param_field_index_deletes
                summary.maybe_param_index_field_deletes = next_maybe_param_index_field_deletes
                summary.maybe_param_field_index_field_deletes = next_maybe_param_field_index_field_deletes
                previous = next_value
                previous_effects = next_effects
                previous_global_writes = next_global_writes
                previous_captured_writes = next_captured_writes
                previous_param_field_writes = next_param_field_writes
                previous_maybe_param_field_writes = next_maybe_param_field_writes
                previous_param_index_writes = next_param_index_writes
                previous_maybe_param_index_writes = next_maybe_param_index_writes
                previous_param_field_index_writes = next_param_field_index_writes
                previous_maybe_param_field_index_writes = next_maybe_param_field_index_writes
                previous_param_index_field_writes = next_param_index_field_writes
                previous_maybe_param_index_field_writes = next_maybe_param_index_field_writes
                previous_param_field_index_field_writes = next_param_field_index_field_writes
                previous_maybe_param_field_index_field_writes = next_maybe_param_field_index_field_writes
                previous_maybe_param_contained_field_writes = next_maybe_param_contained_field_writes
                previous_return_field_writes = next_return_field_writes
                previous_maybe_return_field_writes = next_maybe_return_field_writes
                previous_param_deletes = next_param_deletes
                previous_maybe_param_deletes = next_maybe_param_deletes
                previous_param_field_deletes = next_param_field_deletes
                previous_param_index_deletes = next_param_index_deletes
                previous_param_field_index_deletes = next_param_field_index_deletes
                previous_param_index_field_deletes = next_param_index_field_deletes
                previous_param_field_index_field_deletes = next_param_field_index_field_deletes
                previous_maybe_param_field_deletes = next_maybe_param_field_deletes
                previous_maybe_param_index_deletes = next_maybe_param_index_deletes
                previous_maybe_param_field_index_deletes = next_maybe_param_field_index_deletes
                previous_maybe_param_index_field_deletes = next_maybe_param_index_field_deletes
                previous_maybe_param_field_index_field_deletes = next_maybe_param_field_index_field_deletes
            summary.status = SummaryStatus.FAILED
            raise TypeFlowError(
                f"function summary '{function.name}' did not converge after {self.max_summary_iterations} iteration(s)"
            )
        finally:
            self.current_module = previous_module

    def _external_function_return(self, function: FunctionDef) -> AbstractValue:
        return_annotation = self._resolve_annotation(function.return_annotation)
        object_ids = ("return",) if function.declared_return_field_writes or function.declared_maybe_return_field_writes else ()
        if return_annotation is None:
            value = AbstractValue.unknown(origin=f"external summary {function.name}")
            return replace(value, object_ids=frozenset(object_ids)) if object_ids else value
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(self._annotation_members(return_annotation)),
            storage_type=return_annotation,
            object_ids=object_ids,
            origin=f"external summary {function.name}",
        )

    def _declared_param_field_writes(
        self,
        writes: dict[tuple[int, str], str],
    ) -> dict[tuple[int, str], AbstractValue]:
        return {
            key: AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(annotation)),
                storage_type=self._resolve_annotation(annotation) or annotation,
                origin=f"declared field write {key[0]}.{key[1]}",
            )
            for key, annotation in writes.items()
        }

    def _declared_param_index_writes(
        self,
        writes: dict[tuple[int, object], str],
    ) -> dict[tuple[int, object], AbstractValue]:
        return {
            key: AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(annotation)),
                storage_type=self._resolve_annotation(annotation) or annotation,
                origin=f"declared index write {key[0]}[{key[1]!r}]",
            )
            for key, annotation in writes.items()
        }

    def _declared_param_field_index_writes(
        self,
        writes: dict[tuple[int, tuple[str, ...], object], str],
    ) -> dict[tuple[int, tuple[str, ...], object], AbstractValue]:
        return {
            key: AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(annotation)),
                storage_type=self._resolve_annotation(annotation) or annotation,
                origin=f"declared field index write {key[0]}.{'.'.join(key[1])}[{key[2]!r}]",
            )
            for key, annotation in writes.items()
        }

    def _declared_param_index_field_writes(
        self,
        writes: dict[tuple[int, object, tuple[str, ...]], str],
    ) -> dict[tuple[int, object, tuple[str, ...]], AbstractValue]:
        return {
            key: AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(annotation)),
                storage_type=self._resolve_annotation(annotation) or annotation,
                origin=f"declared index field write {key[0]}[{key[1]!r}].{'.'.join(key[2])}",
            )
            for key, annotation in writes.items()
        }

    def _declared_param_field_index_field_writes(
        self,
        writes: dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], str],
    ) -> dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue]:
        return {
            key: AbstractValue.from_type_set(
                TypeSet.from_iterable(self._annotation_members(annotation)),
                storage_type=self._resolve_annotation(annotation) or annotation,
                origin=(
                    f"declared field index field write "
                    f"{key[0]}.{'.'.join(key[1])}[{key[2]!r}].{'.'.join(key[3])}"
                ),
            )
            for key, annotation in writes.items()
        }

    def _declared_return_field_writes(
        self,
        writes: dict[str, object],
        *,
        root_annotation: str | None = None,
    ) -> dict[tuple[str, str], AbstractValue]:
        result: dict[tuple[str, str], AbstractValue] = {}
        self._collect_declared_return_field_writes(
            "return",
            self._resolve_annotation(root_annotation) if root_annotation is not None else None,
            writes,
            result,
        )
        return result

    def _collect_declared_return_field_writes(
        self,
        owner_id: str,
        owner_annotation: str | None,
        writes: dict[str, object],
        result: dict[tuple[str, str], AbstractValue],
    ) -> None:
        for raw_field_name, spec in writes.items():
            field_name = str(raw_field_name)
            if "." in field_name:
                head, tail = field_name.split(".", 1)
                child_annotation = self._declared_field_storage_type(owner_annotation, head)
                child_id = f"{owner_id}.{head}"
                result[(owner_id, head)] = self._declared_annotation_value(
                    child_annotation,
                    origin=f"declared return field write {owner_id}.{head}",
                    object_ids=(child_id,),
                )
                self._collect_declared_return_field_writes(
                    child_id,
                    child_annotation,
                    {tail: spec},
                    result,
                )
                continue

            annotation, nested_writes = self._declared_return_field_spec(spec)
            if annotation is None:
                annotation = self._declared_field_storage_type(owner_annotation, field_name)
            child_id = f"{owner_id}.{field_name}"
            result[(owner_id, field_name)] = self._declared_annotation_value(
                annotation,
                origin=f"declared return field write {owner_id}.{field_name}",
                object_ids=(child_id,) if nested_writes else (),
            )
            if nested_writes:
                self._collect_declared_return_field_writes(child_id, annotation, nested_writes, result)

    def _declared_return_field_spec(self, spec: object) -> tuple[str | None, dict[str, object]]:
        if isinstance(spec, dict):
            annotation = spec.get("annotation", spec.get("type"))
            nested = (
                spec.get("fields")
                or spec.get("field_writes")
                or spec.get("return_field_writes")
                or {}
            )
            if not isinstance(nested, dict):
                raise TypeFlowError("declared return field nested writes must be a mapping")
            return (str(annotation) if annotation is not None else None), dict(nested)
        return str(spec), {}

    def _declared_field_storage_type(self, owner_annotation: str | None, field_name: str) -> str:
        if owner_annotation is None:
            return "unknown"
        owner_value = self._declared_annotation_value(
            owner_annotation,
            origin=f"declared return field owner {owner_annotation}",
        )
        try:
            return self._field_storage_type(owner_value, field_name)
        except TypeFlowError:
            return "unknown"

    def _declared_annotation_value(
        self,
        annotation: str | None,
        *,
        origin: str,
        object_ids: Iterable[str] = (),
    ) -> AbstractValue:
        resolved = self._resolve_annotation(annotation) if annotation is not None else None
        if resolved is None or resolved == "unknown":
            value = AbstractValue.unknown(origin=origin)
            return replace(value, object_ids=frozenset(object_ids)) if object_ids else value
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(self._annotation_members(resolved)),
            storage_type=resolved,
            object_ids=object_ids,
            origin=origin,
        )

    def _declared_global_writes(self, writes: dict[str, str]) -> dict[str, BindingFact]:
        return {
            name: BindingFact(
                name,
                self._resolve_annotation(annotation),
                self._resolve_annotation(annotation) or annotation,
                AbstractValue.from_type_set(
                    TypeSet.from_iterable(self._annotation_members(annotation)),
                    storage_type=self._resolve_annotation(annotation) or annotation,
                    origin=f"declared global write {name}",
                ),
                scope="global",
            )
            for name, annotation in writes.items()
        }

    def _direct_return_param_field(self, function: FunctionDef) -> tuple[int, str] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, FieldAccess):
            return None
        receiver = stmt.value.receiver
        if not isinstance(receiver, Name):
            return None
        for index, param in enumerate(function.params):
            if param.name == receiver.name:
                return index, stmt.value.field_name
        return None

    def _direct_return_param_field_path(self, function: FunctionDef) -> tuple[int, tuple[str, ...]] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return):
            return None
        root, path = self._field_access_path(stmt.value)
        if root is None or len(path) < 2:
            return None
        for index, param in enumerate(function.params):
            if param.name == root.name:
                return index, path
        return None

    def _field_access_path(self, expr: Expr) -> tuple[Name | None, tuple[str, ...]]:
        fields: list[str] = []
        current = expr
        while isinstance(current, FieldAccess):
            fields.append(current.field_name)
            current = current.receiver
        if not isinstance(current, Name):
            return None, ()
        fields.reverse()
        return current, tuple(fields)

    def _direct_return_param_index(self, function: FunctionDef) -> tuple[int, object] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, IndexAccess):
            return None
        access = stmt.value
        if not isinstance(access.receiver, Name) or not isinstance(access.index, Literal):
            return None
        for index, param in enumerate(function.params):
            if param.name == access.receiver.name:
                return index, access.index.value
        return None

    def _direct_return_param_index_param(self, function: FunctionDef) -> tuple[int, int] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, IndexAccess):
            return None
        access = stmt.value
        if not isinstance(access.receiver, Name) or not isinstance(access.index, Name):
            return None
        receiver_index = self._function_param_index(function, access.receiver.name)
        index_param = self._function_param_index(function, access.index.name)
        if receiver_index is None or index_param is None:
            return None
        return receiver_index, index_param

    def _direct_return_param_field_index(
        self,
        function: FunctionDef,
    ) -> tuple[int, tuple[str, ...], object] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, IndexAccess):
            return None
        access = stmt.value
        if not isinstance(access.index, Literal):
            return None
        root, path = self._field_access_path(access.receiver)
        if root is None or not path:
            return None
        for index, param in enumerate(function.params):
            if param.name == root.name:
                return index, path, access.index.value
        return None

    def _direct_return_param_field_index_param(
        self,
        function: FunctionDef,
    ) -> tuple[int, tuple[str, ...], int] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, IndexAccess):
            return None
        access = stmt.value
        if not isinstance(access.index, Name):
            return None
        root, path = self._field_access_path(access.receiver)
        if root is None or not path:
            return None
        receiver_index = self._function_param_index(function, root.name)
        index_param = self._function_param_index(function, access.index.name)
        if receiver_index is None or index_param is None:
            return None
        return receiver_index, path, index_param

    def _direct_return_param_field_index_param_field(
        self,
        function: FunctionDef,
    ) -> tuple[int, tuple[str, ...], int, tuple[str, ...]] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return):
            return None
        root, container_path, index_param_name, field_path = self._field_index_param_field_access_path(stmt.value)
        if root is None or not container_path or index_param_name is None or not field_path:
            return None
        receiver_index = self._function_param_index(function, root.name)
        index_param = self._function_param_index(function, index_param_name)
        if receiver_index is None or index_param is None:
            return None
        return receiver_index, container_path, index_param, field_path

    def _direct_return_param_field_index_field(
        self,
        function: FunctionDef,
    ) -> tuple[int, tuple[str, ...], object, tuple[str, ...]] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return):
            return None
        root, container_path, index_value, field_path = self._field_index_field_access_path(stmt.value)
        if root is None or not container_path or not field_path:
            return None
        for index, param in enumerate(function.params):
            if param.name == root.name:
                return index, container_path, index_value, field_path
        return None

    def _field_index_field_access_path(
        self,
        expr: Expr,
    ) -> tuple[Name | None, tuple[str, ...], object, tuple[str, ...]]:
        fields: list[str] = []
        current = expr
        while isinstance(current, FieldAccess):
            fields.append(current.field_name)
            current = current.receiver
        if not isinstance(current, IndexAccess) or not isinstance(current.index, Literal):
            return None, (), None, ()
        root, container_path = self._field_access_path(current.receiver)
        if root is None or not container_path:
            return None, (), None, ()
        fields.reverse()
        return root, container_path, current.index.value, tuple(fields)

    def _field_index_param_field_access_path(
        self,
        expr: Expr,
    ) -> tuple[Name | None, tuple[str, ...], str | None, tuple[str, ...]]:
        fields: list[str] = []
        current = expr
        while isinstance(current, FieldAccess):
            fields.append(current.field_name)
            current = current.receiver
        if not isinstance(current, IndexAccess) or not isinstance(current.index, Name):
            return None, (), None, ()
        root, container_path = self._field_access_path(current.receiver)
        if root is None or not container_path:
            return None, (), None, ()
        fields.reverse()
        return root, container_path, current.index.name, tuple(fields)

    def _direct_return_param_index_field(
        self,
        function: FunctionDef,
    ) -> tuple[int, object, tuple[str, ...]] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return):
            return None
        root, index_value, path = self._index_field_access_path(stmt.value)
        if root is None or not path:
            return None
        for index, param in enumerate(function.params):
            if param.name == root.name:
                return index, index_value, path
        return None

    def _index_field_access_path(self, expr: Expr) -> tuple[Name | None, object, tuple[str, ...]]:
        fields: list[str] = []
        current = expr
        while isinstance(current, FieldAccess):
            fields.append(current.field_name)
            current = current.receiver
        if (
            not isinstance(current, IndexAccess)
            or not isinstance(current.receiver, Name)
            or not isinstance(current.index, Literal)
        ):
            return None, None, ()
        fields.reverse()
        return current.receiver, current.index.value, tuple(fields)

    def _direct_return_param_index_param_field(
        self,
        function: FunctionDef,
    ) -> tuple[int, int, tuple[str, ...]] | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return):
            return None
        root, index_param_name, path = self._index_param_field_access_path(stmt.value)
        if root is None or index_param_name is None or not path:
            return None
        receiver_index = self._function_param_index(function, root.name)
        index_param = self._function_param_index(function, index_param_name)
        if receiver_index is None or index_param is None:
            return None
        return receiver_index, index_param, path

    def _index_param_field_access_path(self, expr: Expr) -> tuple[Name | None, str | None, tuple[str, ...]]:
        fields: list[str] = []
        current = expr
        while isinstance(current, FieldAccess):
            fields.append(current.field_name)
            current = current.receiver
        if (
            not isinstance(current, IndexAccess)
            or not isinstance(current.receiver, Name)
            or not isinstance(current.index, Name)
        ):
            return None, None, ()
        fields.reverse()
        return current.receiver, current.index.name, tuple(fields)

    def _function_param_index(self, function: FunctionDef, name: str) -> int | None:
        for index, param in enumerate(function.params):
            if param.name == name:
                return index
        return None

    def _direct_return_deref_param(self, function: FunctionDef) -> int | None:
        if len(function.body) != 1:
            return None
        stmt = function.body[0]
        if not isinstance(stmt, Return) or not isinstance(stmt.value, Deref):
            return None
        expr = stmt.value.ref
        if not isinstance(expr, Name):
            return None
        for index, param in enumerate(function.params):
            if param.name == expr.name:
                return index
        return None

    def _materialize_summary_return_for_call(
        self,
        summary: FunctionSummary,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
        fallback_value: AbstractValue | None = None,
    ) -> AbstractValue:
        if summary.return_param_field_index_field is not None and env is not None:
            index, container_path, index_value, field_path = summary.return_param_field_index_field
            if index < len(args):
                container_value = self._lookup_value_field_path(args[index], container_path, env)
                if container_value is not None:
                    owner_value = self._index_access_with_values(
                        IndexAccess(Literal(None), Literal(index_value)),
                        container_value,
                        self._summary_effect_index_value(summary, index_value, args),
                        env,
                    )
                    field_value = self._lookup_value_field_path(owner_value, field_path, env)
                    if field_value is not None:
                        return field_value
        if summary.return_param_field_index_param_field is not None and env is not None:
            index, container_path, index_param, field_path = summary.return_param_field_index_param_field
            if index < len(args) and index_param < len(args):
                container_value = self._lookup_value_field_path(args[index], container_path, env)
                if container_value is not None:
                    owner_value = self._index_access_with_values(
                        IndexAccess(Literal(None), Literal(None)),
                        container_value,
                        args[index_param],
                        env,
                    )
                    field_value = self._lookup_value_field_path(owner_value, field_path, env)
                    if field_value is not None:
                        return field_value
        if summary.return_param_field_index_param is not None and env is not None:
            index, field_path, index_param = summary.return_param_field_index_param
            if index < len(args) and index_param < len(args):
                owner_value = self._lookup_value_field_path(args[index], field_path, env)
                if owner_value is not None:
                    return self._index_access_with_values(
                        IndexAccess(Literal(None), Literal(None)),
                        owner_value,
                        args[index_param],
                        env,
                    )
        if summary.return_param_index_field is not None and env is not None:
            index, index_value, field_path = summary.return_param_index_field
            if index < len(args):
                owner_value = self._index_access_with_values(
                    IndexAccess(Literal(None), Literal(index_value)),
                    args[index],
                    self._summary_effect_index_value(summary, index_value, args),
                    env,
                )
                field_value = self._lookup_value_field_path(owner_value, field_path, env)
                if field_value is not None:
                    return field_value
        if summary.return_param_index_param_field is not None and env is not None:
            index, index_param, field_path = summary.return_param_index_param_field
            if index < len(args) and index_param < len(args):
                owner_value = self._index_access_with_values(
                    IndexAccess(Literal(None), Literal(None)),
                    args[index],
                    args[index_param],
                    env,
                )
                field_value = self._lookup_value_field_path(owner_value, field_path, env)
                if field_value is not None:
                    return field_value
        if summary.return_param_field_index is not None and env is not None:
            index, field_path, index_value = summary.return_param_field_index
            if index < len(args):
                owner_value = self._lookup_value_field_path(args[index], field_path, env)
                if owner_value is not None:
                    return self._index_access_with_values(
                        IndexAccess(Literal(None), Literal(index_value)),
                        owner_value,
                        self._summary_effect_index_value(summary, index_value, args),
                        env,
                    )
        if summary.return_param_field_path is not None and env is not None:
            index, field_path = summary.return_param_field_path
            if index < len(args):
                field_value = self._lookup_value_field_path(args[index], field_path, env)
                if field_value is not None:
                    return field_value
        if summary.return_param_field is not None and env is not None:
            index, field_name = summary.return_param_field
            if index < len(args):
                storage_type = self._field_storage_type(args[index], field_name)
                field_value = self._lookup_value_field(args[index], field_name, env, storage_type)
                if field_value is not None:
                    return field_value
        if summary.return_param_contained_field is not None and env is not None:
            index, field_name = summary.return_param_contained_field
            if index < len(args):
                storage_type = self._contained_field_storage_type(
                    args[index],
                    field_name,
                    fallback_storage=summary.return_value.storage_type,
                )
                field_value = self._lookup_contained_value_field(args[index], field_name, env, storage_type)
                if field_value is not None:
                    return field_value
        if summary.return_param_contained is not None:
            index = summary.return_param_contained
            if index < len(args):
                contained_value = self._contained_object_owner_value(args[index])
                if contained_value is not None:
                    return contained_value
        if summary.return_param_index is not None:
            index, index_value = summary.return_param_index
            if index < len(args):
                return self._index_access_with_values(
                    IndexAccess(Literal(None), Literal(index_value)),
                    args[index],
                    self._summary_effect_index_value(summary, index_value, args),
                    env,
                )
        if summary.return_param_index_param is not None:
            index, index_param = summary.return_param_index_param
            if index < len(args) and index_param < len(args):
                return self._index_access_with_values(
                    IndexAccess(Literal(None), Literal(None)),
                    args[index],
                    args[index_param],
                    env,
                )
        if summary.return_deref_param is not None and env is not None:
            index = summary.return_deref_param
            if index < len(args):
                return self._read_ref_like_value(args[index], env)
        if summary.return_param is not None:
            index = summary.return_param
            if index < len(args):
                return args[index]
        return self._materialize_summary_return(
            fallback_value if fallback_value is not None else summary.return_value,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
        )

    def _summary_static_index_value(self, value: object) -> AbstractValue:
        if isinstance(value, bool):
            return AbstractValue.of_type("bool", const_value=value, origin="summary return index")
        if isinstance(value, int):
            return AbstractValue.of_type("int64", const_value=value, origin="summary return index")
        if isinstance(value, str):
            return AbstractValue.of_type("str", const_value=value, origin="summary return index")
        if value is None:
            return AbstractValue.of_type("NoneType", const_value=None, origin="summary return index")
        return AbstractValue.unknown(origin="summary return index")

    def _summary_effect_index_value(
        self,
        summary: FunctionSummary,
        value: object,
        args: list[AbstractValue],
    ) -> AbstractValue:
        if isinstance(value, Name):
            try:
                param_index = summary.param_names.index(value.name)
            except ValueError:
                return AbstractValue.unknown(origin="summary effect index")
            if param_index < len(args):
                return args[param_index]
            return AbstractValue.unknown(origin="summary effect index")
        return self._summary_static_index_value(value)

    def _summary_effect_index_is_unknown(self, value: AbstractValue) -> bool:
        return value.const_value is UNKNOWN_CONST

    def _mark_possible_index_values_maybe_deleted(
        self,
        receiver: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        current = env
        for value in self._possible_static_index_values(receiver):
            current = current.mark_object_ids_maybe_deleted(value.object_ids)
        return current

    def _maybe_update_unknown_index_static_facts(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        entries = self._static_list_entries(receiver)
        if entries is not None:
            updated = tuple(entry.join(value, max_members=self.max_variant_members) for entry in entries)
            return self._replace_static_container_facts(receiver_expr, receiver, updated, env, extra_values=(value,))
        prefix_entries = self._static_list_prefix_entries(receiver)
        if prefix_entries is not None:
            updated = tuple(entry.join(value, max_members=self.max_variant_members) for entry in prefix_entries)
            return self._replace_static_container_facts(
                receiver_expr,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, updated),
                env,
                extra_values=(value,),
            )
        tuple_entries = self._static_tuple_entries(receiver)
        if tuple_entries is not None:
            updated = tuple(entry.join(value, max_members=self.max_variant_members) for entry in tuple_entries)
            return self._replace_static_container_facts(
                receiver_expr,
                receiver,
                self._tuple_const_from_values(updated),
                env,
                extra_values=(value,),
            )
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None:
            updated = tuple((key, item.join(value, max_members=self.max_variant_members)) for key, item in dict_entries)
            return self._replace_static_container_facts(receiver_expr, receiver, updated, env, extra_values=(value,))
        return env

    def _restore_static_container_fact(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if receiver.const_value is UNKNOWN_CONST:
            return env
        return self._replace_static_container_facts(receiver_expr, receiver, receiver.const_value, env)

    def _mark_possible_index_field_values_maybe_deleted(
        self,
        receiver: AbstractValue,
        field_path: tuple[str, ...],
        env: TypeEnv,
        *,
        lookup_env: TypeEnv | None = None,
    ) -> TypeEnv:
        current = env
        source_env = lookup_env if lookup_env is not None else env
        for owner_value in self._possible_static_index_values(receiver):
            deleted_value = self._lookup_value_field_path(owner_value, field_path, source_env)
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
        return current

    def _maybe_update_unknown_index_field_static_facts(
        self,
        receiver: AbstractValue,
        field_path: tuple[str, ...],
        value: AbstractValue,
        env: TypeEnv,
        *,
        lookup_env: TypeEnv | None = None,
    ) -> TypeEnv:
        current = env
        source_env = lookup_env if lookup_env is not None else env
        for owner_value in self._possible_static_index_values(receiver):
            existing = self._lookup_value_field_path(owner_value, field_path, source_env)
            joined = value if existing is None else existing.join(value, max_members=self.max_variant_members)
            current = self._assign_value_field_path(owner_value, field_path, joined, current)
        return current

    def _possible_static_index_values(self, receiver: AbstractValue) -> tuple[AbstractValue, ...]:
        entries = self._static_list_entries(receiver)
        if entries is not None:
            return entries
        prefix_entries = self._static_list_prefix_entries(receiver)
        if prefix_entries is not None:
            return prefix_entries
        tuple_entries = self._static_tuple_entries(receiver)
        if tuple_entries is not None:
            return tuple_entries
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None:
            return tuple(value for _, value in dict_entries)
        return ()

    def _existing_static_index_fact(
        self,
        receiver: AbstractValue,
        index: AbstractValue,
    ) -> AbstractValue | None:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return None
        result = AbstractValue.bottom()
        found = False
        for typ in receiver.type_set.members:
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
                try:
                    precise = self._static_list_index_value(receiver, index)
                except TypeFlowError:
                    precise = None
                if precise is not None:
                    result = result.join(precise, max_members=self.max_variant_members)
                    found = True
            elif typ.kind == TypeKind.TUPLE and isinstance(index.const_value, int):
                position = index.const_value
                if position < 0:
                    position += len(typ.args)
                precise = self._static_tuple_index_value(receiver, position)
                if precise is not None:
                    result = result.join(precise, max_members=self.max_variant_members)
                    found = True
            elif typ.kind == TypeKind.DICT:
                precise = self._static_dict_key_value(receiver, index)
                if precise is not None:
                    result = result.join(precise, max_members=self.max_variant_members)
                    found = True
        return result if found else None

    def _materialize_summary_return(
        self,
        value: AbstractValue,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        param_read = self._materialize_summary_param_ref_read(value, key, args, env)
        if param_read is not None:
            return param_read
        summary = self._summaries.get(key)
        param_names = summary.param_names if summary is not None else ()
        mapped_ids: set[str] = set()
        mapped_contained_object_ids: set[str] = set()
        changed = False
        for object_id in value.object_ids:
            mapped = False
            for index, arg in enumerate(args):
                if object_id == _summary_param_object_id(key, index):
                    mapped_ids.update(arg.object_ids)
                    mapped = True
                    changed = True
                    break
                if object_id == _summary_param_contained_object_id(key, index):
                    mapped_ids.update(arg.contained_object_ids)
                    mapped = True
                    changed = True
                    break
            if not mapped:
                mapped_ids.add(_summary_return_object_id(key, materialization_site, object_id))
                changed = True
        for object_id in value.contained_object_ids:
            mapped = False
            for index, arg in enumerate(args):
                if object_id == _summary_param_object_id(key, index):
                    mapped_contained_object_ids.update(arg.object_ids)
                    mapped = True
                    changed = True
                    break
                if object_id == _summary_param_contained_object_id(key, index):
                    mapped_contained_object_ids.update(arg.contained_object_ids)
                    mapped = True
                    changed = True
                    break
            if not mapped:
                mapped_contained_object_ids.add(_summary_return_object_id(key, materialization_site, object_id))
                changed = True
        mapped_local_ref_targets: set[str] = set()
        for target in value.local_ref_targets:
            mapped = False
            for index, arg in enumerate(args):
                if target == _summary_param_local_ref_id(key, index):
                    mapped_local_ref_targets.update(arg.local_ref_targets)
                    mapped = True
                    changed = True
                    break
            if not mapped:
                mapped_local_ref_targets.add(target)
        mapped_ref_targets: set[str] = set()
        mapped_param_ref_targets: set[str] = set()
        extra_lvalue_targets: set[tuple[object, ...]] = set()
        for target in value.ref_targets:
            if target in param_names:
                index = param_names.index(target)
                if index < len(args):
                    arg = args[index]
                    mapped_ref_targets.update(arg.ref_targets)
                    mapped_param_ref_targets.update(arg.param_ref_targets)
                    extra_lvalue_targets.update(arg.lvalue_targets)
                    changed = True
                    continue
            mapped_ref_targets.add(target)
        for target in value.param_ref_targets:
            if target in param_names:
                index = param_names.index(target)
                if index < len(args):
                    arg = args[index]
                    mapped_ref_targets.update(arg.ref_targets)
                    mapped_param_ref_targets.update(arg.param_ref_targets)
                    extra_lvalue_targets.update(arg.lvalue_targets)
                    changed = True
                    continue
            mapped_param_ref_targets.add(target)
        mapped_lvalue_targets = self._materialize_summary_lvalue_targets(value.lvalue_targets, key, args) | frozenset(extra_lvalue_targets)
        if mapped_lvalue_targets != value.lvalue_targets:
            changed = True
        materialized_const = self._materialize_summary_const_value(
            value.const_value,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
        )
        if materialized_const is not value.const_value:
            changed = True
        if changed:
            return replace(
                value,
                object_ids=frozenset(mapped_ids),
                contained_object_ids=frozenset(mapped_contained_object_ids),
                ref_targets=frozenset(mapped_ref_targets),
                lvalue_targets=mapped_lvalue_targets,
                local_ref_targets=frozenset(mapped_local_ref_targets),
                param_ref_targets=frozenset(mapped_param_ref_targets),
                const_value=materialized_const,
            )
        return value

    def _materialize_summary_lvalue_targets(
        self,
        targets: frozenset[tuple[object, ...]],
        key: FunctionKey,
        args: list[AbstractValue],
    ) -> frozenset[tuple[object, ...]]:
        if not targets:
            return targets
        summary = self._summaries.get(key)
        param_names = summary.param_names if summary is not None else ()
        mapped = tuple(
            self._materialize_summary_lvalue_target(target, param_names, args)
            for target in targets
        )
        return frozenset(mapped)

    def _materialize_summary_lvalue_target(
        self,
        target: tuple[object, ...],
        param_names: tuple[str, ...],
        args: list[AbstractValue],
    ) -> tuple[object, ...]:
        if not target:
            return target
        kind = target[0]
        if kind in {"field", "index"} and len(target) == 3:
            owner = self._materialize_summary_lvalue_owner(target[1], param_names, args)
            return (kind, owner, target[2])
        if kind == "index_dynamic" and len(target) in {2, 3}:
            owner = self._materialize_summary_lvalue_owner(target[1], param_names, args)
            if len(target) == 3:
                index_value = self._materialize_summary_dynamic_index(target[2], param_names, args)
                if index_value is not None:
                    return ("index", owner, index_value)
                return (kind, owner, target[2])
            return (kind, owner)
        return target

    def _materialize_summary_dynamic_index(
        self,
        marker: object,
        param_names: tuple[str, ...],
        args: list[AbstractValue],
    ) -> object | None:
        if isinstance(marker, Name) and marker.name in param_names:
            index = param_names.index(marker.name)
            if index < len(args) and args[index].const_value is not UNKNOWN_CONST:
                try:
                    hash(args[index].const_value)
                except TypeError:
                    return None
                return args[index].const_value
        if isinstance(marker, Literal):
            try:
                hash(marker.value)
            except TypeError:
                return None
            return marker.value
        return None

    def _materialize_summary_lvalue_owner(
        self,
        owner: object,
        param_names: tuple[str, ...],
        args: list[AbstractValue],
    ) -> object:
        if isinstance(owner, str) and owner in param_names:
            index = param_names.index(owner)
            if index < len(args):
                arg = args[index]
                if arg.object_ids:
                    return ("object", tuple(sorted(arg.object_ids)), arg.storage_type)
                if len(arg.lvalue_targets) == 1:
                    return next(iter(arg.lvalue_targets))
            return owner
        if not isinstance(owner, tuple) or not owner:
            return owner
        kind = owner[0]
        if kind in {"field", "index"} and len(owner) == 3:
            nested = self._materialize_summary_lvalue_owner(owner[1], param_names, args)
            return (kind, nested, owner[2])
        if kind == "index_dynamic" and len(owner) in {2, 3}:
            nested = self._materialize_summary_lvalue_owner(owner[1], param_names, args)
            if len(owner) == 3:
                index_value = self._materialize_summary_dynamic_index(owner[2], param_names, args)
                if index_value is not None:
                    return ("index", nested, index_value)
            return (kind, nested, owner[2]) if len(owner) == 3 else (kind, nested)
        return owner

    def _materialize_summary_const_value(
        self,
        const_value: object,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> object:
        if const_value is UNKNOWN_CONST:
            return const_value
        if isinstance(const_value, AbstractValue):
            return self._materialize_summary_return(
                const_value,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        if isinstance(const_value, tuple):
            if len(const_value) in {2, 4} and const_value[0] == "list_prefix" and isinstance(const_value[1], tuple):
                materialized_entries = self._materialize_summary_const_value(
                    const_value[1],
                    key,
                    args,
                    env=env,
                    materialization_site=materialization_site,
                )
                if materialized_entries is const_value[1]:
                    return const_value
                if len(const_value) == 4:
                    return (const_value[0], materialized_entries, const_value[2], const_value[3])
                return (const_value[0], materialized_entries)
            changed = False
            items: list[object] = []
            for item in const_value:
                materialized = self._materialize_summary_const_value(
                    item,
                    key,
                    args,
                    env=env,
                    materialization_site=materialization_site,
                )
                if materialized is not item:
                    changed = True
                items.append(materialized)
            return tuple(items) if changed else const_value
        return const_value

    def _materialize_summary_param_ref_read(
        self,
        value: AbstractValue,
        key: FunctionKey,
        args: list[AbstractValue],
        env: TypeEnv | None,
    ) -> AbstractValue | None:
        if env is None or not value.param_ref_targets or value.type_set.is_top or value.type_set.is_bottom:
            return None
        if any(self._is_ref_like_type(member) for member in value.type_set.members):
            return None
        summary = self._summaries.get(key)
        param_names = summary.param_names if summary is not None else ()
        result = AbstractValue.bottom()
        for target in sorted(value.param_ref_targets):
            if target not in param_names:
                return None
            index = param_names.index(target)
            if index >= len(args):
                return None
            read_value = self._read_ref_like_value(args[index], env)
            result = result.join(read_value, max_members=self.max_variant_members)
        if result.type_set.is_bottom:
            return None
        if not self._type_set_assignable_to(result.type_set, value.type_set.to_storage_type()):
            return None
        return result.with_type_set(result.type_set, origin="summary param ref read")

    def _materialize_summary_binding(
        self,
        binding: BindingFact,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> BindingFact:
        value = self._materialize_summary_return(
            binding.value,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
        )
        return binding if value is binding.value else replace(binding, value=value)

    def _global_writes_from_result(self, base_env: TypeEnv, result_env: TypeEnv) -> dict[str, BindingFact]:
        writes: dict[str, BindingFact] = {}
        for name, binding in result_env.bindings.items():
            if binding.scope != "global":
                continue
            if base_env.bindings.get(name) != binding:
                writes[name] = binding
        return writes

    def _captured_writes_from_result(self, base_env: TypeEnv, result_env: TypeEnv) -> dict[str, BindingFact]:
        writes: dict[str, BindingFact] = {}
        for name, binding in result_env.bindings.items():
            if binding.scope != "captured" and name not in result_env.nonlocal_declarations:
                continue
            if base_env.bindings.get(name) != binding:
                writes[name] = binding
        return writes

    def _param_field_writes_from_result(
        self,
        key: FunctionKey,
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, str], AbstractValue]:
        writes: dict[tuple[int, str], AbstractValue] = {}
        field_facts = result_env.possible_field_facts() if include_maybe else result_env.field_facts
        for (object_id, field_name), value in field_facts.items():
            index = self._summary_param_index_for_object_id(key, object_id)
            if index is None:
                continue
            writes[(index, field_name)] = value
        return writes

    def _param_contained_field_writes_from_result(
        self,
        key: FunctionKey,
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, str], AbstractValue]:
        writes: dict[tuple[int, str], AbstractValue] = {}
        field_facts = result_env.possible_field_facts() if include_maybe else result_env.field_facts
        for (object_id, field_name), value in field_facts.items():
            index = self._summary_param_contained_index_for_object_id(key, object_id)
            if index is None:
                continue
            key_value = (index, field_name)
            existing = writes.get(key_value)
            writes[key_value] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return writes

    def _param_index_writes_from_result(
        self,
        param_indices: dict[str, int],
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, object], AbstractValue]:
        writes: dict[tuple[int, object], AbstractValue] = {}
        facts = result_env.possible_param_index_write_facts() if include_maybe else result_env.param_index_write_facts
        definite_facts = result_env.param_index_write_facts if include_maybe else {}
        for (param_name, index_value), value in facts.items():
            if include_maybe and (param_name, index_value) in definite_facts:
                continue
            param_index = param_indices.get(param_name)
            if param_index is None:
                continue
            key = (param_index, index_value)
            existing = writes.get(key)
            writes[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return writes

    def _param_field_index_writes_from_result(
        self,
        param_indices: dict[str, int],
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, tuple[str, ...], object], AbstractValue]:
        writes: dict[tuple[int, tuple[str, ...], object], AbstractValue] = {}
        facts = (
            result_env.possible_param_field_index_write_facts()
            if include_maybe
            else result_env.param_field_index_write_facts
        )
        definite_facts = result_env.param_field_index_write_facts if include_maybe else {}
        for (param_name, field_path, index_value), value in facts.items():
            if include_maybe and (param_name, field_path, index_value) in definite_facts:
                continue
            param_index = param_indices.get(param_name)
            if param_index is None:
                continue
            key = (param_index, field_path, index_value)
            existing = writes.get(key)
            writes[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return writes

    def _param_index_field_writes_from_result(
        self,
        param_indices: dict[str, int],
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, object, tuple[str, ...]], AbstractValue]:
        writes: dict[tuple[int, object, tuple[str, ...]], AbstractValue] = {}
        facts = (
            result_env.possible_param_index_field_write_facts()
            if include_maybe
            else result_env.param_index_field_write_facts
        )
        definite_facts = result_env.param_index_field_write_facts if include_maybe else {}
        for (param_name, index_value, field_path), value in facts.items():
            if include_maybe and (param_name, index_value, field_path) in definite_facts:
                continue
            param_index = param_indices.get(param_name)
            if param_index is None:
                continue
            key = (param_index, index_value, field_path)
            existing = writes.get(key)
            writes[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return writes

    def _param_field_index_field_writes_from_result(
        self,
        param_indices: dict[str, int],
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue]:
        writes: dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue] = {}
        facts = (
            result_env.possible_param_field_index_field_write_facts()
            if include_maybe
            else result_env.param_field_index_field_write_facts
        )
        definite_facts = result_env.param_field_index_field_write_facts if include_maybe else {}
        for (param_name, container_path, index_value, field_path), value in facts.items():
            if include_maybe and (param_name, container_path, index_value, field_path) in definite_facts:
                continue
            param_index = param_indices.get(param_name)
            if param_index is None:
                continue
            key = (param_index, container_path, index_value, field_path)
            existing = writes.get(key)
            writes[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return writes

    def _param_deletes_from_result(
        self,
        key: FunctionKey,
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> frozenset[int]:
        deletes: set[int] = set()
        if include_maybe:
            for index in range(len(key.arg_storage_types)):
                object_id = _summary_param_object_id(key, index)
                if object_id in result_env.maybe_deleted_object_ids and object_id not in result_env.deleted_object_ids:
                    deletes.add(index)
        else:
            for binding in result_env.bindings.values():
                if not binding.deleted:
                    continue
                for object_id in binding.value.object_ids:
                    index = self._summary_param_index_for_object_id(key, object_id)
                    if index is not None:
                        deletes.add(index)
        return frozenset(deletes)

    def _param_child_deletes_from_result(
        self,
        param_indices: dict[str, int],
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> tuple[
        frozenset[tuple[int, tuple[str, ...]]],
        frozenset[tuple[int, object]],
        frozenset[tuple[int, tuple[str, ...], object]],
        frozenset[tuple[int, object, tuple[str, ...]]],
        frozenset[tuple[int, tuple[str, ...], object, tuple[str, ...]]],
    ]:
        paths = (
            result_env.maybe_deleted_param_child_paths - result_env.deleted_param_child_paths
            if include_maybe
            else result_env.deleted_param_child_paths
        )
        field_deletes: set[tuple[int, tuple[str, ...]]] = set()
        index_deletes: set[tuple[int, object]] = set()
        field_index_deletes: set[tuple[int, tuple[str, ...], object]] = set()
        index_field_deletes: set[tuple[int, object, tuple[str, ...]]] = set()
        field_index_field_deletes: set[tuple[int, tuple[str, ...], object, tuple[str, ...]]] = set()
        for path in paths:
            if len(path) < 2:
                continue
            kind = path[0]
            param_name = path[1]
            if not isinstance(param_name, str):
                continue
            index = param_indices.get(param_name)
            if index is None:
                continue
            if kind == "field" and len(path) == 3:
                field_deletes.add((index, path[2]))
            elif kind == "index" and len(path) == 3:
                index_deletes.add((index, path[2]))
            elif kind == "field_index" and len(path) == 4:
                field_index_deletes.add((index, path[2], path[3]))
            elif kind == "index_field" and len(path) == 4:
                index_field_deletes.add((index, path[2], path[3]))
            elif kind == "field_index_field" and len(path) == 5:
                field_index_field_deletes.add((index, path[2], path[3], path[4]))
        return (
            frozenset(field_deletes),
            frozenset(index_deletes),
            frozenset(field_index_deletes),
            frozenset(index_field_deletes),
            frozenset(field_index_field_deletes),
        )

    def _return_field_writes_from_result(
        self,
        key: FunctionKey,
        return_value: AbstractValue,
        result_env: TypeEnv,
        *,
        extra_roots: Iterable[AbstractValue] = (),
        include_maybe: bool = False,
    ) -> dict[tuple[str, str], AbstractValue]:
        writes: dict[tuple[str, str], AbstractValue] = {}
        pending = list(self._summary_return_field_root_object_ids((return_value, *tuple(extra_roots)), result_env))
        if not pending:
            return writes
        field_facts = result_env.possible_field_facts() if include_maybe else result_env.field_facts
        visited: set[str] = set()
        while pending:
            object_id = pending.pop()
            if object_id in visited:
                continue
            visited.add(object_id)
            for (field_object_id, field_name), value in field_facts.items():
                if field_object_id != object_id:
                    continue
                writes[(object_id, field_name)] = value
                for child_object_id in sorted(value.object_ids | value.contained_object_ids):
                    if child_object_id not in visited:
                        pending.append(child_object_id)
        return writes

    def _summary_return_field_root_object_ids(
        self,
        values: Iterable[AbstractValue],
        env: TypeEnv,
    ) -> tuple[str, ...]:
        pending = list(values)
        object_ids: list[str] = []
        visited_values: set[int] = set()
        while pending:
            value = pending.pop()
            value_id = id(value)
            if value_id in visited_values:
                continue
            visited_values.add(value_id)
            object_ids.extend(sorted(value.object_ids | value.contained_object_ids))
            for _, child in env.static_child_values(value):
                pending.append(child)
        return tuple(dict.fromkeys(object_ids))

    def _summary_param_index_for_object_id(self, key: FunctionKey, object_id: str) -> int | None:
        for index in range(len(key.arg_storage_types)):
            if object_id == _summary_param_object_id(key, index):
                return index
        return None

    def _summary_param_contained_index_for_object_id(self, key: FunctionKey, object_id: str) -> int | None:
        for index in range(len(key.arg_storage_types)):
            if object_id == _summary_param_contained_object_id(key, index):
                return index
        return None

    def _join_global_writes(
        self,
        left: dict[str, BindingFact],
        right: dict[str, BindingFact],
    ) -> dict[str, BindingFact]:
        result = dict(left)
        for name, binding in right.items():
            existing = result.get(name)
            result[name] = binding if existing is None else existing.join(binding, max_members=self.max_variant_members)
        return result

    def _join_field_writes(
        self,
        left: dict[tuple[int, str], AbstractValue],
        right: dict[tuple[int, str], AbstractValue],
    ) -> dict[tuple[int, str], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return result

    def _join_index_writes(
        self,
        left: dict[tuple[int, object], AbstractValue],
        right: dict[tuple[int, object], AbstractValue],
    ) -> dict[tuple[int, object], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return result

    def _join_field_index_writes(
        self,
        left: dict[tuple[int, tuple[str, ...], object], AbstractValue],
        right: dict[tuple[int, tuple[str, ...], object], AbstractValue],
    ) -> dict[tuple[int, tuple[str, ...], object], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return result

    def _join_index_field_writes(
        self,
        left: dict[tuple[int, object, tuple[str, ...]], AbstractValue],
        right: dict[tuple[int, object, tuple[str, ...]], AbstractValue],
    ) -> dict[tuple[int, object, tuple[str, ...]], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return result

    def _join_field_index_field_writes(
        self,
        left: dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
        right: dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
    ) -> dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return result

    def _join_return_field_writes(
        self,
        left: dict[tuple[str, str], AbstractValue],
        right: dict[tuple[str, str], AbstractValue],
    ) -> dict[tuple[str, str], AbstractValue]:
        result = dict(left)
        for key, value in right.items():
            existing = result.get(key)
            result[key] = value if existing is None else existing.join(value, max_members=self.max_variant_members)
        return result
