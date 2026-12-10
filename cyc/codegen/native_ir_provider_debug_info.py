"""实现 native IR provider 的 DWARF ``DIBuilder`` 元数据构造职责。"""

from __future__ import annotations

import ctypes
from collections.abc import Sequence

from cyc.codegen.native_ir_provider_handles import (
    NativeIRHandle,
    native_ir_pointer,
)
from cyc.codegen.native_ir_provider_host import NativeIRProviderHost

__all__: list[str] = ["NativeIRProviderDebugInfoMixin"]


def _optional_pointer(value: object | None) -> object:
    """将可选 handle 转换为 C ABI 可空指针。"""

    if value is None:
        return ctypes.c_void_p(0)
    return native_ir_pointer(value)


def _pointer_array(values: Sequence[object]) -> object | None:
    """将 handle 序列转换为 C ABI ``void**`` 指针数组。"""

    if not values:
        return None
    array_type = ctypes.c_void_p * len(values)
    return array_type(*(native_ir_pointer(value) for value in values))


class NativeIRProviderDebugInfoMixin(NativeIRProviderHost):
    """通过 ``lljit`` 窄 C ABI 提供 DWARF 编译单元、类型、位置与变量声明能力。"""

    def debug_builder_create(
        self,
        module: object,
        filename: str,
        directory: str,
        producer: str = "cyc",
        *,
        is_optimized: bool = False,
    ) -> NativeIRHandle:
        """为目标 module 创建 DWARF 调试构造器与根编译单元。"""

        return self.native_call_handle(
            "lljit_cy_ir_debug_builder_create",
            native_ir_pointer(module),
            filename.encode("utf-8"),
            directory.encode("utf-8"),
            producer.encode("utf-8"),
            int(is_optimized),
            kind="debug_builder",
            class_names=("DIBuilder",),
        )

    def debug_builder_finalize(self, debug_builder: object) -> None:
        """封口当前 module 的 ``DIBuilder`` 元数据图。"""

        self.native_call_status(
            "lljit_cy_ir_debug_builder_finalize",
            native_ir_pointer(debug_builder),
        )

    def debug_default_file(self, debug_builder: object) -> NativeIRHandle:
        """返回编译单元默认源文件对应的 ``DIFile`` scope。"""

        return self.native_call_handle(
            "lljit_cy_ir_debug_default_file",
            native_ir_pointer(debug_builder),
            kind="di_scope",
            class_names=("DIFile", "DIScope"),
        )

    def debug_file(
        self,
        debug_builder: object,
        filename: str,
        directory: str,
    ) -> NativeIRHandle:
        """为指定源文件路径创建 ``DIFile`` scope。"""

        return self.native_call_handle(
            "lljit_cy_ir_debug_file",
            native_ir_pointer(debug_builder),
            filename.encode("utf-8"),
            directory.encode("utf-8"),
            kind="di_scope",
            class_names=("DIFile", "DIScope"),
        )

    def debug_basic_type(
        self,
        debug_builder: object,
        name: str,
        size_in_bits: int,
        dwarf_encoding: int,
    ) -> NativeIRHandle:
        """创建基础标量 ``DIBasicType``。"""

        return self.native_call_handle(
            "lljit_cy_ir_debug_basic_type",
            native_ir_pointer(debug_builder),
            name.encode("utf-8"),
            int(size_in_bits),
            int(dwarf_encoding),
            kind="di_type",
            class_names=("DIBasicType", "DIType"),
        )

    def debug_pointer_type(
        self,
        debug_builder: object,
        pointee_type: object | None,
        name: str = "",
    ) -> NativeIRHandle:
        """创建指针 ``DIDerivedType``；pointee 为空时表示 ``void*``。"""

        return self.native_call_handle(
            "lljit_cy_ir_debug_pointer_type",
            native_ir_pointer(debug_builder),
            _optional_pointer(pointee_type),
            name.encode("utf-8"),
            kind="di_type",
            class_names=("DIDerivedType", "DIType"),
        )

    def debug_array_type(
        self,
        debug_builder: object,
        element_type: object,
        element_count: int,
        ir_array_type: object,
    ) -> NativeIRHandle:
        """按照 LLVM DataLayout 创建定长数组 ``DICompositeType``。"""

        return self.native_call_handle(
            "lljit_cy_ir_debug_array_type",
            native_ir_pointer(debug_builder),
            native_ir_pointer(element_type),
            int(element_count),
            native_ir_pointer(ir_array_type),
            kind="di_type",
            class_names=("DICompositeType", "DIType"),
        )

    def debug_struct_type(
        self,
        debug_builder: object,
        file_scope: object,
        name: str,
        line: int,
        ir_struct_type: object,
        member_names: Sequence[str],
        member_types: Sequence[object],
    ) -> NativeIRHandle:
        """按照 LLVM StructLayout 精确偏移创建结构体 ``DICompositeType``。"""

        names_tuple = tuple(member_names)
        types_tuple = tuple(member_types)
        if len(names_tuple) != len(types_tuple):
            raise ValueError("DWARF struct member_names and member_types length mismatch")
        encoded_names = [item.encode("utf-8") for item in names_tuple]
        c_names: object | None = None
        if encoded_names:
            c_name_array = ctypes.c_char_p * len(encoded_names)
            c_names = c_name_array(*encoded_names)
        return self.native_call_handle(
            "lljit_cy_ir_debug_struct_type",
            native_ir_pointer(debug_builder),
            native_ir_pointer(file_scope),
            name.encode("utf-8"),
            int(line),
            native_ir_pointer(ir_struct_type),
            c_names,
            _pointer_array(types_tuple),
            len(types_tuple),
            kind="di_type",
            class_names=("DICompositeType", "DIType"),
        )

    def debug_function(
        self,
        debug_builder: object,
        file_scope: object,
        function_value: object,
        name: str,
        linkage_name: str,
        line: int,
        scope_line: int,
        return_type: object | None,
        param_types: Sequence[object],
        *,
        is_local_to_unit: bool = False,
        is_optimized: bool = False,
    ) -> NativeIRHandle:
        """创建并挂载函数 ``DISubprogram``，返回其局部词法 scope。"""

        params_tuple = tuple(param_types)
        return self.native_call_handle(
            "lljit_cy_ir_debug_function",
            native_ir_pointer(debug_builder),
            native_ir_pointer(file_scope),
            native_ir_pointer(function_value),
            name.encode("utf-8"),
            linkage_name.encode("utf-8"),
            int(line),
            int(scope_line),
            _optional_pointer(return_type),
            _pointer_array(params_tuple),
            len(params_tuple),
            int(is_local_to_unit),
            int(is_optimized),
            kind="di_scope",
            class_names=("DISubprogram", "DILocalScope", "DIScope"),
        )

    def builder_set_debug_location(
        self,
        builder: object,
        local_scope: object,
        line: int,
        column: int,
    ) -> None:
        """设置 IRBuilder 当前指令源码位置；``line=0`` 表示编译器合成指令。"""

        self.native_call_status(
            "lljit_cy_ir_builder_set_debug_location",
            native_ir_pointer(builder),
            native_ir_pointer(local_scope),
            int(line),
            int(column),
        )

    def builder_clear_debug_location(self, builder: object) -> None:
        """清空 IRBuilder 当前挂载的调试位置。"""

        self.native_call_status(
            "lljit_cy_ir_builder_clear_debug_location",
            native_ir_pointer(builder),
        )

    def debug_declare_local(
        self,
        debug_builder: object,
        local_scope: object,
        file_scope: object,
        storage_value: object,
        insert_block: object,
        name: str,
        line: int,
        var_type: object,
        *,
        arg_index_1based: int = 0,
    ) -> None:
        """在指定基本块末尾为局部或参数栈槽插入 DWARF 变量位置声明。"""

        self.native_call_status(
            "lljit_cy_ir_debug_declare_local",
            native_ir_pointer(debug_builder),
            native_ir_pointer(local_scope),
            native_ir_pointer(file_scope),
            native_ir_pointer(storage_value),
            native_ir_pointer(insert_block),
            name.encode("utf-8"),
            int(line),
            int(arg_index_1based),
            native_ir_pointer(var_type),
        )
