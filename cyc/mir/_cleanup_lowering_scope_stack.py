"""Cleanup lowering 的 scope_stack 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

class _CleanupLoweringScopeStack:
    """封装 MIR cleanup 的 scope_stack 阶段。"""

    def _emit_pending_destructors(self):
        """Emit scoped cleanup calls for constructed class values and owned containers."""
        if not self._current_func or not self._current_block:
            return
        self._emit_cleanup_range(0, len(self._cleanup_vars))
        self._cleanup_vars.clear()

    def _enter_scope(self):
        """Mark the current cleanup stack length before entering a new scope."""
        self._scope_stack.append(len(self._cleanup_vars))

    def _leave_scope(self):
        """Emit cleanup calls for values created in the current scope, then pop."""
        if not self._scope_stack or not self._current_block:
            return
        saved_len = self._scope_stack.pop()
        current_len = len(self._cleanup_vars)
        if current_len <= saved_len:
            return
        cleaned_start = getattr(self._current_block, "_cleanup_emitted_start", None)
        if self._current_block.terminator is not None and cleaned_start is not None and cleaned_start <= saved_len:
            del self._cleanup_vars[saved_len:current_len]
            return
        self._emit_cleanup_range(saved_len, current_len)
        del self._cleanup_vars[saved_len:current_len]

    def _loop_info(self, merge_label: str, continue_label: str) -> dict:
        return {
            "merge": merge_label,
            "continue": continue_label,
            "cleanup_start": len(self._cleanup_vars),
        }

    def _emit_control_flow_cleanup(self, loop_info: dict) -> None:
        if not self._current_block:
            return
        start = loop_info.get("cleanup_start", len(self._cleanup_vars))
        end = len(self._cleanup_vars)
        if end <= start:
            return
        self._emit_cleanup_range(start, end)
        previous = getattr(self._current_block, "_cleanup_emitted_start", None)
        self._current_block._cleanup_emitted_start = start if previous is None else min(previous, start)

    def _emit_cleanup_range(self, start: int, end: int):
        for idx in range(end - 1, start - 1, -1):
            kind, var_name, metadata = self._cleanup_vars[idx]
            alloc = self._alloc_for_name(var_name)
            if self._cleanup_owner_moved(kind, alloc):
                continue
            previous_cleanup_context = getattr(self, "_active_cleanup_range_context", None)
            self._active_cleanup_range_context = (start, idx)
            try:
                self._emit_cleanup_entry(kind, var_name, metadata)
            finally:
                self._active_cleanup_range_context = previous_cleanup_context

    def _emit_cleanup_entry(self, kind: str, var_name: str, metadata) -> None:
        if kind == "class":
            if isinstance(metadata, dict) and metadata.get("initialized_flag") is not None:
                self._emit_guarded_class_destructor(var_name, metadata.get("class_name"), metadata["initialized_flag"])
            else:
                self._emit_class_destructor(var_name, metadata)
        elif kind == "variant":
            self._emit_variant_destructor(var_name, metadata)
        elif kind == "tuple":
            self._emit_tuple_destructor(var_name, metadata)
        elif kind in {"list", "dict", "set"}:
            self._emit_container_free(var_name, kind, metadata)
        elif kind == "array":
            self._emit_array_destructor(var_name, metadata)
        elif kind == "callable":
            self._emit_callable_free(var_name, metadata)
        elif kind == "iterator":
            self._emit_iterator_free(var_name, metadata)
        elif kind == "dict_view":
            self._emit_dict_view_free(var_name, metadata)
        elif kind == "type_object_owned_result":
            self._emit_type_object_owned_result_free(var_name)

    def _cleanup_range_has_effect(self, start: int, end: int) -> bool:
        cleanup_vars = getattr(self, "_cleanup_vars", [])
        end = min(end, len(cleanup_vars))
        if end <= start:
            return False
        return any(
            self._cleanup_entry_has_effect(kind, var_name, metadata)
            for kind, var_name, metadata in cleanup_vars[start:end]
        )

    def _cleanup_entry_has_effect(self, kind: str, var_name: str, metadata) -> bool:
        alloc = self._alloc_for_name(var_name)
        if self._cleanup_owner_moved(kind, alloc):
            return False
        if kind == "class":
            cls_name = metadata.get("class_name") if isinstance(metadata, dict) else metadata
            if cls_name is None:
                return False
            return self._class_has_cleanup_effect(cls_name)
        return kind in {
            "variant",
            "tuple",
            "list",
            "dict",
            "set",
            "array",
            "callable",
            "iterator",
            "dict_view",
            "type_object_owned_result",
        }

    def _cleanup_owner_moved(self, kind: str, alloc) -> bool:
        if alloc is None:
            return False
        if kind == "list":
            return bool(getattr(alloc, "_list_moved", False))
        if kind == "dict":
            return bool(getattr(alloc, "_dict_moved", False))
        if kind == "set":
            return bool(getattr(alloc, "_set_moved", False))
        if kind == "array":
            return bool(getattr(alloc, "_array_moved", False))
        if kind == "callable":
            return bool(getattr(alloc, "_callable_env_moved", False))
        if kind == "tuple":
            return bool(getattr(alloc, "_tuple_env_moved", False))
        if kind == "variant":
            return bool(getattr(alloc, "_variant_moved", False))
        return False
