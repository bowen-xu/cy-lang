"""File artifact orchestration for Cy executables, libraries, objects, and archives."""

from __future__ import annotations

import os
import tempfile
from contextlib import AbstractContextManager
from importlib import import_module
from typing import TYPE_CHECKING, Protocol, cast

from cyc.lljit_loader import lljit_backend_error_types
from cyc.optimization import parse_optimization_level
from cyc.profiler import NULL_COMPILER_PROFILER

if TYPE_CHECKING:
    from cyc.codegen.debug_manifest import CyDebugManifest

__all__: list[str] = [
    "compile_to_cylib",
    "compile_to_exe",
    "compile_to_object",
    "compile_to_shared_library",
    "compile_to_static_archive",
    "debug_sidecar_paths",
    "default_artifact_path",
    "emit_object",
]

_OBJECT_SUFFIXES: dict[str, str] = {
    "object": ".o",
    "static-archive": ".a",
    "shared-library": ".so",
}


def default_artifact_path(filepath: str, output: str | None, *, emit: str) -> str:
    """Return the absolute path of the artifact a build writes.

    Args:
        filepath: Entry source path.
        output: Requested output path, or ``None`` for the default location.
        emit: Build emit kind.

    Returns:
        Absolute artifact path.

    Raises:
        ValueError: If ``emit`` is not an artifact-producing kind.
    """

    if output:
        return os.path.abspath(output)
    if emit == "executable":
        # Long-standing default: every ``.cy`` occurrence is dropped, not only a suffix.
        return os.path.abspath(filepath.replace(".cy", ""))
    suffix = _OBJECT_SUFFIXES.get(emit)
    if suffix is None:
        raise ValueError(f"no default artifact path for emit kind: {emit}")
    return os.path.abspath(os.path.splitext(filepath)[0] + suffix)


def debug_sidecar_paths(artifact_path: str, *, emit: str, debug_info: bool) -> tuple[str, ...]:
    """Return the files a debug build writes next to its artifact.

    Executables and shared libraries keep their object under ``.cy-debug/`` so Mach-O
    ``OSO`` entries stay resolvable; every debug artifact also gets a
    ``.cy-debug.json`` manifest. A static archive carries no debug sidecars.

    Args:
        artifact_path: Absolute path of the main artifact.
        emit: Build emit kind.
        debug_info: Whether the build produces debug information.

    Returns:
        Sidecar paths in write order; empty for non-debug builds.
    """

    if not debug_info:
        return ()
    manifest_path = artifact_path + ".cy-debug.json"
    if emit == "object":
        return (manifest_path,)
    if emit not in {"executable", "shared-library"}:
        return ()
    object_path = os.path.join(
        os.path.dirname(artifact_path),
        ".cy-debug",
        os.path.basename(artifact_path) + ".o",
    )
    return (object_path, manifest_path)


def _native_backend_failures() -> tuple[type[Exception], ...]:
    """Return the exception types allowed to convert into runtime errors at the artifact emission boundary."""

    return (
        AttributeError,
        KeyError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
        *lljit_backend_error_types(),
    )


class _ArtifactProfiler(Protocol):
    """Describe the minimal profiler phase protocol used by artifact orchestration."""

    def stage(self, name: str, **meta: object) -> AbstractContextManager[None]:
        """Return a context manager that records an artifact phase."""

        ...

    def event(self, name: str, **meta: object) -> None:
        """Record an artifact orchestration event."""

        ...

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """Save an artifact orchestration snapshot."""

        ...


class _LinkerCapability(Protocol):
    """Describe the minimal fields for final artifact linker capability."""

    @property
    def available(self) -> bool:
        """Report whether the linker is available."""

        ...

    @property
    def message(self) -> str:
        """Report diagnostic information when the linker is unavailable."""

        ...


class _LLJITArtifactModule(Protocol):
    """Describe the LLJIT native capabilities used by artifact emission."""

    def emit_object_file(
        self,
        ir: str,
        output_path: str,
        *,
        opt_level: int = 0,
        module_name: str | None = None,
    ) -> object:
        """Emit LLVM IR to an object file."""

        ...


class _SupportFacade(Protocol):
    """Describe the support facade capabilities consumed by the artifact orchestrator."""

    def require_in_process_linker(
        self, *, profiler: _ArtifactProfiler, context: str
    ) -> _LinkerCapability:
        """Return the in-process executable linker capability."""

        ...

    def require_in_process_shared_library_linker(
        self, *, profiler: _ArtifactProfiler, context: str
    ) -> _LinkerCapability:
        """Return the in-process shared library linker capability."""

        ...

    def compile_file(
        self,
        filepath: str,
        *,
        opt_level: int,
        typeflow_return_gate: str | None,
        profiler: _ArtifactProfiler,
    ) -> str:
        """Compile a source file and return the main module LLVM IR."""

        ...

    def compile_file_with_debug_manifest(
        self,
        filepath: str,
        *,
        opt_level: int,
        typeflow_return_gate: str | None,
        profiler: _ArtifactProfiler,
    ) -> tuple[str, CyDebugManifest]:
        """Compile a source file in debug mode and return LLVM IR with a debug metadata manifest."""

        ...

    def _interface_abi_materialization_inputs(
        self,
        *,
        interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None,
        linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None,
    ) -> list[str]: ...

    def link_support_into_module(
        self,
        main_ir: str,
        *,
        dependency_ir_modules: list[str] | tuple[str, ...] | None,
        interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None,
        interface_abi_ir_modules: list[str] | tuple[str, ...] | None,
        opt_level: int,
        profiler: _ArtifactProfiler,
    ) -> str:
        """Link support and dependency IR into the main module."""

        ...

    def emit_object(self, ir: str, output_path: str, *, opt_level: int) -> None:
        """Emit LLVM IR to an object file."""

        ...

    def link_exe(
        self,
        obj_path: str,
        exe_path: str,
        *,
        extra_objects: list[str],
        profiler: _ArtifactProfiler,
    ) -> None:
        """Link object files into an executable."""

        ...

    def link_shared_library(
        self,
        obj_path: str,
        shared_library_path: str,
        *,
        extra_objects: list[str],
        profiler: _ArtifactProfiler,
    ) -> None:
        """Link object files into a shared library."""

        ...

    def compile_to_object(
        self,
        filepath: str,
        output: str,
        *,
        main_ir: str | None,
        dependency_ir_modules: list[str] | tuple[str, ...] | None,
        interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None,
        interface_abi_ir_modules: list[str] | tuple[str, ...] | None,
        opt_level: int,
        typeflow_return_gate: str | None,
        profiler: _ArtifactProfiler,
    ) -> str:
        """Compile and write an object file."""

        ...

    def create_static_archive_in_process(
        self,
        archive_path: str,
        object_paths: tuple[str, ...],
        *,
        profiler: _ArtifactProfiler,
    ) -> int:
        """Create a static archive in-process."""

        ...

    def load_lljit(self) -> _LLJITArtifactModule:
        """Load the LLJIT module used by artifact emission."""

        ...


def _support_facade() -> _SupportFacade:
    """Lazily load the compatibility facade so public monkeypatch/dependency-injection contracts remain effective.

    Use dynamic import to isolate the reverse runtime dependency between the artifact
    orchestrator and the support facade; support only calls this after module load,
    so initialization order is unchanged.
    """

    return cast(_SupportFacade, cast(object, import_module("cyc.support")))


def _materialization_inputs(
    support: _SupportFacade,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None,
) -> list[str]:
    """Read the compatible ABI input re-export from the support facade."""
    # Cross-module facade contract.
    return support._interface_abi_materialization_inputs(  # pyright: ignore[reportPrivateUsage]
        interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
        linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
    )


def _compile_to_exe(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    dependency_object_paths: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    linker_capability: _LinkerCapability | None = None,
    profiler: _ArtifactProfiler | None = None,
    debug_info: bool = False,
    debug_manifest: CyDebugManifest | None = None,
) -> str:
    support = _support_facade()
    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    if linker_capability is None:
        linker_capability = support.require_in_process_linker(
            profiler=profiler, context="cy build executable generation"
        )
    elif not linker_capability.available:
        error_prefix = "cy build executable generation requires in-process executable linking"
        raise RuntimeError(f"{error_prefix}: {linker_capability.message}")
    dependency_objects = tuple(
        os.path.abspath(path) for path in (dependency_object_paths or ())
    )
    for path in dependency_objects:
        if not os.path.exists(path):
            raise RuntimeError(f"dependency object file not found: {path}")
    ir_str = main_ir
    resolved_manifest = debug_manifest
    if ir_str is None:
        if debug_info:
            ir_str, resolved_manifest = support.compile_file_with_debug_manifest(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
        else:
            ir_str = support.compile_file(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
    linked_ir = support.link_support_into_module(
        ir_str,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=_materialization_inputs(
            support,
            interface_abi_materialization_ir_modules,
            linkable_interface_abi_ir_modules,
        ),
        interface_abi_ir_modules=interface_abi_ir_modules,
        opt_level=normalized_opt_level,
        profiler=profiler,
    )

    exe_file = default_artifact_path(filepath, output, emit="executable")
    exe_parent = os.path.dirname(exe_file) or "."
    os.makedirs(exe_parent, exist_ok=True)
    if debug_info:
        obj_file, manifest_path = debug_sidecar_paths(
            exe_file, emit="executable", debug_info=True
        )
        os.makedirs(os.path.dirname(obj_file), exist_ok=True)
        with profiler.stage(
            "build.emit_object", output=obj_file, opt_level=normalized_opt_level
        ):
            support.emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        with profiler.stage("build.link_exe", output=exe_file):
            support.link_exe(
                obj_file,
                exe_file,
                extra_objects=list(dependency_objects),
                profiler=profiler,
            )
        if resolved_manifest is not None:
            _ = resolved_manifest.with_object_paths(
                (obj_file, *dependency_objects)
            ).write_json(manifest_path)
        return exe_file
    with tempfile.TemporaryDirectory(prefix=".build-exe-", dir=exe_parent) as tmpdir:
        obj_file = os.path.join(tmpdir, os.path.basename(exe_file) + ".o")
        with profiler.stage(
            "build.emit_object", output=obj_file, opt_level=normalized_opt_level
        ):
            support.emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        with profiler.stage("build.link_exe", output=exe_file):
            support.link_exe(
                obj_file,
                exe_file,
                extra_objects=list(dependency_objects),
                profiler=profiler,
            )
    return exe_file


def _compile_to_shared_library(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    dependency_object_paths: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    linker_capability: _LinkerCapability | None = None,
    profiler: _ArtifactProfiler | None = None,
    debug_info: bool = False,
    debug_manifest: CyDebugManifest | None = None,
) -> str:
    """Compile a Cy module to a shared library without invoking external tools."""
    support = _support_facade()

    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    if linker_capability is None:
        linker_capability = support.require_in_process_shared_library_linker(
            profiler=profiler,
            context="cy build shared-library generation",
        )
    elif not linker_capability.available:
        error_prefix = (
            "cy build shared-library generation requires in-process "
            "shared-library linking"
        )
        raise RuntimeError(f"{error_prefix}: {linker_capability.message}")
    dependency_objects = tuple(
        os.path.abspath(path) for path in (dependency_object_paths or ())
    )
    for path in dependency_objects:
        if not os.path.exists(path):
            raise RuntimeError(f"dependency object file not found: {path}")
    ir_str = main_ir
    resolved_manifest = debug_manifest
    if ir_str is None:
        if debug_info:
            ir_str, resolved_manifest = support.compile_file_with_debug_manifest(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
        else:
            ir_str = support.compile_file(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
    linked_ir = support.link_support_into_module(
        ir_str,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=_materialization_inputs(
            support,
            interface_abi_materialization_ir_modules,
            linkable_interface_abi_ir_modules,
        ),
        interface_abi_ir_modules=interface_abi_ir_modules,
        opt_level=normalized_opt_level,
        profiler=profiler,
    )

    shared_file = default_artifact_path(filepath, output, emit="shared-library")
    shared_parent = os.path.dirname(shared_file) or "."
    os.makedirs(shared_parent, exist_ok=True)
    if debug_info:
        obj_file, manifest_path = debug_sidecar_paths(
            shared_file, emit="shared-library", debug_info=True
        )
        os.makedirs(os.path.dirname(obj_file), exist_ok=True)
        with profiler.stage(
            "build.emit_object", output=obj_file, opt_level=normalized_opt_level
        ):
            support.emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        with profiler.stage("build.link_shared_library", output=shared_file):
            support.link_shared_library(
                obj_file,
                shared_file,
                extra_objects=list(dependency_objects),
                profiler=profiler,
            )
        if resolved_manifest is not None:
            _ = resolved_manifest.with_object_paths(
                (obj_file, *dependency_objects)
            ).write_json(manifest_path)
        return shared_file
    with tempfile.TemporaryDirectory(
        prefix=".build-shared-", dir=shared_parent
    ) as tmpdir:
        obj_file = os.path.join(tmpdir, os.path.basename(shared_file) + ".o")
        with profiler.stage(
            "build.emit_object", output=obj_file, opt_level=normalized_opt_level
        ):
            support.emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        with profiler.stage("build.link_shared_library", output=shared_file):
            support.link_shared_library(
                obj_file,
                shared_file,
                extra_objects=list(dependency_objects),
                profiler=profiler,
            )
    return shared_file


def _compile_to_object(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler: _ArtifactProfiler | None = None,
    debug_info: bool = False,
    debug_manifest: CyDebugManifest | None = None,
) -> str:
    """Compile a Cy module to a native object without invoking external tools."""
    support = _support_facade()

    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    ir_str = main_ir
    resolved_manifest = debug_manifest
    if ir_str is None:
        if debug_info:
            ir_str, resolved_manifest = support.compile_file_with_debug_manifest(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
        else:
            ir_str = support.compile_file(
                filepath,
                opt_level=normalized_opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
            )
    linked_ir = support.link_support_into_module(
        ir_str,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=_materialization_inputs(
            support,
            interface_abi_materialization_ir_modules,
            linkable_interface_abi_ir_modules,
        ),
        interface_abi_ir_modules=interface_abi_ir_modules,
        opt_level=normalized_opt_level,
        profiler=profiler,
    )
    object_file = default_artifact_path(filepath, output, emit="object")
    with profiler.stage(
        "build.emit_object", output=object_file, opt_level=normalized_opt_level
    ):
        support.emit_object(linked_ir, object_file, opt_level=normalized_opt_level)
    if debug_info and resolved_manifest is not None:
        _ = resolved_manifest.with_object_paths((object_file,)).write_json(
            debug_sidecar_paths(object_file, emit="object", debug_info=True)[0]
        )
    return object_file


def _compile_to_static_archive(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    dependency_object_paths: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler: _ArtifactProfiler | None = None,
) -> str:
    """Compile a Cy module and dependency objects into a static archive."""
    support = _support_facade()

    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    dependency_objects = tuple(
        os.path.abspath(path) for path in (dependency_object_paths or ())
    )
    for path in dependency_objects:
        if not os.path.exists(path):
            raise RuntimeError(f"dependency object file not found: {path}")

    archive_file = default_artifact_path(filepath, output, emit="static-archive")
    archive_parent = os.path.dirname(archive_file) or "."
    os.makedirs(archive_parent, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".build-archive-", dir=archive_parent
    ) as tmpdir:
        object_file = os.path.join(
            tmpdir, os.path.splitext(os.path.basename(filepath))[0] + ".o"
        )
        _ = support.compile_to_object(
            filepath,
            object_file,
            main_ir=main_ir,
            dependency_ir_modules=dependency_ir_modules,
            interface_abi_materialization_ir_modules=_materialization_inputs(
                support,
                interface_abi_materialization_ir_modules,
                linkable_interface_abi_ir_modules,
            ),
            interface_abi_ir_modules=interface_abi_ir_modules,
            opt_level=normalized_opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=profiler,
        )
        with profiler.stage("build.create_static_archive", output=archive_file):
            _ = support.create_static_archive_in_process(
                archive_file,
                (object_file, *dependency_objects),
                profiler=profiler,
            )
    return archive_file


def _emit_object(
    ir_str: str, output_path: str, *, opt_level: str | int | None = 0
) -> None:
    support = _support_facade()
    normalized_opt_level = parse_optimization_level(opt_level)
    lljit = support.load_lljit()
    try:
        _ = lljit.emit_object_file(
            ir_str,
            output_path,
            opt_level=normalized_opt_level,
            module_name=os.path.basename(output_path) or "<cy-object>",
        )
        return
    except _native_backend_failures() as exc:
        raise RuntimeError("native LLJIT object emission failed") from exc


class _CylibCliFacade(Protocol):
    """Describe the `.cylib` packaging entry point loaded lazily by the artifact orchestrator."""

    def build_cylib_by_linkage_name(
        self,
        filepath: str,
        output: str | None,
        *,
        linkage_name: str,
        opt_level: int,
        typeflow_return_gate: str,
        forced_dynamic: tuple[str, ...] = (),
        load_std_prelude: bool = True,
    ) -> str:
        """Package a Cy source module into a `.cylib` artifact."""

        ...


def _compile_to_cylib(
    filepath: str,
    output: str | None = None,
    *,
    linkage: str = "static",
    opt_level: str | int | None = 0,
    typeflow_return_gate: str = "off",
    forced_dynamic_modules: tuple[str, ...] = (),
    load_std_prelude: bool = True,
) -> str:
    """Package a Cy module into a `.cylib` (static container or dynamic native image) plus `.cyi`."""

    # Use dynamic import like `_support_facade()` so `support_artifacts` stays
    # acyclic with `cyc.cylib` (which emits objects via `cyc.support`).
    cli_facade = cast(_CylibCliFacade, cast(object, import_module("cyc.cylib.cli")))
    if not load_std_prelude:
        return cli_facade.build_cylib_by_linkage_name(
            filepath,
            output,
            linkage_name=linkage,
            opt_level=parse_optimization_level(opt_level),
            typeflow_return_gate=typeflow_return_gate,
            forced_dynamic=forced_dynamic_modules,
            load_std_prelude=False,
        )
    return cli_facade.build_cylib_by_linkage_name(
        filepath,
        output,
        linkage_name=linkage,
        opt_level=parse_optimization_level(opt_level),
        typeflow_return_gate=typeflow_return_gate,
        forced_dynamic=forced_dynamic_modules,
    )


# Public artifact orchestration contract; legacy private functions remain for facade and patch seam compatibility.
compile_to_cylib = _compile_to_cylib
compile_to_exe = _compile_to_exe
compile_to_object = _compile_to_object
compile_to_shared_library = _compile_to_shared_library
compile_to_static_archive = _compile_to_static_archive
emit_object = _emit_object
