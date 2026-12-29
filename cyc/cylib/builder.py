"""Build `.cylib` artifacts (and their `.cyi` stubs) from Cy source modules."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import tempfile
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from typing import Final, Protocol

from cyc.atomic_file import write_bytes_atomically
from cyc.cylib.archive import CylibArchive
from cyc.cylib.cyi_exporter import cyi_path_for, layout_cyi_spans, render_cyi
from cyc.cylib.errors import CylibBuildError
from cyc.cylib.forced_truncation import ForcedTruncationSession, forced_dynamic_session
from cyc.cylib.loader import template_origin_archive
from cyc.cylib.manifest import (
    CylibManifest,
    DynamicInterface,
    InterfaceAbiModuleEntry,
    Linkage,
)
from cyc.cylib.manifest_extract import ManifestExtractor
from cyc.cylib.native_link import (
    emit_cymeta_object,
    link_shared_library_isolated,
    native_target_triple,
)
from cyc.cylib.source_template import (
    prune_unused_converged_imports,
    prune_unused_private_top_level_functions,
    seal_function_bodies,
)
from cyc.hir.nodes import HirModule

__all__: list[str] = [
    "CylibBuildRequest",
    "CylibBuildResult",
    "CylibBuilder",
    "SolidifiedInterfaces",
    "cyi_path_for",
]

_DEFINE_RE: Final[re.Pattern[str]] = re.compile(
    r'^define\s+(?P<linkage>[^@\n]*)@(?:"(?P<quoted>[^"]+)"|(?P<bare>[\w.$]+))\s*\(',
    re.MULTILINE,
)
_GLOBAL_RE: Final[re.Pattern[str]] = re.compile(
    r'^@(?:"(?P<quoted>[^"]+)"|(?P<bare>[\w.$]+))\s*=\s*(?P<linkage>[^\n]*)$', re.MULTILINE
)
_LOCAL_LINKAGES: Final[tuple[str, ...]] = ("internal", "private", "available_externally")


class _BuildProfiler(Protocol):
    """Profiler capability accepted by the builder and compiler entry points."""

    def stage(self, name: str, **meta: object) -> AbstractContextManager[None]:
        """Return a timing context."""

        ...

    def event(self, name: str, **meta: object) -> None:
        """Record an event."""

        ...

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """Record an intermediate artifact."""

        ...


@dataclass(frozen=True, slots=True)
class SolidifiedInterfaces:
    """Dynamic interfaces converged from `.cyd` caches during outer packaging.

    Attributes:
        objects: Native objects implementing the entrypoints, keyed by name.
        interfaces: Entrypoints the objects provide.
        ir_modules: Prepared LLVM IR modules paired with ``objects`` for JIT runs.
    """

    objects: Mapping[str, bytes] = field(default_factory=dict[str, bytes])
    interfaces: tuple[DynamicInterface, ...] = ()
    ir_modules: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True, slots=True)
class CylibBuildRequest:
    """Inputs of one `.cylib` build."""

    source_path: str
    output_path: str | None = None
    linkage: Linkage = Linkage.STATIC
    opt_level: int = 0
    typeflow_return_gate: str = "off"
    emit_cyi: bool = True
    load_std_prelude: bool = True
    prune_private_template_functions: bool = False
    search_paths: tuple[str, ...] = ()
    forced_dynamic_modules: tuple[str, ...] = ()
    solidified: SolidifiedInterfaces = SolidifiedInterfaces()
    # Outer packaging hook: receives the prepared provider IR and recorded
    # forced-dynamic specializations, returning converged payloads.
    dynamic_dependency_solidifier: (
        Callable[[str, ForcedTruncationSession], SolidifiedInterfaces] | None
    ) = None


@dataclass(frozen=True, slots=True)
class CylibBuildResult:
    """Artifacts written by a `.cylib` build."""

    archive: CylibArchive
    cylib_path: str
    cyi_path: str | None


class CylibBuilder:
    """Package one Cy source module into a `.cylib` plus `.cyi`.

    Args:
        profiler: Optional compiler profiler forwarded to compilation stages.
    """

    _profiler: _BuildProfiler | None

    def __init__(self, profiler: _BuildProfiler | None = None) -> None:
        self._profiler = profiler

    def build(self, request: CylibBuildRequest) -> CylibBuildResult:
        """Build and write the artifacts described by ``request``.

        Raises:
            CylibBuildError: If the module cannot be packaged.
        """

        source_path = os.path.abspath(request.source_path)
        module_name = os.path.splitext(os.path.basename(source_path))[0]
        output = os.path.abspath(request.output_path or os.path.splitext(source_path)[0] + ".cylib")
        with open(source_path, encoding="utf-8") as handle:
            source = handle.read()

        # Step 1: Load semantic HIR; it fixes the import policy and the exact
        # declarations whose spans anchor every captured signature.
        hir_module, imports_cylibs = self._load_semantic_hir(source_path, module_name, request)

        # Step 2: Compile the prepared provider IR inside a forced-dynamic session
        # when outer packaging converges `.cyd` dependencies.
        with forced_dynamic_session(request.forced_dynamic_modules) as truncation_session:
            provider_ir = self._provider_ir(source_path, request, externalize=imports_cylibs)
        solidified = request.solidified
        if request.dynamic_dependency_solidifier is not None:
            solidified = request.dynamic_dependency_solidifier(provider_ir, truncation_session)
        request = replace(request, solidified=solidified)

        # Step 3: Extract the authoritative manifest and assign `.cyi` lines,
        # which the fingerprint covers.
        extracted = ManifestExtractor(
            hir_module, source, _external_definitions(provider_ir)
        ).extract()
        manifest = CylibManifest(
            module_name=module_name,
            linkage=request.linkage,
            source_digest=hashlib.sha256(source.encode("utf-8")).hexdigest(),
            target_triple=native_target_triple(),
            opt_level=request.opt_level,
            classes=extracted.classes,
            functions=extracted.functions,
            globals=extracted.globals,
            interface_abi=_interface_abi_entries(provider_ir),
        ).with_dynamic_interfaces(request.solidified.interfaces)
        cyi_lines, cyi_spans = layout_cyi_spans(manifest)
        manifest = manifest.with_cyi_lines(cyi_lines, cyi_spans)

        # Step 4: Seal provider-truncated `@interface` bodies; when outer packaging
        # converges external dependencies, also seal compiled non-template bodies
        # and prune internal-only imports of converged providers so the outer
        # `.cylib` can be distributed without them.
        converged_modules = frozenset(
            {
                *(entry.provider_module for entry in request.solidified.interfaces),
                *(name.split("/", 1)[0] for name in request.solidified.objects),
            }
        )
        lines_to_seal = list(extracted.sealed_keyword_lines)
        if converged_modules:
            lines_to_seal.extend(extracted.non_template_keyword_lines)
        template = seal_function_bodies(source, lines_to_seal)
        if converged_modules:
            template = prune_unused_converged_imports(template, converged_modules)
        if request.prune_private_template_functions:
            template = prune_unused_private_top_level_functions(template)

        # Step 5: Produce the native payload and write the artifact.
        archive = self._write_archive(manifest, template, provider_ir, output, request)

        # Step 6: Export the read-only `.cyi` stub bound to the fingerprint.
        cyi_path = _write_cyi(archive, output) if request.emit_cyi else None
        return CylibBuildResult(archive=archive, cylib_path=output, cyi_path=cyi_path)

    def _load_semantic_hir(
        self, source_path: str, module_name: str, request: CylibBuildRequest
    ) -> tuple[HirModule, bool]:
        """Load HIR and enforce that imports are builtin modules or `.cylib` providers."""

        # Local import: the HIR loader imports `cyc.cylib.loader` itself.
        from cyc.hir.modules import (
            BUILTINS_DIR,
            ModuleLoadError,
            load_semantic_hir,
        )

        search_paths = [os.path.dirname(source_path), *request.search_paths, os.getcwd()]
        try:
            module = load_semantic_hir(
                source_path,
                search_paths=search_paths,
                include_entry_declarations=False,
                module_name_override=module_name,
                profiler=self._profiler,
                load_std_prelude=request.load_std_prelude,
            )
        except ModuleLoadError as error:
            raise CylibBuildError(str(error)) from error
        builtin_root = os.path.abspath(BUILTINS_DIR) + os.sep
        imports_cylibs = False
        for imported in module.module_metadata.resolved_import_modules:
            path = os.path.abspath(imported.source_path or "")
            if path.startswith(builtin_root):
                continue
            if template_origin_archive(path) is not None:
                imports_cylibs = True
                continue
            raise CylibBuildError(
                f"{module_name}: import of source module {imported.name!r} is not supported "
                + "inside a .cylib; package it as its own .cylib first"
            )
        return module, imports_cylibs

    def _provider_ir(
        self, source_path: str, request: CylibBuildRequest, *, externalize: bool
    ) -> str:
        # Local import: the compiler imports `cyc.cylib.loader`;
        # deferring it keeps module import order acyclic.
        from cyc.main_dependencies import prepared_dependency_source_ir

        try:
            return prepared_dependency_source_ir(
                source_path,
                opt_level=request.opt_level,
                profiler=self._profiler,
                typeflow_return_gate=request.typeflow_return_gate,
                externalize_imports=externalize,
                qualify_public_functions=True,
                load_std_prelude=request.load_std_prelude,
                search_paths=request.search_paths,
            )
        except (RuntimeError, ValueError) as error:
            raise CylibBuildError(f"failed to compile {source_path}: {error}") from error

    def _write_archive(
        self,
        manifest: CylibManifest,
        template: str,
        provider_ir: str,
        output: str,
        request: CylibBuildRequest,
    ) -> CylibArchive:
        # Local import: the compiler imports `cyc.cylib.loader`;
        # deferring it keeps module import order acyclic.
        from cyc.support import emit_object

        with tempfile.TemporaryDirectory(prefix=".cylib-build-") as workdir:
            code_object = os.path.join(workdir, f"{manifest.module_name}.o")
            emit_object(provider_ir, code_object, opt_level=request.opt_level)
            if manifest.linkage is Linkage.STATIC:
                with open(code_object, "rb") as handle:
                    native_object = handle.read()
                archive = CylibArchive.create(
                    manifest,
                    template_source=template,
                    provider_ir=provider_ir,
                    native_object=native_object,
                    solidified_objects=request.solidified.objects,
                    solidified_irs=request.solidified.ir_modules,
                )
                return CylibArchive(
                    manifest=archive.manifest,
                    container=archive.container,
                    path=archive.write_static(output),
                )
            archive = CylibArchive.create(
                manifest, template_source=template, provider_ir=provider_ir
            )
            extra_objects = _materialize_objects(workdir, request.solidified.objects)
            meta_object = emit_cymeta_object(
                archive.encode_container(),
                os.path.join(workdir, "cymeta.o"),
                # Avoid the reserved `cy_` / `__cy_` runtime prefixes policed by
                # support_runtime_policy.
                symbol=f"__cymeta_{manifest.module_name}_{archive.fingerprint[:16]}",
            )
            path = link_shared_library_isolated([code_object, *extra_objects, meta_object], output)
            return CylibArchive(manifest=archive.manifest, container=archive.container, path=path)


def _write_cyi(archive: CylibArchive, cylib_path: str) -> str:
    """Write the read-only `.cyi` stub next to a `.cylib` and return its path."""

    path = cyi_path_for(cylib_path)
    rendering = render_cyi(archive.manifest, archive.fingerprint)
    write_bytes_atomically(path, rendering.text.encode("utf-8"))
    # Mark the stub read-only: it documents the binary and is never compiled.
    os.chmod(path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    return path


def _materialize_objects(directory: str, objects: Mapping[str, bytes]) -> list[str]:
    """Write named object payloads into ``directory`` and return their paths."""

    paths: list[str] = []
    for index, (name, payload) in enumerate(sorted(objects.items())):
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", name)
        path = os.path.join(directory, f"solidified-{index}-{safe}.o")
        with open(path, "wb") as handle:
            _ = handle.write(payload)
        paths.append(path)
    return paths


def _external_definitions(ir: str) -> frozenset[str]:
    """Return symbols defined with external linkage in LLVM IR text."""

    symbols: set[str] = set()
    for match in _DEFINE_RE.finditer(ir):
        if not any(word in match.group("linkage").split() for word in _LOCAL_LINKAGES):
            symbols.add(match.group("quoted") or match.group("bare"))
    for match in _GLOBAL_RE.finditer(ir):
        linkage = match.group("linkage").split()
        if linkage and linkage[0] not in (*_LOCAL_LINKAGES, "external"):
            symbols.add(match.group("quoted") or match.group("bare"))
    return frozenset(symbols)


def _interface_abi_entries(ir: str) -> tuple[InterfaceAbiModuleEntry, ...]:
    """Summarize the interface ABI manifests embedded in provider IR."""

    # Local import: the compiler imports `cyc.cylib.loader`;
    # deferring it keeps module import order acyclic.
    from cyc.interface_abi import parse_interface_abi_manifests

    return tuple(
        InterfaceAbiModuleEntry(
            symbol=item.symbol,
            module_component=item.module_component,
            abi_version=item.abi_version,
            module_hash=item.module_hash,
            vref_count=item.vref_count,
            static_count=item.static_count,
            constructor_count=item.constructor_count,
        )
        for item in parse_interface_abi_manifests(ir)
    )
