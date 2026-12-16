"""Automatic standard library prelude loading and on-demand `.cylib` linking.

Loads public declarations (`slice`, `str`, ...) from the precompiled
`stdlib/std.cylib` archive without ever consulting `stdlib/std.cyi` for ABI
or layout, while preserving `std.cyi` source spans for LSP navigation.
"""

from __future__ import annotations

import copy
import hashlib
import os
import pickle
import re
import sys
from collections.abc import Sequence
from typing import Final, cast

from cyc.cylib.archive import write_bytes_atomically
from cyc.cylib.errors import CylibError
from cyc.cylib.loader import (
    cylib_cache_root,
    materialize_template,
    open_cylib,
    remap_hir_provenance_to_cyi,
)
from cyc.grammar.lexer import parse
from cyc.hir.builder import HirBuilder
from cyc.hir.module_load_setup import tag_module_origin
from cyc.hir.nodes import HirClass, HirFunction, HirModule, HirNode, HirVarDecl

__all__: list[str] = [
    "STDLIB_DIR",
    "STD_CYLIB_PATH",
    "clear_std_prelude_cache",
    "inject_std_prelude",
    "ir_declares_unresolved_std_symbols",
    "load_std_prelude_declarations",
    "std_provider_ir_for_linking",
]

PROJECT_ROOT: Final[str] = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
STDLIB_DIR: Final[str] = os.path.join(PROJECT_ROOT, "stdlib")
STD_CYLIB_PATH: Final[str] = os.path.join(STDLIB_DIR, "std.cylib")

_STD_DECLARE_RE: Final[re.Pattern[str]] = re.compile(
    r'^declare\s+[^@\n]*@(?:"(?P<quoted>std__[^"]+)"|(?P<bare>std__[\w.$]+))\s*\(',
    re.MULTILINE,
)
_STD_DEFINE_RE: Final[re.Pattern[str]] = re.compile(
    r'^define\s+[^@\n]*@(?:"(?P<quoted>std__[^"]+)"|(?P<bare>std__[\w.$]+))\s*\(',
    re.MULTILINE,
)

# Cache keyed by (absolute_cylib_path, mtime_ns, size) so rebuilds invalidate automatically.
_PRELUDE_CACHE: dict[tuple[str, int, int], tuple[HirNode, ...]] = {}
_prelude_hir_cache_schema_hash_value: str | None = None


def _prelude_hir_cache_schema_hash() -> str:
    """Return a stable schema digest invalidating cached HIR when node definitions change."""

    global _prelude_hir_cache_schema_hash_value
    if _prelude_hir_cache_schema_hash_value is not None:
        return _prelude_hir_cache_schema_hash_value
    digest = hashlib.sha256()
    digest.update(f"py-{sys.version_info.major}.{sys.version_info.minor}".encode())
    hir_dir = os.path.dirname(os.path.abspath(__file__))
    for filename in (
        "std_prelude.py",
        "nodes.py",
        "expression_nodes.py",
        "statement_nodes.py",
        "type_nodes.py",
        "builder.py",
        "builder_expressions.py",
        "builder_statements.py",
        "builder_types.py",
    ):
        candidate = os.path.join(hir_dir, filename)
        try:
            with open(candidate, "rb") as handle:
                digest.update(filename.encode("utf-8"))
                digest.update(handle.read())
        except OSError:
            continue
    _prelude_hir_cache_schema_hash_value = digest.hexdigest()[:16]
    return _prelude_hir_cache_schema_hash_value


def _prelude_hir_cache_path(fingerprint: str) -> str:
    """Return the content-addressed disk cache path for parsed std prelude HIR."""

    schema = _prelude_hir_cache_schema_hash()
    return os.path.join(
        cylib_cache_root(),
        "cylib-templates",
        fingerprint,
        f"std-prelude-hir-{schema}.pkl",
    )


def _try_load_cached_prelude_decls(
    fingerprint: str,
    resolved_cylib_path: str,
) -> tuple[HirNode, ...] | None:
    """Load pre-parsed std prelude declarations from disk when verified by fingerprint."""

    cache_path = _prelude_hir_cache_path(fingerprint)
    if not os.path.isfile(cache_path):
        return None
    try:
        with open(cache_path, "rb") as handle:
            payload = cast(object, pickle.load(handle))
    except (OSError, EOFError, pickle.PickleError, AttributeError, ValueError):
        return None
    if not isinstance(payload, tuple):
        return None
    pair = cast(tuple[object, ...], payload)
    if len(pair) != 2:
        return None
    cached_path, raw_decls = pair
    if cached_path != resolved_cylib_path or not isinstance(raw_decls, tuple):
        return None
    items = cast(tuple[object, ...], raw_decls)
    decls: list[HirNode] = []
    for node in items:
        if not isinstance(node, HirNode):
            return None
        decls.append(node)
    return tuple(decls)


def _store_cached_prelude_decls(
    fingerprint: str,
    resolved_cylib_path: str,
    decls: tuple[HirNode, ...],
) -> None:
    """Persist parsed std prelude declarations atomically under the verified fingerprint."""

    cache_path = _prelude_hir_cache_path(fingerprint)
    try:
        data = pickle.dumps((resolved_cylib_path, decls), protocol=pickle.HIGHEST_PROTOCOL)
        write_bytes_atomically(cache_path, data)
    except (OSError, pickle.PickleError):
        return


def clear_std_prelude_cache() -> None:
    """Clear the cached semantic prelude declarations (intended for tests)."""

    _PRELUDE_CACHE.clear()


def _resolve_std_cylib_path(cylib_path: str | None = None) -> str | None:
    """Return the existing absolute path of `std.cylib`, or ``None`` if absent."""

    candidate = os.path.abspath(cylib_path or STD_CYLIB_PATH)
    if not os.path.isfile(candidate):
        return None
    return candidate


def _mark_prelude_node(node: HirNode) -> None:
    """Tag a declaration and its class members as originating from the `std` prelude."""

    node.provenance.is_std_prelude = True
    node.provenance.origin_module_name = "std"
    if isinstance(node, HirFunction):
        for param in node.params:
            param.provenance.is_std_prelude = True
            param.provenance.origin_module_name = "std"
    if isinstance(node, HirClass):
        for member in node.members:
            _mark_prelude_node(member)


def load_std_prelude_declarations(
    cylib_path: str | None = None,
) -> tuple[HirNode, ...]:
    """Load and cache public HIR declarations from `stdlib/std.cylib`.

    Only the fingerprinted binary `.cylib` container is read; `.cyi` files on
    disk are never consulted.
    """

    resolved = _resolve_std_cylib_path(cylib_path)
    if resolved is None:
        return ()
    try:
        stat_result = os.stat(resolved)
    except OSError:
        return ()
    cache_key = (resolved, stat_result.st_mtime_ns, stat_result.st_size)
    cached = _PRELUDE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    archive = open_cylib(resolved)
    cached_disk = _try_load_cached_prelude_decls(archive.fingerprint, resolved)
    if cached_disk is not None:
        _PRELUDE_CACHE.clear()
        _PRELUDE_CACHE[cache_key] = cached_disk
        return cached_disk
    materialized = materialize_template(archive, "std")
    with open(materialized.source_path, encoding="utf-8") as handle:
        template_source = handle.read()
    std_module = HirBuilder("std").visit(parse(template_source))
    if not isinstance(std_module, HirModule):
        raise CylibError(f"failed to parse std template from {resolved}")
    std_module.source_path = os.path.abspath(materialized.source_path)
    tag_module_origin(std_module)
    remap_hir_provenance_to_cyi(std_module, resolved)
    public_decls: list[HirNode] = []
    for decl in std_module.declarations:
        if decl.provenance.origin_module_name != "std":
            continue
        if isinstance(decl, HirClass) and (
            not decl.name.startswith("_") or bool(decl.generic_params)
        ):
            _mark_prelude_node(decl)
            public_decls.append(decl)
        elif isinstance(decl, HirFunction):
            name = decl.source_name or decl.name
            if not name.startswith("_") and name != "main" and not decl.is_lambda_function:
                _mark_prelude_node(decl)
                public_decls.append(decl)
        elif isinstance(decl, HirVarDecl) and not decl.name.startswith("_"):
            _mark_prelude_node(decl)
            public_decls.append(decl)

    result = tuple(public_decls)
    _store_cached_prelude_decls(archive.fingerprint, resolved, result)
    _PRELUDE_CACHE.clear()
    _PRELUDE_CACHE[cache_key] = result
    return result


def inject_std_prelude(
    hir_module: HirModule,
    *,
    cylib_path: str | None = None,
) -> None:
    """Inject independent deep copies of `std.cylib` prelude declarations into ``hir_module``.

    Any top-level declaration already defined by ``hir_module`` takes precedence
    over the corresponding prelude declaration.
    """

    prelude_decls = load_std_prelude_declarations(cylib_path=cylib_path)
    if not prelude_decls:
        return
    existing_names = {
        decl.name
        for decl in hir_module.declarations
        if isinstance(decl, (HirClass, HirFunction, HirVarDecl))
    }
    injected: list[HirNode] = []
    for decl in prelude_decls:
        if isinstance(decl, (HirClass, HirFunction, HirVarDecl)) and decl.name in existing_names:
            continue
        injected.append(copy.deepcopy(decl))
    if not injected:
        return
    hir_module.declarations = injected + hir_module.declarations
    hir_module.body = injected + hir_module.body


def ir_declares_unresolved_std_symbols(
    main_ir: str,
    *,
    defined_in: Sequence[str] = (),
) -> bool:
    """Return whether ``main_ir`` declares any ``std__*`` symbol not defined in ``defined_in``."""

    declared = {
        match.group("quoted") or match.group("bare")
        for match in _STD_DECLARE_RE.finditer(main_ir)
    }
    if not declared:
        return False
    defined: set[str] = {
        match.group("quoted") or match.group("bare")
        for match in _STD_DEFINE_RE.finditer(main_ir)
    }
    for ir_module in defined_in:
        for match in _STD_DEFINE_RE.finditer(ir_module):
            defined.add(match.group("quoted") or match.group("bare"))
    return bool(declared - defined)


def std_provider_ir_for_linking(cylib_path: str | None = None) -> str | None:
    """Return the precompiled LLVM IR payload from `stdlib/std.cylib` for linking."""

    resolved = _resolve_std_cylib_path(cylib_path)
    if resolved is None:
        return None
    try:
        archive = open_cylib(resolved)
    except CylibError:
        return None
    return archive.provider_ir
