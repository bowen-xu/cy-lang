"""Locate, verify, and materialize `.cylib` providers for importers.

Importers trust only the `.cylib` container: the template that rebuilds the
provider's HIR is extracted from the fingerprinted ``template`` section into a
content-addressed cache directory, and is rewritten whenever the cached copy no
longer matches the archive. `.cyi` stubs are never consulted.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Final

from cyc.atomic_file import write_bytes_atomically
from cyc.cache_root import cy_cache_root, mark_cache_entry_used
from cyc.cylib.archive import CylibArchive
from cyc.cylib.cyi_exporter import cyi_path_for
from cyc.cylib.errors import CylibFormatError
from cyc.cylib.json_codec import load_json_object
from cyc.cylib.manifest import CyiSpan, FunctionSignature
from cyc.hir.nodes import HirClass, HirFunction, HirModule, HirNode, HirVarDecl

__all__: list[str] = [
    "CYLIB_SUFFIX",
    "MaterializedTemplate",
    "cylib_cache_root",
    "find_cylib",
    "materialize_cylib_import",
    "materialize_template",
    "open_cylib",
    "remap_hir_provenance_to_cyi",
    "template_origin_archive",
]

CYLIB_SUFFIX: Final[str] = ".cylib"
_TEMPLATE_DIR: Final[str] = "cylib-templates"
_ORIGIN_FILE: Final[str] = ".cylib-origin"


@dataclass(frozen=True, slots=True)
class MaterializedTemplate:
    """Template source extracted from a verified `.cylib`.

    Attributes:
        archive_path: Absolute path of the provider `.cylib`.
        fingerprint: Provider content fingerprint.
        module_name: Import name the template was materialized for.
        source_path: Absolute path of the materialized `.cy` template.
    """

    archive_path: str
    fingerprint: str
    module_name: str
    source_path: str


def cylib_cache_root() -> str:
    """Return the Cy cache root (same policy as ``cyc.support.cy_cache_root``)."""

    return cy_cache_root()


def open_cylib(path: str) -> CylibArchive:
    """Read and verify a `.cylib`, memoized by path, size, and modification time."""

    absolute = os.path.abspath(path)
    try:
        status = os.stat(absolute)
    except OSError as error:
        raise CylibFormatError(f"cannot stat .cylib {absolute}: {error}") from error
    return _read_archive_cached(absolute, status.st_mtime_ns, status.st_size)


def find_cylib(name: str, search_paths: list[str]) -> str | None:
    """Locate ``<name>.cylib`` (dotted names map to directories) on the search paths."""

    parts = name.split(".")
    for directory in search_paths:
        for candidate in (
            os.path.join(directory, f"{name}{CYLIB_SUFFIX}"),
            os.path.join(directory, *parts) + CYLIB_SUFFIX,
        ):
            if os.path.isfile(candidate):
                return os.path.abspath(candidate)
    return None


def materialize_template(archive: CylibArchive, module_name: str) -> MaterializedTemplate:
    """Extract the archive's template into the content-addressed template cache.

    The cached file is compared with the archive on every call and rewritten if
    it was modified, so a tampered cache copy can never reach the compiler.

    Args:
        archive: Verified provider archive (must carry a path).
        module_name: Dotted import name; determines the template file layout.

    Returns:
        Description of the materialized template.
    """

    if archive.path is None:
        raise CylibFormatError("only archives read from disk can be materialized")
    root = os.path.join(cylib_cache_root(), _TEMPLATE_DIR, archive.fingerprint)
    # Pruning drops an entry of this cache by its age, so the use is recorded before the
    # template is read.
    _ = mark_cache_entry_used(root)
    source_path = os.path.join(root, *module_name.split(".")) + ".cy"
    expected = archive.template_source.encode("utf-8")
    if _read_bytes(source_path) != expected:
        write_bytes_atomically(source_path, expected)
    origin = json.dumps(
        {
            "cylib": archive.path,
            "fingerprint": archive.fingerprint,
            "module": module_name,
        },
        sort_keys=True,
    ).encode("utf-8")
    origin_path = os.path.join(root, _ORIGIN_FILE)
    if _read_bytes(origin_path) != origin:
        write_bytes_atomically(origin_path, origin)
    return MaterializedTemplate(
        archive_path=archive.path,
        fingerprint=archive.fingerprint,
        module_name=module_name,
        source_path=source_path,
    )


def materialize_cylib_import(cylib_path: str, module_name: str) -> str:
    """Return the trusted template source path that stands in for an imported `.cylib`."""

    return materialize_template(open_cylib(cylib_path), module_name).source_path


def template_origin_archive(path: str) -> str | None:
    """Return the `.cylib` a materialized template came from, or ``None`` for real sources."""

    root = os.path.join(os.path.abspath(cylib_cache_root()), _TEMPLATE_DIR) + os.sep
    directory = os.path.dirname(os.path.abspath(path))
    while directory.startswith(root):
        origin_path = os.path.join(directory, _ORIGIN_FILE)
        payload = _read_bytes(origin_path)
        if payload is not None:
            return load_json_object(payload, context=origin_path).text("cylib")
        directory = os.path.dirname(directory)
    return None


def remap_hir_provenance_to_cyi(hir_module: HirModule, cylib_path: str) -> None:
    """Point a loaded `.cylib` module's declaration provenance and spans at its `.cyi`.

    This reads only the verified `.cylib` manifest (`cyi_spans` and interface
    descriptors); it never reads or parses any `.cyi` file on disk.
    """

    archive = open_cylib(cylib_path)
    stub_path = cyi_path_for(os.path.abspath(cylib_path))
    spans = archive.manifest.cyi_spans
    top_level_sigs = _index_function_signatures(archive.manifest.functions)
    class_method_sigs = {
        cls_sig.name: _index_function_signatures(cls_sig.methods)
        for cls_sig in archive.manifest.classes
    }
    fn_ordinals: dict[str, int] = {}
    for decl in hir_module.body:
        span, sig = _resolve_decl_metadata(decl, spans, top_level_sigs, fn_ordinals)
        _apply_cyi_provenance(decl, stub_path, archive.fingerprint, span, sig)
        if isinstance(decl, HirClass):
            member_ordinals: dict[str, int] = {}
            method_sigs = class_method_sigs.get(decl.name, {})
            for member in decl.members:
                member_span, member_sig = _resolve_member_metadata(
                    decl.name, member, spans, method_sigs, member_ordinals
                )
                _apply_cyi_provenance(
                    member, stub_path, archive.fingerprint, member_span, member_sig
                )


def _index_function_signatures(
    signatures: tuple[FunctionSignature, ...],
) -> dict[str, list[FunctionSignature]]:
    """Group manifest function signatures by source name in declaration order."""

    indexed: dict[str, list[FunctionSignature]] = {}
    for sig in signatures:
        indexed.setdefault(sig.name, []).append(sig)
    return indexed


def _resolve_decl_metadata(
    node: HirNode,
    spans: Mapping[str, CyiSpan],
    signatures: Mapping[str, list[FunctionSignature]],
    ordinals: dict[str, int],
) -> tuple[CyiSpan | None, FunctionSignature | None]:
    if isinstance(node, HirFunction):
        name = node.source_name or node.name
        if name.startswith("_") or name == "main" or node.is_lambda_function:
            return None, None
        ordinal = ordinals.get(name, 0)
        ordinals[name] = ordinal + 1
        span = spans.get(f"{name}#{ordinal}") or spans.get(name)
        overloads = signatures.get(name, ())
        sig = overloads[ordinal] if ordinal < len(overloads) else None
        return span, sig
    if isinstance(node, (HirClass, HirVarDecl)):
        return spans.get(node.name), None
    return None, None


def _resolve_member_metadata(
    class_name: str,
    member: HirNode,
    spans: Mapping[str, CyiSpan],
    signatures: Mapping[str, list[FunctionSignature]],
    ordinals: dict[str, int],
) -> tuple[CyiSpan | None, FunctionSignature | None]:
    if isinstance(member, HirFunction):
        source_name = member.source_name or member.name
        if source_name.startswith("_") and not (
            len(source_name) > 4 and source_name[:2] == "_" * 2 and source_name[-2:] == "_" * 2
        ):
            return None, None
        key = f"{class_name}.{source_name}"
        ordinal = ordinals.get(key, 0)
        ordinals[key] = ordinal + 1
        span = spans.get(f"{key}#{ordinal}") or spans.get(key)
        overloads = signatures.get(source_name, ())
        sig = overloads[ordinal] if ordinal < len(overloads) else None
        return span, sig
    if isinstance(member, HirVarDecl):
        return spans.get(f"{class_name}.{member.name}"), None
    return None, None


def _apply_cyi_provenance(
    node: HirNode,
    stub_path: str,
    fingerprint: str,
    cyi_span: CyiSpan | None,
    signature: FunctionSignature | None,
) -> None:
    node.provenance.origin_source_path = stub_path
    node.provenance.origin_source_digest = fingerprint
    if cyi_span is not None:
        node.provenance.span = cyi_span.to_source_span()
        node.provenance.name_span = cyi_span.to_name_span()
    if (
        isinstance(node, HirFunction)
        and signature is not None
        and signature.is_interface
        and signature.symbol is not None
    ):
        node.provenance.provider_sealed_interface = True
        node.provenance.provider_exception_may_unwind = signature.exception_effect.may_unwind
        node.symbol_identity.abi_name_override = signature.symbol


@lru_cache(maxsize=64)
def _read_archive_cached(path: str, mtime_ns: int, size: int) -> CylibArchive:
    """Memoized archive read; the stat values are part of the cache key only."""

    del mtime_ns, size
    return CylibArchive.read(path)


def _read_bytes(path: str) -> bytes | None:
    """Return file bytes or ``None`` when the file does not exist."""

    try:
        with open(path, "rb") as handle:
            return handle.read()
    except FileNotFoundError:
        return None
