"""Native IR provider 的 memory_and_aggregates capability 分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.native_ir_provider import (
    ctypes,
)

class _NativeIrProviderMemoryAndAggregates01:
    """封装 memory_and_aggregates 相关的 native provider 适配。"""

    def builder_alloca(self, builder, typ, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_alloca,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(typ.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_load(self, builder, ptr, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_load,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(ptr.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_store(self, builder, value, ptr):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_store,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(ptr.ptr),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_bitcast(self, builder, value, target_type, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_bitcast,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            ctypes.c_void_p(target_type.ptr),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_gep(self, builder, value, indices, name: str = ""):
        index_values = tuple(indices)
        array = None
        if index_values:
            array_type = ctypes.c_void_p * len(index_values)
            array = array_type(*(ctypes.c_void_p(index.ptr) for index in index_values))
        return self._call_handle(
            self._native.lljit_cy_ir_builder_gep,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(value.ptr),
            array,
            len(index_values),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_extract_value(self, builder, aggregate, index, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_extract_value,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(aggregate.ptr),
            int(index),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )

    def builder_insert_value(self, builder, aggregate, value, index, name: str = ""):
        return self._call_handle(
            self._native.lljit_cy_ir_builder_insert_value,
            ctypes.c_void_p(builder.ptr),
            ctypes.c_void_p(aggregate.ptr),
            ctypes.c_void_p(value.ptr),
            int(index),
            str(name).encode("utf-8"),
            kind="value",
            class_names=("Instruction", "Value"),
        )
