"""`.cyd` incremental dynamic cache anchored to a base `.cylib`.

A `.cyd` is a native shared library built next to (never instead of) a static
`.cylib`. Its cymeta section holds a ``CYD`` container whose index records the
base `.cylib` fingerprint and ABI version, every dynamic entrypoint generated so
far, and the object chunks compiled for them. Rules:

* A `.cyd` whose anchor does not match the base `.cylib` is refused.
* Callers that request already-present entries share the same image without
  recompiling (one dynamic instance per provider build).
* New entries compile only one new chunk; previous chunk objects are relinked
  byte-for-byte.
* ``solidify`` hands every object to outer packaging so final executables and
  outer `.cylib` files never depend on the cache.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Final, Protocol, cast

from cyc.cache_root import mark_cache_entry_used
from cyc.cylib.archive import CylibArchive
from cyc.cylib.builder import SolidifiedInterfaces
from cyc.cylib.container import CYLIB_ABI_VERSION, ContainerKind, SectionContainer
from cyc.cylib.cyd_shims import (
    DynamicEntryRequest,
    SpecializationShim,
    render_specialization_shim,
)
from cyc.cylib.cyd_witness import (
    WITNESS_RT_LLVM_IR,
    WITNESS_RT_MODULE_NAME,
    WITNESS_RT_STUB_SOURCE,
    render_witness_generic_shim,
)
from cyc.cylib.errors import CydCacheError, CylibError
from cyc.cylib.forced_truncation import forced_dynamic_session
from cyc.cylib.json_codec import dump_canonical_json, load_json_object
from cyc.cylib.loader import cylib_cache_root, open_cylib
from cyc.cylib.manifest import DynamicInterface, DynamicInterfaceKind, Linkage
from cyc.cylib.native_image import detect_native_image, extract_cymeta_section
from cyc.cylib.native_link import emit_cymeta_object, link_shared_library_isolated

__all__: list[str] = [
    "CYD_SUFFIX",
    "ChunkArtifact",
    "ChunkCompiler",
    "CydCache",
    "CydEnsureResult",
    "CydIndex",
    "DynamicEntryRequest",
    "TemplateChunkCompiler",
    "open_cyd_for_cylib",
    "read_cyd_index",
]

CYD_SUFFIX: Final[str] = ".cyd"
_SECTION_INDEX: Final[str] = "cyd_index"
_CHUNK_PREFIX: Final[str] = "chunk/"
_CHUNK_IR_PREFIX: Final[str] = "chunk_ir/"

type SharedLibraryLinker = Callable[[Sequence[str], str], str]


@dataclass(frozen=True, slots=True)
class ChunkArtifact:
    """Compiled native object and prepared LLVM IR of one `.cyd` chunk."""

    object_bytes: bytes
    ir_text: str


@dataclass(frozen=True, slots=True)
class CydIndex:
    """Decoded `.cyd` index anchored to one base `.cylib` build."""

    base_module: str
    base_fingerprint: str
    abi_version: int
    entries: tuple[DynamicInterface, ...] = ()
    chunks: dict[str, bytes] = field(default_factory=dict[str, bytes])
    chunk_irs: dict[str, str] = field(default_factory=dict[str, str])
    # Specialized entry key -> name of the chunk that implements it.
    entry_chunks: dict[str, str] = field(default_factory=dict[str, str])

    def entry(self, key: str) -> DynamicInterface | None:
        """Return the entry with ``key`` if present."""

        return next((item for item in self.entries if item.key == key), None)

    def to_container(self) -> SectionContainer:
        """Encode the index and chunk payloads as a ``CYD`` container."""

        index = dump_canonical_json(
            {
                "base_module": self.base_module,
                "base_fingerprint": self.base_fingerprint,
                "abi_version": self.abi_version,
                "entries": [item.to_json() for item in self.entries],
                "chunks": sorted(self.chunks),
                "entry_chunks": dict(sorted(self.entry_chunks.items())),
            }
        )
        sections = {_SECTION_INDEX: index}
        sections.update({_CHUNK_PREFIX + name: data for name, data in self.chunks.items()})
        sections.update(
            {_CHUNK_IR_PREFIX + name: ir.encode("utf-8") for name, ir in self.chunk_irs.items()}
        )
        return SectionContainer(
            kind=ContainerKind.CYD, abi_version=self.abi_version, sections=sections
        )

    @classmethod
    def from_container(cls, container: SectionContainer) -> CydIndex:
        """Decode an index from a verified ``CYD`` container."""

        if container.kind is not ContainerKind.CYD:
            raise CydCacheError("cymeta container is not a .cyd index")
        data = load_json_object(container.section(_SECTION_INDEX), context="cyd_index")
        chunk_names = data.texts("chunks")
        chunks = {name: container.section(_CHUNK_PREFIX + name) for name in chunk_names}
        chunk_irs: dict[str, str] = {}
        for name in chunk_names:
            ir_bytes = container.optional_section(_CHUNK_IR_PREFIX + name)
            if ir_bytes is not None:
                chunk_irs[name] = ir_bytes.decode("utf-8")
        owners = data.child("entry_chunks")
        entry_chunks = {key: owners.text(key) for key in owners.field_names()}
        if not set(entry_chunks.values()) <= set(chunks):
            raise CydCacheError("cyd index references a missing chunk")
        return cls(
            base_module=data.text("base_module"),
            base_fingerprint=data.text("base_fingerprint"),
            abi_version=data.integer("abi_version"),
            entries=tuple(DynamicInterface.from_json(item) for item in data.objects("entries")),
            chunks=chunks,
            chunk_irs=chunk_irs,
            entry_chunks=entry_chunks,
        )


@dataclass(frozen=True, slots=True)
class CydEnsureResult:
    """Outcome of ``CydCache.ensure``.

    Attributes:
        image_path: Shared library implementing the requested entries.
        entries: Entries matching the request, in request order.
        compiled_chunks: Chunks compiled by this call (empty on a cache hit).
        relinked: Whether the image was (re)linked by this call.
        invalidated: Whether a stale `.cyd` with a foreign anchor was discarded.
    """

    image_path: str
    entries: tuple[DynamicInterface, ...]
    compiled_chunks: tuple[str, ...]
    relinked: bool
    invalidated: bool = False


class ChunkCompiler(Protocol):
    """Strategy that compiles a specialization shim into a native object and IR."""

    def compile_chunk(
        self, shim: SpecializationShim, archive: CylibArchive, workdir: str
    ) -> ChunkArtifact:
        """Return the compiled native object and LLVM IR for ``shim``."""

        ...


def read_cyd_index(path: str, archive: CylibArchive) -> CydIndex:
    """Read a `.cyd` and verify it is anchored to ``archive``.

    If ``archive`` came from disk, its `.cylib` file must still exist and match
    ``archive.fingerprint``; a `.cyd` without a matching `.cylib` is always invalid.

    Raises:
        CydCacheError: If the file is unreadable, not a `.cyd`, or anchored to a
            missing, mismatched, or ABI-incompatible `.cylib`.
    """

    _verify_base_archive_present(archive)
    try:
        with open(path, "rb") as handle:
            data = handle.read()
        if detect_native_image(data) is None:
            raise CydCacheError(f"{path} is not a native .cyd image")
        section = extract_cymeta_section(data)
        if section is None:
            raise CydCacheError(f"{path} has no cymeta index section")
        index = CydIndex.from_container(SectionContainer.decode(section))
    except OSError as error:
        raise CydCacheError(f"cannot read .cyd {path}: {error}") from error
    except CydCacheError:
        raise
    except CylibError as error:
        raise CydCacheError(f"corrupt .cyd {path}: {error}") from error
    if index.base_fingerprint != archive.fingerprint or index.base_module != archive.module_name:
        raise CydCacheError(
            f"{path} is anchored to {index.base_module}@{index.base_fingerprint[:16]}, "
            + f"not {archive.module_name}@{archive.fingerprint[:16]}; refusing stale cache"
        )
    if index.abi_version != CYLIB_ABI_VERSION:
        raise CydCacheError(f"{path} uses ABI version {index.abi_version}; refusing")
    return index


def open_cyd_for_cylib(cyd_path: str, cylib_path: str) -> CydIndex:
    """Open ``cyd_path`` only if ``cylib_path`` exists and matches its anchor.

    Raises:
        CydCacheError: If ``cylib_path`` is missing/corrupt or ``cyd_path`` is
            not anchored to it.
    """

    if not os.path.isfile(cylib_path):
        raise CydCacheError(f"refusing .cyd {cyd_path}: base .cylib {cylib_path} is missing")
    try:
        archive = open_cylib(cylib_path)
    except CylibError as error:
        raise CydCacheError(f"refusing .cyd {cyd_path}: invalid base .cylib: {error}") from error
    return read_cyd_index(cyd_path, archive)


def _verify_base_archive_present(archive: CylibArchive) -> None:
    if archive.path is None:
        return
    if not os.path.isfile(archive.path):
        raise CydCacheError(
            f"base .cylib {archive.path} no longer exists; .cyd is invalid without its .cylib"
        )
    try:
        on_disk = open_cylib(archive.path)
    except CylibError as error:
        raise CydCacheError(f"base .cylib {archive.path} is invalid: {error}") from error
    if on_disk.fingerprint != archive.fingerprint:
        raise CydCacheError(
            f"base .cylib {archive.path} changed on disk ({on_disk.fingerprint[:16]} != "
            + f"{archive.fingerprint[:16]}); refusing stale .cyd"
        )


class CydCache:
    """Incremental dynamic cache of one static base `.cylib`.

    Args:
        archive: Verified base archive (must use static linkage).
        cache_dir: Directory holding the `.cyd`; defaults to a fingerprint-keyed
            directory under the Cy cache root.
        compiler: Chunk compilation strategy.
        linker: Shared-library linker (isolated by default; see ``native_link``).
    """

    _archive: CylibArchive
    _path: str
    _compiler: ChunkCompiler
    _linker: SharedLibraryLinker
    _dependency_link_inputs: tuple[str, ...]

    def __init__(
        self,
        archive: CylibArchive,
        *,
        cache_dir: str | None = None,
        compiler: ChunkCompiler | None = None,
        linker: SharedLibraryLinker | None = None,
        dependency_link_inputs: Sequence[str] = (),
    ) -> None:
        if archive.manifest.linkage is not Linkage.STATIC or archive.native_object is None:
            raise CydCacheError(
                f"{archive.module_name}.cylib is already dynamic; link it directly instead of "
                + "deriving a .cyd"
            )
        directory = cache_dir or os.path.join(
            cylib_cache_root(), "cyd", f"{archive.module_name}-{archive.fingerprint[:16]}"
        )
        self._archive = archive
        self._path = os.path.join(os.path.abspath(directory), archive.module_name + CYD_SUFFIX)
        self._compiler = compiler or TemplateChunkCompiler()
        self._linker = linker or link_shared_library_isolated
        self._dependency_link_inputs = tuple(dependency_link_inputs)

    @property
    def path(self) -> str:
        """Return the `.cyd` image path."""

        return self._path

    def current_index(self) -> CydIndex | None:
        """Return the valid index on disk, or ``None`` if absent."""

        if not os.path.exists(self._path):
            return None
        return read_cyd_index(self._path, self._archive)

    def ensure(self, requests: Sequence[DynamicEntryRequest]) -> CydEnsureResult:
        """Guarantee that every requested entry exists in the `.cyd` image.

        Raises:
            CydCacheError: If a request does not name a valid provider entry.
        """

        # Pruning drops an entry of this cache by its age, so the use is recorded before the
        # image is read.
        _ = mark_cache_entry_used(os.path.dirname(self._path))

        # Step 0: Verify the base `.cylib` is still intact before reading or extending `.cyd`.
        _verify_base_archive_present(self._archive)

        # Step 1: Load the anchored index; a foreign anchor is discarded, never reused.
        invalidated = False
        try:
            index = self.current_index()
        except CydCacheError:
            index, invalidated = None, True
        if index is None:
            index = CydIndex(
                base_module=self._archive.module_name,
                base_fingerprint=self._archive.fingerprint,
                abi_version=CYLIB_ABI_VERSION,
            )
        needs_link = invalidated or not os.path.exists(self._path)

        # Step 2: Split requests into hits and missing direct / specialized / witness entries.
        missing = [r for r in _unique(requests) if index.entry(r.key()) is None]
        direct = [
            self._direct_entry(r) for r in missing if not r.type_arguments and not r.witness_driven
        ]
        specialized = [r for r in missing if r.type_arguments]
        witness_generic = [r for r in missing if r.witness_driven]

        # Step 3: Compile incremental chunks only for newly requested entries.
        compiled_names: list[str] = []
        chunks = dict(index.chunks)
        chunk_irs = dict(index.chunk_irs)
        entry_chunks = dict(index.entry_chunks)
        new_entries = list(direct)
        if specialized:
            chunk_name = f"spec-{len(chunks):04d}"
            shim = render_specialization_shim(
                self._archive.manifest, specialized, shim_module=self._shim_module(chunk_name)
            )
            with tempfile.TemporaryDirectory(prefix=".cyd-chunk-") as workdir:
                artifact = self._compiler.compile_chunk(shim, self._archive, workdir)
            chunks[chunk_name] = artifact.object_bytes
            chunk_irs[chunk_name] = artifact.ir_text
            compiled_names.append(chunk_name)
            entry_chunks.update({entry.request.key(): chunk_name for entry in shim.entries})
            new_entries.extend(
                DynamicInterface(
                    key=entry.request.key(),
                    template=entry.request.template,
                    symbol=entry.symbol,
                    kind=DynamicInterfaceKind.SPECIALIZED,
                    provider_module=self._archive.module_name,
                    provider_fingerprint=self._archive.fingerprint,
                    type_arguments=entry.request.type_arguments,
                )
                for entry in shim.entries
            )
        if witness_generic:
            chunk_name = f"vw-{len(chunks):04d}"
            shim = render_witness_generic_shim(
                self._archive.manifest,
                witness_generic,
                shim_module=self._shim_module(chunk_name),
            )
            with tempfile.TemporaryDirectory(prefix=".cyd-chunk-") as workdir:
                artifact = self._compiler.compile_chunk(shim, self._archive, workdir)
            chunks[chunk_name] = artifact.object_bytes
            chunk_irs[chunk_name] = artifact.ir_text
            compiled_names.append(chunk_name)
            entry_chunks.update({entry.request.key(): chunk_name for entry in shim.entries})
            new_entries.extend(
                DynamicInterface(
                    key=entry.request.key(),
                    template=entry.request.template,
                    symbol=entry.symbol,
                    kind=DynamicInterfaceKind.WITNESS_GENERIC,
                    provider_module=self._archive.module_name,
                    provider_fingerprint=self._archive.fingerprint,
                )
                for entry in shim.entries
            )
        compiled = tuple(compiled_names)
        updated = CydIndex(
            base_module=index.base_module,
            base_fingerprint=index.base_fingerprint,
            abi_version=index.abi_version,
            entries=tuple(sorted((*index.entries, *new_entries), key=lambda e: e.key)),
            chunks=chunks,
            chunk_irs=chunk_irs,
            entry_chunks=entry_chunks,
        )

        # Step 4: Relink only when the entry set changed (or the image is missing).
        if new_entries or needs_link:
            self._link(updated)
        resolved = tuple(_require(updated.entry(r.key()), r) for r in requests)
        return CydEnsureResult(
            image_path=self._path,
            entries=resolved,
            compiled_chunks=compiled,
            relinked=bool(new_entries or needs_link),
            invalidated=invalidated,
        )

    def solidify(
        self, requests: Sequence[DynamicEntryRequest] | None = None
    ) -> SolidifiedInterfaces:
        """Return the objects and entries that converge the cache into outer packaging.

        Args:
            requests: Entries the packaging caller actually uses; ``None``
                converges every cached entry. Only chunks implementing the
                selected entries are included (the base object always is).

        Raises:
            CydCacheError: If a selected entry has not been ensured yet.
        """

        index = self.current_index()
        base_object = self._archive.native_object
        if base_object is None:  # Guarded by __init__; kept for type narrowing.
            raise CydCacheError("base archive has no native object")
        objects = {f"{self._archive.module_name}/base": base_object}
        ir_modules = {f"{self._archive.module_name}/base": self._archive.provider_ir}
        if index is None:
            if requests:
                raise CydCacheError("cannot solidify entries that were never ensured")
            return SolidifiedInterfaces(objects=objects, ir_modules=ir_modules)
        if requests is None:
            entries = index.entries
        else:
            entries = tuple(_require(index.entry(r.key()), r) for r in _unique(requests))
        for chunk in sorted(
            {index.entry_chunks[e.key] for e in entries if e.key in index.entry_chunks}
        ):
            key = f"{self._archive.module_name}/{chunk}"
            objects[key] = index.chunks[chunk]
            if chunk in index.chunk_irs:
                ir_modules[key] = index.chunk_irs[chunk]
        return SolidifiedInterfaces(objects=objects, interfaces=entries, ir_modules=ir_modules)

    def _direct_entry(self, request: DynamicEntryRequest) -> DynamicInterface:
        signature = self._archive.manifest.find_function(request.template)
        if signature is None:
            raise CydCacheError(f"{self._archive.module_name} has no callable {request.template!r}")
        if signature.symbol is None:
            raise CydCacheError(
                f"{request.template!r} is a template; request it with type descriptors"
            )
        return DynamicInterface(
            key=request.key(),
            template=request.template,
            symbol=signature.symbol,
            kind=DynamicInterfaceKind.DIRECT,
            provider_module=self._archive.module_name,
            provider_fingerprint=self._archive.fingerprint,
        )

    def _shim_module(self, chunk_name: str) -> str:
        suffix = re.sub(r"[^A-Za-z0-9_]", "_", chunk_name)
        return f"cydshim_{self._archive.module_name}_{self._archive.fingerprint[:12]}_{suffix}"

    def _link(self, index: CydIndex) -> None:
        base_object = self._archive.native_object
        if base_object is None:
            raise CydCacheError("base archive has no native object")
        directory = os.path.dirname(self._path)
        os.makedirs(directory, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".cyd-link-", dir=directory) as workdir:
            objects = [_write(os.path.join(workdir, "base.o"), base_object)]
            for idx, (_name, data) in enumerate(sorted(self._archive.solidified_objects().items())):
                objects.append(_write(os.path.join(workdir, f"solidified-{idx:04d}.o"), data))
            objects.extend(
                _write(os.path.join(workdir, f"{name}.o"), data)
                for name, data in sorted(index.chunks.items())
            )
            objects.extend(self._dependency_link_inputs)
            container = index.to_container()
            objects.append(
                emit_cymeta_object(
                    container.encode(),
                    os.path.join(workdir, "cyd-index.o"),
                    symbol=(
                        f"__cymeta_cyd_{self._archive.module_name}_" + container.fingerprint()[:16]
                    ),
                )
            )
            staged = os.path.join(workdir, os.path.basename(self._path))
            _ = self._linker(objects, staged)
            os.replace(staged, self._path)


class TemplateChunkCompiler:
    """Compile specialization shims against the provider template (static rail)."""

    def compile_chunk(
        self, shim: SpecializationShim, archive: CylibArchive, workdir: str
    ) -> ChunkArtifact:
        """Compile ``shim`` with the provider externalized and return object + IR."""

        # Local import: the compiler imports `cyc.cylib.loader`;
        # deferring it keeps module import order acyclic.
        from cyc.compiler import CompileError
        from cyc.lljit_loader import load_lljit
        from cyc.main_dependencies import prepared_dependency_source_ir
        from cyc.support import emit_object

        # The provider template sits next to the shim so the shim's import
        # resolves to it; externalized lowering then references the base
        # object's exported symbols instead of duplicating provider state.
        template_path = os.path.join(workdir, f"{archive.module_name}.cy")
        shim_path = os.path.join(workdir, f"{shim.module_name}.cy")
        _ = _write(template_path, archive.template_source.encode("utf-8"))
        if shim.requires_witness_runtime:
            rt_stub = os.path.join(workdir, f"{WITNESS_RT_MODULE_NAME}.cy")
            _ = _write(rt_stub, WITNESS_RT_STUB_SOURCE.encode("utf-8"))
        _ = _write(shim_path, shim.source.encode("utf-8"))
        try:
            # Always lower the chunk itself on the static rail so every
            # instantiated specialization of `archive.module_name` is emitted here.
            chunk_search_paths: list[str] = []
            if archive.path:
                chunk_search_paths.append(os.path.dirname(os.path.abspath(archive.path)))
            chunk_search_paths.append(os.getcwd())
            with forced_dynamic_session(()):
                shim_ir = prepared_dependency_source_ir(
                    shim_path,
                    opt_level=archive.manifest.opt_level,
                    externalize_imports=True,
                    qualify_public_functions=True,
                    export_symbol_prefix=archive.module_name,
                    load_std_prelude=archive.module_name != "std",
                    search_paths=chunk_search_paths,
                )
            if shim.requires_witness_runtime:
                linker = cast(_IrLinker, cast(object, load_lljit()))
                shim_ir = linker.link_ir_modules(
                    shim_ir,
                    [WITNESS_RT_LLVM_IR],
                    opt_level=archive.manifest.opt_level,
                    module_name=shim.module_name,
                )
        except (CompileError, RuntimeError, ValueError) as error:
            raise CydCacheError(f"failed to compile dynamic chunk: {error}") from error
        object_path = os.path.join(workdir, f"{shim.module_name}.o")
        emit_object(shim_ir, object_path, opt_level=archive.manifest.opt_level)
        with open(object_path, "rb") as handle:
            return ChunkArtifact(object_bytes=handle.read(), ir_text=shim_ir)


def _unique(requests: Sequence[DynamicEntryRequest]) -> list[DynamicEntryRequest]:
    """Deduplicate requests by key while keeping first-seen order."""

    seen: set[str] = set()
    result: list[DynamicEntryRequest] = []
    for request in requests:
        if request.key() not in seen:
            seen.add(request.key())
            result.append(request)
    return result


def _require(entry: DynamicInterface | None, request: DynamicEntryRequest) -> DynamicInterface:
    if entry is None:
        raise CydCacheError(f"dynamic entry {request.key()!r} was not produced")
    return entry


def _write(path: str, payload: bytes) -> str:
    with open(path, "wb") as handle:
        _ = handle.write(payload)
    return path


class _IrLinker(Protocol):
    """LLJIT capability used to merge companion witness runtime IR into a chunk."""

    def link_ir_modules(
        self,
        main_ir: str,
        modules: list[str],
        *,
        opt_level: int,
        module_name: str,
    ) -> str:
        """Link LLVM IR modules into one module."""

        ...
