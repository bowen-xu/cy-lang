"""定义 vref wrapper lowering 的 witness slot 与 provider IR 契约。"""

from __future__ import annotations

from typing import Protocol, cast

from cyc import vref_abi
from cyc.hir.nodes import HirParam, HirType

__all__: list[str] = [
    "VrefIRFunctionLike",
    "VrefIRValueLike",
    "VrefInterfaceSlotKey",
    "ir_literal_struct_element_types",
    "ir_pointer_pointee_type",
    "ir_value_type",
    "vref_parameter_declared_type",
    "vref_unimplemented_symbol",
    "vref_wrapper_symbol",
]

type VrefInterfaceSlotKey = tuple[str, str, tuple[str, ...], str]


class VrefIRValueLike(Protocol):
    """声明 vref wrapper emitter 消费的 backend value 最小接口。"""

    type: object
    name: str


class VrefIRFunctionLike(VrefIRValueLike, Protocol):
    """声明可缓存和调用的 backend function value。"""


class _VrefIRLiteralStructTypeLike(Protocol):
    """声明 tuple ABI 转换读取的 literal struct element 类型。"""

    elements: tuple[object, ...]


class _VrefIRPointerTypeLike(Protocol):
    """声明 non-opaque class pointer 转换读取的 pointee 类型。"""

    pointee: object


class _VrefWrapperSymbolBuilder(Protocol):
    """声明共享 vref ABI wrapper symbol builder 的类型边界。"""

    def __call__(
        self,
        *,
        actual_name: str,
        owner_name: str,
        method_name: str,
        clean: bool,
        slot_key: VrefInterfaceSlotKey | None,
    ) -> str: ...


class _VrefUnimplementedSymbolBuilder(Protocol):
    """声明共享 vref ABI missing-witness symbol builder 的类型边界。"""

    def __call__(
        self,
        *,
        actual_name: str,
        owner_name: str,
        source_name: str,
        method_name: str,
        clean: bool,
        slot_key: VrefInterfaceSlotKey | None,
    ) -> str: ...


def ir_value_type(value: VrefIRValueLike) -> object:
    """返回 backend value 的 LLVM 类型句柄。"""

    return value.type


def ir_literal_struct_element_types(typ: object) -> tuple[object, ...]:
    """返回已由 provider 确认为 literal struct 的元素类型。"""

    return cast(_VrefIRLiteralStructTypeLike, typ).elements


def ir_pointer_pointee_type(typ: object) -> object:
    """返回已由 provider 确认为 pointer 的 pointee 类型。"""

    return cast(_VrefIRPointerTypeLike, typ).pointee


def vref_parameter_declared_type(parameter: HirParam) -> HirType | None:
    """返回 vref interface 参数的声明类型或已解析类型。"""

    return parameter.type_annotation or parameter.resolved_type


def vref_wrapper_symbol(
    *,
    actual_name: str,
    owner_name: str,
    method_name: str,
    clean: bool,
    slot_key: VrefInterfaceSlotKey | None,
) -> str:
    """构造 overload-safe 的 vref clean wrapper ABI symbol。"""

    builder = cast(
        _VrefWrapperSymbolBuilder,
        cast(object, vref_abi.vref_wrapper_symbol),
    )
    return builder(
        actual_name=actual_name,
        owner_name=owner_name,
        method_name=method_name,
        clean=clean,
        slot_key=slot_key,
    )


def vref_unimplemented_symbol(
    *,
    actual_name: str,
    owner_name: str,
    source_name: str,
    method_name: str,
    clean: bool,
    slot_key: VrefInterfaceSlotKey | None,
) -> str:
    """构造 overload-safe 的缺失 vref witness ABI symbol。"""

    builder = cast(
        _VrefUnimplementedSymbolBuilder,
        cast(object, vref_abi.vref_unimplemented_symbol),
    )
    return builder(
        actual_name=actual_name,
        owner_name=owner_name,
        source_name=source_name,
        method_name=method_name,
        clean=clean,
        slot_key=slot_key,
    )
