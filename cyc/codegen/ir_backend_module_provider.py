"""LLVM IR backend module/function/global contract."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendModuleProvider"]


@runtime_checkable
class IRBackendModuleProvider(Protocol):
    """声明 module、function、global 与 symbol metadata 能力。"""

    def module(self, name: str) -> object:
        """创建 module。"""

        ...

    def set_module_triple(self, module: object, triple: str) -> None:
        """设置 module target triple。"""

        ...

    def module_ir(self, module: object) -> str:
        """序列化 module IR。"""

        ...

    def get_global(self, module: object, name: str) -> object:
        """返回必需的 global。"""

        ...

    def find_global(self, module: object, name: str) -> object | None:
        """查找可选 global。"""

        ...

    def function(self, module: object, function_type: object, name: str) -> object:
        """创建 function。"""

        ...

    def global_variable(self, module: object, typ: object, name: str) -> object:
        """创建 global。"""

        ...

    def append_basic_block(self, function: object, name: str) -> object:
        """向 function 追加 basic block。"""

        ...

    def function_args(self, function: object) -> tuple[object, ...]:
        """返回 function arguments。"""

        ...

    def function_arg_types(self, function: object) -> tuple[object, ...]:
        """返回 function 参数类型。"""

        ...

    def function_return_type(self, function: object) -> object:
        """返回 function 返回类型。"""

        ...

    def function_set_personality(self, function: object, personality: object) -> bool:
        """设置 function EH personality。"""

        ...

    def function_add_attribute(self, function: object, attribute: str) -> None:
        """向 function 添加 attribute。"""

        ...

    def set_linkage(self, value: object, linkage: str) -> None:
        """设置 global value linkage。"""

        ...

    def set_global_constant(self, global_value: object, is_constant: bool) -> None:
        """设置 global constant 标记。"""

        ...

    def set_initializer(self, global_value: object, initializer: object) -> None:
        """设置 global initializer。"""

        ...
