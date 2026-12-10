"""声明 LLVM IR backend 可选支持的 DWARF 调试信息构造协议。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendDebugInfoProvider"]


@runtime_checkable
class IRBackendDebugInfoProvider(Protocol):
    """声明封装 ``llvm::DIBuilder`` 的窄 opaque DWARF 元数据能力。"""

    def debug_builder_create(
        self,
        module: object,
        filename: str,
        directory: str,
        producer: str = "cyc",
        *,
        is_optimized: bool = False,
    ) -> object:
        """为目标 module 创建 DWARF 调试构造器与根编译单元。"""

        ...

    def debug_builder_finalize(self, debug_builder: object) -> None:
        """在序列化或编译 module 前封口 DIBuilder 元数据图。"""

        ...

    def debug_default_file(self, debug_builder: object) -> object:
        """返回编译单元默认源文件对应的 ``DIFile`` scope。"""

        ...

    def debug_file(
        self,
        debug_builder: object,
        filename: str,
        directory: str,
    ) -> object:
        """为指定源文件路径创建 ``DIFile`` scope。"""

        ...

    def debug_basic_type(
        self,
        debug_builder: object,
        name: str,
        size_in_bits: int,
        dwarf_encoding: int,
    ) -> object:
        """创建基础标量 ``DIBasicType``。"""

        ...

    def debug_pointer_type(
        self,
        debug_builder: object,
        pointee_type: object | None,
        name: str = "",
    ) -> object:
        """创建指针 ``DIDerivedType``；pointee 为空时表示 ``void*``。"""

        ...

    def debug_array_type(
        self,
        debug_builder: object,
        element_type: object,
        element_count: int,
        ir_array_type: object,
    ) -> object:
        """按照 LLVM DataLayout 创建定长数组 ``DICompositeType``。"""

        ...

    def debug_struct_type(
        self,
        debug_builder: object,
        file_scope: object,
        name: str,
        line: int,
        ir_struct_type: object,
        member_names: Sequence[str],
        member_types: Sequence[object],
    ) -> object:
        """按照 LLVM StructLayout 精确偏移创建结构体 ``DICompositeType``。"""

        ...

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
    ) -> object:
        """创建并挂载函数 ``DISubprogram``，返回其局部词法 scope。"""

        ...

    def builder_set_debug_location(
        self,
        builder: object,
        local_scope: object,
        line: int,
        column: int,
    ) -> None:
        """设置 IRBuilder 当前指令源码位置；``line=0`` 表示编译器合成指令。"""

        ...

    def builder_clear_debug_location(self, builder: object) -> None:
        """清空 IRBuilder 当前挂载的调试位置。"""

        ...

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

        ...
