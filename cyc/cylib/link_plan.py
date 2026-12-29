"""Link planning for importers of `.cylib` providers (``cy run`` / ``ir`` / ``build``).

The plan discovers which imports resolve to `.cylib` providers and decides,
per provider, how its machine code reaches the importer:

* static `.cylib`: provider IR is linked into the JIT module (``run``) or its
  native object is linked statically (``build``);
* dynamic `.cylib`: the image is ``dlopen``-ed (``run``) or dynamically linked
  (``build``);
* caller-forced dynamic (``--cylib-dynamic MODULE``) on a static `.cylib`: the
  entries the importer actually references are ensured in the provider's
  `.cyd`; ``run`` ``dlopen``-s the `.cyd`, ``build`` converges the `.cyd`
  objects into the output so the artifact never depends on the cache.

Importers are compiled with externalized imports whenever a plan is active, so
non-generic provider code is truncated at its entrypoints while generic
templates are instantiated locally from the trusted template.
"""

from __future__ import annotations

import ctypes
import os
import re
from collections import deque
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Final

from cyc.atomic_file import write_bytes_atomically
from cyc.cache_root import mark_cache_entry_used
from cyc.cylib.archive import CylibArchive
from cyc.cylib.builder import SolidifiedInterfaces
from cyc.cylib.cyd_cache import CydCache, DynamicEntryRequest
from cyc.cylib.errors import CylibError
from cyc.cylib.forced_truncation import (
    ForcedSpecialization,
    ForcedTruncationSession,
    forced_dynamic_session,
)
from cyc.cylib.loader import cylib_cache_root, open_cylib, template_origin_archive
from cyc.cylib.manifest import CylibManifest, DynamicInterface, Linkage, TypeDescriptor

__all__: list[str] = [
    "CylibImport",
    "CylibLinkPlan",
    "discover_cylib_link_plan",
    "requested_dynamic_entries",
]

_DECLARE_RE: Final[re.Pattern[str]] = re.compile(
    r'^declare\s+[^@\n]*@(?:"(?P<quoted>[^"]+)"|(?P<bare>[\w.$]+))\s*\(', re.MULTILINE
)
_MAIN_DEFINE_RE: Final[re.Pattern[str]] = re.compile(
    r'^(?P<prefix>define\s+[^@\n]*?)@(?:"main"|main)\s*\(\s*\)', re.MULTILINE
)
_LIFECYCLE_LINE_RE: Final[re.Pattern[str]] = re.compile(
    r"^@llvm\.global_(?P<kind>ctors|dtors)\b[^\n]*$", re.MULTILINE
)
_LIFECYCLE_FN_RE: Final[re.Pattern[str]] = re.compile(
    r'ptr\s+@(?:"(?P<quoted>__cy_module_[^"]+)"|(?P<bare>__cy_module_[\w.$]+))'
)


@dataclass(frozen=True, slots=True)
class CylibImport:
    """One `.cylib` provider reachable from the importer."""

    module_name: str
    archive: CylibArchive
    forced_dynamic: bool = False

    @property
    def is_dynamic_image(self) -> bool:
        """Return whether the provider itself is a dynamic `.cylib`."""

        return self.archive.manifest.linkage is Linkage.DYNAMIC


@dataclass(slots=True)
class CylibLinkPlan:
    """Resolved `.cylib` link inputs for one importer compilation.

    Attributes:
        imports: `.cylib` providers in discovery order.
        source_import_paths: Plain source modules in the import closure; they
            must be compiled separately whenever imports are externalized.
    """

    imports: tuple[CylibImport, ...] = ()
    source_import_paths: tuple[str, ...] = ()
    _loaded_images: list[ctypes.CDLL] = field(default_factory=list)
    _forced_specializations: dict[str, list[ForcedSpecialization]] = field(
        default_factory=dict[str, list[ForcedSpecialization]]
    )

    @property
    def active(self) -> bool:
        """Return whether any import resolves to a `.cylib`."""

        return bool(self.imports)

    def forced_module_names(self) -> tuple[str, ...]:
        """Return module names forced onto the `.cyd` dynamic rail by the caller."""

        return tuple(item.module_name for item in self.imports if item.forced_dynamic)

    @contextmanager
    def truncation_session(self) -> Generator[ForcedTruncationSession]:
        """Scope MIR forced-dynamic generic truncation and capture its requests."""

        with forced_dynamic_session(self.forced_module_names()) as session:
            yield session
        for spec in session.specializations:
            bucket = self._forced_specializations.setdefault(spec.provider_module, [])
            if spec not in bucket:
                bucket.append(spec)

    def interface_abi_irs(self) -> list[str]:
        """Return provider IR used only for interface ABI materialization."""

        irs: list[str] = []
        for item in self.imports:
            irs.append(item.archive.provider_ir)
            irs.extend(item.archive.solidified_irs().values())
        return irs

    def jit_dependency_irs(self, *, opt_level: int) -> list[str]:
        """Return LLVM IR modules linked into the JIT for static providers and sources."""

        if not self.active:
            return []
        # Local import: the compiler imports `cyc.cylib.loader`;
        # deferring it keeps module import order acyclic.
        from cyc.main_dependencies import prepared_dependency_source_ir

        provided = self._solidified_provider_fingerprints()
        modules: list[str] = []
        for item in self.imports:
            if item.is_dynamic_image or item.forced_dynamic:
                continue
            if item.archive.fingerprint in provided:
                continue
            modules.append(item.archive.provider_ir)
            modules.extend(item.archive.solidified_irs().values())
        modules.extend(
            prepared_dependency_source_ir(path, opt_level=opt_level)
            for path in self.source_import_paths
        )
        return modules

    def ensure_dynamic_caches(self, importer_ir: str) -> tuple[str, ...]:
        """Ensure `.cyd` images for forced-dynamic providers without `dlopen`-ing them."""

        paths: list[str] = []
        resolved_cyds: dict[str, str] = {}
        for item in reversed(self.imports):
            if item.forced_dynamic and not item.is_dynamic_image:
                requests = self._requests_for(item, importer_ir)
                dep_inputs = self._cyd_dependency_link_inputs(item, resolved_cyds)
                image_path = CydCache(
                    item.archive, dependency_link_inputs=dep_inputs
                ).ensure(requests).image_path
                resolved_cyds[item.module_name] = image_path
                paths.append(image_path)
        return tuple(paths)

    def load_dynamic_images(self, importer_ir: str) -> tuple[str, ...]:
        """``dlopen`` dynamic providers (and forced `.cyd` caches) for JIT symbol lookup.

        The JIT resolves process symbols, so images opened with ``RTLD_GLOBAL``
        satisfy the importer's externalized references.

        Returns:
            Paths of the opened images, in load order.
        """

        paths: list[str] = []
        resolved_cyds: dict[str, str] = {}
        for item in reversed(self.imports):
            if item.is_dynamic_image and item.archive.path is not None:
                paths.append(item.archive.path)
            elif item.forced_dynamic:
                requests = self._requests_for(item, importer_ir)
                dep_inputs = self._cyd_dependency_link_inputs(item, resolved_cyds)
                image_path = CydCache(
                    item.archive, dependency_link_inputs=dep_inputs
                ).ensure(requests).image_path
                resolved_cyds[item.module_name] = image_path
                paths.append(image_path)
        for path in paths:
            self._loaded_images.append(ctypes.CDLL(path, mode=ctypes.RTLD_GLOBAL))
        return tuple(paths)

    def bind_jit_lifecycle(self, linked_ir: str) -> str:
        """Run static provider ``@llvm.global_ctors`` / ``dtors`` around JIT ``@main``.

        ``lljit.run_ir`` invokes ``@main`` directly without executing LLVM's
        static constructor/destructor arrays, whereas ``dlopen`` and native
        executables run them via the OS loader. Wrapping ``@main`` for JIT runs
        keeps static `.cylib` globals initialized identically across modes.
        """

        if not self.active:
            return linked_ir
        ctors, dtors = _collect_lifecycle_hooks(linked_ir)
        if not ctors and not dtors:
            return linked_ir
        if _MAIN_DEFINE_RE.search(linked_ir) is None:
            return linked_ir
        rewritten = _MAIN_DEFINE_RE.sub(
            lambda m: f"{m.group('prefix')}@__cylib_jit_entry_body()",
            linked_ir,
            count=1,
        )
        body_lines = ["define i64 @main() {", "entry:"]
        body_lines.extend(f'  call void @"{sym}"()' for sym in ctors)
        body_lines.append("  %rc = call i64 @__cylib_jit_entry_body()")
        body_lines.extend(f'  call void @"{sym}"()' for sym in reversed(dtors))
        body_lines.extend(["  ret i64 %rc", "}"])
        return rewritten.rstrip() + "\n\n" + "\n".join(body_lines) + "\n"

    def build_link_inputs(self, importer_ir: str) -> tuple[str, ...]:
        """Return native link inputs for ``cy build`` outputs.

        Static providers contribute their (content-addressed, extracted) object;
        dynamic providers contribute the image itself; forced-dynamic providers
        converge their `.cyd` objects into the output. Providers whose code is
        already solidified inside another imported `.cylib` are skipped.
        """

        provided = self._solidified_provider_fingerprints()
        inputs: list[str] = []
        for item in self.imports:
            if item.archive.fingerprint in provided and not item.is_dynamic_image:
                continue
            if item.is_dynamic_image and item.archive.path is not None:
                inputs.append(item.archive.path)
            elif item.forced_dynamic:
                dep_inputs = self._cyd_dependency_link_inputs(item, {})
                cache = CydCache(item.archive, dependency_link_inputs=dep_inputs)
                requests = self._requests_for(item, importer_ir)
                _ = cache.ensure(requests)
                inputs.extend(_materialize_objects(item.archive, cache.solidify(requests).objects))
            else:
                objects = {f"{item.module_name}/base": item.archive.native_object or b""}
                objects.update(item.archive.solidified_objects())
                inputs.extend(_materialize_objects(item.archive, objects))
        return tuple(inputs)

    def solidify_forced(
        self,
        importer_ir: str,
        truncation_session: ForcedTruncationSession | None = None,
    ) -> SolidifiedInterfaces:
        """Converge forced-dynamic providers for packaging an outer `.cylib`."""

        objects: dict[str, bytes] = {}
        ir_modules: dict[str, str] = {}
        interfaces: list[DynamicInterface] = []
        for item in self.imports:
            if not item.forced_dynamic:
                continue
            specs = (
                truncation_session.for_module(item.module_name)
                if truncation_session is not None
                else tuple(self._forced_specializations.get(item.module_name, ()))
            )
            dep_inputs = self._cyd_dependency_link_inputs(item, {})
            cache = CydCache(item.archive, dependency_link_inputs=dep_inputs)
            requests = requested_dynamic_entries(
                importer_ir, item.archive.manifest, specializations=specs
            )
            _ = cache.ensure(requests)
            solidified = cache.solidify(requests)
            objects.update(solidified.objects)
            ir_modules.update(solidified.ir_modules)
            interfaces.extend(solidified.interfaces)
        return SolidifiedInterfaces(
            objects=objects,
            interfaces=tuple(interfaces),
            ir_modules=ir_modules,
        )

    def _cyd_dependency_link_inputs(
        self,
        target: CylibImport,
        resolved_cyds: Mapping[str, str],
    ) -> tuple[str, ...]:
        """Collect native link inputs of sibling `.cylib` providers for linking ``target``'s `.cyd`."""

        provided = self._solidified_provider_fingerprints()
        dep_inputs: list[str] = []
        for dep in reversed(self.imports):
            if dep.module_name == target.module_name:
                continue
            if dep.module_name in resolved_cyds:
                dep_inputs.append(resolved_cyds[dep.module_name])
                continue
            if dep.is_dynamic_image and dep.archive.path is not None:
                dep_inputs.append(dep.archive.path)
                continue
            if dep.archive.fingerprint in provided:
                continue
            objects: dict[str, bytes] = {}
            if dep.archive.native_object:
                objects[f"{dep.module_name}/base"] = dep.archive.native_object
            objects.update(dep.archive.solidified_objects())
            if objects:
                dep_inputs.extend(_materialize_objects(dep.archive, objects))
        return tuple(dep_inputs)

    def _requests_for(self, item: CylibImport, importer_ir: str) -> list[DynamicEntryRequest]:
        return requested_dynamic_entries(
            importer_ir,
            item.archive.manifest,
            specializations=self._forced_specializations.get(item.module_name, ()),
        )

    def _solidified_provider_fingerprints(self) -> set[str]:
        fingerprints: set[str] = set()
        for item in self.imports:
            fingerprints.update(
                entry.provider_fingerprint for entry in item.archive.manifest.dynamic_interfaces
            )
        return fingerprints


def requested_dynamic_entries(
    importer_ir: str,
    manifest: CylibManifest,
    *,
    specializations: Sequence[ForcedSpecialization] = (),
) -> list[DynamicEntryRequest]:
    """Derive on-demand dynamic entries from external declarations and truncated generics."""

    declared = {m.group("quoted") or m.group("bare") for m in _DECLARE_RE.finditer(importer_ir)}
    requests: list[DynamicEntryRequest] = []
    for function in manifest.functions:
        if function.symbol in declared:
            requests.append(DynamicEntryRequest(function.qualified_name))
    for cls in manifest.classes:
        for method in cls.methods:
            if method.symbol in declared:
                requests.append(DynamicEntryRequest(method.qualified_name))
    for spec in specializations:
        descriptors = tuple(_type_descriptor_for_name(name) for name in spec.type_names)
        requests.append(
            DynamicEntryRequest(
                template=spec.template,
                type_arguments=descriptors,
                is_class_template=spec.is_class,
                target_symbol=spec.primary_symbol,
            )
        )
    return requests


def _type_descriptor_for_name(type_name: str) -> TypeDescriptor:
    """Build a canonical descriptor for a surface Cy type name."""

    sizes: dict[str, tuple[int, int]] = {
        "bool": (1, 1),
        "int8": (1, 1),
        "uint8": (1, 1),
        "int16": (2, 2),
        "uint16": (2, 2),
        "int32": (4, 4),
        "uint32": (4, 4),
        "float32": (4, 4),
        "int64": (8, 8),
        "uint64": (8, 8),
        "float64": (8, 8),
        "uref": (8, 8),
        "str": (16, 8),
    }
    size, align = sizes.get(type_name, (0, 8))
    return TypeDescriptor(name=type_name, size=size, align=align)


def discover_cylib_link_plan(
    filepath: str,
    *,
    search_paths: list[str] | None = None,
    forced_dynamic: tuple[str, ...] = (),
) -> CylibLinkPlan:
    """Walk the import closure of ``filepath`` and collect `.cylib` providers.

    Args:
        filepath: Importer source file.
        search_paths: Import search paths (defaults to the compiler's defaults).
        forced_dynamic: Module names the caller forces onto the dynamic rail.

    Raises:
        RuntimeError: If the closure cannot be loaded, a provider is invalid, or
            a forced-dynamic module is not a `.cylib` import.
    """

    from cyc.hir.modules import BUILTINS_DIR, ModuleLoadError, build_hir, find_module

    entry = os.path.abspath(filepath)
    if not os.path.isfile(entry) and not forced_dynamic:
        # Leave missing entry diagnostics (and mocked `compile_file` unit tests)
        # to the main compiler entry point.
        return CylibLinkPlan()
    paths = search_paths or [os.path.dirname(entry), os.getcwd()]
    builtin_root = os.path.abspath(BUILTINS_DIR) + os.sep
    imports: dict[str, CylibImport] = {}
    sources: list[str] = []
    seen: set[str] = {entry}
    pending: deque[str] = deque([entry])
    while pending:
        current = pending.popleft()
        try:
            module, _builder = build_hir(current)
            resolved = [(imp.module, find_module(imp.module, paths)) for imp in module.imports]
        except (ModuleLoadError, CylibError) as error:
            raise RuntimeError(str(error)) from error
        for name, module_file in resolved:
            if module_file is None:
                raise RuntimeError(f"Import module not found: {name}")
            absolute = os.path.abspath(module_file)
            if absolute.startswith(builtin_root) or absolute in seen:
                continue
            seen.add(absolute)
            pending.append(absolute)
            origin = template_origin_archive(absolute)
            if origin is None:
                sources.append(absolute)
                continue
            try:
                archive = open_cylib(origin)
            except CylibError as error:
                raise RuntimeError(f"invalid .cylib {origin}: {error}") from error
            _ = imports.setdefault(
                name, CylibImport(name, archive, forced_dynamic=name in forced_dynamic)
            )
    if "std" in forced_dynamic and "std" not in imports:
        from cyc.hir.std_prelude import STD_CYLIB_PATH

        if os.path.isfile(STD_CYLIB_PATH):
            try:
                std_archive = open_cylib(STD_CYLIB_PATH)
            except CylibError as error:
                raise RuntimeError(
                    f"invalid .cylib {STD_CYLIB_PATH}: {error}"
                ) from error
            imports["std"] = CylibImport("std", std_archive, forced_dynamic=True)
    unknown = sorted(set(forced_dynamic) - set(imports))
    if unknown:
        raise RuntimeError(f"--cylib-dynamic names non-.cylib imports: {', '.join(unknown)}")
    if not imports:
        return CylibLinkPlan()
    return CylibLinkPlan(imports=tuple(imports.values()), source_import_paths=tuple(sources))


def _materialize_objects(archive: CylibArchive, objects: Mapping[str, bytes]) -> list[str]:
    """Extract object payloads into a content-addressed cache directory."""

    directory = os.path.join(cylib_cache_root(), "cylib-objects", archive.fingerprint)
    # Pruning drops an entry of this cache by its age, so the use is recorded before the
    # objects are linked.
    _ = mark_cache_entry_used(directory)
    paths: list[str] = []
    for name, payload in sorted(objects.items()):
        path = os.path.join(directory, re.sub(r"[^A-Za-z0-9_.-]", "_", name) + ".o")
        if not os.path.exists(path) or _read(path) != payload:
            write_bytes_atomically(path, payload)
        paths.append(path)
    return paths


def _read(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def _collect_lifecycle_hooks(linked_ir: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Extract ordered constructor and destructor hook symbols from linked LLVM IR."""

    ctors: list[str] = []
    dtors: list[str] = []
    for line_match in _LIFECYCLE_LINE_RE.finditer(linked_ir):
        target = ctors if line_match.group("kind") == "ctors" else dtors
        for fn_match in _LIFECYCLE_FN_RE.finditer(line_match.group(0)):
            sym = fn_match.group("quoted") or fn_match.group("bare")
            if sym not in target:
                target.append(sym)
    return tuple(ctors), tuple(dtors)
