"""Temporary LLVM IR builder shim for Python codegen.

This module is a compatibility boundary, not a new public IR builder. It keeps
the legacy factory names available without loading the llvmlite-backed provider
until one of those factories is actually called. The final C++ compiler should
use LLVM's native C++ IRBuilder directly.
"""

from __future__ import annotations

from collections.abc import Sequence

from cyc.codegen.ir_backend_provider import IRBackendProvider
from cyc.codegen.ir_migration_manifest import (
    IR_BUILDER_LEGACY_EXPORTS,
    IR_BUILDER_MIGRATION_GROUPS,
    IR_BUILDER_MIGRATION_TARGETS,
)

_legacy_provider_cache: IRBackendProvider | None = None

__all__: list[str] = [
    "IR_BUILDER_LEGACY_EXPORTS",
    "IR_BUILDER_MIGRATION_GROUPS",
    "IR_BUILDER_MIGRATION_TARGETS",
    "create_array_type",
    "create_constant",
    "create_double_type",
    "create_float_type",
    "create_function",
    "create_function_type",
    "create_global_variable",
    "create_int_type",
    "create_ir_builder_at",
    "create_literal_struct_type",
    "create_module",
    "create_pointer_type",
    "create_void_type",
]


def __dir__() -> list[str]:
    return sorted(__all__)


def _legacy_provider() -> IRBackendProvider:
    global _legacy_provider_cache
    provider = _legacy_provider_cache
    if provider is None:
        from cyc.codegen.ir_backend_registry import create_default_ir_backend_provider

        provider = create_default_ir_backend_provider()
        _legacy_provider_cache = provider
    return provider


def create_int_type(bits: int) -> object:
    """创建指定位宽的 LLVM 整数类型。"""

    return _legacy_provider().int_type(bits)


def create_float_type() -> object:
    """创建 LLVM 单精度浮点类型。"""

    return _legacy_provider().float_type()


def create_double_type() -> object:
    """创建 LLVM 双精度浮点类型。"""

    return _legacy_provider().double_type()


def create_void_type() -> object:
    """创建 LLVM void 类型。"""

    return _legacy_provider().void_type()


def create_pointer_type(typ: object) -> object:
    """创建指向给定类型的 LLVM pointer 类型。"""

    return _legacy_provider().pointer_type(typ)


def create_array_type(element_type: object, count: int) -> object:
    """创建固定长度的 LLVM array 类型。"""

    return _legacy_provider().array_type(element_type, count)


def create_literal_struct_type(element_types: Sequence[object]) -> object:
    """创建由给定元素组成的 LLVM literal struct 类型。"""

    return _legacy_provider().literal_struct_type(element_types)


def create_function_type(
    ret_type: object,
    arg_types: Sequence[object] = (),
) -> object:
    """创建非 variadic LLVM function 类型。"""

    return _legacy_provider().function_type(ret_type, arg_types)


def create_module(name: str) -> object:
    """创建 LLVM module。"""

    return _legacy_provider().module(name)


def create_function(module: object, function_type: object, name: str) -> object:
    """在 module 中创建 LLVM function。"""

    return _legacy_provider().function(module, function_type, name)


def create_global_variable(module: object, typ: object, name: str) -> object:
    """在 module 中创建 LLVM global variable。"""

    return _legacy_provider().global_variable(module, typ, name)


def create_ir_builder_at(block: object) -> object:
    """创建定位到指定 basic block 的 IR builder。"""

    return _legacy_provider().builder_at(block)


def create_constant(typ: object, value: object) -> object:
    """创建给定 LLVM 类型的常量。"""

    return _legacy_provider().constant(typ, value)
