"""Unit tests for `.cylib` binary section containers, native section extraction, and manifests."""

from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from cyc.cylib.archive import CylibArchive
from cyc.cylib.container import (
    CONTAINER_MAGIC,
    CYLIB_ABI_VERSION,
    CYLIB_FORMAT_VERSION,
    ContainerKind,
    SectionContainer,
    is_container_bytes,
)
from cyc.cylib.errors import CylibFormatError, CylibIntegrityError
from cyc.cylib.manifest import (
    ClassSignature,
    CyiSpan,
    CylibManifest,
    DynamicInterface,
    DynamicInterfaceKind,
    ExceptionEffect,
    FieldLayout,
    FunctionSignature,
    GlobalSignature,
    InterfaceAbiModuleEntry,
    LineSpan,
    Linkage,
    ParamSignature,
    TypeDescriptor,
)
from cyc.cylib.native_image import (
    CYMETA_ELF_SECTION,
    CYMETA_MACHO_SECTION,
    CYMETA_MACHO_SEGMENT,
    NativeImageKind,
    cymeta_section_ir,
    detect_native_image,
    extract_cymeta_section,
)


def _sample_manifest(*, linkage: Linkage = Linkage.STATIC) -> CylibManifest:
    """Construct a representative manifest exercising every schema descriptor."""

    counter_init = FunctionSignature(
        name="__init__",
        qualified_name="Counter.__init__",
        symbol="demo__Counter____init__",
        params=(
            ParamSignature(name="self", annotation=None),
            ParamSignature(name="start", annotation="int64", default="0"),
        ),
        return_type=None,
        exception_effect=ExceptionEffect(may_unwind=False),
        doc="Initialize counter.",
        source_span=LineSpan(start=5, end=8),
    )
    sealed_fn = FunctionSignature(
        name="sealed",
        qualified_name="sealed",
        symbol="demo__sealed",
        params=(ParamSignature(name="x", annotation="int64"),),
        return_type="int64",
        decorators=("interface",),
        is_interface=True,
        exception_effect=ExceptionEffect(
            may_unwind=True,
            thrown_types=("ValueError",),
            includes_unknown=False,
            dynamic_call_boundary=False,
        ),
        source_span=LineSpan(start=10, end=14),
    )
    generic_fn = FunctionSignature(
        name="twice",
        qualified_name="twice",
        symbol=None,
        params=(ParamSignature(name="x", annotation="T"),),
        return_type="T",
        generic_params=("T",),
        is_template=True,
        exception_effect=ExceptionEffect(may_unwind=False),
    )
    cls = ClassSignature(
        name="Counter",
        generic_params=(),
        bases=(),
        fields=(FieldLayout(name="value", annotation="int64", index=0),),
        layout=("value",),
        methods=(counter_init,),
        doc="Counter state.",
        source_span=LineSpan(start=1, end=9),
    )
    span = CyiSpan(
        start_line=8,
        start_column=0,
        end_line=15,
        end_column=7,
        name_line=8,
        name_column=6,
        name_end_column=13,
    )
    return CylibManifest(
        module_name="demo",
        linkage=linkage,
        source_digest="a" * 64,
        target_triple="arm64-apple-darwin25.0.0",
        opt_level=2,
        classes=(cls,),
        functions=(sealed_fn, generic_fn),
        globals=(GlobalSignature(name="LIMIT", annotation="int64", symbol="demo__LIMIT"),),
        interface_abi=(
            InterfaceAbiModuleEntry(
                symbol="__cy_module_demo_interface_abi_manifest",
                module_component="demo",
                abi_version=1,
                module_hash=12345,
                vref_count=1,
                static_count=2,
                constructor_count=0,
            ),
        ),
        dynamic_interfaces=(
            DynamicInterface(
                key="twice[int64/s8/a8/c-/d-/p]",
                template="twice",
                symbol="cydshim__entry_twice",
                kind=DynamicInterfaceKind.SPECIALIZED,
                provider_module="demo",
                provider_fingerprint="b" * 64,
                type_arguments=(TypeDescriptor(name="int64", size=8, align=8),),
            ),
        ),
        cyi_lines={"Counter": 8},
        cyi_spans={"Counter": span},
    )


def _synthetic_elf64_with_section(section_name: str, payload: bytes) -> bytes:
    """Build a minimal valid little-endian ELF64 image containing one custom section."""

    shstrtab = b"\x00.shstrtab\x00" + section_name.encode("ascii") + b"\x00"
    custom_name_offset = len(b"\x00.shstrtab\x00")
    elf_header_size = 64
    shstr_offset = elf_header_size
    payload_offset = shstr_offset + len(shstrtab)
    pad = (8 - (payload_offset + len(payload)) % 8) % 8
    shoff = payload_offset + len(payload) + pad

    header = bytearray(elf_header_size)
    header[0:4] = b"\x7fELF"
    header[4] = 2  # ELFCLASS64
    header[5] = 1  # ELFDATA2LSB
    header[6] = 1  # EV_CURRENT
    struct.pack_into("<HHIQQQIHHHHHH", header, 16, 3, 62, 1, 0, 0, shoff, 0, 64, 0, 0, 64, 3, 1)

    sec_hdr = struct.Struct("<IIQQQQIIQQ")
    null_sh = sec_hdr.pack(0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    shstr_sh = sec_hdr.pack(1, 3, 0, 0, shstr_offset, len(shstrtab), 0, 0, 1, 0)
    custom_sh = sec_hdr.pack(custom_name_offset, 1, 2, 0, payload_offset, len(payload), 0, 0, 16, 0)
    return bytes(header) + shstrtab + payload + (b"\x00" * pad) + null_sh + shstr_sh + custom_sh


def _synthetic_macho64_with_section(segment: str, section: str, payload: bytes) -> bytes:
    """Build a minimal valid 64-bit Mach-O image containing one section."""

    macho_header = struct.Struct("<IiiIIIII")
    segment_cmd = struct.Struct("<II16sQQQQiiII")
    section_rec = struct.Struct("<16s16sQQIIIIIIII")
    cmd_size = segment_cmd.size + section_rec.size
    payload_offset = macho_header.size + cmd_size
    head = macho_header.pack(0xFEEDFACF, 0x0100000C, 0, 6, 1, cmd_size, 0, 0)
    seg_bytes = segment.encode("ascii").ljust(16, b"\x00")
    sec_bytes = section.encode("ascii").ljust(16, b"\x00")
    seg = segment_cmd.pack(
        0x19, cmd_size, seg_bytes, 0, len(payload), payload_offset, len(payload), 1, 1, 1, 0
    )
    sec = section_rec.pack(
        sec_bytes, seg_bytes, 0, len(payload), payload_offset, 4, 0, 0, 0, 0, 0, 0
    )
    return head + seg + sec + payload


class SectionContainerTests(unittest.TestCase):
    """Verify deterministic encoding and integrity checks of cymeta containers."""

    def test_fingerprint_and_encoding_are_independent_of_insertion_order(self) -> None:
        first = SectionContainer(
            kind=ContainerKind.CYLIB,
            abi_version=CYLIB_ABI_VERSION,
            sections={"beta": b"two", "alpha": b"one"},
        )
        second = SectionContainer(
            kind=ContainerKind.CYLIB,
            abi_version=CYLIB_ABI_VERSION,
            sections={"alpha": b"one", "beta": b"two"},
        )

        self.assertEqual(first.fingerprint(), second.fingerprint())
        self.assertEqual(first.encode(), second.encode())
        self.assertTrue(is_container_bytes(first.encode()))

    def test_decode_ignores_trailing_native_section_padding(self) -> None:
        container = SectionContainer(
            kind=ContainerKind.CYLIB,
            abi_version=CYLIB_ABI_VERSION,
            sections={"manifest": b"{}"},
        )
        padded = container.encode() + (b"\x00" * 15)

        decoded = SectionContainer.decode(padded)

        self.assertEqual(decoded.fingerprint(), container.fingerprint())
        self.assertEqual(decoded.section("manifest"), b"{}")

    def test_decode_rejects_bad_magic_version_and_truncation(self) -> None:
        encoded = SectionContainer(
            kind=ContainerKind.CYLIB,
            abi_version=CYLIB_ABI_VERSION,
            sections={"manifest": b"payload"},
        ).encode()

        with self.assertRaises(CylibFormatError):
            _ = SectionContainer.decode(b"short")
        with self.assertRaises(CylibFormatError):
            _ = SectionContainer.decode(b"BADMAGIC" + encoded[8:])

        wrong_version = bytearray(encoded)
        struct.pack_into("<H", wrong_version, len(CONTAINER_MAGIC), CYLIB_FORMAT_VERSION + 99)
        with self.assertRaises(CylibFormatError):
            _ = SectionContainer.decode(bytes(wrong_version))

        with self.assertRaises(CylibFormatError):
            _ = SectionContainer.decode(encoded[:-2])

    def test_decode_rejects_tampered_payload_or_header_fingerprint(self) -> None:
        encoded = bytearray(
            SectionContainer(
                kind=ContainerKind.CYLIB,
                abi_version=CYLIB_ABI_VERSION,
                sections={"manifest": b"trusted-bytes"},
            ).encode()
        )
        corrupted_payload = bytearray(encoded)
        corrupted_payload[-1] ^= 0xFF
        with self.assertRaises(CylibIntegrityError):
            _ = SectionContainer.decode(bytes(corrupted_payload))

        corrupted_fp = bytearray(encoded)
        corrupted_fp[20] ^= 0xFF
        with self.assertRaises(CylibIntegrityError):
            _ = SectionContainer.decode(bytes(corrupted_fp))


class NativeImageExtractionTests(unittest.TestCase):
    """Verify Mach-O and ELF64 cymeta section extraction."""

    def test_extracts_cymeta_from_macho64_and_elf64_images(self) -> None:
        payload = b"cymeta-binary-payload"
        macho = _synthetic_macho64_with_section(CYMETA_MACHO_SEGMENT, CYMETA_MACHO_SECTION, payload)
        elf = _synthetic_elf64_with_section(CYMETA_ELF_SECTION, payload)

        self.assertEqual(detect_native_image(macho), NativeImageKind.MACHO)
        self.assertEqual(detect_native_image(elf), NativeImageKind.ELF)
        self.assertEqual(extract_cymeta_section(macho), payload)
        self.assertEqual(extract_cymeta_section(elf), payload)

    def test_returns_none_when_native_image_has_no_cymeta_section(self) -> None:
        macho = _synthetic_macho64_with_section("__TEXT", "__const", b"abc")
        elf = _synthetic_elf64_with_section(".rodata", b"abc")

        self.assertIsNone(extract_cymeta_section(macho))
        self.assertIsNone(extract_cymeta_section(elf))

    def test_cymeta_section_ir_selects_target_section_convention(self) -> None:
        darwin_ir = cymeta_section_ir(
            b"\x01\x02", symbol="__cymeta_demo", target_triple="arm64-apple-darwin25.0.0"
        )
        linux_ir = cymeta_section_ir(
            b"\x01\x02", symbol="__cymeta_demo", target_triple="x86_64-unknown-linux-gnu"
        )

        self.assertIn('section "__CY,__cymeta"', darwin_ir)
        self.assertIn('section ".cymeta"', linux_ir)

    def test_cymeta_section_ir_starts_its_code_with_a_function_that_never_unwinds(self) -> None:
        ir = cymeta_section_ir(
            b"\x01\x02", symbol="__cymeta_demo", target_triple="arm64-apple-darwin25.0.0"
        )

        # The linker records an unwind entry where the `__text` of the object starts. Without a
        # function there, the entry falls on the first function of the Cy support runtime.
        self.assertEqual(ir.count("\ndefine "), 1)
        self.assertIn(
            "define private void @__cymeta_code_anchor() nounwind noinline {\nentry:\n  ret void\n}",
            ir,
        )


class ManifestAndArchiveTests(unittest.TestCase):
    """Verify manifest serialization, SourceSpan roundtrips, and archive validation."""

    def test_manifest_json_roundtrip_preserves_all_descriptors_and_cyi_spans(self) -> None:
        manifest = _sample_manifest()

        restored = CylibManifest.from_json_bytes(manifest.to_json_bytes())

        self.assertEqual(restored, manifest)
        self.assertEqual(
            restored.exported_symbols(),
            (
                "cydshim__entry_twice",
                "demo__Counter____init__",
                "demo__LIMIT",
                "demo__sealed",
            ),
        )
        source_span = restored.cyi_source_span("Counter")
        name_span = restored.cyi_name_span("Counter")
        assert source_span is not None and name_span is not None
        self.assertEqual((source_span.start.line, source_span.end.line), (8, 15))
        self.assertEqual((name_span.start.column, name_span.end.column), (6, 13))

    def test_archive_roundtrip_for_static_and_embedded_dynamic_images(self) -> None:
        static_archive = CylibArchive.create(
            _sample_manifest(linkage=Linkage.STATIC),
            template_source="def twice[T](x: T) -> T:\n    return x\n",
            provider_ir="; provider ir\n",
            native_object=b"\xcf\xfa\xed\xfeobject",
            solidified_objects={"dep/base": b"dep-obj"},
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "demo.cylib")
            _ = static_archive.write_static(path)
            loaded_static = CylibArchive.read(path)

        self.assertEqual(loaded_static.fingerprint, static_archive.fingerprint)
        self.assertEqual(loaded_static.solidified_objects(), {"dep/base": b"dep-obj"})

        dyn_archive = CylibArchive.create(
            _sample_manifest(linkage=Linkage.DYNAMIC),
            template_source="def twice[T](x: T) -> T:\n    return x\n",
            provider_ir="; provider ir\n",
        )
        elf_cylib = _synthetic_elf64_with_section(
            CYMETA_ELF_SECTION, dyn_archive.encode_container()
        )
        loaded_dyn = CylibArchive.from_bytes(elf_cylib)
        self.assertEqual(loaded_dyn.fingerprint, dyn_archive.fingerprint)
        self.assertEqual(loaded_dyn.manifest.linkage, Linkage.DYNAMIC)

    def test_archive_rejects_abi_version_or_linkage_mismatch(self) -> None:
        manifest = _sample_manifest(linkage=Linkage.DYNAMIC)
        bad_static = SectionContainer(
            kind=ContainerKind.CYLIB,
            abi_version=CYLIB_ABI_VERSION,
            sections={
                "manifest": manifest.to_json_bytes(),
                "template": b"",
                "provider_ir": b"",
            },
        ).encode()
        with self.assertRaises(CylibIntegrityError):
            _ = CylibArchive.from_bytes(bad_static)

        future_abi = SectionContainer(
            kind=ContainerKind.CYLIB,
            abi_version=CYLIB_ABI_VERSION + 1,
            sections={
                "manifest": _sample_manifest(linkage=Linkage.STATIC).to_json_bytes(),
                "template": b"",
                "provider_ir": b"",
                "object": b"obj",
            },
        ).encode()
        with self.assertRaises(CylibIntegrityError):
            _ = CylibArchive.from_bytes(future_abi)


if __name__ == "__main__":
    _ = unittest.main()
