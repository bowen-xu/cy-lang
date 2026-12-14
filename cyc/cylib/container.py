"""Binary section container shared by `.cylib` metadata and `.cyd` caches.

The container is the payload of the ``cymeta`` section. A static `.cylib` file
is exactly one container; a dynamic `.cylib` (and every `.cyd`) is a native
shared library whose read-only ``__CY,__cymeta`` / ``.cymeta`` section holds one.

Layout (all integers little-endian)::

    magic            8 bytes  b"\\x89CYMETA\\n"
    format_version   u16
    kind             u16      ContainerKind
    abi_version      u32
    section_count    u32
    fingerprint      32 bytes SHA-256, see ``SectionContainer.fingerprint``
    sections         section_count x {u16 name_len, name, u64 size, 32-byte digest, data}
"""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Final

from cyc.cylib.errors import CylibFormatError, CylibIntegrityError

__all__: list[str] = [
    "CONTAINER_MAGIC",
    "CYLIB_ABI_VERSION",
    "CYLIB_FORMAT_VERSION",
    "ContainerKind",
    "SectionContainer",
    "is_container_bytes",
]

CONTAINER_MAGIC: Final[bytes] = b"\x89CYMETA\n"
CYLIB_FORMAT_VERSION: Final[int] = 1
# Bump whenever the manifest schema or the cross-module calling convention
# changes incompatibly; `.cyd` caches and importers refuse mismatching values.
CYLIB_ABI_VERSION: Final[int] = 1

_HEADER: Final[struct.Struct] = struct.Struct("<8sHHII32s")
_SECTION_NAME_LEN: Final[struct.Struct] = struct.Struct("<H")
_HEADER_INTS: Final[struct.Struct] = struct.Struct("<HHII")
_SECTION_BODY_HEADER: Final[struct.Struct] = struct.Struct("<Q32s")
_SECTION_SIZE: Final[struct.Struct] = struct.Struct("<Q")
_MAX_SECTION_NAME: Final[int] = 255


class ContainerKind(IntEnum):
    """Identify which artifact family a container belongs to."""

    CYLIB = 1
    CYD = 2


@dataclass(frozen=True, slots=True)
class SectionContainer:
    """Immutable set of named binary sections with a content fingerprint.

    Attributes:
        kind: Artifact family of the container.
        abi_version: Cy library ABI version the payload was produced for.
        sections: Section payloads keyed by section name.
    """

    kind: ContainerKind
    abi_version: int
    sections: Mapping[str, bytes] = field(default_factory=dict[str, bytes])

    def __post_init__(self) -> None:
        for name in self.sections:
            encoded = name.encode("utf-8")
            if not encoded or len(encoded) > _MAX_SECTION_NAME:
                raise CylibFormatError(f"invalid container section name: {name!r}")

    def fingerprint(self) -> str:
        """Return the SHA-256 content fingerprint as lowercase hex.

        The fingerprint covers the format version, kind, ABI version, and every
        section's name and digest in sorted order, so it is independent of the
        insertion order of sections and of the native image wrapping them.
        """

        digest = hashlib.sha256(b"cymeta-fingerprint\0")
        digest.update(struct.pack("<HHI", CYLIB_FORMAT_VERSION, self.kind, self.abi_version))
        for name in sorted(self.sections):
            digest.update(name.encode("utf-8") + b"\0")
            digest.update(hashlib.sha256(self.sections[name]).digest())
        return digest.hexdigest()

    def section(self, name: str) -> bytes:
        """Return a required section payload.

        Raises:
            CylibFormatError: If the section is absent.
        """

        payload = self.sections.get(name)
        if payload is None:
            raise CylibFormatError(f"container is missing required section {name!r}")
        return payload

    def optional_section(self, name: str) -> bytes | None:
        """Return a section payload or ``None`` when it is absent."""

        return self.sections.get(name)

    def with_sections(self, updates: Mapping[str, bytes]) -> SectionContainer:
        """Return a copy with sections added or replaced."""

        merged = dict(self.sections)
        merged.update(updates)
        return SectionContainer(kind=self.kind, abi_version=self.abi_version, sections=merged)

    def encode(self) -> bytes:
        """Serialize the container deterministically (sections sorted by name)."""

        chunks = [
            _HEADER.pack(
                CONTAINER_MAGIC,
                CYLIB_FORMAT_VERSION,
                self.kind,
                self.abi_version,
                len(self.sections),
                bytes.fromhex(self.fingerprint()),
            )
        ]
        for name in sorted(self.sections):
            payload = self.sections[name]
            encoded_name = name.encode("utf-8")
            chunks.append(_SECTION_NAME_LEN.pack(len(encoded_name)))
            chunks.append(encoded_name)
            chunks.append(_SECTION_BODY_HEADER.pack(len(payload), hashlib.sha256(payload).digest()))
            chunks.append(payload)
        return b"".join(chunks)

    @classmethod
    def decode(cls, data: bytes) -> SectionContainer:
        """Parse and fully verify a serialized container.

        Trailing bytes after the last section are ignored so that native
        section padding does not invalidate the payload.

        Raises:
            CylibFormatError: If the bytes are truncated or use an unknown format.
            CylibIntegrityError: If a section digest or the fingerprint mismatches.
        """

        if len(data) < _HEADER.size:
            raise CylibFormatError("cymeta container is truncated")
        if data[: len(CONTAINER_MAGIC)] != CONTAINER_MAGIC:
            raise CylibFormatError("bytes are not a cymeta container")
        version, raw_kind, abi_version, count = _unpack_ints(
            _HEADER_INTS, data, len(CONTAINER_MAGIC)
        )
        stored = data[_HEADER.size - 32 : _HEADER.size]
        if version != CYLIB_FORMAT_VERSION:
            raise CylibFormatError(f"unsupported cymeta format version {version}")
        try:
            kind = ContainerKind(raw_kind)
        except ValueError as error:
            raise CylibFormatError(f"unknown cymeta container kind {raw_kind}") from error
        sections = _decode_sections(data, _HEADER.size, count)
        container = cls(kind=kind, abi_version=abi_version, sections=sections)
        if container.fingerprint() != stored.hex():
            raise CylibIntegrityError("cymeta container fingerprint does not match its sections")
        return container


def is_container_bytes(data: bytes) -> bool:
    """Return whether bytes start with the cymeta container magic."""

    return data[: len(CONTAINER_MAGIC)] == CONTAINER_MAGIC


def _decode_sections(data: bytes, offset: int, count: int) -> dict[str, bytes]:
    """Decode ``count`` sections starting at ``offset`` and verify their digests."""

    sections: dict[str, bytes] = {}
    cursor = offset
    for _ in range(count):
        if cursor + _SECTION_NAME_LEN.size > len(data):
            raise CylibFormatError("cymeta section table is truncated")
        (name_len,) = _unpack_ints(_SECTION_NAME_LEN, data, cursor)
        cursor += _SECTION_NAME_LEN.size
        name_end = cursor + name_len
        body_start = name_end + _SECTION_BODY_HEADER.size
        if body_start > len(data):
            raise CylibFormatError("cymeta section header is truncated")
        name = data[cursor:name_end].decode("utf-8")
        (size,) = _unpack_ints(_SECTION_SIZE, data, name_end)
        digest = data[name_end + _SECTION_SIZE.size : body_start]
        payload_end = body_start + size
        if payload_end > len(data):
            raise CylibFormatError(f"cymeta section {name!r} is truncated")
        payload = bytes(data[body_start:payload_end])
        if hashlib.sha256(payload).digest() != digest:
            raise CylibIntegrityError(f"cymeta section {name!r} digest mismatch")
        if name in sections:
            raise CylibFormatError(f"duplicate cymeta section {name!r}")
        sections[name] = payload
        cursor = payload_end
    return sections


def _unpack_ints(layout: struct.Struct, data: bytes, offset: int) -> tuple[int, ...]:
    """Unpack an all-integer struct layout with precise result types."""

    values: tuple[object, ...] = layout.unpack_from(data, offset)
    result: list[int] = []
    for value in values:
        if not isinstance(value, int):
            raise CylibFormatError("unexpected non-integer field in cymeta header")
        result.append(value)
    return tuple(result)
