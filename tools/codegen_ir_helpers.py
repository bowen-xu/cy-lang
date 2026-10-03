"""Tooling-only LLVM IR construction helpers.

Migration and diagnostic tools should not keep the production-facing
``cyc.codegen.ir`` shim alive. These helpers expose the small fixture surface
those tools need directly through llvmlite test/tooling objects.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast

import llvmlite.ir as _ir  # pyright: ignore[reportMissingTypeStubs]  # llvmlite 没有随包提供静态类型桩

__all__: list[str] = [
    "create_constant",
    "create_function",
    "create_function_type",
    "create_int_type",
    "create_ir_builder_at",
    "create_pointer_type",
    "create_void_type",
]


def create_int_type(bits: int) -> _ir.IntType:
    """创建 tooling fixture 使用的 LLVM 整数类型。"""

    return cast(_ir.IntType, _ir.IntType(int(bits)))


def create_void_type() -> _ir.VoidType:
    """创建 tooling fixture 使用的 LLVM void 类型。"""

    return _ir.VoidType()


def create_pointer_type(typ: _ir.Type) -> _ir.PointerType:
    """创建指向给定 LLVM 类型的指针类型。"""

    return _ir.PointerType(typ)


def create_function_type(
    ret_type: _ir.Type,
    arg_types: Iterable[_ir.Type] = (),
) -> _ir.FunctionType:
    """创建 tooling fixture 使用的 LLVM 函数类型。"""

    return _ir.FunctionType(ret_type, list(arg_types))


def create_function(
    module: _ir.Module,
    function_type: _ir.FunctionType,
    name: str,
) -> _ir.Function:
    """在 LLVM module 中创建命名函数。"""

    return _ir.Function(module, function_type, name)


def create_ir_builder_at(block: _ir.Block) -> _ir.IRBuilder:
    """在指定基本块的当前位置创建 LLVM IR builder。"""

    return _ir.IRBuilder(block)


def create_constant(typ: _ir.Type, value: object) -> _ir.Constant:
    """使用给定 LLVM 类型和值创建常量。"""

    return _ir.Constant(typ, value)
