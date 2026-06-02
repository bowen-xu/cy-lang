"""Shared LLVM helpers for builtin container runtime calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirPrimitiveType, PrimitiveKind


class ContainerRuntimeUtilsMixin:
    """Shared utilities used by list/dict/set runtime codegen."""

    def _emit_temp_ptr(self, value: ll.Value, target_type: ll.Type, name: str) -> ll.Value:
        if hasattr(value.type, "pointee") and str(value.type.pointee) == str(target_type):
            value = self._builder.load(value, name=name + "_value")
        if value.type != target_type:
            value = self._coerce_value_to_type(value, target_type)
        slot = self._builder.alloca(target_type, name=name + "_tmp")
        self._builder.store(value, slot)
        return self._builder.bitcast(slot, ll.PointerType(self._int8), name=name)

    def _coerce_index_to_i64(self, value: ll.Value) -> ll.Value:
        if isinstance(value.type, ll.IntType) and value.type.width != self._int64.width:
            return self._coerce_value_to_type(value, self._int64)
        return value

    def _bool_from_i64(self, value: ll.Value, name: str) -> ll.Value:
        return self._builder.icmp_unsigned("!=", value, ll.Constant(self._int64, 0), name=name.strip("%") + "_bool")

    def _hash_key_kind(self, hir_type) -> int:
        if isinstance(hir_type, HirPrimitiveType) and hir_type.kind == PrimitiveKind.STR:
            return 1
        return 0
