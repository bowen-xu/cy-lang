"""Define handles, errors, and owner capabilities for the native IR provider."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, override

from cyc.codegen.ir_backend_provider import IRBackendBuilderProvider
from cyc.codegen.native_ir_provider_contracts import NativeIRKind

__all__: list[str] = [
    "UNKNOWN_CONSTANT_VALUE",
    "NativeIRCatchClause",
    "NativeIRHandle",
    "NativeIRHandleOwner",
    "NativeIRMetadataUnavailableError",
    "NativeIRProviderNotImplementedError",
    "native_ir_pointer",
    "require_native_ir_handle",
]


UNKNOWN_CONSTANT_VALUE: object = object()


class NativeIRProviderNotImplementedError(NotImplementedError):
    """Indicate that the native provider does not yet support the requested value construction."""


class NativeIRMetadataUnavailableError(LookupError):
    """Indicate that a valid native handle lacks the requested optional type metadata."""


class NativeIRHandleOwner(IRBackendBuilderProvider, Protocol):
    """Declare the minimal contract used when a handle calls back into its provider."""

    def value_name(self, value: NativeIRHandle) -> str:
        """Return the value name."""

        ...

    def set_value_name(self, value: NativeIRHandle, name: str) -> None:
        """Update the value name."""

        ...

    def function_is_declaration(self, value: NativeIRHandle) -> bool:
        """Return whether the function is a declaration."""

        ...

    def value_type(self, value: NativeIRHandle) -> NativeIRHandle:
        """Return the value type."""

        ...

    def type_int_width(self, typ: NativeIRHandle) -> int:
        """Return the integer type bit width."""

        ...

    def type_pointee_type(self, typ: NativeIRHandle) -> NativeIRHandle:
        """Return the pointee metadata of the pointer."""

        ...

    def type_elements(self, typ: NativeIRHandle) -> tuple[NativeIRHandle, ...]:
        """Return the aggregate element metadata."""

        ...

    def phi_add_incoming(
        self,
        phi: NativeIRHandle,
        value: NativeIRHandle,
        block: NativeIRHandle,
    ) -> None:
        """Add an incoming edge to the PHI."""

        ...

    def landingpad_add_clause(
        self,
        landingpad: NativeIRHandle,
        clause: NativeIRCatchClause,
    ) -> None:
        """Add a catch clause to the landingpad."""

        ...

    def switch_add_case(
        self,
        switch: NativeIRHandle,
        value: NativeIRHandle,
        block: NativeIRHandle,
    ) -> None:
        """Add a case to the switch."""

        ...


@dataclass(frozen=True)
class NativeIRCatchClause:
    """Store the native value of the landingpad catch clause."""

    value: NativeIRHandle


@dataclass(eq=False)
class NativeIRHandle:
    """Wrap an opaque IR handle owned by the same native provider context."""

    ptr: int
    kind: NativeIRKind
    class_names: tuple[str, ...] = ()
    owner: NativeIRHandleOwner | None = field(default=None, repr=False, compare=False)
    supports_add_incoming: bool = False
    supports_add_clause: bool = False
    supports_add_case: bool = False
    constant: object = field(default=UNKNOWN_CONSTANT_VALUE, repr=False, compare=False)

    @override
    def __eq__(self, other: object) -> bool:
        return (
            isinstance(other, NativeIRHandle)
            and self.kind == other.kind
            and self.ptr == other.ptr
        )

    @override
    def __hash__(self) -> int:
        return hash((self.kind, self.ptr))

    @property
    def name(self) -> str:
        """Return the native value name."""

        return self._require_owner().value_name(self)

    @name.setter
    def name(self, value: str) -> None:
        """Update the native value name."""

        self._require_owner().set_value_name(self, value)

    @property
    def is_declaration(self) -> bool:
        """Return whether the handle is a function declaration."""

        return self._require_owner().function_is_declaration(self)

    @property
    def type(self) -> NativeIRHandle:
        """Return the native type handle of the value."""

        return self._require_owner().value_type(self)

    @property
    def width(self) -> int:
        """Return the integer type bit width."""

        return self._require_owner().type_int_width(self)

    @property
    def pointee(self) -> NativeIRHandle:
        """Return the Cy producer pointee metadata of the pointer."""

        try:
            return self._require_owner().type_pointee_type(self)
        except NativeIRMetadataUnavailableError as error:
            raise AttributeError(
                "native Cy IR type does not carry pointee metadata"
            ) from error

    @property
    def elements(self) -> tuple[NativeIRHandle, ...]:
        """Return the element metadata of the aggregate type."""

        try:
            return self._require_owner().type_elements(self)
        except NativeIRMetadataUnavailableError as error:
            raise AttributeError("native Cy IR type does not have elements") from error

    @property
    def element(self) -> NativeIRHandle:
        """Return the element metadata of the array type."""

        elements = self.elements
        if not elements:
            raise AttributeError("native Cy IR type does not have an element type")
        return elements[0]

    @property
    def count(self) -> int:
        """Return the element count of the aggregate type."""

        return len(self.elements)

    def add(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit integer addition on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_add(self, lhs, rhs, name=name)
        )

    def sub(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit integer subtraction on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_sub(self, lhs, rhs, name=name)
        )

    def mul(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit integer multiplication on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_mul(self, lhs, rhs, name=name)
        )

    def fadd(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit floating-point addition on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_fadd(self, lhs, rhs, name=name)
        )

    def fsub(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit floating-point subtraction on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_fsub(self, lhs, rhs, name=name)
        )

    def fmul(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit floating-point multiplication on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_fmul(self, lhs, rhs, name=name)
        )

    def fdiv(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit floating-point division on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_fdiv(self, lhs, rhs, name=name)
        )

    def sdiv(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit signed integer division on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_sdiv(self, lhs, rhs, name=name)
        )

    def udiv(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit unsigned integer division on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_udiv(self, lhs, rhs, name=name)
        )

    def srem(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit signed integer remainder on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_srem(self, lhs, rhs, name=name)
        )

    def urem(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit unsigned integer remainder on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_urem(self, lhs, rhs, name=name)
        )

    def and_(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit bitwise AND on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_and_(self, lhs, rhs, name=name)
        )

    def or_(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit bitwise OR on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_or_(self, lhs, rhs, name=name)
        )

    def xor(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit bitwise XOR on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_xor(self, lhs, rhs, name=name)
        )

    def shl(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit shift left on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_shl(self, lhs, rhs, name=name)
        )

    def lshr(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit logical shift right on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_lshr(self, lhs, rhs, name=name)
        )

    def ashr(
        self,
        lhs: NativeIRHandle,
        rhs: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit arithmetic shift right on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_ashr(self, lhs, rhs, name=name)
        )

    def not_(
        self,
        value: NativeIRHandle,
        *,
        name: str = "",
    ) -> NativeIRHandle:
        """Emit bitwise NOT on the current builder."""

        return require_native_ir_handle(
            self._require_owner().builder_not_(self, value, name=name)
        )

    def add_incoming(self, value: NativeIRHandle, block: NativeIRHandle) -> None:
        """Add an incoming edge to the PHI handle."""

        if not self.supports_add_incoming:
            raise AttributeError("native Cy IR handle does not support add_incoming")
        self._require_owner().phi_add_incoming(self, value, block)

    def add_clause(self, clause: NativeIRCatchClause) -> None:
        """Add a catch clause to the landingpad handle."""

        if not self.supports_add_clause:
            raise AttributeError("native Cy IR handle does not support add_clause")
        self._require_owner().landingpad_add_clause(self, clause)

    def add_case(self, value: NativeIRHandle, block: NativeIRHandle) -> None:
        """Add a case to the switch handle."""

        if not self.supports_add_case:
            raise AttributeError("native Cy IR handle does not support add_case")
        self._require_owner().switch_add_case(self, value, block)

    def _require_owner(self) -> NativeIRHandleOwner:
        owner = self.owner
        if owner is None:
            raise AttributeError("native Cy IR handle is detached from its provider")
        return owner


def require_native_ir_handle(value: object) -> NativeIRHandle:
    """Validate and return an opaque handle belonging to the native provider.

    Args:
        value: Backend-specific opaque object received by the provider API.

    Returns:
        Runtime-validated native handle.

    Raises:
        TypeError: If the object is not a handle created by the native provider.
    """

    if not isinstance(value, NativeIRHandle):
        raise TypeError("native IR provider requires a NativeIRHandle")
    return value


def native_ir_pointer(value: object) -> object:
    """Return the ``ctypes.c_void_p`` accepted by the native C ABI.

    The return type remains ``object`` so low-level ctypes details stay confined to the provider adapter boundary.
    """

    import ctypes

    return ctypes.c_void_p(require_native_ir_handle(value).ptr)
