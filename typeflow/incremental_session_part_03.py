"""TypeFlowIncrementalSession 的第 3 个有界职责分片。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

__all__: list[str] = [
    "TypeFlowIncrementalSessionPart03",
]

from typeflow.functions import ModuleDef, module_import_dependencies
from typeflow.incremental import (
    hashable,
)


class TypeFlowIncrementalSessionPart03:
    """保留原协作类方法契约的内部实现分片。"""

    def _function_summary_signature(self, summary: Any) -> object:
        return (
            summary.key,
            summary.status,
            summary.iterations,
            self._value_signature(summary.return_value),
            summary.return_param,
            summary.return_param_contained,
            summary.return_param_field,
            summary.return_param_field_path,
            summary.return_param_field_index,
            summary.return_param_field_index_param,
            summary.return_param_field_index_param_field,
            summary.return_param_field_index_field,
            summary.return_param_contained_field,
            summary.return_param_index,
            summary.return_param_index_param,
            summary.return_param_index_param_field,
            summary.return_param_index_field,
            summary.return_deref_param,
            summary.param_names,
            summary.effects,
            self._binding_map_signature(summary.global_writes),
            self._binding_map_signature(summary.maybe_global_writes),
            self._binding_map_signature(summary.captured_writes),
            self._value_map_signature(summary.param_field_writes),
            self._value_map_signature(summary.maybe_param_field_writes),
            self._value_map_signature(summary.param_index_writes),
            self._value_map_signature(summary.maybe_param_index_writes),
            self._value_map_signature(summary.param_field_index_writes),
            self._value_map_signature(summary.maybe_param_field_index_writes),
            self._value_map_signature(summary.param_index_field_writes),
            self._value_map_signature(summary.maybe_param_index_field_writes),
            self._value_map_signature(summary.param_field_index_field_writes),
            self._value_map_signature(summary.maybe_param_field_index_field_writes),
            self._value_map_signature(summary.param_contained_field_writes),
            self._value_map_signature(summary.maybe_param_contained_field_writes),
            self._value_map_signature(summary.return_field_writes),
            self._value_map_signature(summary.maybe_return_field_writes),
            self._stable_set_signature(summary.param_deletes),
            self._stable_set_signature(summary.maybe_param_deletes),
            self._stable_set_signature(summary.param_field_deletes),
            self._stable_set_signature(summary.param_index_deletes),
            self._stable_set_signature(summary.param_field_index_deletes),
            self._stable_set_signature(summary.param_index_field_deletes),
            self._stable_set_signature(summary.param_field_index_field_deletes),
            self._stable_set_signature(summary.maybe_param_field_deletes),
            self._stable_set_signature(summary.maybe_param_index_deletes),
            self._stable_set_signature(summary.maybe_param_field_index_deletes),
            self._stable_set_signature(summary.maybe_param_index_field_deletes),
            self._stable_set_signature(summary.maybe_param_field_index_field_deletes),
        )

    def _binding_signature(self, binding: Any) -> object:
        return (
            binding.name,
            binding.declared_type,
            binding.storage_type,
            self._value_signature(binding.value),
            binding.scope,
            binding.initialized,
            binding.escaped,
            binding.value_escaped,
            tuple(sorted(binding.escaped_local_ref_targets)),
            binding.deleted,
            binding.moved,
            binding.version,
        )

    def _value_signature(self, value: Any) -> object:
        return (
            value.type_set,
            value.storage_type,
            value.current_type,
            self._stable_set_signature(value.object_ids),
            self._stable_set_signature(value.contained_object_ids),
            self._stable_set_signature(value.ref_targets),
            self._stable_set_signature(value.borrow_targets),
            self._stable_set_signature(value.lvalue_targets),
            self._stable_set_signature(value.local_ref_targets),
            self._stable_set_signature(value.param_ref_targets),
            self._stable_set_signature(value.callable_ids),
            value.lazy_iterator_effects,
            value.const_value
            if hashable(value.const_value)
            else repr(value.const_value),
            value.variant,
            value.certainty,
        )

    def _replace_reverse_import_edges(
        self,
        module_name: str,
        old_imports: Iterable[str],
        new_imports: Iterable[str],
    ) -> None:
        for imported in old_imports:
            dependents = self._reverse_imports.get(imported)
            if dependents is None:
                continue
            dependents.discard(module_name)
            if not dependents:
                self._reverse_imports.pop(imported, None)
        for imported in new_imports:
            self._reverse_imports.setdefault(imported, set()).add(module_name)

    def _reachable_revisions(self, module_name: str) -> dict[str, int]:
        result: dict[str, int] = {}
        worklist = [module_name]
        while worklist:
            current = worklist.pop()
            if current in result:
                continue
            if current not in self._modules:
                continue
            result[current] = self._revisions.get(current, 0)
            worklist.extend(reversed(self._module_dependencies(self._modules[current])))
        return dict(sorted(result.items()))

    def _module_dependencies(self, module: ModuleDef) -> tuple[str, ...]:
        return module_import_dependencies(
            module,
            self._modules,
            include_symbol_prefix_candidates=True,
        )
