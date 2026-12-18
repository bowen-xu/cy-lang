"""Dynamic libraries that the native toolchain loads from outside its own package.

``liblljit_native`` is linked against the LLVM and lld libraries of the machine it was
built on. A package manager replaces those files without touching the native library, so
the toolchain fingerprint (``cyc.cache.compiler_identity``) has to tell one version of
them from another. On macOS the load commands of the library name them; on Linux the
dynamic loader does, through ``ldd``.
"""

from __future__ import annotations

import os
import platform
import re
import struct
import subprocess
import sys
from typing import BinaryIO, Final

__all__: list[str] = ["linked_libraries"]

_MACHO_HEADER: Final[struct.Struct] = struct.Struct("<IiiIIIII")
# Magic, CPU type, CPU subtype, file type, command count, commands size, flags, reserved.
_LOAD_COMMAND: Final[struct.Struct] = struct.Struct("<II")
# Command, command size.
_DYLIB_COMMAND: Final[struct.Struct] = struct.Struct("<IIIIII")
# Command, command size, name offset, time stamp, current version, compatibility version.
_RPATH_COMMAND: Final[struct.Struct] = struct.Struct("<III")
# Command, command size, path offset.
_FAT_HEADER: Final[struct.Struct] = struct.Struct(">II")
# Magic, architecture count. A fat file stores its integers big-endian.
_FAT_ARCH: Final[struct.Struct] = struct.Struct(">IIIII")
# CPU type, CPU subtype, offset, size, alignment.
_MACHO_MAGIC: Final[int] = 0xFEEDFACF
_FAT_MAGIC: Final[int] = 0xCAFEBABE
_LC_REQ_DYLD: Final[int] = 0x80000000
_LC_RPATH: Final[int] = 0x8000001C
# Load, load weak, re-export, and upward-bind commands name a library the image needs.
_DYLIB_COMMANDS: Final[frozenset[int]] = frozenset(
    {0x0C, 0x18 | _LC_REQ_DYLD, 0x1F | _LC_REQ_DYLD, 0x23 | _LC_REQ_DYLD}
)
_CPU_TYPES: Final[dict[str, int]] = {"arm64": 0x0100000C, "x86_64": 0x01000007}
_RPATH_PREFIX: Final[str] = "@rpath/"
_LDD_TIMEOUT_SECONDS: Final[float] = 10.0
# ``name => /path (0xaddress)``. A line without ``=>`` is the loader itself.
_LDD_ENTRY: Final[re.Pattern[str]] = re.compile(
    r"^\s*\S+\s+=>\s+(/\S+)\s+\(0x[0-9A-Fa-f]+\)$"
)


def linked_libraries(native_library: str) -> tuple[str, ...]:
    """Return the system libraries that ``native_library`` was linked to load.

    Only what the library names itself is listed, not what those libraries load in turn.

    Args:
        native_library: Path of the native library.

    Returns:
        Absolute paths in link order, limited to files that exist. The operating system
        keeps some of its libraries in the loader's cache instead, and a library whose
        location this cannot work out is left out as well. The tuple is empty when the
        platform has no way to list them.
    """

    if sys.platform == "darwin":
        names = _macho_libraries(native_library)
    elif sys.platform.startswith("linux"):
        names = _elf_libraries(native_library)
    else:
        return ()
    return tuple(name for name in names if os.path.exists(name))


def _macho_libraries(native_library: str) -> tuple[str, ...]:
    """Return the libraries named by the load commands of a Mach-O file."""

    try:
        with open(native_library, "rb") as handle:
            directory = os.path.dirname(os.path.abspath(native_library))
            return _image_libraries(handle, directory)
    except OSError:
        return ()


def _image_libraries(handle: BinaryIO, library_directory: str) -> tuple[str, ...]:
    """Return the libraries a Mach-O image names, reading ``handle`` from its start."""

    prefix = handle.read(_MACHO_HEADER.size)
    if (
        len(prefix) == _MACHO_HEADER.size
        and _ints(_MACHO_HEADER, prefix)[0] == _MACHO_MAGIC
    ):
        return _command_libraries(handle, prefix, library_directory)
    if len(prefix) < _FAT_HEADER.size:
        return ()
    magic, architecture_count = _ints(_FAT_HEADER, prefix)
    if magic != _FAT_MAGIC:
        return ()
    # A fat file holds one image per architecture. The one that matches this process is
    # the one the loader maps; an architecture this does not know takes the first image.
    expected = _CPU_TYPES.get(platform.machine())
    first: tuple[int, bytes] | None = None
    for index in range(architecture_count):
        _ = handle.seek(_FAT_HEADER.size + index * _FAT_ARCH.size)
        architecture = handle.read(_FAT_ARCH.size)
        if len(architecture) < _FAT_ARCH.size:
            break
        cpu_type, _cpu_subtype, offset, _size, _alignment = _ints(
            _FAT_ARCH, architecture
        )
        _ = handle.seek(offset)
        header = handle.read(_MACHO_HEADER.size)
        if (
            len(header) != _MACHO_HEADER.size
            or _ints(_MACHO_HEADER, header)[0] != _MACHO_MAGIC
        ):
            continue
        if cpu_type == expected:
            return _command_libraries(handle, header, library_directory)
        if first is None:
            first = (offset, header)
    if first is None:
        return ()
    _ = handle.seek(first[0] + _MACHO_HEADER.size)
    return _command_libraries(handle, first[1], library_directory)


def _command_libraries(
    handle: BinaryIO, header: bytes, library_directory: str
) -> tuple[str, ...]:
    """Return the libraries named by the load commands that follow ``header``.

    ``handle`` has to be positioned at the first command.
    """

    command_count, commands_size = _ints(_MACHO_HEADER, header)[4:6]
    commands = handle.read(commands_size)
    search_paths: list[str] = []
    names: list[str] = []
    cursor = 0
    for _ in range(command_count):
        if cursor + _LOAD_COMMAND.size > len(commands):
            break
        command, command_size = _ints(_LOAD_COMMAND, commands, cursor)
        if command_size < _LOAD_COMMAND.size or cursor + command_size > len(commands):
            break
        if command in _DYLIB_COMMANDS:
            if command_size < _DYLIB_COMMAND.size:
                break
            name_offset = _ints(_DYLIB_COMMAND, commands, cursor)[2]
            name = _text(commands, cursor + name_offset, cursor + command_size)
            if name:
                names.append(name)
        elif command == _LC_RPATH:
            if command_size < _RPATH_COMMAND.size:
                break
            path_offset = _ints(_RPATH_COMMAND, commands, cursor)[2]
            path = _text(commands, cursor + path_offset, cursor + command_size)
            if path:
                search_paths.append(path)
        cursor += command_size
    located = [_locate(name, search_paths, library_directory) for name in names]
    return tuple(name for name in located if name is not None)


def _elf_libraries(native_library: str) -> tuple[str, ...]:
    """Return the libraries the dynamic loader resolves for an ELF file."""

    try:
        listing = subprocess.run(
            ["ldd", native_library],
            capture_output=True,
            check=False,
            text=True,
            errors="replace",
            timeout=_LDD_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        # Without an answer from the loader there is nothing to tell the libraries by.
        return ()
    libraries: list[str] = []
    for line in listing.stdout.splitlines():
        match = _LDD_ENTRY.match(line)
        if match is not None:
            libraries.append(match.group(1))
    return tuple(libraries)


def _text(data: bytes, start: int, end: int) -> str:
    """Return the NUL-terminated string at ``start`` of ``data[:end]``, or an empty one."""

    if start < 0 or start >= min(end, len(data)):
        return ""
    return data[start:end].split(b"\0", 1)[0].decode("utf-8", "replace")


def _locate(name: str, search_paths: list[str], library_directory: str) -> str | None:
    """Return the path a dependency is loaded from, if it is one this can work out."""

    if os.path.isabs(name):
        return name
    if not name.startswith(_RPATH_PREFIX):
        return None
    for search_path in search_paths:
        root = _search_root(search_path, library_directory)
        if root is None:
            continue
        candidate = os.path.join(root, name[len(_RPATH_PREFIX) :])
        if os.path.exists(candidate):
            return candidate
    return None


def _search_root(search_path: str, library_directory: str) -> str | None:
    """Return the directory a run path starts at, or ``None`` for one this cannot expand."""

    for placeholder in ("@loader_path", "$ORIGIN"):
        if search_path == placeholder:
            return library_directory
        if search_path.startswith(placeholder + os.sep):
            return library_directory + search_path[len(placeholder) :]
    return search_path if os.path.isabs(search_path) else None


def _ints(layout: struct.Struct, data: bytes, offset: int = 0) -> tuple[int, ...]:
    """Unpack an all-integer struct layout with precise result types.

    Raises:
        TypeError: If the layout is not made of integers alone, which is a bug here.
    """

    values: tuple[object, ...] = layout.unpack_from(data, offset)
    result: list[int] = []
    for value in values:
        if not isinstance(value, int):
            raise TypeError("unexpected non-integer field in a native image header")
        result.append(value)
    return tuple(result)
