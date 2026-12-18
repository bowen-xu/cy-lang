"""Libraries the native toolchain loads from the system, and how they are fingerprinted."""

from __future__ import annotations

import hashlib
import os
import platform
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Final, Protocol, cast
from unittest import mock

from cyc.cache.compiler_identity import (
    system_libraries_fingerprint,
)
from cyc.cache.linked_libraries import _elf_libraries, linked_libraries
from cyc.lljit_loader import load_lljit

__all__: list[str] = [
    "ElfLibrariesTests",
    "LinkedLibrariesTests",
    "NativeToolchainTests",
    "SystemLibrariesFingerprintTests",
]

_MACHO_MAGIC: Final[int] = 0xFEEDFACF
_FAT_MAGIC: Final[int] = 0xCAFEBABE
_ARM64: Final[int] = 0x0100000C
_X86_64: Final[int] = 0x01000007
_LC_ID_DYLIB: Final[int] = 0x0D
_LC_LOAD_DYLIB: Final[int] = 0x0C
_LC_LOAD_WEAK_DYLIB: Final[int] = 0x80000018
_LC_RPATH: Final[int] = 0x8000001C
_CPU_TYPES: Final[dict[str, int]] = {"arm64": _ARM64, "x86_64": _X86_64}


@unittest.skipUnless(sys.platform == "darwin", "reads Mach-O load commands")
class LinkedLibrariesTests(unittest.TestCase):
    def test_the_libraries_are_named_in_link_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            llvm = _touch(Path(tmpdir), "llvm/libLLVM.dylib")
            lld = _touch(Path(tmpdir), "lld/liblldCommon.dylib")
            local = _touch(Path(tmpdir), "bin/lib/liblocal.dylib")
            library = Path(tmpdir) / "bin" / "libnative.dylib"
            # The install name of the library itself names no library; a dependency that
            # is not on disk, or whose location no run path resolves, is left out.
            _ = library.write_bytes(
                _image(
                    _dylib(_LC_ID_DYLIB, "@rpath/libnative.dylib"),
                    _dylib(_LC_LOAD_DYLIB, str(llvm)),
                    _rpath(str(Path(tmpdir) / "lld")),
                    _rpath("@loader_path/lib"),
                    _dylib(_LC_LOAD_WEAK_DYLIB, "@rpath/liblldCommon.dylib"),
                    _dylib(_LC_LOAD_DYLIB, "@rpath/liblocal.dylib"),
                    _dylib(_LC_LOAD_DYLIB, "@rpath/libgone.dylib"),
                    _dylib(_LC_LOAD_DYLIB, "@executable_path/libnext.dylib"),
                    _dylib(_LC_LOAD_DYLIB, "libplain.dylib"),
                    _dylib(_LC_LOAD_DYLIB, str(Path(tmpdir) / "gone" / "libc.dylib")),
                )
            )

            libraries = linked_libraries(str(library))

            self.assertEqual(libraries, (str(llvm), str(lld), str(local)))

    def test_a_fat_image_names_the_libraries_of_the_running_architecture(self) -> None:
        cpu_type = _CPU_TYPES.get(platform.machine())
        if cpu_type is None:
            self.skipTest(f"unknown architecture {platform.machine()}")
        other_type = _X86_64 if cpu_type == _ARM64 else _ARM64
        with tempfile.TemporaryDirectory() as tmpdir:
            running = _touch(Path(tmpdir), "running.dylib")
            other = _touch(Path(tmpdir), "other.dylib")
            library = Path(tmpdir) / "libnative.dylib"
            _ = library.write_bytes(
                _fat(
                    (other_type, _image(_dylib(_LC_LOAD_DYLIB, str(other)))),
                    (cpu_type, _image(_dylib(_LC_LOAD_DYLIB, str(running)))),
                )
            )

            self.assertEqual(linked_libraries(str(library)), (str(running),))

    def test_a_file_that_is_not_a_native_image_names_no_library(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            for payload in (b"", b"\x7fELF" + bytes(64), os.urandom(4096), bytes(8)):
                _ = (Path(tmpdir) / "image").write_bytes(payload)

                self.assertEqual(linked_libraries(str(Path(tmpdir) / "image")), ())

    def test_a_file_that_cannot_be_read_names_no_library(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            self.assertEqual(linked_libraries(str(Path(tmpdir) / "missing.dylib")), ())


class ElfLibrariesTests(unittest.TestCase):
    """The answer of the dynamic loader is parsed on its own, whatever this platform is."""

    def test_resolved_libraries_are_taken_and_the_rest_is_left(self) -> None:
        listing = (
            "\tlinux-vdso.so.1 (0x00007ffd12345678)\n"
            "\tlibLLVM-23.so.1 => /usr/lib/llvm-23/lib/libLLVM-23.so.1 (0x00007f0000000000)\n"
            "\tlibmissing.so.1 => not found\n"
            "\t/lib64/ld-linux-x86-64.so.2 (0x00007f0000000000)\n"
        )
        completed = subprocess.CompletedProcess(
            ["ldd", "libnative.so"], 0, stdout=listing, stderr=""
        )
        with mock.patch.object(subprocess, "run", return_value=completed) as run:
            libraries = _elf_libraries("libnative.so")

        self.assertEqual(libraries, ("/usr/lib/llvm-23/lib/libLLVM-23.so.1",))
        self.assertEqual(run.call_args.args[0], ["ldd", "libnative.so"])

    def test_a_loader_that_cannot_be_asked_names_no_library(self) -> None:
        for failure in (FileNotFoundError("ldd"), subprocess.TimeoutExpired("ldd", 10)):
            with (
                self.subTest(failure=type(failure).__name__),
                mock.patch.object(subprocess, "run", side_effect=failure),
            ):
                self.assertEqual(_elf_libraries("libnative.so"), ())


class NativeToolchainTests(unittest.TestCase):
    """What the fingerprint covers on this machine, which needs a built LLJIT."""

    def test_the_libraries_come_from_outside_the_native_package(self) -> None:
        toolchain = cast(_Toolchain, cast(object, load_lljit()))
        native_library = os.path.abspath(toolchain.native_library_path())
        package = os.path.dirname(native_library) + os.sep

        libraries = linked_libraries(native_library)

        for library in libraries:
            with self.subTest(library):
                self.assertTrue(os.path.exists(library))
                self.assertFalse(os.path.abspath(library).startswith(package))


class SystemLibrariesFingerprintTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "darwin", "reads Mach-O load commands")
    def test_the_digest_follows_the_files_the_library_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            llvm = _touch(Path(tmpdir), "llvm/libLLVM.dylib")
            lld = _touch(Path(tmpdir), "lld/liblld.dylib")
            library = Path(tmpdir) / "libnative.dylib"
            _ = library.write_bytes(
                _image(
                    _dylib(_LC_LOAD_DYLIB, str(llvm)),
                    _dylib(_LC_LOAD_DYLIB, str(lld)),
                )
            )
            before = system_libraries_fingerprint(str(library))
            created = lld.stat()

            _ = lld.write_bytes(b"a longer file")
            resized = system_libraries_fingerprint(str(library))
            _ = lld.write_bytes(b"")
            stale = time.time() - 40 * 86_400
            os.utime(lld, (stale, stale))
            restamped = system_libraries_fingerprint(str(library))
            os.utime(lld, ns=(created.st_atime_ns, created.st_mtime_ns))

            self.assertEqual(len(before), 64)
            self.assertNotEqual(resized, before)
            self.assertNotEqual(restamped, resized)
            self.assertEqual(system_libraries_fingerprint(str(library)), before)

    def test_without_a_library_the_digest_is_of_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            library = Path(tmpdir) / "libnative.so"
            _ = library.write_bytes(b"not a native image")

            digest = system_libraries_fingerprint(str(library))

            self.assertEqual(digest, hashlib.sha256().hexdigest())


class _Toolchain(Protocol):
    """Declare the LLJIT path accessor the test depends on."""

    def native_library_path(self) -> str:
        """Return the path of the loaded native library."""

        ...


def _touch(root: Path, relative: str) -> Path:
    path = root / relative
    _ = path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_bytes(b"")
    return path


def _image(*commands: bytes) -> bytes:
    """Return a thin 64-bit Mach-O image that holds exactly ``commands``."""

    header = struct.pack(
        "<IiiIIIII",
        _MACHO_MAGIC,
        _ARM64,
        0,
        6,
        len(commands),
        sum(len(command) for command in commands),
        0,
        0,
    )
    return header + b"".join(commands)


def _dylib(command: int, name: str) -> bytes:
    """Return a load command that names the dynamic library ``name``."""

    payload = name.encode("utf-8") + b"\0"
    # The name follows the fixed 24 bytes of the command.
    return struct.pack("<IIIIII", command, 24 + len(payload), 24, 1, 0, 0) + payload


def _rpath(path: str) -> bytes:
    """Return a load command that adds ``path`` to the run paths of the image."""

    payload = path.encode("utf-8") + b"\0"
    return struct.pack("<III", _LC_RPATH, 12 + len(payload), 12) + payload


def _fat(*images: tuple[int, bytes]) -> bytes:
    """Return a fat Mach-O file with one image per ``(CPU type, image)``."""

    offsets: list[int] = []
    cursor = 8 + 20 * len(images)
    for _cpu_type, image in images:
        offsets.append(cursor)
        cursor += len(image)
    table = b"".join(
        struct.pack(">IIIII", cpu_type, 0, offset, len(image), 0)
        for (cpu_type, image), offset in zip(images, offsets, strict=True)
    )
    header = struct.pack(">II", _FAT_MAGIC, len(images))
    return header + table + b"".join(image for _cpu_type, image in images)


if __name__ == "__main__":
    unittest.main()
