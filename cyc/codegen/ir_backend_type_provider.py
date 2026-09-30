"""LLVM IR backend type construction contract."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendTypeProvider"]


@runtime_checkable
class IRBackendTypeProvider(Protocol):
    """声明 producer 的类型构造与类型形状查询能力。"""

    def is_backend_instance(self, value: object, class_name: str) -> bool:
        """判断 opaque handle 是否属于指定 backend 类别。"""

        ...

    def int_type(self, bits: int) -> object:
        """创建整数类型。"""

        ...

    def float_type(self) -> object:
        """创建单精度浮点类型。"""

        ...

    def double_type(self) -> object:
        """创建双精度浮点类型。"""

        ...

    def void_type(self) -> object:
        """创建 void 类型。"""

        ...

    def pointer_type(self, typ: object) -> object:
        """创建 opaque pointer 类型。"""

        ...

    def array_type(self, element_type: object, count: int) -> object:
        """创建固定长度 array 类型。"""

        ...

    def literal_struct_type(self, element_types: Sequence[object]) -> object:
        """创建 literal struct 类型。"""

        ...

    def function_type(
        self,
        return_type: object,
        argument_types: Sequence[object] = (),
    ) -> object:
        """创建非 variadic function 类型。"""

        ...

    def function_type_arg_types(self, function_type: object) -> tuple[object, ...]:
        """返回 function type 的参数类型。"""

        ...

    def function_type_return_type(self, function_type: object) -> object:
        """返回 function type 的返回类型。"""

        ...
