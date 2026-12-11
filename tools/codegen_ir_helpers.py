"""Tooling-only LLVM IR construction helpers.

Migration and diagnostic tools should not keep the production-facing
``cyc.codegen.ir`` shim alive. These helpers expose the small fixture surface
those tools need directly through llvmlite test/tooling objects.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast

import llvmlite.ir as _ir  # pyright: ignore[reportMissingTypeStubs]  # llvmlite ships without static type stubs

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
    """Create an LLVM integer type for tooling fixtures."""

    return cast(_ir.IntType, _ir.IntType(int(bits)))


def create_void_type() -> _ir.VoidType:
    """Create the LLVM void type for tooling fixtures."""

    return _ir.VoidType()


def create_pointer_type(typ: _ir.Type) -> _ir.PointerType:
    """Create a pointer type to the given LLVM type."""

    return _ir.PointerType(typ)


def create_function_type(
    ret_type: _ir.Type,
    arg_types: Iterable[_ir.Type] = (),
) -> _ir.FunctionType:
    """Create an LLVM function type used by tooling fixtures."""

    return _ir.FunctionType(ret_type, list(arg_types))


def create_function(
    module: _ir.Module,
    function_type: _ir.FunctionType,
    name: str,
) -> _ir.Function:
    """Create a named function in an LLVM module."""

    return _ir.Function(module, function_type, name)


def create_ir_builder_at(block: _ir.Block) -> _ir.IRBuilder:
    """Create an LLVM IR builder positioned at the given basic block."""

    return _ir.IRBuilder(block)


def create_constant(typ: _ir.Type, value: object) -> _ir.Constant:
    """Create a constant with the given LLVM type and value."""

    return _ir.Constant(typ, value)
