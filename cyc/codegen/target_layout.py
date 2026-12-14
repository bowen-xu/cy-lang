"""Compute runtime object sizes using the target LLVM layout."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol, cast

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike

__all__: list[str] = ["target_storage_align", "target_storage_size"]


class _TargetLayoutHost(Protocol):
    """Minimal provider capability required to emit target layout expressions."""

    _int8: object
    _int64: object

    def _ptr_to(self, typ: object) -> object: ...
    def _null(self, typ: object) -> object: ...
    def _const_i32(self, value: int) -> object: ...
    def _const_i64(self, value: int) -> object: ...
    def _gep(
        self, pointer: object, indices: Iterable[object], *, name: str = ""
    ) -> object: ...
    def _ptrtoint(
        self, value: object, target_type: object, *, name: str = ""
    ) -> object: ...


class _TargetAlignLayoutHost(_TargetLayoutHost, Protocol):
    """Extend layout capabilities with anonymous probe struct construction."""

    def _struct_type(self, elements: list[object]) -> object: ...


class _TargetAlignHelper(_TargetAlignLayoutHost, Protocol):
    """Compute target ABI alignment inside the layout host hierarchy."""

    def storage_align(self, value_type: object) -> ContainerIRValueLike:
        """Emit target ABI alignment for ``value_type`` via a ``{ i8, T }`` probe."""

        probe_type = self._struct_type([self._int8, value_type])
        pointer = self._null(self._ptr_to(probe_type))
        field_ptr = self._gep(
            pointer,
            [self._const_i32(0), self._const_i32(1)],
        )
        align = self._ptrtoint(field_ptr, self._int64)
        return cast(ContainerIRValueLike, align)


def target_storage_size(
    host: _TargetLayoutHost, value_type: object
) -> ContainerIRValueLike:
    """Emit the actual allocation stride for one element of the target type.

    Args:
        host: Codegen host providing target LLVM layout instructions.
        value_type: LLVM type whose storage stride is computed.

    Returns:
        LLVM integer value in bytes.
    """
    # Reuse LLVM provider layout operations through a narrow host contract.
    pointer_type = host._ptr_to(value_type)  # pyright: ignore[reportPrivateUsage]  # layout host contract
    pointer = host._null(pointer_type)  # pyright: ignore[reportPrivateUsage]  # layout host contract
    one = host._const_i64(1)  # pyright: ignore[reportPrivateUsage]  # layout host contract
    end = host._gep(pointer, [one])  # pyright: ignore[reportPrivateUsage]  # layout host contract
    int_type = host._int64  # pyright: ignore[reportPrivateUsage]  # layout host contract
    size = host._ptrtoint(end, int_type)  # pyright: ignore[reportPrivateUsage]  # layout host contract
    return cast(ContainerIRValueLike, size)


def target_storage_align(
    host: _TargetAlignLayoutHost, value_type: object
) -> ContainerIRValueLike:
    """Emit the ABI alignment in bytes for one element of ``value_type``.

    Uses a ``{ i8, T }`` probe struct so LLVM's target DataLayout computes the
    exact byte offset required to align ``T`` after a single byte.
    """

    return _TargetAlignHelper.storage_align(cast(_TargetAlignHelper, host), value_type)
