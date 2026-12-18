"""Fingerprint of the native toolchain behind every build output.

Two things take part in every target key:

- the compiler distribution, fingerprinted by ``cyc.compiler_identity``. The compiler
  core needs that digest for the artifacts it derives from its own files, so it does not
  live here with the driver.
- the native toolchain, fingerprinted here: ``liblljit_native.dylib`` and the Cy support
  runtime archive that is linked into every executable.

The system LLVM and lld dylibs that the native library links against are not
fingerprinted. After upgrading them, run ``cy build --force-build`` or ``cy cache clear``
to drop artifacts produced by the previous toolchain.
"""

from __future__ import annotations

from typing import Protocol, cast

from cyc.compilation_inputs import file_sha256

__all__: list[str] = ["native_toolchain_fingerprint"]


def native_toolchain_fingerprint() -> dict[str, str]:
    """Return digests of the native library and the Cy support runtime archive.

    Returns:
        Mapping of toolchain component name to its hexadecimal SHA-256 digest, or a
        marker when a component is absent.

    Raises:
        ModuleNotFoundError: If neither the workspace nor an installed LLJIT is usable.
    """

    # Local import: loading the package opens the native library, which must not
    # happen merely to answer whether an artifact is up to date. The project loader
    # picks the workspace submodule over a stale installed copy.
    from cyc.lljit_loader import load_lljit

    toolchain = cast(_ToolchainPaths, cast(object, load_lljit()))
    return {
        "native_library": _component_digest(toolchain.native_library_path()),
        "support_archive": _component_digest(
            toolchain.cy_support_runtime_archive_path()
        ),
    }


class _ToolchainPaths(Protocol):
    """Declare the LLJIT path accessors the fingerprint depends on."""

    def native_library_path(self) -> str:
        """Return the path of the loaded native library."""

        ...

    def cy_support_runtime_archive_path(self) -> str | None:
        """Return the path of the Cy support runtime archive, if present."""

        ...


def _component_digest(path: str | None) -> str:
    if path is None:
        return "missing"
    return file_sha256(path) or "unreadable"
