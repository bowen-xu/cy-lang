"""编译器函数身份、实例化种类与 capability 元数据。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto

__all__: list[str] = [
    "FunctionCapability",
    "FunctionInstanceKind",
    "FunctionSymbolIdentity",
]


class FunctionCapability(Enum):
    """不依赖最终符号拼写的函数语义 capability。"""

    ENTRYPOINT = auto()
    VARIADIC_PRINT = auto()
    BUILTIN = auto()
    INTERFACE_ABI = auto()


class FunctionInstanceKind(Enum):
    """函数定义或编译期实例化来源。"""

    SOURCE = auto()
    OVERLOAD = auto()
    GENERIC = auto()
    VARARGS = auto()
    KWARGS = auto()
    INTERFACE = auto()
    SYNTHETIC = auto()


@dataclass(slots=True)
class FunctionSymbolIdentity:
    """跨 HIR/MIR/codegen 传播的显式函数身份。"""

    source_name: str
    owner_name: str | None = None
    origin_module: str | None = None
    emitted_name_override: str | None = None
    instance_kind: FunctionInstanceKind = FunctionInstanceKind.SOURCE
    capabilities: set[FunctionCapability] = field(default_factory=set)

    def has(self, capability: FunctionCapability) -> bool:
        """判断函数是否显式声明 capability。"""

        return capability in self.capabilities

    def add(self, capability: FunctionCapability) -> None:
        """在身份构建阶段增加 capability。"""

        self.capabilities.add(capability)
