"""Atomic file writes shared by the caches and the `.cylib` package."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from typing import override
from unittest import mock

from cyc.atomic_file import write_bytes_atomically
from cyc.cylib.archive import write_bytes_atomically as archive_writer

__all__: list[str] = ["AtomicFileTests"]

# What the caches read back. A temporary file whose name ended like one of these could be
# taken for an entry.
_CACHE_SUFFIXES: tuple[str, ...] = (".json", ".pkl", ".ll", ".o", ".cylib")


class AtomicFileTests(unittest.TestCase):
    root: Path

    def __init__(self, methodName: str = "runTest") -> None:
        super().__init__(methodName)
        self.root = Path()

    @override
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_a_new_file_is_written_together_with_its_directories(self) -> None:
        target = self.root / "cache" / "nested" / "entry.bin"

        write_bytes_atomically(str(target), b"content")

        self.assertEqual(target.read_bytes(), b"content")
        self.assertEqual(os.listdir(target.parent), ["entry.bin"])

    def test_an_existing_file_ends_up_holding_the_new_content_only(self) -> None:
        target = self.root / "entry.bin"
        _ = target.write_bytes(b"previous content, longer than what replaces it")

        write_bytes_atomically(str(target), b"new")

        self.assertEqual(target.read_bytes(), b"new")
        self.assertEqual(os.listdir(self.root), ["entry.bin"])

    def test_a_relative_path_writes_into_the_working_directory(self) -> None:
        previous = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, previous)

        write_bytes_atomically("entry.bin", b"content")

        self.assertEqual((self.root / "entry.bin").read_bytes(), b"content")
        self.assertEqual(os.listdir(self.root), ["entry.bin"])

    def test_a_write_that_fails_keeps_the_previous_content_and_no_leftover(self) -> None:
        target = self.root / "entry.bin"
        _ = target.write_bytes(b"previous")

        with (
            mock.patch("os.replace", side_effect=OSError("rename refused")),
            self.assertRaises(OSError),
        ):
            write_bytes_atomically(str(target), b"new")

        self.assertEqual(target.read_bytes(), b"previous")
        self.assertEqual(os.listdir(self.root), ["entry.bin"])

    def test_the_temporary_file_is_hidden_and_does_not_look_like_an_entry(self) -> None:
        target = self.root / "cache" / "entry.json"
        renamed: list[str] = []
        replace = os.replace

        def record(source: str, destination: str) -> None:
            renamed.append(source)
            replace(source, destination)

        with mock.patch("os.replace", side_effect=record):
            write_bytes_atomically(str(target), b"{}")

        self.assertEqual(len(renamed), 1)
        name = os.path.basename(renamed[0])
        self.assertEqual(os.path.dirname(renamed[0]), str(target.parent))
        self.assertTrue(name.startswith("."), name)
        self.assertFalse(name.endswith(_CACHE_SUFFIXES), name)

    def test_the_cylib_archive_module_still_hands_out_the_writer(self) -> None:
        self.assertIs(archive_writer, write_bytes_atomically)


if __name__ == "__main__":
    _ = unittest.main()
