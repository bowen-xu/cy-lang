"""Native image helpers for embedding and extracting the ``cymeta`` section.

Dynamic `.cylib` and `.cyd` files are ordinary Mach-O / ELF shared libraries so
that ``dlopen`` and the system linkers accept them regardless of extension. The
metadata container lives in a read-only data section: ``__CY,__cymeta`` on
Mach-O and ``.cymeta`` on ELF. This module only reads section tables; it never
executes or relocates the image.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import Enum
from typing import Final

from cyc.cylib.errors import CylibFormatError

__all__: list[str] = [
    "CYMETA_ELF_SECTION",
    "CYMETA_MACHO_SECTION",
    "CYMETA_MACHO_SEGMENT",
    "NativeImageKind",
    "cymeta_section_ir",
    "detect_native_image",
    "extract_cymeta_section",
]

CYMETA_MACHO_SEGMENT: Final[str] = "__CY"
CYMETA_MACHO_SECTION: Final[str] = "__cymeta"
CYMETA_ELF_SECTION: Final[str] = ".cymeta"

_MACHO_MAGIC_64: Final[int] = 0xFEEDFACF
_MACHO_HEADER: Final[struct.Struct] = struct.Struct("<IiiIIIII")
_LOAD_COMMAND: Final[struct.Struct] = struct.Struct("<II")
_LC_SEGMENT_64: Final[int] = 0x19
_SEGMENT_64_SIZE: Final[int] = 72
_SEGMENT_NSECTS_OFFSET: Final[int] = 64
_SECTION_64_SIZE: Final[int] = 80
# addr (u64), size (u64), offset (u32) following sectname[16] and segname[16].
_SECTION_64_RANGE: Final[struct.Struct] = struct.Struct("<QQI")
_UINT32: Final[struct.Struct] = struct.Struct("<I")
_UINT64: Final[struct.Struct] = struct.Struct("<Q")
_ELF_SECTION_TABLE: Final[struct.Struct] = struct.Struct("<HHH")
_ELF_MAGIC: Final[bytes] = b"\x7fELF"
_ELF_SECTION_HEADER: Final[struct.Struct] = struct.Struct("<IIQQQQIIQQ")
_ELF_SHT_NOBITS: Final[int] = 8


class NativeImageKind(Enum):
    """Native object/image container families understood by the reader."""

    MACHO = "mach-o"
    ELF = "elf"


@dataclass(frozen=True, slots=True)
class _SectionSlice:
    """File range of one native section."""

    name: str
    segment: str
    offset: int
    size: int


def detect_native_image(data: bytes) -> NativeImageKind | None:
    """Return the native image family of ``data`` or ``None`` if unrecognized."""

    if len(data) >= 4 and _unpack_ints(_UINT32, data, 0)[0] == _MACHO_MAGIC_64:
        return NativeImageKind.MACHO
    if data[:4] == _ELF_MAGIC:
        return NativeImageKind.ELF
    return None


def extract_cymeta_section(data: bytes) -> bytes | None:
    """Return the raw ``cymeta`` section bytes of a native image, if present.

    Args:
        data: Complete bytes of a Mach-O (64-bit little-endian) or ELF64
            little-endian object, shared library, or executable.

    Returns:
        The section payload, or ``None`` when the image has no cymeta section.

    Raises:
        CylibFormatError: If the bytes are not a supported native image or the
            section table is malformed.
    """

    kind = detect_native_image(data)
    if kind is NativeImageKind.MACHO:
        sections = _macho_sections(data)
        wanted = (CYMETA_MACHO_SEGMENT, CYMETA_MACHO_SECTION)
        matches = [s for s in sections if (s.segment, s.name) == wanted]
    elif kind is NativeImageKind.ELF:
        matches = [s for s in _elf_sections(data) if s.name == CYMETA_ELF_SECTION]
    else:
        raise CylibFormatError("file is neither a cymeta container nor a Mach-O/ELF image")
    if not matches:
        return None
    section = matches[0]
    end = section.offset + section.size
    if end > len(data):
        raise CylibFormatError("cymeta section extends beyond the end of the image")
    return bytes(data[section.offset : end])


def cymeta_section_ir(payload: bytes, *, symbol: str, target_triple: str) -> str:
    """Render a standalone LLVM IR module that places ``payload`` in the cymeta section.

    The global is external so it survives shared-library linking without
    relying on ``@llvm.used`` in the (possibly already annotated) code module.

    The module also defines a one-instruction private function. The linker records an unwind
    entry at the start of the ``__text`` of every object it links. The ``__text`` of a data-only
    object is empty, so its entry lands on the function that follows it in the image: the first
    function of the Cy support runtime, which can be one that unwinds. With a function of its
    own, the entry belongs to that function, which never unwinds.

    Args:
        payload: Encoded container bytes.
        symbol: Unique global symbol name for the embedded payload.
        target_triple: LLVM target triple; selects the Mach-O or ELF section name.

    Returns:
        LLVM IR text defining one constant global and one private function.
    """

    section = (
        f"{CYMETA_MACHO_SEGMENT},{CYMETA_MACHO_SECTION}"
        if _is_macho_triple(target_triple)
        else CYMETA_ELF_SECTION
    )
    escaped = "".join(f"\\{byte:02X}" for byte in payload)
    return (
        f'target triple = "{target_triple}"\n\n'
        f'@"{symbol}" = constant [{len(payload)} x i8] c"{escaped}", '
        f'section "{section}", align 16\n'
        f"\n"
        f"define private void @__cymeta_code_anchor() nounwind noinline {{\n"
        f"entry:\n"
        f"  ret void\n"
        "}\n"
    )


def _is_macho_triple(target_triple: str) -> bool:
    """Return whether an LLVM triple produces Mach-O images."""

    lowered = target_triple.lower()
    return any(token in lowered for token in ("apple", "darwin", "macos", "ios"))


def _fixed_name(raw: bytes) -> str:
    """Decode a NUL-padded fixed-width Mach-O name."""

    return raw.split(b"\0", 1)[0].decode("ascii", errors="replace")


def _macho_sections(data: bytes) -> list[_SectionSlice]:
    """List file-backed sections from every LC_SEGMENT_64 command."""

    if len(data) < _MACHO_HEADER.size:
        raise CylibFormatError("Mach-O header is truncated")
    command_count = _unpack_ints(_MACHO_HEADER, data, 0)[4]
    sections: list[_SectionSlice] = []
    cursor = _MACHO_HEADER.size
    for _ in range(command_count):
        if cursor + _LOAD_COMMAND.size > len(data):
            raise CylibFormatError("Mach-O load commands are truncated")
        command, command_size = _unpack_ints(_LOAD_COMMAND, data, cursor)
        if command_size < _LOAD_COMMAND.size:
            raise CylibFormatError("Mach-O load command has an invalid size")
        if command == _LC_SEGMENT_64:
            sections.extend(_macho_segment_sections(data, cursor))
        cursor += command_size
    return sections


def _macho_segment_sections(data: bytes, cursor: int) -> list[_SectionSlice]:
    """Decode the section_64 records following one segment command."""

    if cursor + _SEGMENT_64_SIZE > len(data):
        raise CylibFormatError("Mach-O segment command is truncated")
    (section_count,) = _unpack_ints(_UINT32, data, cursor + _SEGMENT_NSECTS_OFFSET)
    sections: list[_SectionSlice] = []
    record = cursor + _SEGMENT_64_SIZE
    for _ in range(section_count):
        if record + _SECTION_64_SIZE > len(data):
            raise CylibFormatError("Mach-O section table is truncated")
        _address, size, offset = _unpack_ints(_SECTION_64_RANGE, data, record + 32)
        if offset:
            sections.append(
                _SectionSlice(
                    name=_fixed_name(data[record : record + 16]),
                    segment=_fixed_name(data[record + 16 : record + 32]),
                    offset=offset,
                    size=size,
                )
            )
        record += _SECTION_64_SIZE
    return sections


def _elf_sections(data: bytes) -> list[_SectionSlice]:
    """List file-backed sections of an ELF64 little-endian image."""

    if len(data) < 0x40 or data[4] != 2 or data[5] != 1:
        raise CylibFormatError("only ELF64 little-endian images are supported")
    (section_offset,) = _unpack_ints(_UINT64, data, 0x28)
    entry_size, entry_count, names_index = _unpack_ints(_ELF_SECTION_TABLE, data, 0x3A)
    if entry_size != _ELF_SECTION_HEADER.size:
        raise CylibFormatError("unexpected ELF section header size")
    if section_offset + entry_count * entry_size > len(data):
        raise CylibFormatError("ELF section table is truncated")
    headers = [
        _unpack_ints(_ELF_SECTION_HEADER, data, section_offset + index * entry_size)
        for index in range(entry_count)
    ]
    if names_index >= len(headers):
        raise CylibFormatError("ELF section name table index is out of range")
    names_offset = headers[names_index][4]
    sections: list[_SectionSlice] = []
    for header in headers:
        name_offset, section_type, _flags, _address, offset, size = header[:6]
        if section_type == _ELF_SHT_NOBITS:
            continue
        name_start = names_offset + name_offset
        name_end = data.index(b"\0", name_start)
        sections.append(
            _SectionSlice(
                name=data[name_start:name_end].decode("ascii", errors="replace"),
                segment="",
                offset=offset,
                size=size,
            )
        )
    return sections


def _unpack_ints(layout: struct.Struct, data: bytes, offset: int) -> tuple[int, ...]:
    """Unpack an all-integer struct layout with precise result types."""

    values: tuple[object, ...] = layout.unpack_from(data, offset)
    result: list[int] = []
    for value in values:
        if not isinstance(value, int):
            raise CylibFormatError("unexpected non-integer field in native header")
        result.append(value)
    return tuple(result)
