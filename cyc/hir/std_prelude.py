"""Automatic standard library prelude loading and on-demand `.cylib` linking.

Loads public declarations (`slice`, `str`, ...) from the precompiled
`stdlib/std.cylib` archive without ever consulting `stdlib/std.cyi` for ABI
or layout, while preserving `std.cyi` source spans for LSP navigation.
"""

from __future__ import annotations

import copy
import os
import re
from collections.abc import Sequence
from typing import Final

from cyc.cylib.errors import CylibError
from cyc.cylib.loader import (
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
    if isinstance(node, HirClass):
        for member in node.members:
            member.provenance.is_std_prelude = True
            member.provenance.origin_module_name = "std"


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
        if isinstance(decl, HirClass) and not decl.name.startswith("_"):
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
