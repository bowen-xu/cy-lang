"""In-memory model and file I/O of a `.cylib` artifact.

A static `.cylib` file *is* a cymeta container. A dynamic `.cylib` is a native
shared library whose cymeta section holds the container. ``CylibArchive.read``
accepts both, so importers never need to know which linkage they received.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from cyc.cylib.container import (
    CYLIB_ABI_VERSION,
    ContainerKind,
    SectionContainer,
    is_container_bytes,
)
from cyc.cylib.errors import CylibFormatError, CylibIntegrityError
from cyc.cylib.manifest import CylibManifest, Linkage
from cyc.cylib.native_image import detect_native_image, extract_cymeta_section

__all__: list[str] = [
    "SECTION_MANIFEST",
    "SECTION_OBJECT",
    "SECTION_PROVIDER_IR",
    "SECTION_TEMPLATE",
    "SOLIDIFIED_IR_SECTION_PREFIX",
    "SOLIDIFIED_SECTION_PREFIX",
    "CylibArchive",
    "write_bytes_atomically",
]

SECTION_MANIFEST: Final[str] = "manifest"
SECTION_TEMPLATE: Final[str] = "template"
SECTION_PROVIDER_IR: Final[str] = "provider_ir"
SECTION_OBJECT: Final[str] = "object"
SOLIDIFIED_SECTION_PREFIX: Final[str] = "solidified/"
SOLIDIFIED_IR_SECTION_PREFIX: Final[str] = "solidified_ir/"


@dataclass(frozen=True, slots=True)
class CylibArchive:
    """Verified `.cylib` content.

    Attributes:
        manifest: Authoritative manifest decoded from the container.
        container: Verified section container (fingerprint already checked).
        path: Absolute file path the archive was read from, if any.
    """

    manifest: CylibManifest
    container: SectionContainer
    path: str | None = None

    @classmethod
    def create(
        cls,
        manifest: CylibManifest,
        *,
        template_source: str,
        provider_ir: str,
        native_object: bytes | None = None,
        solidified_objects: Mapping[str, bytes] | None = None,
        solidified_irs: Mapping[str, str] | None = None,
    ) -> CylibArchive:
        """Assemble a new archive from its parts.

        Args:
            manifest: Final manifest (including `.cyi` line mapping).
            template_source: Sealed source template used for HIR rematerialization.
            provider_ir: Prepared provider LLVM IR (interface ABI sidecar; also
                the linkable module of a static archive).
            native_object: Native object bytes; required for static linkage.
            solidified_objects: Converged dynamic-cache objects keyed by name.
            solidified_irs: Converged LLVM IR modules keyed by name (for JIT runs).

        Raises:
            CylibFormatError: If a static archive lacks its native object.
        """

        if manifest.linkage is Linkage.STATIC and native_object is None:
            raise CylibFormatError("static .cylib requires a native object payload")
        sections: dict[str, bytes] = {
            SECTION_MANIFEST: manifest.to_json_bytes(),
            SECTION_TEMPLATE: template_source.encode("utf-8"),
            SECTION_PROVIDER_IR: provider_ir.encode("utf-8"),
        }
        if native_object is not None:
            sections[SECTION_OBJECT] = native_object
        for name, payload in (solidified_objects or {}).items():
            sections[SOLIDIFIED_SECTION_PREFIX + name] = payload
        for name, ir_text in (solidified_irs or {}).items():
            sections[SOLIDIFIED_IR_SECTION_PREFIX + name] = ir_text.encode("utf-8")
        container = SectionContainer(
            kind=ContainerKind.CYLIB, abi_version=CYLIB_ABI_VERSION, sections=sections
        )
        return cls(manifest=manifest, container=container)

    @property
    def fingerprint(self) -> str:
        """Return the SHA-256 content fingerprint."""

        return self.container.fingerprint()

    @property
    def module_name(self) -> str:
        """Return the provider module name."""

        return self.manifest.module_name

    @property
    def template_source(self) -> str:
        """Return the sealed template source."""

        return self.container.section(SECTION_TEMPLATE).decode("utf-8")

    @property
    def provider_ir(self) -> str:
        """Return the prepared provider LLVM IR."""

        return self.container.section(SECTION_PROVIDER_IR).decode("utf-8")

    @property
    def native_object(self) -> bytes | None:
        """Return the static native object payload, if any."""

        return self.container.optional_section(SECTION_OBJECT)

    def solidified_objects(self) -> dict[str, bytes]:
        """Return converged dynamic-cache objects keyed by name."""

        return {
            name.removeprefix(SOLIDIFIED_SECTION_PREFIX): payload
            for name, payload in sorted(self.container.sections.items())
            if name.startswith(SOLIDIFIED_SECTION_PREFIX)
        }

    def solidified_irs(self) -> dict[str, str]:
        """Return converged dynamic-cache LLVM IR modules keyed by name."""

        return {
            name.removeprefix(SOLIDIFIED_IR_SECTION_PREFIX): payload.decode("utf-8")
            for name, payload in sorted(self.container.sections.items())
            if name.startswith(SOLIDIFIED_IR_SECTION_PREFIX)
        }

    def encode_container(self) -> bytes:
        """Return the serialized cymeta container."""

        return self.container.encode()

    def write_static(self, path: str) -> str:
        """Write a static `.cylib` file atomically and return its absolute path."""

        if self.manifest.linkage is not Linkage.STATIC:
            raise CylibFormatError("only static archives are written as bare containers")
        absolute = os.path.abspath(path)
        write_bytes_atomically(absolute, self.encode_container())
        return absolute

    @classmethod
    def from_bytes(cls, data: bytes, *, path: str | None = None) -> CylibArchive:
        """Decode an archive from static-container or native-image bytes.

        Raises:
            CylibFormatError: If the bytes carry no valid cymeta container.
            CylibIntegrityError: If the fingerprint, ABI version, or linkage
                recorded in the manifest is inconsistent with the file.
        """

        native_kind = detect_native_image(data)
        if is_container_bytes(data):
            payload = data
        elif native_kind is not None:
            section = extract_cymeta_section(data)
            if section is None:
                raise CylibFormatError("native image has no cymeta section; not a .cylib")
            payload = section
        else:
            raise CylibFormatError("file is not a .cylib (unknown magic)")
        container = SectionContainer.decode(payload)
        if container.kind is not ContainerKind.CYLIB:
            raise CylibFormatError("cymeta container is not a .cylib payload")
        if container.abi_version != CYLIB_ABI_VERSION:
            raise CylibIntegrityError(
                f".cylib ABI version {container.abi_version} is incompatible with "
                + f"compiler ABI version {CYLIB_ABI_VERSION}"
            )
        manifest = CylibManifest.from_json_bytes(container.section(SECTION_MANIFEST))
        expected_linkage = Linkage.DYNAMIC if native_kind is not None else Linkage.STATIC
        if manifest.linkage is not expected_linkage:
            raise CylibIntegrityError(
                f"manifest declares {manifest.linkage} linkage but file is {expected_linkage}"
            )
        return cls(manifest=manifest, container=container, path=path)

    @classmethod
    def read(cls, path: str) -> CylibArchive:
        """Read and verify a `.cylib` file.

        Raises:
            CylibFormatError: If the file cannot be read or decoded.
        """

        absolute = os.path.abspath(path)
        try:
            with open(absolute, "rb") as handle:
                data = handle.read()
        except OSError as error:
            raise CylibFormatError(f"cannot read .cylib {absolute}: {error}") from error
        return cls.from_bytes(data, path=absolute)


def write_bytes_atomically(path: str, payload: bytes) -> None:
    """Write bytes through a sibling temporary file and atomic rename."""

    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=".cylib-", dir=directory)
    try:
        with os.fdopen(handle, "wb") as stream:
            _ = stream.write(payload)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise
