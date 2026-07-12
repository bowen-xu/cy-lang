"""EngineSummaries 职责的第 1 个有界实现分片。"""

from __future__ import annotations

__all__: list[str] = []

from typeflow._engine_model import (
    AbstractValue,
    Expr,
    FunctionSummary,
    Literal,
    TypeEnv,
    replace,
)

class _EngineSummariesPart01:
    """保持原 TypeFlowEngine 私有方法契约的内聚分片。"""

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
