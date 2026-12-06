"""编译器函数身份、实例化种类与 capability 元数据。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Protocol

__all__: list[str] = [
    "FunctionCapability",
    "FunctionInstanceKind",
    "FunctionSymbolIdentity",
    "FunctionSymbolOwner",
    "function_abi_symbol_name",
    "function_owner_symbol_name",
    "set_function_owner",
    "set_function_source_name",
]


class FunctionSymbolOwner(Protocol):
    """符号身份 helper 所需的最小函数节点契约。"""

    name: str
    source_name: str
    symbol_identity: FunctionSymbolIdentity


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
    grounding_module: str | None = None
    emitted_name_override: str | None = None
    inline_name_prefix: str | None = None
    abi_name_override: str | None = None
    instance_kind: FunctionInstanceKind = FunctionInstanceKind.SOURCE
    capabilities: set[FunctionCapability] = field(default_factory=set)

    def has(self, capability: FunctionCapability) -> bool:
        """判断函数是否显式声明 capability。"""

        return capability in self.capabilities

    def add(self, capability: FunctionCapability) -> None:
        """在身份构建阶段增加 capability。"""

        self.capabilities.add(capability)


def set_function_source_name(
    function: FunctionSymbolOwner,
    source_name: str,
) -> None:
    """同步更新函数的源码名称及其稳定身份。"""

    function.source_name = source_name
    function.symbol_identity.source_name = source_name


def set_function_owner(
    function: FunctionSymbolOwner,
    owner_name: str,
    *,
    owner_qualified_name: str | None = None,
) -> None:
    """登记 owner，并可显式指定已经确定的 owner-qualified 名称。"""

    function.symbol_identity.owner_name = owner_name
    function.symbol_identity.emitted_name_override = owner_qualified_name


def function_owner_symbol_name(
    function: FunctionSymbolOwner,
    *,
    fallback_owner_name: str | None = None,
) -> str:
    """根据显式身份编码类成员符号，不反向解析现有字符串。"""

    identity = function.symbol_identity
    if identity.emitted_name_override is not None:
        return identity.emitted_name_override
    owner_name = identity.owner_name or fallback_owner_name
    if owner_name is None:
        return function.name
    return f"{owner_name}__{function.name}"


def function_abi_symbol_name(
    function: FunctionSymbolOwner,
    *,
    fallback_owner_name: str | None = None,
    origin_module: str | None = None,
    current_module: str | None = None,
    externalize_imported: bool = False,
) -> str:
    """编码函数 ABI 名称；origin 前缀只由 provenance 决定。"""

    if function.symbol_identity.abi_name_override is not None:
        return function.symbol_identity.abi_name_override
    base_name = function_owner_symbol_name(
        function,
        fallback_owner_name=fallback_owner_name,
    )
    if not externalize_imported and function.symbol_identity.inline_name_prefix:
        return f"{function.symbol_identity.inline_name_prefix}{base_name}"
    if (
        not externalize_imported
        or origin_module is None
        or origin_module == current_module
    ):
        return base_name
    return f"{origin_module}__{base_name}"
